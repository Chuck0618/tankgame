#include "stats.hpp"
#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <cmath>

namespace fs = std::filesystem;
namespace arena {
namespace {
void write_atomic(const fs::path &path, const json &value) {
    fs::create_directories(path.parent_path());
    auto temporary = path;
    temporary += ".tmp";
    { std::ofstream output(temporary); output << value.dump(2) << '\n'; }
    fs::rename(temporary, path);
}
}

PersistentStats::PersistentStats() {
    players = json::object();
    std::ifstream input("data/stats.json");
    if (input) {
        auto stored = json::parse(input, nullptr, false);
        if (stored.is_object()) players = std::move(stored);
    }
    std::ifstream history_input("data/history.json");
    if (history_input) {
        auto stored = json::parse(history_input, nullptr, false);
        if (stored.is_array()) {
            for (auto &entry : stored) if (entry.is_object()) history.push_back(std::move(entry));
        }
    }
    trim_history();
}

void PersistentStats::trim_history() {
    if (history.size() > max_history) history.erase(history.begin() + max_history, history.end());
}

void PersistentStats::save() const {
    write_atomic("data/stats.json", players);
    write_atomic("data/history.json", history);
}

void PersistentStats::record_match(const Engine &engine, long long replay_id) {
    if (engine.status != "ended" || !engine.match_result.is_object()) return;
    const std::string winner = engine.match_result.contains("winner_id") && engine.match_result["winner_id"].is_string()
        ? engine.match_result["winner_id"].get<std::string>() : "";
    json participants = json::array();
    for (const auto &tank : engine.tanks) {
        if (tank.fortress) continue;  // Engine-controlled fortress is not a ranked player.
        json entry = players.value(tank.name, json{
            {"matches", 0}, {"wins", 0}, {"losses", 0}, {"kills", 0}, {"deaths", 0},
            {"points", 0}, {"win_rate", 0.0},
        });
        entry["matches"] = entry.value("matches", 0) + 1;
        if (!winner.empty() && winner == tank.id) entry["wins"] = entry.value("wins", 0) + 1;
        else entry["losses"] = entry.value("losses", 0) + 1;
        entry["kills"] = entry.value("kills", 0) + tank.kills;
        entry["deaths"] = entry.value("deaths", 0) + tank.deaths;
        entry["win_rate"] = round(entry.value("wins", 0) * 1000.0 /
                                  std::max(1, entry.value("matches", 0))) / 1000.0;
        int awarded = 0;
        json placement = nullptr;
        if (engine.match_result.contains("standings") && engine.match_result["standings"].is_array()) {
            for (const auto &standing : engine.match_result["standings"]) {
                if (standing.value("id", "") != tank.id) continue;
                awarded = standing.value("points", 0);
                if (standing.contains("placement")) placement = standing["placement"];
                break;
            }
        }
        entry["points"] = entry.value("points", 0) + awarded;
        players[tank.name] = std::move(entry);
        participants.push_back({{"name", tank.name}, {"kills", tank.kills}, {"deaths", tank.deaths},
                                {"hp", tank.hp}, {"alive", tank.alive},
                                {"placement", placement}, {"points", awarded}});
    }
    const auto stamp = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
    json winner_name = engine.match_result.contains("winner_name") ? engine.match_result["winner_name"] : json(nullptr);
    json record = {
        {"id", stamp}, {"ended_at", stamp}, {"winner_name", winner_name},
        {"reason", engine.match_result.value("reason", "unknown")},
        {"frames", engine.frame_id},
        {"duration_seconds", round((engine.config.match_seconds - engine.time_left) * 100.0) / 100.0},
        {"players", std::move(participants)},
    };
    if (replay_id > 0) record["replay_id"] = replay_id;
    history.insert(history.begin(), std::move(record));
    trim_history();
    save();
}

void PersistentStats::clear_history() {
    players = json::object();
    history = json::array();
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
    }
    for (auto &match : history) {
        if (match.contains("winner_name") && match["winner_name"] == old_name) match["winner_name"] = new_name;
        if (!match.contains("players") || !match["players"].is_array()) continue;
        for (auto &player : match["players"]) {
            if (player.contains("name") && player["name"] == old_name) player["name"] = new_name;
        }
    }
    save();
    return true;
}

json PersistentStats::payload() const {
    std::vector<json> entries;
    for (const auto &[name, value] : players.items()) {
        json entry = value; entry["name"] = name; entries.push_back(std::move(entry));
    }
    std::sort(entries.begin(), entries.end(), [](const json &a, const json &b) {
        if (a.value("points", 0) != b.value("points", 0)) return a.value("points", 0) > b.value("points", 0);
        if (a.value("win_rate", 0.0) != b.value("win_rate", 0.0))
            return a.value("win_rate", 0.0) > b.value("win_rate", 0.0);
        if (a.value("wins", 0) != b.value("wins", 0)) return a.value("wins", 0) > b.value("wins", 0);
        if (a.value("kills", 0) != b.value("kills", 0)) return a.value("kills", 0) > b.value("kills", 0);
        return a.value("name", "") < b.value("name", "");
    });
    return {{"players", entries}, {"history", history}, {"permanent", true}, {"identity", "name"}};
}
}
