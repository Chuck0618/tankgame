#include "presets.hpp"
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace arena {
namespace {
struct PresetInfo { const char *id, *label, *description; };
const PresetInfo INFO[] = {
    {"hunter", "Aggressive Hunter", "Chase the nearest enemy; relocate instead of firing through a blocked lane."},
    {"dodger", "Bullet Dodger", "Prioritize closest-approach bullet evasion, then chase."},
    {"hit-and-run", "Hit and Run", "Retreat when close, advance when safe, and dodge bullets."},
    {"orbit", "Orbit Sniper", "Circle the nearest target while maintaining fire."},
    {"random", "Random Explorer", "Change direction periodically while targeting enemies."},
    {"sentinel", "Sentinel", "Hold the spawn position and fire at the nearest enemy."},
    {"ambusher", "Patient Ambusher", "Wait motionless for a close opening, then commit to the attack."},
    {"flanker", "Alternating Flanker", "Approach on changing diagonal flanks rather than a straight line."},
    {"wallflower", "Perimeter Patrol", "Circle a safe inner perimeter while firing across the arena."},
    {"brawler", "Weakness Brawler", "Focus the lowest-HP player and flank when the direct shot is blocked."},
    {"sniper", "Long-range Sniper", "Hold a 280–430 pixel firing band and retreat from rushes."},
    {"evader", "Survival Evader", "Dodge predicted bullet paths and escape the wall-damage band."},
    {"berserker", "Wounded Berserker", "Zigzag or charge by HP, but relocate when a wall blocks the shot."},
    {"quartermaster", "Ammo Quartermaster", "Conserve finite rounds, fire only at useful range, and disengage at low ammo."},
    {"avenger", "Kill-leader Avenger", "Hunt the kill leader; leave a blocked dueling position instead of wasting shots."},
    {"conservative", "Conservative Quartermaster", "Budget shots by time and ammo, reject blocked lanes, and spend reserves in the final eight seconds."},
};

std::string read_preset(const std::string &id) {
    const auto path = std::string("presets/") + id + ".py";
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("Missing strategy preset file: " + path);
    std::ostringstream content; content << input.rdbuf();
    if (content.str().empty()) throw std::runtime_error("Empty strategy preset file: " + path);
    return content.str();
}
}

json strategy_presets() {
    json result = json::array();
    for (const auto &info : INFO) {
        result.push_back({{"id", info.id}, {"label", info.label},
                          {"description", info.description}, {"code", read_preset(info.id)}});
    }
    return result;
}

std::string preset_code(const std::string &id) {
    for (const auto &preset : strategy_presets()) {
        if (preset["id"] == id) return preset["code"];
    }
    return "";
}
}
