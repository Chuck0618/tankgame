#include "arena.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <stdexcept>

namespace arena {
static const std::unordered_map<std::string, std::pair<double, double>> DIRECTIONS = {
    {"N", {0, -1}}, {"NE", {1, -1}}, {"E", {1, 0}}, {"SE", {1, 1}},
    {"S", {0, 1}}, {"SW", {-1, 1}}, {"W", {-1, 0}}, {"NW", {-1, -1}}, {"STAY", {0, 0}},
};
static double round3(double value) { return std::round(value * 1000.0) / 1000.0; }

Engine::Engine(GameConfig config_, std::vector<std::string> names_)
    : config(config_), names(std::move(names_)), rng(std::random_device{}()) {
    rng.seed(rng() ^ static_cast<unsigned long>(
        std::chrono::high_resolution_clock::now().time_since_epoch().count()));
    reset();
}

void Engine::reset() {
    walls = default_walls();
    const auto spawns = random_spawns();
    tanks.clear();
    const std::vector<std::string> angles = {"N", "NE", "E", "SE", "S", "SW", "W", "NW"};
    for (size_t i = 0; i < names.size(); ++i) {
        auto [x, y] = spawns[i];
        Tank tank; tank.id = "T" + std::to_string(i + 1); tank.name = names[i];
        tank.x = x; tank.y = y; tank.hp = config.max_hp;
        tank.ammo = config.ammo_infinite ? -1 : config.ammo_limit;
        tank.angle = angles[rng() % angles.size()];
        tanks.push_back(std::move(tank));
    }
    bullets.clear(); events.clear(); snapshots.clear();
    frame_id = 1; bullet_sequence = 0; status = "preparing";
    time_left = config.match_seconds; match_result = nullptr;
}

std::vector<std::pair<double, double>> Engine::random_spawns() {
    std::vector<std::pair<double, double>> chosen;
    std::uniform_real_distribution<double> xs(55.0, config.width - 55.0);
    std::uniform_real_distribution<double> ys(55.0, config.height - 55.0);
    for (size_t i = 0; i < names.size(); ++i) {
        bool found = false;
        for (int attempt = 0; attempt < 400 && !found; ++attempt) {
            double x = xs(rng), y = ys(rng);
            if (blocked(x, y, 24)) continue;
            found = true;
            for (const auto &[px, py] : chosen) {
                if (std::hypot(x - px, y - py) < 90.0) { found = false; break; }
            }
            if (found) chosen.emplace_back(x, y);
        }
        // Deterministic fallback is used only if random rejection cannot find space.
        for (double y = 60; y < config.height && !found; y += 100) {
            for (double x = 60; x < config.width && !found; x += 100) {
                if (blocked(x, y, 24)) continue;
                bool spaced = true;
                for (const auto &[px, py] : chosen) {
                    if (std::hypot(x - px, y - py) < 60.0) { spaced = false; break; }
                }
                if (spaced) { chosen.emplace_back(x, y); found = true; }
            }
        }
        if (!found) throw std::runtime_error("map has insufficient safe spawn space");
    }
    return chosen;
}

std::vector<Wall> Engine::default_walls() const {
    return {
        {220, 130, 26, 150}, {220, 130, 170, 26},
        {710, 320, 26, 150}, {566, 444, 170, 26},
        {430, 245, 100, 26}, {430, 245, 26, 110},
        {110, 360, 120, 22}, {730, 110, 110, 22},
    };
}

void Engine::start() {
    if (status == "ended") reset();
    if (status == "preparing") status = "running";
}
void Engine::toggle_pause() {
    if (status == "running") status = "paused";
    else if (status == "paused") status = "running";
}

Tank *Engine::by_id(const std::string &id) {
    for (auto &tank : tanks) if (tank.id == id) return &tank;
    return nullptr;
}
std::vector<Tank *> Engine::alive_tanks() {
    std::vector<Tank *> result;
    for (auto &tank : tanks) if (tank.alive) result.push_back(&tank);
    return result;
}

json Engine::tank_dict(const Tank &tank) const {
    return {
        {"id", tank.id}, {"name", tank.name}, {"x", round3(tank.x)}, {"y", round3(tank.y)},
        {"hp", tank.hp}, {"max_hp", config.max_hp}, {"angle", tank.angle},
        {"alive", tank.alive}, {"cooldown_ready", tank.cooldown <= 0},
        {"kills", tank.kills}, {"deaths", tank.deaths}, {"connected", tank.connected},
        {"last_action", tank.last_action}, {"last_fire", tank.last_fire},
        {"ammo", config.ammo_infinite ? json(nullptr) : json(tank.ammo)},
        {"ammo_infinite", config.ammo_infinite}, {"wall_touching", tank.wall_touching},
    };
}
json Engine::bullet_dict(const Bullet &bullet) const {
    return {{"id", bullet.id}, {"x", round3(bullet.x)}, {"y", round3(bullet.y)},
            {"vx", round3(bullet.vx)}, {"vy", round3(bullet.vy)}, {"owner_id", bullet.owner_id}};
}

json Engine::state_for(const std::string &tank_id) const {
    const Tank *me = nullptr;
    for (const auto &tank : tanks) if (tank.id == tank_id) me = &tank;
    if (!me) throw std::invalid_argument("unknown tank id");
    json enemies = json::array();
    for (const auto &enemy : tanks) {
        if (!enemy.alive || enemy.id == me->id) continue;
        json item = tank_dict(enemy);
        item["distance"] = round3(std::hypot(enemy.x - me->x, enemy.y - me->y));
        enemies.push_back(std::move(item));
    }
    json bullet_list = json::array();
    for (const auto &bullet : bullets) bullet_list.push_back(bullet_dict(bullet));
    json wall_list = json::array();
    for (const auto &wall : walls) wall_list.push_back({{"x", wall.x}, {"y", wall.y}, {"w", wall.w}, {"h", wall.h}});
    return {{"type", "STATE_UPDATE"}, {"frame_id", frame_id}, {"time_left", round3(time_left)},
            {"map_width", config.width}, {"map_height", config.height},
            {"me", tank_dict(*me)}, {"enemies", std::move(enemies)},
            {"bullets", std::move(bullet_list)}, {"walls", std::move(wall_list)}};
}

json Engine::snapshot() const {
    json tank_list = json::array();
    for (const auto &tank : tanks) tank_list.push_back(tank_dict(tank));
    json bullet_list = json::array();
    for (const auto &bullet : bullets) bullet_list.push_back(bullet_dict(bullet));
    json wall_list = json::array();
    for (const auto &wall : walls) wall_list.push_back({{"x", wall.x}, {"y", wall.y}, {"w", wall.w}, {"h", wall.h}});
    return {{"type", "GAME_SNAPSHOT"}, {"frame_id", frame_id}, {"time_left", round3(time_left)},
            {"status", status}, {"map_width", config.width}, {"map_height", config.height},
            {"walls", std::move(wall_list)}, {"tanks", std::move(tank_list)},
            {"bullets", std::move(bullet_list)}, {"events", events}, {"result", match_result}};
}

bool Engine::blocked(double x, double y, double half) const {
    if (x - half < 0 || y - half < 0 || x + half > config.width || y + half > config.height) return true;
    for (const auto &wall : walls) {
        if (x + half > wall.x && x - half < wall.x + wall.w &&
            y + half > wall.y && y - half < wall.y + wall.h) return true;
    }
    return false;
}

void Engine::move_tank(Tank &tank, const std::string &direction) {
    auto found = DIRECTIONS.find(direction);
    auto vector = found == DIRECTIONS.end() ? DIRECTIONS.at("STAY") : found->second;
    double dx = vector.first, dy = vector.second;
    if (dx != 0 && dy != 0) { dx *= std::sqrt(.5); dy *= std::sqrt(.5); }
    const double scale = config.tank_speed * config.tick_ms / 1000.0;
    dx *= scale; dy *= scale;
    if (!blocked(tank.x + dx, tank.y + dy)) { tank.x += dx; tank.y += dy; }
    else if (dx != 0 && !blocked(tank.x + dx, tank.y)) tank.x += dx;
    else if (dy != 0 && !blocked(tank.x, tank.y + dy)) tank.y += dy;
    if (direction != "STAY") tank.angle = direction;
}

void Engine::fire(Tank &tank, Tank &target) {
    const double dx = target.x - tank.x, dy = target.y - tank.y;
    const double length = std::hypot(dx, dy);
    if (length == 0) return;
    const double vx = dx / length * config.bullet_speed, vy = dy / length * config.bullet_speed;
    bullets.push_back({++bullet_sequence, tank.x + dx / length * 22, tank.y + dy / length * 22, vx, vy, tank.id});
    tank.cooldown = config.bullet_cooldown;
    if (!config.ammo_infinite) tank.ammo = std::max(0, tank.ammo - 1);
    events.push_back({{"type", "SHOT"}, {"source", tank.id}, {"target", target.id}});
}

bool Engine::point_blocked(double x, double y, double radius) const {
    if (x < 0 || y < 0 || x > config.width || y > config.height) return true;
    for (const auto &wall : walls) {
        if (x + radius > wall.x && x - radius < wall.x + wall.w &&
            y + radius > wall.y && y - radius < wall.y + wall.h) return true;
    }
    return false;
}

bool Engine::bullet_hit(Bullet &bullet) {
    if (point_blocked(bullet.x, bullet.y)) {
        events.push_back({{"type", "WALL_HIT"}, {"bullet", bullet.id}}); return true;
    }
    for (auto &tank : tanks) {
        if (!tank.alive || tank.id == bullet.owner_id) continue;
        if (std::abs(bullet.x - tank.x) <= 18 && std::abs(bullet.y - tank.y) <= 18) {
            tank.hp = std::max(0, tank.hp - config.bullet_damage);
            events.push_back({{"type", "HIT"}, {"source", bullet.owner_id}, {"target", tank.id}, {"hp", tank.hp}});
            if (tank.hp == 0) {
                tank.alive = false; ++tank.deaths;
                if (auto owner = by_id(bullet.owner_id)) ++owner->kills;
                events.push_back({{"type", "DESTROY"}, {"source", bullet.owner_id}, {"target", tank.id}});
            }
            return true;
        }
    }
    return false;
}

void Engine::move_bullets() {
    std::vector<Bullet> survivors;
    for (auto bullet : bullets) {
        const double distance = std::hypot(bullet.vx, bullet.vy) * config.tick_ms / 1000.0;
        const int steps = std::max(1, static_cast<int>(std::ceil(distance / 4.0)));
        bool hit = false;
        for (int i = 0; i < steps; ++i) {
            bullet.x += bullet.vx * config.tick_ms / 1000.0 / steps;
            bullet.y += bullet.vy * config.tick_ms / 1000.0 / steps;
            if (bullet_hit(bullet)) { hit = true; break; }
        }
        if (!hit) survivors.push_back(std::move(bullet));
    }
    bullets = std::move(survivors);
}

void Engine::collide_tanks() {
    auto alive = alive_tanks();
    for (size_t i = 0; i < alive.size(); ++i) {
        for (size_t j = i + 1; j < alive.size(); ++j) {
            auto &first = *alive[i]; auto &second = *alive[j];
            if (!first.alive || !second.alive) continue;
            if (std::abs(first.x - second.x) < 30 && std::abs(first.y - second.y) < 30) {
                first.alive = second.alive = false; ++first.deaths; ++second.deaths;
                events.push_back({{"type", "COLLISION"}, {"tanks", {first.id, second.id}}});
            }
        }
    }
}

bool Engine::touching_wall(const Tank &tank) const {
    const double half = 15, margin = config.wall_damage_range;
    if (tank.x - half <= margin || tank.y - half <= margin ||
        tank.x + half >= config.width - margin || tank.y + half >= config.height - margin) return true;
    for (const auto &wall : walls) {
        if (tank.x + half > wall.x - margin && tank.x - half < wall.x + wall.w + margin &&
            tank.y + half > wall.y - margin && tank.y - half < wall.y + wall.h + margin) return true;
    }
    return false;
}

void Engine::apply_wall_damage(double dt) {
    for (auto &tank : tanks) {
        tank.wall_touching = tank.alive && touching_wall(tank);
        if (!tank.alive || !tank.wall_touching) { tank.wall_damage_carry = 0; continue; }
        tank.wall_damage_carry += config.wall_damage_rate * dt;
        const int damage = static_cast<int>(std::floor(tank.wall_damage_carry));
        if (damage <= 0) continue;
        tank.wall_damage_carry -= damage;
        tank.hp = std::max(0, tank.hp - damage);
        events.push_back({{"type", "WALL_DAMAGE"}, {"target", tank.id}, {"hp", tank.hp}});
        if (tank.hp == 0) {
            tank.alive = false; ++tank.deaths;
            events.push_back({{"type", "DESTROY"}, {"source", nullptr}, {"target", tank.id}});
        }
    }
}

ValidatedAction Engine::validate_action(Tank &tank, const json *action) {
    ValidatedAction result;
    if (!tank.alive || !action || !action->is_object()) return result;
    auto frame = action->find("frame_id");
    if (frame == action->end() || !frame->is_number_integer() || frame->get<int>() != frame_id) return result;
    auto found = action->find("action");
    if (found == action->end() || !found->is_object()) return result;
    std::string move = "STAY";
    auto move_field = found->find("move");
    if (move_field != found->end() && move_field->is_string()) move = move_field->get<std::string>();
    result.move = DIRECTIONS.count(move) ? move : "STAY";
    auto fire_field = found->find("fire");
    result.fire = fire_field != found->end() && fire_field->is_boolean() && fire_field->get<bool>();
    std::string target;
    auto target_field = found->find("target_id");
    if (target_field != found->end() && target_field->is_string()) target = target_field->get<std::string>();
    result.target = by_id(target);
    if (tank.cooldown > 0 || !result.target || !result.target->alive ||
        (!config.ammo_infinite && tank.ammo <= 0)) result.fire = false;
    return result;
}

json Engine::step(const std::unordered_map<std::string, json> &actions) {
    if (status != "running") return snapshot();
    events.clear();
    const double dt = config.tick_ms / 1000.0;
    for (auto &tank : tanks) tank.cooldown = std::max(0.0, tank.cooldown - dt);
    for (auto &tank : tanks) {
        if (!tank.alive) continue;
        auto found = actions.find(tank.id);
        const json *raw = found == actions.end() ? nullptr : &found->second;
        auto action = validate_action(tank, raw);
        move_tank(tank, action.move);
        if (action.fire) fire(tank, *action.target);
        tank.last_action = action.move; tank.last_fire = action.fire;
    }
    apply_wall_damage(dt);
    move_bullets(); collide_tanks();
    time_left = std::max(0.0, time_left - dt); ++frame_id;
    if (time_left <= 0 || (tanks.size() > 1 && alive_tanks().size() <= 1)) finish(time_left <= 0 ? "time" : "elimination");
    auto current = snapshot(); snapshots.push_back(current); return current;
}

void Engine::finish(const std::string &reason) {
    if (status == "ended") return;
    status = "ended";
    std::vector<Tank *> candidates = alive_tanks();
    if (candidates.empty()) for (auto &tank : tanks) candidates.push_back(&tank);
    Tank *winner = nullptr;
    if (!candidates.empty()) {
        winner = candidates[0];
        for (auto tank : candidates) {
            if (tank->kills > winner->kills ||
                (tank->kills == winner->kills && tank->hp > winner->hp) ||
                (tank->kills == winner->kills && tank->hp == winner->hp && tank->deaths < winner->deaths)) winner = tank;
        }
    }
    match_result = {{"reason", reason}, {"winner_id", winner ? winner->id : nullptr},
                    {"winner_name", winner ? winner->name : nullptr}};
    json event = {{"type", "MATCH_END"}}; event.update(match_result); events.push_back(std::move(event));
}

json Engine::replay() const {
    json cfg = {{"width", config.width}, {"height", config.height}, {"tick_ms", config.tick_ms},
                {"match_seconds", config.match_seconds}, {"tank_speed", config.tank_speed},
                {"bullet_speed", config.bullet_speed}, {"bullet_cooldown", config.bullet_cooldown},
                {"bullet_damage", config.bullet_damage}, {"max_hp", config.max_hp},
                {"ammo_limit", config.ammo_limit}, {"ammo_infinite", config.ammo_infinite},
                {"wall_damage_rate", config.wall_damage_rate},
                {"wall_damage_range", config.wall_damage_range}};
    return {{"format", "tank-arena-replay-v1"}, {"config", std::move(cfg)},
            {"names", names}, {"result", match_result}, {"snapshots", snapshots}};
}
}
