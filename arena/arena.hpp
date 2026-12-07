#pragma once
#include <nlohmann/json.hpp>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>

namespace arena {
using json = nlohmann::json;

struct GameConfig {
    int width = 960, height = 600, tick_ms = 50;
    double match_seconds = 90.0, tank_speed = 125.0, bullet_speed = 340.0;
    double bullet_cooldown = 0.55;
    int bullet_damage = 25, max_hp = 100, ammo_limit = 30;
    int collision_damage = 200;
    bool ammo_infinite = false;
    double wall_damage_rate = 5.0, wall_damage_range = 2.0;
    bool fortress_enabled = false;
    double fortress_cooldown = 0.28;
    double fortress_final_cooldown = 0.4;
    double fortress_turn_rate = 2.4;
    int fortress_hp = 10000;
};

struct Wall { double x, y, w, h; };
struct Tank {
    std::string id, name;
    double x, y;
    int hp;
    std::string angle = "N";
    double turret_angle = -1.5707963267948966;
    bool alive = true, connected = false;
    double cooldown = 0.0;
    int kills = 0, deaths = 0;
    int shots_fired = 0;
    std::string last_action = "STAY";
    bool last_fire = false;
    int ammo = 30;
    double wall_damage_carry = 0.0;
    bool wall_touching = false;
    bool fortress = false;
    double aim_angle = 1.5707963267948966;
    std::string aim_target_id;
    bool turret_aligned = false;
    double idle_seconds = 0.0, last_x = 0.0, last_y = 0.0;
};
struct Bullet { int id; double x, y, vx, vy; std::string owner_id; bool ignore_walls = false; };
struct ValidatedAction { std::string move = "STAY"; bool fire = false; Tank *target = nullptr; };

class Engine {
public:
    Engine(GameConfig config, std::vector<std::string> names);
    void reset();
    void start();
    void sync_fortress();
    void toggle_pause();
    Tank *by_id(const std::string &id);
    std::vector<Tank *> alive_tanks();
    json state_for(const std::string &tank_id) const;
    json snapshot() const;
    json step(const std::unordered_map<std::string, json> &actions);
    json replay() const;
    GameConfig config;
    std::vector<std::string> names;
    std::vector<Tank> tanks;
    std::vector<Bullet> bullets;
    std::vector<Wall> walls;
    std::vector<json> events;
    std::vector<std::string> snapshots;
    int frame_id = 1, bullet_sequence = 0;
    std::string status = "waiting";
    double time_left = 90.0;
    json match_result = nullptr;

private:
    std::vector<Wall> random_walls();
    std::vector<std::pair<double, double>> random_spawns();
    void add_fortress();
    void update_fortress();
    void fire_fortress(Tank &fortress, Tank &target);
    double current_fortress_cooldown() const;
    void spawn_bullet(Tank &tank, double angle, bool ignore_walls);
    int living_players() const;
    std::mt19937 rng;
    json tank_dict(const Tank &tank) const;
    json bullet_dict(const Bullet &bullet) const;
    bool blocked(double x, double y, double half = 15) const;
    bool point_blocked(double x, double y, double radius = 3) const;
    void move_tank(Tank &tank, const std::string &direction);
    void fire(Tank &tank, Tank &target);
    bool bullet_hit(Bullet &bullet);
    void move_bullets();
    void collide_tanks();
    bool touching_wall(const Tank &tank) const;
    void apply_wall_damage(double dt);
    ValidatedAction validate_action(Tank &tank, const json *action);
    void finish(const std::string &reason);
};
}
