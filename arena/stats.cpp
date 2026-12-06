#include "stats.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <cmath>

namespace fs = std::filesystem;
namespace arena {

PersistentStats::PersistentStats() {
    players = json::object();
    std::ifstream input("data/stats.json");
    if (!input) return;
    auto stored = json::parse(input, nullptr, false);
    if (stored.is_object()) players = std::move(stored);
}

void PersistentStats::save() const {
    fs::create_directories("data");
    auto temporary = fs::path("data/stats.json.tmp");
    { std::ofstream output(temporary); output << players.dump(2) << '\n'; }
    fs::rename(temporary, "data/stats.json");
}

void PersistentStats::record_match(const Engine &engine) {
    if (engine.status != "ended" || !engine.match_result.is_object()) return;
    const std::string winner = engine.match_result.value("winner_id", "");
    for (const auto &tank : engine.tanks) {
        json entry = players.value(tank.name, json{
            {"matches", 0}, {"wins", 0}, {"losses", 0}, {"kills", 0}, {"deaths", 0}, {"win_rate", 0.0},
        });
        entry["matches"] = entry.value("matches", 0) + 1;
        if (!winner.empty() && winner == tank.id) entry["wins"] = entry.value("wins", 0) + 1;
        else entry["losses"] = entry.value("losses", 0) + 1;
        entry["kills"] = entry.value("kills", 0) + tank.kills;
        entry["deaths"] = entry.value("deaths", 0) + tank.deaths;
        entry["win_rate"] = round(entry.value("wins", 0) * 1000.0 /
                                  std::max(1, entry.value("matches", 0))) / 1000.0;
        players[tank.name] = std::move(entry);
    }
    save();
}

bool PersistentStats::rename_player(const std::string &old_name, const std::string &new_name,
                                    std::string &error) {
    if (old_name == new_name) return true;
    if (players.contains(new_name)) {
        error = "The new name already has permanent ranking history";
        return false;
    }
    if (players.contains(old_name)) {
        players[new_name] = std::move(players[old_name]);
        players.erase(old_name);
        save();
    }
    return true;
}

json PersistentStats::payload() const {
    std::vector<json> entries;
    for (const auto &[name, value] : players.items()) {
        json entry = value; entry["name"] = name; entries.push_back(std::move(entry));
    }
    std::sort(entries.begin(), entries.end(), [](const json &a, const json &b) {
        if (a.value("win_rate", 0.0) != b.value("win_rate", 0.0))
            return a.value("win_rate", 0.0) > b.value("win_rate", 0.0);
        if (a.value("wins", 0) != b.value("wins", 0)) return a.value("wins", 0) > b.value("wins", 0);
        if (a.value("kills", 0) != b.value("kills", 0)) return a.value("kills", 0) > b.value("kills", 0);
        return a.value("name", "") < b.value("name", "");
    });
    return {{"players", entries}, {"permanent", true}, {"identity", "name"}};
}
}
