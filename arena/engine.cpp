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

static double direction_angle(const std::string &direction) {
    auto found = DIRECTIONS.find(direction);
    if (found == DIRECTIONS.end() || direction == "STAY") return 0.0;
    return std::atan2(found->second.second, found->second.first);
}

static std::string nearest_direction(double angle) {
    static const std::vector<std::string> directions = {"E", "SE", "S", "SW", "W", "NW", "N", "NE"};
    const double step = std::acos(-1.0) / 4.0;
    int index = static_cast<int>(std::round(angle / step)) % 8;
    if (index < 0) index += 8;
    return directions[index];
}

Engine::Engine(GameConfig config_, std::vector<std::string> names_)
    : config(config_), names(std::move(names_)), rng(std::random_device{}()) {
    rng.seed(rng() ^ static_cast<unsigned long>(
        std::chrono::high_resolution_clock::now().time_since_epoch().count()));
    reset();
}

void Engine::reset() {
    walls = random_walls();
    const auto spawns = random_spawns();
    tanks.clear();
    const std::vector<std::string> angles = {"N", "NE", "E", "SE", "S", "SW", "W", "NW"};
    for (size_t i = 0; i < names.size(); ++i) {
        auto [x, y] = spawns[i];
        Tank tank; tank.id = "T" + std::to_string(i + 1); tank.name = names[i];
        tank.x = x; tank.y = y; tank.hp = config.max_hp;
        tank.ammo = config.ammo_infinite ? -1 : config.ammo_limit;
        tank.angle = angles[rng() % angles.size()];
        tank.turret_angle = direction_angle(tank.angle);
        tanks.push_back(std::move(tank));
    }
    add_fortress();
    bullets.clear(); events.clear(); snapshots.clear();
    frame_id = 1; bullet_sequence = 0; status = "waiting";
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
            if (config.fortress_enabled && std::hypot(x - config.width / 2, y - config.height / 2) < 120) continue;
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
            if (config.fortress_enabled && std::hypot(x - config.width / 2, y - config.height / 2) < 120) continue;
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

std::vector<Wall> Engine::random_walls() {
    std::vector<Wall> result;
    const int count = 6 + static_cast<int>(rng() % 5);
    std::uniform_real_distribution<double> xs(35, config.width - 200);
    std::uniform_real_distribution<double> ys(35, config.height - 170);
    std::uniform_real_distribution<double> ws(24, 165);
    std::uniform_real_distribution<double> hs(22, 125);
    for (int i = 0; i < count; ++i) {
        // Rejection sampling keeps a visible gap, so rectangles can neither
        // overlap nor collapse into a single ambiguous collision surface.
        for (int attempt = 0; attempt < 250; ++attempt) {
            double w = std::round(ws(rng)), h = std::round(hs(rng));
            double x = std::round(xs(rng)), y = std::round(ys(rng));
            if (config.fortress_enabled) {
                const double cx = config.width / 2, cy = config.height / 2;
                if (x < cx + 125 && x + w > cx - 125 && y < cy + 100 && y + h > cy - 100) continue;
            }
            constexpr double gap = 10.0;
            const bool overlaps = std::any_of(result.begin(), result.end(), [&](const Wall &other) {
                return x < other.x + other.w + gap && x + w + gap > other.x &&
                       y < other.y + other.h + gap && y + h + gap > other.y;
            });
            if (overlaps) continue;
            result.push_back({x, y, w, h});
            break;
        }
    }
    return result;
}

void Engine::add_fortress() {
    if (!config.fortress_enabled || by_id("FORT")) return;
    Tank fort;
    fort.id = "FORT"; fort.name = "Central Fortress";
    fort.x = config.width / 2; fort.y = config.height / 2;
    fort.hp = config.fortress_hp; fort.fortress = true; fort.connected = true;
    fort.ammo = -1; fort.angle = "S"; fort.turret_angle = direction_angle("S");
    fort.aim_angle = fort.turret_angle;
    fort.last_x = fort.x; fort.last_y = fort.y;
    tanks.push_back(std::move(fort));
}

void Engine::sync_fortress() {
    if (config.fortress_enabled) {
        add_fortress();
        if (auto fort = by_id("FORT")) fort->hp = config.fortress_hp;
    } else {
        tanks.erase(std::remove_if(tanks.begin(), tanks.end(), [](const Tank &tank) { return tank.fortress; }), tanks.end());
    }
}

int Engine::living_players() const {
    return std::count_if(tanks.begin(), tanks.end(), [](const Tank &tank) { return !tank.fortress && tank.alive; });
}

void Engine::start() {
    if (status == "ended") reset();
    if (status == "waiting") status = "running";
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
    json result = {
        {"id", tank.id}, {"name", tank.name}, {"x", round3(tank.x)}, {"y", round3(tank.y)},
        {"hp", tank.hp}, {"max_hp", tank.fortress ? config.fortress_hp : config.max_hp},
        {"angle", tank.angle}, {"turret_angle", round3(tank.turret_angle)},
        {"alive", tank.alive}, {"cooldown_ready", tank.cooldown <= 0},
        {"kills", tank.kills}, {"deaths", tank.deaths}, {"connected", tank.connected},
        {"shots_fired", tank.shots_fired},
        {"attack_rate", round3(tank.shots_fired / std::max(1.0, config.match_seconds - time_left))},
        {"last_action", tank.last_action}, {"last_fire", tank.last_fire},
        {"ammo", (tank.fortress || config.ammo_infinite) ? json(nullptr) : json(tank.ammo)},
        {"ammo_infinite", tank.fortress || config.ammo_infinite}, {"wall_touching", tank.wall_touching},
        {"fortress", tank.fortress}, {"idle_seconds", round3(tank.idle_seconds)},
    };
    if (tank.fortress) {
        result["aim_target_id"] = tank.aim_target_id;
        result["aim_angle"] = round3(tank.aim_angle);
        result["turret_aligned"] = tank.turret_aligned;
        result["cooldown_duration"] = round3(current_fortress_cooldown());
    }
    return result;
}
json Engine::bullet_dict(const Bullet &bullet) const {
    return {{"id", bullet.id}, {"x", round3(bullet.x)}, {"y", round3(bullet.y)},
            {"vx", round3(bullet.vx)}, {"vy", round3(bullet.vy)}, {"owner_id", bullet.owner_id},
            {"ignore_walls", bullet.ignore_walls}};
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
    if (direction != "STAY") {
        tank.angle = direction;
        tank.turret_angle = direction_angle(direction);
    }
}

void Engine::spawn_bullet(Tank &tank, double angle, bool ignore_walls) {
    const double vx = std::cos(angle) * config.bullet_speed;
    const double vy = std::sin(angle) * config.bullet_speed;
    const double muzzle = tank.fortress ? 34.0 : 22.0;
    bullets.push_back({++bullet_sequence, tank.x + std::cos(angle) * muzzle,
                       tank.y + std::sin(angle) * muzzle, vx, vy, tank.id, ignore_walls});
}

void Engine::fire(Tank &tank, Tank &target) {
    const double dx = target.x - tank.x, dy = target.y - tank.y;
    if (std::hypot(dx, dy) == 0) return;
    const double aim = std::atan2(dy, dx);
    tank.turret_angle = aim;
    tank.angle = nearest_direction(aim);
    spawn_bullet(tank, aim, false);
    tank.cooldown = config.bullet_cooldown;
    ++tank.shots_fired;
    if (!config.ammo_infinite) tank.ammo = std::max(0, tank.ammo - 1);
    events.push_back({{"type", "SHOT"}, {"source", tank.id}, {"target", target.id}});
}

double Engine::current_fortress_cooldown() const {
    const double progress = config.match_seconds > 0
        ? std::clamp(1.0 - time_left / config.match_seconds, 0.0, 1.0) : 1.0;
    return config.fortress_cooldown * (1.0 - progress) +
           config.fortress_final_cooldown * progress;
}

void Engine::fire_fortress(Tank &fortress, Tank &target) {
    const double base = std::atan2(target.y - fortress.y, target.x - fortress.x);
    fortress.turret_angle = base;
    fortress.angle = nearest_direction(base);
    for (double spread : {-0.13, 0.0, 0.13}) spawn_bullet(fortress, base + spread, true);
    fortress.cooldown = current_fortress_cooldown();
    events.push_back({{"type", "SHOT"}, {"source", fortress.id}, {"target", target.id}});
}

void Engine::update_fortress() {
    auto fort = by_id("FORT");
    if (!fort || !fort->alive) return;
    Tank *target = by_id(fort->aim_target_id);
    if (!target || target->fortress || !target->alive) {
        std::vector<Tank *> candidates;
        for (auto &candidate : tanks) {
            if (!candidate.fortress && candidate.alive) candidates.push_back(&candidate);
        }
        if (candidates.empty()) {
            fort->turret_aligned = false;
            fort->aim_target_id.clear();
            return;
        }
        std::uniform_int_distribution<size_t> pick(0, candidates.size() - 1);
        target = candidates[pick(rng)];
        fort->aim_target_id = target->id;  // Keep this random target until the shot completes.
    }

    fort->aim_angle = std::atan2(target->y - fort->y, target->x - fort->x);
    const double delta = std::remainder(fort->aim_angle - fort->turret_angle,
                                        2.0 * std::acos(-1.0));
    const double max_step = config.fortress_turn_rate * config.tick_ms / 1000.0;
    if (std::abs(delta) <= max_step + 1e-9) {
        fort->turret_angle = fort->aim_angle;
        fort->turret_aligned = true;
    } else {
        fort->turret_angle += std::copysign(max_step, delta);
        fort->turret_aligned = false;
    }
    fort->angle = nearest_direction(fort->turret_angle);
    // Rotation continues during cooldown, but alignment alone never fires.
    if (fort->turret_aligned && fort->cooldown <= 0) {
        fire_fortress(*fort, *target);
        fort->aim_target_id.clear();  // Next attack cycle chooses a fresh random target.
    }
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
    // Fortress rounds cross interior walls, but never accumulate outside the arena.
    if (bullet.ignore_walls && (bullet.x < 0 || bullet.y < 0 ||
                                bullet.x > config.width || bullet.y > config.height)) return true;
    if (!bullet.ignore_walls && point_blocked(bullet.x, bullet.y)) {
        events.push_back({{"type", "WALL_HIT"}, {"bullet", bullet.id},
                          {"x", round3(bullet.x)}, {"y", round3(bullet.y)}});
        return true;
    }
    for (auto &tank : tanks) {
        if (!tank.alive || tank.id == bullet.owner_id) continue;
        const int hitbox = tank.fortress ? 27 : 18;
        if (std::abs(bullet.x - tank.x) <= hitbox && std::abs(bullet.y - tank.y) <= hitbox) {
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
            const double collision_range = (first.fortress || second.fortress) ? 40 : 30;
            if (std::abs(first.x - second.x) < collision_range && std::abs(first.y - second.y) < collision_range) {
                const bool fortress_collision = first.fortress || second.fortress;
                for (Tank *tank : {&first, &second}) {
                    tank->hp = std::max(0, tank->hp - config.collision_damage);
                    if (tank->alive && tank->hp == 0) { tank->alive = false; ++tank->deaths; }
                }
                json hp = json::object();
                hp[first.id] = first.hp; hp[second.id] = second.hp;
                events.push_back({{"type", "COLLISION"}, {"tanks", {first.id, second.id}},
                                  {"fortress", fortress_collision}, {"damage", config.collision_damage},
                                  {"hp", std::move(hp)}});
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
        if (tank.fortress) continue;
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
    for (auto &tank : tanks) {
        tank.cooldown = std::max(0.0, tank.cooldown - dt);
        tank.last_x = tank.x; tank.last_y = tank.y;
    }
    for (auto &tank : tanks) {
        if (!tank.alive || tank.fortress) continue;
        auto found = actions.find(tank.id);
        const json *raw = found == actions.end() ? nullptr : &found->second;
        auto action = validate_action(tank, raw);
        move_tank(tank, action.move);
        if (action.fire) fire(tank, *action.target);
        tank.last_action = action.move; tank.last_fire = action.fire;
    }
    for (auto &tank : tanks) {
        if (tank.fortress || !tank.alive) continue;
        const double moved = std::hypot(tank.x - tank.last_x, tank.y - tank.last_y);
        tank.idle_seconds = moved < 0.5 ? tank.idle_seconds + dt : 0.0;
    }
    update_fortress();
    apply_wall_damage(dt);
    move_bullets(); collide_tanks();
    time_left = std::max(0.0, time_left - dt); ++frame_id;
    if (time_left <= 0 || living_players() <= 1) finish(time_left <= 0 ? "time" : "elimination");
    auto current = snapshot(); snapshots.push_back(current.dump()); return current;
}

void Engine::finish(const std::string &reason) {
    if (status == "ended") return;
    status = "ended";
    std::vector<Tank *> candidates;
    for (auto &tank : tanks) if (tank.alive && !tank.fortress) candidates.push_back(&tank);
    // The fortress is terrain with health, never a competitor or winner.
    // If every player is destroyed simultaneously the result is a draw.
    Tank *winner = nullptr;
    if (!candidates.empty()) {
        winner = candidates[0];
        for (auto tank : candidates) {
            if (tank->kills > winner->kills ||
                (tank->kills == winner->kills && tank->hp > winner->hp) ||
                (tank->kills == winner->kills && tank->hp == winner->hp && tank->deaths < winner->deaths)) winner = tank;
        }
    }
    std::vector<Tank *> ranked;
    for (auto &tank : tanks) if (!tank.fortress) ranked.push_back(&tank);
    std::sort(ranked.begin(), ranked.end(), [](const Tank *a, const Tank *b) {
        if (a->alive != b->alive) return a->alive > b->alive;
        if (a->kills != b->kills) return a->kills > b->kills;
        if (a->hp != b->hp) return a->hp > b->hp;
        if (a->deaths != b->deaths) return a->deaths < b->deaths;
        return a->id < b->id;
    });
    json standings = json::array();
    const bool award_points = !candidates.empty();
    size_t index = 0;
    while (index < ranked.size()) {
        size_t end = index + 1;
        auto tied = [&](const Tank *tank) {
            return tank->alive == ranked[index]->alive && tank->kills == ranked[index]->kills &&
                   tank->hp == ranked[index]->hp && tank->deaths == ranked[index]->deaths;
        };
        while (end < ranked.size() && tied(ranked[end])) ++end;
        const int placement = static_cast<int>(index + 1);  // Competition ranking: 1, 1, 3, ...
        const int points = !award_points ? 0 : placement == 1 ? 4 : placement == 2 ? 2 : placement == 3 ? 1 : 0;
        for (size_t i = index; i < end; ++i) {
            const Tank *tank = ranked[i];
            standings.push_back({{"id", tank->id}, {"name", tank->name},
                                 {"placement", award_points ? json(placement) : json(nullptr)},
                                 {"points", points}, {"alive", tank->alive}, {"kills", tank->kills},
                                 {"hp", tank->hp}, {"deaths", tank->deaths}});
        }
        index = end;
    }
    match_result = {{"reason", reason},
                    {"winner_id", winner ? json(winner->id) : json(nullptr)},
                    {"winner_name", winner ? json(winner->name) : json(nullptr)},
                    {"points_rule", {{"first", 4}, {"second", 2}, {"third", 1}, {"others", 0}}},
                    {"standings", std::move(standings)}};
    json event = {{"type", "MATCH_END"}}; event.update(match_result); events.push_back(std::move(event));
}

json Engine::replay() const {
    json cfg = {{"width", config.width}, {"height", config.height}, {"tick_ms", config.tick_ms},
                {"match_seconds", config.match_seconds}, {"tank_speed", config.tank_speed},
                {"bullet_speed", config.bullet_speed}, {"bullet_cooldown", config.bullet_cooldown},
                {"bullet_damage", config.bullet_damage}, {"collision_damage", config.collision_damage},
                {"max_hp", config.max_hp},
                {"ammo_limit", config.ammo_limit}, {"ammo_infinite", config.ammo_infinite},
                {"wall_damage_rate", config.wall_damage_rate},
                {"wall_damage_range", config.wall_damage_range},
                {"fortress_enabled", config.fortress_enabled},
                {"fortress_hp", config.fortress_hp},
                {"fortress_cooldown", config.fortress_cooldown},
                {"fortress_final_cooldown", config.fortress_final_cooldown},
                {"fortress_turn_rate", config.fortress_turn_rate}};
    json frames = json::array();
    for (const auto &encoded : snapshots) frames.push_back(json::parse(encoded));
    return {{"format", "tank-arena-replay-v1"}, {"config", std::move(cfg)},
            {"names", names}, {"result", match_result}, {"snapshots", std::move(frames)}};
}
}
