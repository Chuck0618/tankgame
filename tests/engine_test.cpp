#include "arena.hpp"
#include <cassert>
#include <cmath>
#include <iostream>

using namespace arena;

static std::unordered_map<std::string, json> action(Engine &engine, Tank &tank,
                                                     std::string move = "STAY", bool fire = false,
                                                     std::string target = "") {
    return {{tank.id, {{"frame_id", engine.frame_id},
                       {"action", {{"move", move}, {"fire", fire}, {"target_id", target}}}}}};
}

static GameConfig test_config(int tick_ms = 50, double bullet_speed = 340) {
    GameConfig config; config.tick_ms = tick_ms; config.bullet_speed = bullet_speed; return config;
}

int main() {
    {
        Engine e(test_config(100), {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &tank = e.tanks[0]; double x = tank.x, y = tank.y;
        e.step(action(e, tank, "NE"));
        double distance = std::hypot(tank.x - x, tank.y - y);
        assert(std::abs(distance - e.config.tank_speed * .1) < .001);
    }
    {
        Engine e(test_config(100), {"A", "B"}); e.status = "running";
        auto &tank = e.tanks[0]; tank.x = 80; tank.y = 100; e.walls = {{100, 0, 20, 600}};
        double y = tank.y; e.step(action(e, tank, "NE"));
        assert(tank.x == 80 && tank.y < y);
    }
    {
        Engine e(test_config(100, 2000), {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 50; a.y = 100; b.x = 200; b.y = 100; e.walls = {{100, 0, 10, 600}};
        e.step(action(e, a, "STAY", true, b.id));
        assert(e.bullets.empty());
        bool wall_hit = false; for (auto &event : e.events) if (event["type"] == "WALL_HIT") wall_hit = true;
        assert(wall_hit);
    }
    {
        Engine e(GameConfig{}, {"A", "B"}); e.status = "running";
        e.tanks[0].x = 100; e.tanks[0].y = 100; e.tanks[1].x = 115; e.tanks[1].y = 100;
        e.step({}); assert(!e.tanks[0].alive && !e.tanks[1].alive && e.status == "ended");
    }
    {
        Engine e(GameConfig{}, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; auto &b = e.tanks[1]; b.alive = false;
        e.step(action(e, a, "STAY", true, b.id)); assert(e.bullets.empty());
        b.alive = true; a.cooldown = 1;
        e.step(action(e, a, "STAY", true, b.id)); assert(e.bullets.empty());
    }
    {
        Engine e(GameConfig{}, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; double x = a.x, y = a.y;
        auto invalid = action(e, a, "E"); invalid[a.id]["frame_id"] = e.frame_id - 1;
        e.step(invalid); assert(a.x == x && a.y == y);
        auto malformed = action(e, a, "E"); malformed[a.id]["action"]["move"] = json::array();
        // JSON type errors are reduced to STAY rather than stopping the engine.
        try { e.step(malformed); } catch (...) { assert(false); }
    }
    {
        Engine e(test_config(), {"A", "B", "C", "D"});
        assert(e.status == "preparing");
        std::vector<std::pair<double, double>> before;
        for (const auto &tank : e.tanks) before.emplace_back(tank.x, tank.y);
        for (size_t i = 0; i < e.tanks.size(); ++i) {
            for (const auto &wall : e.walls) {
                const auto &tank = e.tanks[i];
                assert(!(tank.x + 15 > wall.x && tank.x - 15 < wall.x + wall.w &&
                         tank.y + 15 > wall.y && tank.y - 15 < wall.y + wall.h));
            }
            for (size_t j = i + 1; j < e.tanks.size(); ++j) {
                assert(std::hypot(e.tanks[i].x - e.tanks[j].x,
                                  e.tanks[i].y - e.tanks[j].y) >= 90.0);
            }
        }
        e.reset();
        bool changed = false;
        for (size_t i = 0; i < e.tanks.size(); ++i) {
            if (std::hypot(e.tanks[i].x - before[i].first, e.tanks[i].y - before[i].second) > 1) changed = true;
        }
        assert(changed);
    }
    {
        GameConfig cfg = test_config(100); cfg.ammo_limit = 1; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        e.step(action(e, a, "STAY", true, b.id));
        assert(a.ammo == 0 && e.bullets.size() == 1);
        a.cooldown = 0; e.bullets.clear();
        e.step(action(e, a, "STAY", true, b.id));
        assert(e.bullets.empty() && a.ammo == 0);
    }
    {
        GameConfig cfg = test_config(100); cfg.ammo_limit = 0; cfg.ammo_infinite = true; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        e.step(action(e, a, "STAY", true, b.id));
        assert(a.ammo == -1 && e.bullets.size() == 1);
        assert(e.snapshot()["tanks"][0]["ammo"].is_null());
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 5;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; a.x = 85; a.y = 100; e.walls = {{100, 0, 20, 600}};
        for (int i = 0; i < 10; ++i) e.step(action(e, a));
        assert(a.wall_touching && a.hp == 95);
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 5; cfg.wall_damage_range = 20;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; a.x = 75; a.y = 100; e.walls = {{100, 0, 20, 600}};
        double x = a.x;
        for (int i = 0; i < 10; ++i) e.step(action(e, a));
        assert(a.hp == 95 && a.x == x);  // Near and stationary still takes damage.
    }
    std::cout << "C++ engine tests passed\n";
}
