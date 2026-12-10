#include "arena.hpp"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <iostream>
#include <set>

using namespace arena;

static std::unordered_map<std::string, json> action(Engine &engine, Tank &tank,
                                                     std::string move = "STAY", bool fire = false,
                                                     std::string target = "") {
    return {{tank.id, {{"frame_id", engine.frame_id},
                       {"action", {{"move", move}, {"fire", fire}, {"target_id", target}}}}}};
}

static GameConfig test_config(int tick_ms = 50, double bullet_speed = 340) {
    GameConfig config; config.tick_ms = tick_ms; config.bullet_speed = bullet_speed; config.ghost_count = 0; return config;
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
        bool wall_hit = false;
        for (auto &event : e.events) if (event["type"] == "WALL_HIT") {
            wall_hit = true;
            assert(event.contains("x") && event.contains("y"));
            assert(event["x"].get<double>() >= 90 && event["x"].get<double>() <= 110);
            assert(std::abs(event["y"].get<double>() - 100) < .001);
        }
        assert(wall_hit);
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 50; a.y = 100; b.x = 200; b.y = 160;
        a.angle = "N"; a.turret_angle = -std::acos(-1.0) / 2.0;
        const double expected = std::atan2(60.0, 150.0);
        e.step(action(e, a, "STAY", true, b.id));
        assert(e.bullets.size() == 1);
        assert(std::abs(a.turret_angle - expected) < 1e-9);
        assert(std::abs(std::atan2(e.bullets[0].vy, e.bullets[0].vx) - expected) < 1e-9);
        assert(a.angle == "E");
        assert(e.snapshot()["tanks"][0]["turret_angle"].is_number());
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
        assert(e.status == "waiting");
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
        GameConfig cfg; cfg.max_hp = 500; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        e.tanks[0].x = e.tanks[1].x = 100; e.tanks[0].y = e.tanks[1].y = 100;
        e.step({});
        assert(e.tanks[0].alive && e.tanks[1].alive);
        assert(e.tanks[0].hp == 300 && e.tanks[1].hp == 300);
        const auto &event = e.events.back();
        assert(event["type"] == "COLLISION" && event["damage"] == 200);
        assert(event["hp"]["T1"] == 300 && event["hp"]["T2"] == 300);
    }
    {
        GameConfig cfg; cfg.max_hp = 500; cfg.wall_damage_rate = 0; cfg.fortress_enabled = true;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        e.tanks[0].x = e.tanks[0].y = 100; e.tanks[1].x = 800; e.tanks[1].y = 500;
        auto *fort = e.by_id("FORT"); fort->x = fort->y = 100; fort->cooldown = 999;
        e.step({});
        assert(e.tanks[0].alive && e.tanks[0].hp == 300);
        assert(fort->alive && fort->hp == cfg.fortress_hp - 200);
        const auto &event = e.events.back();
        assert(event["type"] == "COLLISION" && event["fortress"] == true && event["damage"] == 200);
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
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 85; a.y = 100; b.x = 800; b.y = 500; e.walls = {{100, 0, 20, 600}};
        for (int i = 0; i < 10; ++i) e.step(action(e, a));
        assert(a.wall_touching && a.hp == 95);
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 5; cfg.wall_damage_range = 2;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 75; a.y = 100; b.x = 800; b.y = 500; e.walls = {{100, 0, 20, 600}};
        double x = a.x;
        for (int i = 0; i < 10; ++i) e.step(action(e, a));
        assert(!a.wall_touching && a.hp == 100 && a.x == x);  // Ten pixels away is safe.
        a.x = 83.5;  // Collision edge is 1.5px from the wall: close enough to hurt.
        for (int i = 0; i < 10; ++i) e.step(action(e, a));
        assert(a.wall_touching && a.hp == 95 && a.x == 83.5);
    }
    {
        Engine e(test_config(), {"A", "B", "C", "D"});
        std::string first;
        for (const auto &wall : e.walls) first += std::to_string(wall.x) + ':' + std::to_string(wall.y) + ';';
        e.reset();
        std::string second;
        for (const auto &wall : e.walls) second += std::to_string(wall.x) + ':' + std::to_string(wall.y) + ';';
        assert(first != second);  // A reset creates a new map, not only new tank positions.
    }
    {
        GameConfig cfg = test_config(100); cfg.fortress_enabled = true;
        cfg.wall_damage_rate = 0; cfg.fortress_turn_rate = 1.0;
        Engine e(cfg, {"A", "B", "C", "D"}); e.status = "running";
        e.tanks[0].x = 800; e.tanks[0].y = 300; e.tanks[0].idle_seconds = 5.0;
        e.tanks[1].x = 100; e.tanks[1].y = 100;
        e.tanks[2].x = 100; e.tanks[2].y = 500;
        e.tanks[3].x = 800; e.tanks[3].y = 500;
        auto *fort = e.by_id("FORT");
        fort->turret_angle = fort->aim_angle = std::acos(-1.0);  // Facing west, target is east.
        fort->angle = "W";
        fort->aim_target_id = "T1";  // Hold one target to test rotation independently of random selection.
        e.step({});
        assert(fort->aim_target_id == "T1");
        assert(!fort->turret_aligned && e.bullets.empty());
        assert(fort->turret_angle < std::acos(-1.0));  // Rotated instead of instant aim/fire.
        bool fired = false;
        for (int i = 0; i < 60 && !fired; ++i) {
            e.step({});
            for (const auto &event : e.events) {
                if (event["type"] == "SHOT" && event["source"] == "FORT") {
                    fired = true;
                    assert(event["target"] == "T1");
                    assert(fort->turret_aligned);
                    assert(std::abs(std::remainder(fort->turret_angle, 2 * std::acos(-1.0))) < .001);
                }
            }
        }
        assert(fired && e.bullets.size() == 3);
        assert(fort->aim_target_id.empty());  // A completed shot releases the target for a new random draw.
        for (const auto &bullet : e.bullets) assert(bullet.ignore_walls && bullet.owner_id == "FORT");
        assert(fort->hp == cfg.fortress_hp);
        const auto replay = e.replay();
        assert(replay["config"]["fortress_enabled"] == true);
        assert(replay["config"]["fortress_hp"] == cfg.fortress_hp);
        assert(replay["config"]["fortress_cooldown"] == cfg.fortress_cooldown);
        assert(replay["config"]["fortress_final_cooldown"] == cfg.fortress_final_cooldown);
        assert(replay["config"]["fortress_turn_rate"] == cfg.fortress_turn_rate);
    }
    {
        GameConfig cfg = test_config(); cfg.fortress_enabled = true; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B", "C", "D"}); e.status = "running";
        e.tanks[0].x = 100; e.tanks[0].y = 100; e.tanks[0].shots_fired = 100;
        e.tanks[1].x = 800; e.tanks[1].y = 100; e.tanks[1].shots_fired = 0;
        e.tanks[2].x = 100; e.tanks[2].y = 500; e.tanks[2].shots_fired = 50;
        e.tanks[3].x = 800; e.tanks[3].y = 500; e.tanks[3].shots_fired = 1;
        auto *fort = e.by_id("FORT"); fort->cooldown = 999;
        std::set<std::string> targets;
        for (int i = 0; i < 120; ++i) {
            fort->aim_target_id.clear();
            e.step({});
            assert(!fort->aim_target_id.empty());
            targets.insert(fort->aim_target_id);
        }
        assert(targets == std::set<std::string>({"T1", "T2", "T3", "T4"}));
        assert(e.snapshot()["tanks"][0]["attack_rate"].is_number());
    }
    {
        GameConfig cfg = test_config(100, 2000); cfg.fortress_enabled = true; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B", "C", "D"}); e.status = "running";
        e.walls = {{100, 0, 10, 600}};
        for (size_t i = 0; i < e.tanks.size(); ++i) {
            if (!e.tanks[i].fortress) { e.tanks[i].x = 650 + i * 55; e.tanks[i].y = 500; }
        }
        e.by_id("FORT")->cooldown = 5;
        e.bullets = {{1, 90, 50, 2000, 0, "FORT", true}};
        e.step({});
        auto crossed = std::find_if(e.bullets.begin(), e.bullets.end(), [](const Bullet &b) { return b.id == 1; });
        assert(crossed != e.bullets.end() && crossed->x > 110);  // Actually crosses the wall.

        e.bullets = {{2, 90, 150, 2000, 0, "T1", false}};
        e.step({});
        assert(std::find_if(e.bullets.begin(), e.bullets.end(), [](const Bullet &b) { return b.id == 2; }) == e.bullets.end());

        e.bullets = {{3, 950, 50, 2000, 0, "FORT", true}};
        e.step({});
        assert(std::find_if(e.bullets.begin(), e.bullets.end(), [](const Bullet &b) { return b.id == 3; }) == e.bullets.end());
    }
    {
        GameConfig cfg = test_config(); cfg.fortress_enabled = true; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        e.tanks[0].x = 100; e.tanks[0].y = 100; e.tanks[1].x = 800; e.tanks[1].y = 500;
        auto *fort = e.by_id("FORT"); fort->cooldown = 999;
        // 23px from center misses the old 18px box but hits the larger fortress.
        e.bullets = {{99, 503, 300, 0, 0, "T1", false}};
        e.step({});
        assert(fort->hp == cfg.fortress_hp - cfg.bullet_damage);
        assert(std::find_if(e.bullets.begin(), e.bullets.end(), [](const Bullet &b) { return b.id == 99; }) == e.bullets.end());
    }
    {
        GameConfig cfg = test_config(); cfg.fortress_enabled = true;
        Engine e(cfg, {"A", "B", "C", "D", "E", "F", "G", "H"});
        for (int round = 0; round < 25; ++round) {
            if (round) e.reset();
            assert(e.tanks.size() == 9);  // Eight entrants plus one non-player hazard.
            for (size_t i = 0; i < e.walls.size(); ++i) {
                for (size_t j = i + 1; j < e.walls.size(); ++j) {
                    const auto &a = e.walls[i]; const auto &b = e.walls[j];
                    assert(!(a.x < b.x + b.w && a.x + a.w > b.x &&
                             a.y < b.y + b.h && a.y + a.h > b.y));
                }
            }
            for (const auto &tank : e.tanks) {
                if (tank.fortress) continue;
                for (const auto &wall : e.walls) {
                    assert(!(tank.x + 15 > wall.x && tank.x - 15 < wall.x + wall.w &&
                             tank.y + 15 > wall.y && tank.y - 15 < wall.y + wall.h));
                }
            }
        }
    }
    {
        GameConfig cfg = test_config(); cfg.fortress_enabled = true; cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        e.tanks[0].x = e.tanks[1].x = 100;
        e.tanks[0].y = e.tanks[1].y = 100;
        e.step({});
        assert(e.status == "ended" && e.match_result["winner_id"].is_null());
        assert(e.match_result["winner_name"].is_null());  // Fortress cannot win or become a player.
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B", "C", "D"}); e.status = "running";
        e.time_left = .1;
        e.tanks[0].x = 100; e.tanks[0].y = 100; e.tanks[0].kills = 2;
        e.tanks[1].x = 800; e.tanks[1].y = 100; e.tanks[1].kills = 1;
        e.tanks[2].x = 100; e.tanks[2].y = 500; e.tanks[2].kills = 1; e.tanks[2].hp = 80;
        e.tanks[3].alive = false; e.tanks[3].hp = 0; e.tanks[3].kills = 9;
        e.step({});
        const auto &standings = e.match_result["standings"];
        assert(standings.size() == 4);
        assert(standings[0]["id"] == "T1" && standings[0]["points"] == 4 && standings[0]["placement"] == 1);
        assert(standings[1]["id"] == "T2" && standings[1]["points"] == 2 && standings[1]["placement"] == 2);
        assert(standings[2]["id"] == "T3" && standings[2]["points"] == 1 && standings[2]["placement"] == 3);
        assert(standings[3]["id"] == "T4" && standings[3]["points"] == 0);
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B", "C"}); e.status = "running"; e.time_left = .1;
        e.tanks[0].kills = e.tanks[1].kills = 2;
        e.tanks[2].kills = 1;
        e.step({});
        const auto &s = e.match_result["standings"];
        assert(s[0]["placement"] == 1 && s[1]["placement"] == 1 && s[2]["placement"] == 3);
        assert(s[0]["points"] == 4 && s[1]["points"] == 4 && s[2]["points"] == 1);
    }
    {
        GameConfig cfg = test_config(100); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.time_left = .1;
        for (auto &tank : e.tanks) { tank.alive = false; tank.hp = 0; }
        e.step({});
        assert(e.match_result["winner_id"].is_null());
        for (const auto &standing : e.match_result["standings"])
            assert(standing["points"] == 0 && standing["placement"].is_null());
    }
    {
        GameConfig cfg = test_config(); cfg.match_seconds = 100;
        cfg.fortress_enabled = true; cfg.fortress_cooldown = 4.0;
        Engine e(cfg, {"A", "B"});
        auto duration = [&]() {
            const auto snap = e.snapshot();
            for (const auto &tank : snap["tanks"]) {
                if (tank["fortress"]) return tank["cooldown_duration"].get<double>();
            }
            return 0.0;
        };
        e.time_left = 100; assert(std::abs(duration() - 4.0) < .001);
        e.time_left = 50; assert(std::abs(duration() - 2.2) < .001);
        e.time_left = 0; assert(std::abs(duration() - 0.4) < .001);
    }
    {
        GameConfig cfg = test_config(); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        assert(cfg.bullet_knockback == 6.0);
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 200; b.y = 100;
        e.bullets = {{1, 180, 100, 2000, 0, a.id, false}};
        e.step({});
        assert(b.knockback_left > 0 && b.knockback_x > 0);
        bool hit = false;
        for (const auto &event : e.events) if (event["type"] == "HIT") {
            hit = true; assert(event["knockback"] == 6.0);
        }
        assert(hit);
        for (int i = 0; i < 3; ++i) e.step({});
        assert(std::abs(b.x - 206.0) < .001);
        assert(b.knockback_left == 0 && b.knockback_x == 0);
        assert(e.replay()["config"]["bullet_knockback"] == 6.0);
    }
    {
        GameConfig cfg = test_config(); cfg.wall_damage_rate = 0; cfg.bullet_knockback = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 200; b.y = 100;
        e.bullets = {{1, 180, 100, 2000, 0, a.id, false}};
        e.step({});
        assert(b.x == 200 && b.knockback_left == 0);
    }
    {
        GameConfig cfg = test_config(); cfg.wall_damage_rate = 0;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 80; b.y = 100; e.walls = {{100, 0, 20, 600}};
        e.bullets = {{1, 65, 100, 2000, 0, a.id, false}};
        e.step({});
        for (int i = 0; i < 3; ++i) e.step({});
        assert(b.x >= 80 && b.x <= 85);  // Recoil cannot push a tank through a wall.
    }
    {
        GameConfig cfg = test_config(); cfg.wall_damage_rate = 0; cfg.fortress_enabled = true;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto *fort = e.by_id("FORT");
        a.x = 100; a.y = 100; fort->x = 200; fort->y = 100;
        e.bullets = {{1, 180, 100, 2000, 0, a.id, false}};
        e.step({});
        assert(fort->x == 200 && fort->knockback_left == 0);  // The fortress is fixed terrain.
    }
    {
        GameConfig cfg = test_config(100); cfg.ghost_count = true;
        cfg.ghost_hidden_min_seconds = cfg.ghost_hidden_max_seconds = .1;
        cfg.ghost_fade_seconds = .2; cfg.ghost_solid_seconds = .3;
        Engine e(cfg, {"A", "B"}); e.status = "running";
        std::set<std::string> phases;
        for (int i = 0; i < 9; ++i) { e.step({}); phases.insert(e.ghosts[0].phase); }
        assert(phases.count("fade_in") && phases.count("solid") && phases.count("fade_out") && phases.count("hidden"));
        assert(e.ghosts[0].alpha >= 0 && e.ghosts[0].alpha <= 1);
        assert(e.snapshot()["ghosts"].size() == 1 && e.snapshot()["ghosts"][0]["enabled"] == true);
    }
    {
        GameConfig cfg = test_config(100); cfg.ghost_count = true; cfg.ghost_solid_seconds = 100;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 800; b.y = 500;
        e.ghosts[0].phase = "solid"; e.ghosts[0].phase_left = 100; e.ghosts[0].alpha = 1; e.ghosts[0].x = 200; e.ghosts[0].y = 100;
        e.bullets = {{1, 100, 100, 2000, 0, a.id, false}};
        e.step({});
        assert(e.bullets.size() == 1 && e.bullets[0].x > 200);  // Bullets pass through the ghost without damage.
        for (const auto &event : e.events) assert(event["type"] != "GHOST_HIT");
    }
    {
        GameConfig cfg = test_config(100); cfg.ghost_count = true; cfg.ghost_solid_seconds = 100;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 210; b.y = 100; b.hp = 400;
        e.ghosts[0].phase = "solid"; e.ghosts[0].phase_left = 100; e.ghosts[0].alpha = 1; e.ghosts[0].x = 200; e.ghosts[0].y = 100;
        e.step({});
        assert(b.hp == 100);
        assert(e.events.back()["type"] == "GHOST_HIT" && e.events.back()["damage"] == 300);
        const int hp_after_hit = b.hp;
        e.step({});
        assert(b.hp == hp_after_hit);  // Contact cooldown prevents damage on every tick.
        for (const auto &tank : e.snapshot()["tanks"]) assert(tank["id"] != "GHOST1");
    }
    {
        GameConfig cfg = test_config(100); cfg.ghost_count = false;
        Engine e(cfg, {"A", "B"}); e.status = "running"; e.walls.clear();
        auto &a = e.tanks[0]; auto &b = e.tanks[1];
        a.x = 100; a.y = 100; b.x = 210; b.y = 100;
        e.step({});
        assert(b.hp == 100 && e.snapshot()["ghosts"].empty());
    }
    {
        GameConfig cfg = test_config(); cfg.ghost_count = 3;
        Engine e(cfg, {"A", "B"});
        assert(e.ghosts.size() == 3);
        std::set<std::string> ids;
        for (const auto &ghost : e.ghosts) ids.insert(ghost.id);
        assert(ids.size() == 3 && ids.count("GHOST1") && ids.count("GHOST2") && ids.count("GHOST3"));
        e.config.ghost_count = 10; e.sync_ghost();
        assert(e.ghosts.size() == 10);
        for (const auto &ghost : e.ghosts) ids.insert(ghost.id);
        assert(ids.size() == 10);
        e.config.ghost_count = 2; e.sync_ghost();
        assert(e.ghosts.size() == 2);
        e.config.ghost_count = 0; e.sync_ghost();
        assert(e.ghosts.empty() && e.snapshot()["ghosts"].empty());
    }
    {
        GameConfig cfg = test_config(100); cfg.ghost_count = 2; cfg.ghost_solid_seconds = 100;
        Engine e(cfg, {"A", "B"});
        e.ghosts[0].phase = "solid";
        auto state = e.state_for("T1");
        assert(state["ghosts"].is_array() && state["ghosts"].size() == 2);
        for (const auto &ghost : state["ghosts"]) {
            assert(ghost["enabled"] == true);
            assert(ghost.contains("id") && ghost.contains("phase") && ghost.contains("alpha"));
            assert(ghost.contains("speed") && ghost.contains("damage") && ghost.contains("collision_range"));
            assert(ghost.contains("phase_left"));
            assert(ghost["damage"] == 300 && ghost["speed"] == 45.0);
        }
        bool found_hazard = false;
        for (const auto &enemy : state["enemies"]) {
            if (enemy["id"] == "GHOST1") {
                found_hazard = true;
                assert(enemy["fortress"] == true && enemy["ghost"] == true && enemy.contains("distance"));
            }
        }
        assert(found_hazard);
    }
    std::cout << "C++ engine tests passed\n";
}
