#include "server.hpp"
#include "presets.hpp"
#include <algorithm>
#include <chrono>
#include <cctype>
#include <cmath>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <regex>
#include <sstream>
#include <limits>
#include <zlib.h>

namespace fs = std::filesystem;
namespace arena {

static json read_json_file(const fs::path &path) {
    std::ifstream input(path);
    if (!input) return nullptr;
    return json::parse(input, nullptr, false);
}
static std::string read_text(const fs::path &path) {
    std::ifstream input(path, std::ios::binary);
    std::ostringstream out; out << input.rdbuf(); return out.str();
}
static void write_atomic(const fs::path &path, const std::string &content) {
    fs::create_directories(path.parent_path());
    auto temporary = path; temporary += ".tmp";
    { std::ofstream out(temporary, std::ios::binary); out << content; }
    fs::rename(temporary, path);
}
static bool ends_with(const std::string &value, const std::string &suffix) {
    return value.size() >= suffix.size() && value.compare(value.size() - suffix.size(), suffix.size(), suffix) == 0;
}

// Replays are gzip files on disk, but the HTTP API keeps returning plain JSON.
// Compression runs in replay_pool, never on the authoritative game loop.
static void write_replay_gzip_atomic(const fs::path &path, const std::string &content) {
    fs::create_directories(path.parent_path());
    auto temporary = path; temporary += ".tmp";
    gzFile output = gzopen(temporary.c_str(), "wb6");
    if (!output) throw std::runtime_error("cannot open compressed replay for writing");
    size_t offset = 0;
    while (offset < content.size()) {
        const auto chunk = static_cast<unsigned int>(std::min<size_t>(content.size() - offset, 1u << 20));
        const int written = gzwrite(output, content.data() + offset, chunk);
        if (written <= 0) {
            gzclose(output);
            std::error_code ignore; fs::remove(temporary, ignore);
            throw std::runtime_error("compressed replay write failed");
        }
        offset += static_cast<size_t>(written);
    }
    if (gzclose(output) != Z_OK) {
        std::error_code ignore; fs::remove(temporary, ignore);
        throw std::runtime_error("compressed replay close failed");
    }
    std::error_code error;
    fs::rename(temporary, path, error);
    if (error) {
        std::error_code ignore; fs::remove(temporary, ignore);
        throw std::runtime_error("compressed replay rename failed: " + error.message());
    }
}

static std::string read_replay_text(const fs::path &path) {
    if (!ends_with(path.string(), ".gz")) return read_text(path);
    gzFile input = gzopen(path.c_str(), "rb");
    if (!input) throw std::runtime_error("cannot open compressed replay");
    std::string content;
    char buffer[65536];
    for (;;) {
        const int count = gzread(input, buffer, sizeof(buffer));
        if (count > 0) {
            content.append(buffer, static_cast<size_t>(count));
            // Local administrators own these files; the cap also prevents a bad
            // archive from expanding without bound inside an API worker.
            if (content.size() > 512u * 1024u * 1024u) {
                gzclose(input);
                throw std::runtime_error("compressed replay expands beyond 512MB");
            }
        } else if (count == 0) {
            break;
        } else {
            int code = Z_OK;
            const char *message = gzerror(input, &code);
            const std::string detail = message ? message : "unknown gzip error";
            gzclose(input);
            throw std::runtime_error("compressed replay read failed: " + detail);
        }
    }
    if (gzclose(input) != Z_OK) throw std::runtime_error("compressed replay close failed");
    return content;
}

static long long replay_id_from_filename(const std::string &name) {
    if (name.rfind("replay-", 0) != 0) return 0;
    size_t suffix_size = 0;
    if (ends_with(name, ".json.gz")) suffix_size = 8;
    else if (ends_with(name, ".json")) suffix_size = 5;
    else return 0;
    if (name.size() <= 7 + suffix_size) return 0;
    const std::string digits = name.substr(7, name.size() - 7 - suffix_size);
    if (digits.empty() || !std::all_of(digits.begin(), digits.end(), [](unsigned char c) { return std::isdigit(c); })) return 0;
    try {
        const long long id = std::stoll(digits);
        return id > 0 ? id : 0;
    } catch (...) {
        return 0;
    }
}

static fs::path find_replay_file(long long id) {
    const fs::path base = fs::path("replays") / ("replay-" + std::to_string(id));
    const fs::path compressed = base.string() + ".json.gz";
    if (fs::is_regular_file(compressed)) return compressed;
    const fs::path plain = base.string() + ".json";
    if (fs::is_regular_file(plain)) return plain;
    return {};
}

static std::string content_type(const std::string &path) {
    if (ends_with(path, ".html")) return "text/html; charset=utf-8";
    if (ends_with(path, ".css")) return "text/css; charset=utf-8";
    if (ends_with(path, ".js")) return "text/javascript; charset=utf-8";
    if (ends_with(path, ".json")) return "application/json; charset=utf-8";
    if (ends_with(path, ".svg")) return "image/svg+xml";
    return "application/octet-stream";
}
// Coarse pre-screen for player-supplied strategy code. The strict import
// whitelist and AST enforcement live client-side (clients/sandbox.py); this
// gate keeps obviously hostile submissions out of saved configs and the
// custom preset library.
static bool code_is_hostile(const std::string &code, std::string &error) {
    static const std::regex banned[] = {
        std::regex(R"(\b(?:import|from)[ \t]+(?:os|sys|subprocess|socket|shutil|ctypes|multiprocessing|threading|signal|pty|pickle|marshal|pathlib|importlib|builtins|resource|webbrowser|urllib|http|requests|asyncio|telnetlib|cgi|platform|tempfile)\b)"),
        std::regex(R"(\b(?:eval|exec|compile|__import__)[ \t]*\()"),
        std::regex(R"((__class__|__subclasses__|__bases__|__globals__|__builtins__|__code__|__reduce__|mro[ \t]*\([ \t]*\)))"),
        std::regex(R"(\b(?:vars|globals|locals|open|input|breakpoint)[ \t]*\()"),
    };
    for (const auto &pattern : banned) {
        if (std::regex_search(code, pattern)) {
            error = "code rejected: forbidden module, built-in, or dunder reference";
            return true;
        }
    }
    return false;
}

static json normalize_strategy(const json &input, const json &base, const json &custom_presets,
                               std::string &error) {
    json result = base;
    if (!input.is_object()) { error = "Strategy config must be an object"; return nullptr; }
    for (const char *field : {"enabled", "fire"}) {
        if (input.contains(field) && !input[field].is_boolean()) {
            error = std::string(field) + " must be boolean when supplied"; return nullptr;
        }
    }
    // Player behavior is always live; legacy false values are intentionally
    // normalized instead of allowing a client to become a passive obstacle.
    result["enabled"] = true;
    result["fire"] = true;
    if (input.contains("code")) {
        if (!input["code"].is_string() || input["code"].get<std::string>().size() > 20000) {
            error = "code must be a string of at most 20000 bytes"; return nullptr;
        }
        if (code_is_hostile(input["code"].get<std::string>(), error)) return nullptr;
        result["code"] = input["code"];
    }
    if (input.contains("preset")) {
        const std::string id = input["preset"].is_string() ? input["preset"].get<std::string>() : "";
        if (id != "custom" && preset_code(id).empty() && !custom_presets.contains(id)) {
            error = "Unknown strategy preset"; return nullptr;
        }
        result["preset"] = input["preset"];
    }
    return result;
}

ArenaServer::ArenaServer(Engine engine_, std::string public_root_, bool auto_start_, bool fast_, bool no_replay_)
    : engine(std::move(engine_)), timer(io), public_root(std::move(public_root_)),
      auto_start(auto_start_), fast(fast_), no_replay(no_replay_) {
    load_roster();
    load_strategies();
    load_match_settings();
    load_replay_catalog();
    // Match settings can enable the fortress, whose center clearance must be
    // part of map generation rather than an after-the-fact placement.
    reset_match();
}

void ArenaServer::load_replay_catalog() {
    replay_ids.clear();
    if (!fs::exists("replays")) return;
    for (const auto &entry : fs::directory_iterator("replays")) {
        if (!entry.is_regular_file()) continue;
        const long long id = replay_id_from_filename(entry.path().filename().string());
        if (id > 0) replay_ids.insert(id);
    }
    prune_replay_storage();  // Respect the storage cap even after offline file changes.
}

// Delete the oldest replay files until their on-disk bytes fit replay_storage_gb.
// Both legacy .json and compressed .json.gz files count; the newest always stays.
void ArenaServer::prune_replay_storage() {
    if (!fs::exists("replays")) return;
    const long long target = static_cast<long long>(replay_storage_gb) * 1000000000LL;
    std::vector<std::pair<long long, fs::path>> files;
    long long total = 0;
    for (const auto &entry : fs::directory_iterator("replays")) {
        if (!entry.is_regular_file()) continue;
        const long long id = replay_id_from_filename(entry.path().filename().string());
        if (id <= 0) continue;
        std::error_code size_error;
        const auto size = static_cast<long long>(entry.file_size(size_error));
        if (size_error) continue;
        total += size;
        files.emplace_back(id, entry.path());
    }
    std::sort(files.begin(), files.end());
    size_t index = 0;
    while (total > target && index + 1 < files.size()) {  // Never delete the newest file.
        std::error_code ignore;
        const auto size = static_cast<long long>(fs::file_size(files[index].second, ignore));
        if (ignore) { ++index; continue; }
        if (fs::remove(files[index].second, ignore) && !ignore) {
            total -= size;
            replay_ids.erase(files[index].first);
            std::cout << "Replay storage over " << replay_storage_gb << "GB; deleted oldest "
                      << files[index].second.string() << '\n';
        } else ++index;
    }
}

long long ArenaServer::find_replay_id(const json &record) const {
    if (record.contains("replay_id") && record["replay_id"].is_number()) {
        const long long id = record["replay_id"].get<long long>();
        return replay_ids.count(id) ? id : 0;
    }
    const long long ended = record.value("ended_at", 0LL);
    if (ended <= 0 || replay_ids.empty()) return 0;
    long long best = 0, best_diff = std::numeric_limits<long long>::max();
    auto consider = [&](long long id) {
        const long long stamp_ms = id / 1000000;
        const long long diff = stamp_ms >= ended ? stamp_ms - ended : ended - stamp_ms;
        if (diff < best_diff) { best = id; best_diff = diff; }
    };
    auto candidate = replay_ids.lower_bound(ended * 1000000);
    if (candidate != replay_ids.end()) consider(*candidate);
    if (candidate != replay_ids.begin()) { --candidate; consider(*candidate); }
    return best_diff <= 5000 ? best : 0;
}

json ArenaServer::history_payload() const {
    json payload = rankings.payload();
    if (!payload.contains("history") || !payload["history"].is_array()) return payload;
    for (auto &record : payload["history"]) {
        const long long id = find_replay_id(record);
        record["replay_id"] = id > 0 ? json(std::to_string(id)) : json(nullptr);
        record["replay_available"] = id > 0;
    }
    return payload;
}

json ArenaServer::default_strategy(const std::string &name) const {
    static const std::vector<std::string> slot_presets = {
        "hunter", "dodger", "hit-and-run", "orbit",
        "random", "sentinel", "ambusher", "conservative",
    };
    auto position = std::find(roster_names.begin(), roster_names.end(), name);
    const size_t index = position == roster_names.end() ? 0 :
                         static_cast<size_t>(std::distance(roster_names.begin(), position));
    const std::string preset = slot_presets[index % slot_presets.size()];
    return {{"enabled", true}, {"fire", true}, {"preset", preset},
            {"code", preset_code(preset)}};
}

json ArenaServer::all_presets() const {
    auto result = strategy_presets();
    for (const auto &[id, preset] : custom_presets.items()) result.push_back(preset);
    return result;
}

json ArenaServer::strategy_payload() const {
    return {{"players", strategies}, {"presets", all_presets()}};
}

void ArenaServer::load_strategies() {
    strategies = json::object();
    for (const auto &name : roster_names) strategies[name] = default_strategy(name);
    auto stored = read_json_file("config/strategies.json");
    if (!stored.is_object() || !stored.contains("players") || !stored["players"].is_object()) return;
    bool migrated = false;
    if (stored.contains("custom_presets") && stored["custom_presets"].is_object()) {
        for (const auto &[id, preset] : stored["custom_presets"].items()) {
            const bool safe_id = !id.empty() && id.size() <= 160 && std::all_of(id.begin(), id.end(), [](unsigned char c) {
                return c >= 0x80 || std::isalnum(c) || c == '-';
            });
            if (!safe_id || !preset.is_object() || !preset.contains("label") || !preset["label"].is_string() ||
                preset["label"].get<std::string>().empty() || preset["label"].get<std::string>().size() > 40) continue;
            const std::string relative = "presets/" + id + ".py";
            std::string code = read_text(relative);
            if (code.empty() && preset.contains("code") && preset["code"].is_string()) {
                code = preset["code"].get<std::string>();
                if (!code.empty() && code.size() <= 20000) {
                    write_atomic(relative, code);  // Migrate older JSON-only custom presets.
                    migrated = true;
                }
            }
            if (code.empty() || code.size() > 20000) continue;
            json item = preset; item["id"] = id; item["custom"] = true;
            item["file"] = relative; item["code"] = code;
            custom_presets[id] = std::move(item);
        }
    }
    for (const auto &name : roster_names) {
        if (!stored["players"].contains(name)) continue;
        json incoming = stored["players"][name];
        // Older tree-only configurations fall back to the Hunter code preset.
        if (incoming.value("mode", "") == "tree" && incoming.contains("nodes")) incoming.erase("code");
        std::string error;
        auto normalized = normalize_strategy(incoming, strategies[name], custom_presets, error);
        if (!normalized.is_null()) strategies[name] = normalized;
        else std::cerr << "Ignoring stored strategy for " << name << ": " << error << '\n';
    }
    if (migrated) save_strategies();
}

void ArenaServer::save_strategies() {
    json metadata = json::object();
    for (const auto &[id, preset] : custom_presets.items()) {
        json item = preset;
        item.erase("code");  // Python files are canonical; JSON stores catalogue metadata only.
        metadata[id] = std::move(item);
    }
    write_atomic("config/strategies.json",
                 json({{"players", strategies}, {"custom_presets", metadata}}).dump(2) + "\n");
}

bool ArenaServer::save_custom_preset(const json &body, std::string &error, std::string &preset_id) {
    if (!body.is_object() || !body.contains("label") || !body["label"].is_string() ||
        !body.contains("code") || !body["code"].is_string()) {
        error = "label and code are required"; return false;
    }
    std::string label = body["label"];
    const auto first = label.find_first_not_of(" \t\n");
    const auto last = label.find_last_not_of(" \t\n");
    label = first == std::string::npos ? "" : label.substr(first, last - first + 1);
    const std::string code = body["code"];
    std::string description = body.value("description", "Custom strategy saved from Player code");
    if (label.empty() || label.size() > 40) { error = "Preset name must contain 1–40 characters"; return false; }
    if (description.size() > 160) { error = "Preset description is limited to 160 characters"; return false; }
    if (code.empty() || code.size() > 20000) { error = "Preset code must contain 1–20000 bytes"; return false; }
    if (code_is_hostile(code, error)) return false;

    std::string slug;
    bool separator = false;
    for (unsigned char c : label) {
        if (c < 0x80 && std::isalnum(c)) {
            if (separator && !slug.empty() && slug.back() != '-') slug += '-';
            slug += static_cast<char>(std::tolower(c));
            separator = false;
        } else if (c >= 0x80) {
            if (separator && !slug.empty() && slug.back() != '-') slug += '-';
            slug += static_cast<char>(c);  // Preserve readable UTF-8 names.
            separator = false;
        } else separator = true;
    }
    while (!slug.empty() && slug.front() == '-') slug.erase(slug.begin());
    while (!slug.empty() && slug.back() == '-') slug.pop_back();
    if (slug.empty()) slug = "custom";
    const auto now = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
    const std::tm utc = *std::gmtime(&now);
    char stamp[24];
    std::strftime(stamp, sizeof(stamp), "%Y%m%d-%H%M%S", &utc);
    slug += "-" + std::string(stamp);
    preset_id = slug;
    int suffix = 2;
    while (!preset_code(preset_id).empty() || custom_presets.contains(preset_id)) {
        preset_id = slug + "-" + std::to_string(suffix++);
    }
    const std::string relative = "presets/" + preset_id + ".py";
    write_atomic(relative, code);
    custom_presets[preset_id] = {{"id", preset_id}, {"label", label},
                                 {"description", description}, {"file", relative},
                                 {"code", code}, {"custom", true}};
    save_strategies();
    return true;
}

bool ArenaServer::delete_custom_preset(const json &body, std::string &error) {
    if (!body.is_object() || !body.contains("id") || !body["id"].is_string()) {
        error = "Custom preset id is required"; return false;
    }
    const std::string id = body["id"];
    if (!custom_presets.contains(id)) { error = "Custom preset not found"; return false; }
    std::error_code filesystem_error;
    fs::remove("presets/" + id + ".py", filesystem_error);
    if (filesystem_error) { error = "Cannot remove preset source file: " + filesystem_error.message(); return false; }
    custom_presets.erase(id);
    // Existing players retain their code as a custom assignment after deletion.
    for (auto &[name, strategy] : strategies.items()) {
        if (strategy.value("preset", "") == id) strategy["preset"] = "custom";
    }
    save_strategies();
    return true;
}

void ArenaServer::send_strategy(const std::string &name) {
    auto found = ai_handles.find(name);
    if (found == ai_handles.end() || !strategies.contains(name)) return;
    send_json(found->second, {{"type", "STRATEGY_CONFIG"}, {"ai_name", name},
                              {"config", strategies[name]}});
}

bool ArenaServer::update_strategy(const json &body, std::string &error) {
    if (!body.is_object() || !body.contains("player") || !body["player"].is_string()) {
        error = "player is required"; return false;
    }
    const std::string name = body["player"];
    if (std::find(roster_names.begin(), roster_names.end(), name) == roster_names.end()) {
        error = "Unknown player"; return false;
    }
    if (body.value("reset", false)) {
        strategies[name] = default_strategy(name);
    } else {
        if (!body.contains("config")) { error = "config is required"; return false; }
        auto normalized = normalize_strategy(body["config"], strategies[name], custom_presets, error);
        if (normalized.is_null()) return false;
        strategies[name] = std::move(normalized);
    }
    save_strategies(); send_strategy(name); return true;
}

json ArenaServer::match_settings() const {
    return {
        {"tick_ms", engine.config.tick_ms}, {"match_seconds", engine.config.match_seconds},
        {"max_hp", engine.config.max_hp}, {"tank_speed", engine.config.tank_speed},
        {"bullet_speed", engine.config.bullet_speed}, {"bullet_cooldown", engine.config.bullet_cooldown},
        {"bullet_damage", engine.config.bullet_damage}, {"collision_damage", engine.config.collision_damage},
        {"bullet_knockback", engine.config.bullet_knockback},
        {"ammo_limit", engine.config.ammo_limit},
        {"ammo_infinite", engine.config.ammo_infinite}, {"wall_damage_rate", engine.config.wall_damage_rate},
        {"wall_damage_range", engine.config.wall_damage_range},
        {"fortress_enabled", engine.config.fortress_enabled}, {"fortress_hp", engine.config.fortress_hp},
        {"fortress_cooldown", engine.config.fortress_cooldown},
        {"fortress_final_cooldown", engine.config.fortress_final_cooldown},
        {"fortress_turn_rate", engine.config.fortress_turn_rate},
        {"ghost_count", engine.config.ghost_count}, {"ghost_speed", engine.config.ghost_speed},
        {"ghost_damage", engine.config.ghost_damage}, {"ghost_fade_seconds", engine.config.ghost_fade_seconds},
        {"ghost_solid_seconds", engine.config.ghost_solid_seconds},
        {"ghost_hidden_min_seconds", engine.config.ghost_hidden_min_seconds},
        {"ghost_hidden_max_seconds", engine.config.ghost_hidden_max_seconds},
        {"ghost_collision_range", engine.config.ghost_collision_range},
        {"ghost_hit_cooldown", engine.config.ghost_hit_cooldown},
        {"replay_storage_gb", replay_storage_gb},
    };
}

void ArenaServer::load_match_settings() {
    auto stored = read_json_file("config/match.json");
    if (!stored.is_object()) return;
    std::string error;
    if (!update_match_settings(stored, error)) std::cerr << "Ignoring match settings: " << error << '\n';
}

bool ArenaServer::update_match_settings(const json &body, std::string &error) {
    if (!body.is_object()) { error = "Settings must be an object"; return false; }
    GameConfig next = engine.config;
    if (body.value("reset", false)) { next = GameConfig{}; replay_storage_gb = 100; }
    int storage_gb = replay_storage_gb;
    auto integer = [&](const char *field, int min, int max, int &target) {
        if (!body.contains(field)) return true;
        if (!body[field].is_number_integer()) { error = std::string(field) + " must be an integer"; return false; }
        int value = body[field].get<int>();
        if (value < min || value > max) { error = std::string(field) + " is outside its allowed range"; return false; }
        target = value; return true;
    };
    auto number = [&](const char *field, double min, double max, double &target) {
        if (!body.contains(field)) return true;
        if (!body[field].is_number()) { error = std::string(field) + " must be numeric"; return false; }
        double value = body[field].get<double>();
        if (value < min || value > max) { error = std::string(field) + " is outside its allowed range"; return false; }
        target = value; return true;
    };
    if (!integer("tick_ms", 10, 1000, next.tick_ms) ||
        !number("match_seconds", 1, 600, next.match_seconds) ||
        !integer("max_hp", 1, 1000, next.max_hp) ||
        !number("tank_speed", 10, 500, next.tank_speed) ||
        !number("bullet_speed", 20, 2000, next.bullet_speed) ||
        !number("bullet_cooldown", 0, 10, next.bullet_cooldown) ||
        !integer("bullet_damage", 1, 100, next.bullet_damage) ||
        !integer("collision_damage", 1, 10000, next.collision_damage) ||
        !number("bullet_knockback", 0, 200, next.bullet_knockback) ||
        !integer("ammo_limit", 0, 999, next.ammo_limit) ||
        !number("wall_damage_rate", 0, 100, next.wall_damage_rate) ||
        !number("wall_damage_range", 0, 150, next.wall_damage_range) ||
        !integer("fortress_hp", 100, 100000, next.fortress_hp) ||
        !number("fortress_cooldown", 0.05, 5, next.fortress_cooldown) ||
        !number("fortress_final_cooldown", 0.05, 5, next.fortress_final_cooldown) ||
        !number("fortress_turn_rate", 0.2, 12, next.fortress_turn_rate) ||
        !integer("ghost_count", 0, 10, next.ghost_count) ||
        !number("ghost_speed", 0, 200, next.ghost_speed) ||
        !number("ghost_damage", 1, 10000, next.ghost_damage) ||
        !number("ghost_fade_seconds", 0.1, 10, next.ghost_fade_seconds) ||
        !number("ghost_solid_seconds", 0.2, 60, next.ghost_solid_seconds) ||
        !number("ghost_hidden_min_seconds", 0, 120, next.ghost_hidden_min_seconds) ||
        !number("ghost_hidden_max_seconds", 0, 120, next.ghost_hidden_max_seconds) ||
        !number("ghost_collision_range", 5, 100, next.ghost_collision_range) ||
        !number("ghost_hit_cooldown", 0.05, 10, next.ghost_hit_cooldown) ||
        !integer("replay_storage_gb", 1, 4000, storage_gb)) return false;
    if (next.ghost_hidden_min_seconds > next.ghost_hidden_max_seconds) {
        error = "ghost_hidden_min_seconds must not exceed ghost_hidden_max_seconds"; return false;
    }
    if (body.contains("ammo_infinite")) {
        if (!body["ammo_infinite"].is_boolean()) { error = "ammo_infinite must be boolean"; return false; }
        next.ammo_infinite = body["ammo_infinite"];
    }
    if (body.contains("fortress_enabled")) {
        if (!body["fortress_enabled"].is_boolean()) { error = "fortress_enabled must be boolean"; return false; }
        next.fortress_enabled = body["fortress_enabled"];
    }
    engine.config = next;
    replay_storage_gb = storage_gb;
    engine.sync_fortress();
    engine.sync_ghost();
    engine.time_left = next.match_seconds;
    prune_replay_storage();  // A lowered cap takes effect immediately.
    for (auto &tank : engine.tanks) {
        if (tank.fortress) {
            tank.hp = next.fortress_hp;
            tank.ammo = -1;
            continue;
        }
        tank.hp = std::min(tank.hp, next.max_hp);
        tank.ammo = next.ammo_infinite ? -1 : next.ammo_limit;
    }
    write_atomic("config/match.json", match_settings().dump(2) + "\n");
    return true;
}

void ArenaServer::load_roster() {
    const auto defaults = engine.names;
    roster_names = defaults;
    auto stored = read_json_file("config/roster.json");
    if (stored.is_object() && stored.contains("names") && stored["names"].is_array()) {
        std::vector<std::string> candidate;
        bool valid = !stored["names"].empty() && stored["names"].size() <= 8;
        for (const auto &entry : stored["names"]) {
            if (!entry.is_string()) { valid = false; break; }
            std::string name = entry.get<std::string>();
            if (name.empty() || name.size() > 40) { valid = false; break; }
            candidate.push_back(std::move(name));
        }
        if (valid && std::set<std::string>(candidate.begin(), candidate.end()).size() == candidate.size()) {
            roster_names = std::move(candidate);
        }
    }
    // Migrate the former four-name roster without discarding renamed players.
    for (const auto &name : defaults) {
        if (roster_names.size() >= defaults.size()) break;
        if (std::find(roster_names.begin(), roster_names.end(), name) == roster_names.end()) {
            roster_names.push_back(name);
        }
    }

    std::vector<std::string> active;
    if (stored.is_object() && stored.contains("active") && stored["active"].is_array()) {
        for (const auto &entry : stored["active"]) {
            if (!entry.is_string()) { active.clear(); break; }
            const std::string name = entry.get<std::string>();
            if (std::find(roster_names.begin(), roster_names.end(), name) == roster_names.end() ||
                std::find(active.begin(), active.end(), name) != active.end()) {
                active.clear(); break;
            }
            active.push_back(name);
        }
    }
    if (active.size() < 2) {
        active.clear();
        const size_t count = std::min<size_t>(4, roster_names.size());
        active.insert(active.end(), roster_names.begin(), roster_names.begin() + count);
    }
    engine.names = std::move(active);
    reset_match();
}

void ArenaServer::save_roster() const {
    write_atomic("config/roster.json",
                 json({{"names", roster_names}, {"active", engine.names}}).dump(2) + "\n");
}

int ArenaServer::active_connected() const {
    return std::count_if(engine.names.begin(), engine.names.end(), [this](const std::string &name) {
        return ai_handles.find(name) != ai_handles.end();
    });
}

bool ArenaServer::selected_clients_ready() const {
    return engine.names.size() >= 2 && active_connected() == static_cast<int>(engine.names.size());
}

json ArenaServer::roster_payload() const {
    json players = json::array();
    for (const auto &name : roster_names) {
        const bool active = std::find(engine.names.begin(), engine.names.end(), name) != engine.names.end();
        std::string tank_id;
        for (const auto &tank : engine.tanks) {
            if (!tank.fortress && tank.name == name) { tank_id = tank.id; break; }
        }
        players.push_back({{"name", name}, {"active", active},
                           {"connected", ai_handles.find(name) != ai_handles.end()},
                           {"tank_id", tank_id.empty() ? json(nullptr) : json(tank_id)},
                           {"preset", strategies.contains(name) ? strategies[name].value("preset", "custom") : "custom"}});
    }
    json restart_in = nullptr;
    if (restart_pending && engine.status == "ended") {
        const double left = std::max(0.0, std::chrono::duration<double>(restart_at - std::chrono::steady_clock::now()).count());
        restart_in = std::ceil(left * 10.0) / 10.0;
    }
    return {{"names", roster_names}, {"active", engine.names}, {"players", std::move(players)},
            {"server_slots", roster_names.size()}, {"active_connected", active_connected()},
            {"auto_restart_seconds", auto_restart_seconds}, {"restart_in", restart_in}};
}

json ArenaServer::viewer_snapshot() const {
    return viewer_snapshot(engine.snapshot());
}

json ArenaServer::viewer_snapshot(const json &base) const {
    auto snapshot = base;
    const auto roster = roster_payload();
    snapshot["roster"] = roster["players"];
    snapshot["active_players"] = roster["active"];
    snapshot["server_slots"] = roster["server_slots"];
    snapshot["auto_restart_seconds"] = roster["auto_restart_seconds"];
    snapshot["restart_in"] = roster["restart_in"];
    snapshot["history_revision"] = history_revision;
    return snapshot;
}

void ArenaServer::reset_match() {
    engine.reset();
    for (auto &tank : engine.tanks) {
        if (!tank.fortress) tank.connected = ai_handles.find(tank.name) != ai_handles.end();
    }
    inbox.clear();
    replay_saved = false;
    restart_pending = false;
    broadcast_started = false;
}

void ArenaServer::sync_ai_registrations() {
    for (const auto &[name, handle] : ai_handles) {
        Tank *tank = nullptr;
        for (auto &candidate : engine.tanks) {
            if (!candidate.fortress && candidate.name == name) { tank = &candidate; break; }
        }
        auto peer = peers.find(handle);
        if (peer != peers.end()) {
            peer->second.name = name;
            peer->second.tank_id = tank ? tank->id : "";
        }
        if (tank) tank->connected = true;
        send_json(handle, {{"type", "WELCOME"}, {"protocol", "tank-arena-v1"},
                           {"tank_id", tank ? json(tank->id) : json(nullptr)},
                           {"active", tank != nullptr}, {"ai_name", name},
                           {"strategy", strategies.value(name, default_strategy(name))}});
    }
}

bool ArenaServer::update_roster(const json &body, std::string &error) {
    if (!body.is_object()) { error = "Roster update must be an object"; return false; }
    std::vector<std::string> selected;
    if (body.value("reset", false)) {
        const size_t count = std::min<size_t>(4, roster_names.size());
        selected.insert(selected.end(), roster_names.begin(), roster_names.begin() + count);
    } else {
        if (!body.contains("active") || !body["active"].is_array()) {
            error = "active must be an array of roster names"; return false;
        }
        for (const auto &entry : body["active"]) {
            if (!entry.is_string()) { error = "Every active player must be a name"; return false; }
            const std::string name = entry.get<std::string>();
            if (std::find(roster_names.begin(), roster_names.end(), name) == roster_names.end()) {
                error = "Unknown roster player: " + name; return false;
            }
            if (std::find(selected.begin(), selected.end(), name) != selected.end()) {
                error = "A player can enter only once"; return false;
            }
            selected.push_back(name);
        }
    }
    if (selected.size() < 2 || selected.size() > 8) {
        error = "Select between 2 and 8 participants"; return false;
    }
    engine.names = std::move(selected);
    save_roster();
    reset_match();
    sync_ai_registrations();
    return true;
}

bool ArenaServer::rename_player(const json &body, std::string &error) {
    if (!body.is_object() || !body.contains("player") || !body["player"].is_string() ||
        !body.contains("name") || !body["name"].is_string()) {
        error = "player and name are required"; return false;
    }
    const std::string old_name = body["player"];
    std::string new_name = body["name"];
    const auto first = new_name.find_first_not_of(" \t\n");
    const auto last = new_name.find_last_not_of(" \t\n");
    new_name = first == std::string::npos ? "" : new_name.substr(first, last - first + 1);
    if (new_name.empty() || new_name.size() > 40) { error = "Name must contain 1–40 characters"; return false; }
    if (old_name == new_name) return true;
    auto position = std::find(roster_names.begin(), roster_names.end(), old_name);
    if (position == roster_names.end()) { error = "Unknown player"; return false; }
    if (std::find(roster_names.begin(), roster_names.end(), new_name) != roster_names.end()) {
        error = "That name is already in use"; return false;
    }
    if (!rankings.rename_player(old_name, new_name, error)) return false;
    json strategy = strategies.value(old_name, default_strategy(old_name));
    strategies.erase(old_name); strategies[new_name] = std::move(strategy);
    *position = new_name;
    std::replace(engine.names.begin(), engine.names.end(), old_name, new_name);
    for (auto &tank : engine.tanks) if (!tank.fortress && tank.name == old_name) tank.name = new_name;
    auto ai = ai_handles.find(old_name);
    if (ai != ai_handles.end()) {
        auto handle = ai->second; ai_handles.erase(ai); ai_handles[new_name] = handle;
    }
    for (auto &entry : peers) if (entry.second.name == old_name) entry.second.name = new_name;
    save_roster(); save_strategies(); sync_ai_registrations();
    return true;
}

void ArenaServer::send_json(handle handle, const json &message, bool state) {
    send_text(handle, message.dump(), state);
}

void ArenaServer::send_text(handle handle, const std::string &message, bool state) {
    auto connection = server.get_con_from_hdl(handle);
    if (!connection) return;
    // Drop stale state under pressure instead of blocking the game loop.
    if (state && connection->get_buffered_amount() > 256 * 1024) return;
    websocketpp::lib::error_code ec;
    server.send(handle, message, websocketpp::frame::opcode::text, ec);
    if (ec) {
        std::cerr << "WebSocket send failed: " << ec.message() << '\n';
        server.close(handle, websocketpp::close::status::going_away, "send failure", ec);
    }
}

void ArenaServer::publish(const json &snapshot) {
    const bool has_viewer = std::any_of(peers.begin(), peers.end(), [](const auto &entry) {
        return entry.second.role == Role::VIEWER;
    });
    if (!has_viewer) return;
    const std::string encoded = snapshot.dump();  // Serialize once for every viewer.
    for (const auto &[handle, peer] : peers) {
        if (peer.role == Role::VIEWER) send_text(handle, encoded, true);
    }
}

void ArenaServer::accept_action(handle source, const json &message) {
    if (!message.is_object() || message.value("type", "") != "ACTION_REPLY") return;
    auto tank_field = message.find("tank_id");
    auto frame_field = message.find("frame_id");
    if (tank_field == message.end() || !tank_field->is_string() ||
        frame_field == message.end() || !frame_field->is_number_integer()) return;
    const std::string tank = tank_field->get<std::string>();
    const int frame = frame_field->get<int>();
    if (frame < engine.frame_id) return;
    auto tank_ptr = engine.by_id(tank);
    if (!tank_ptr) return;
    // The current connection must match both its AI name and tank ID.
    auto handle = ai_handles.find(tank_ptr->name);
    if (handle == ai_handles.end()) return;
    auto current = handle->second;
    handle_less less;
    if (less(current, source) || less(source, current)) return;
    inbox[frame][tank] = message;
    if (fast && awaiting_replies && frame == engine.frame_id && ++got_replies >= expected_replies) {
        awaiting_replies = false;
        tick();  // Lockstep: advance immediately instead of waiting for the wall clock.
    }
}

void ArenaServer::control(const json &message) {
    const std::string command = message.value("command", "");
    if (command == "start") {
        if (selected_clients_ready()) {
            engine.start(); broadcast_started = false;
        }
    } else if (command == "pause") {
        engine.toggle_pause();
    } else if (command == "restart") {
        save_replay();
        reset_match();
        sync_ai_registrations();
        if (auto_start && selected_clients_ready()) engine.start();
    }
}

void ArenaServer::on_open(handle handle) {
    auto connection = server.get_con_from_hdl(handle);
    const auto resource = connection->get_uri()->get_resource();
    const auto path = resource.substr(0, resource.find('?'));
    if (path == "/ws/ai") {
        peers[handle] = Peer{Role::AI, "", ""};
    } else if (path == "/ws/viewer" || path == "/ws/spectator") {
        peers[handle] = Peer{Role::VIEWER, "", "", path == "/ws/spectator"};
        send_json(handle, viewer_snapshot());
    }
}

void ArenaServer::on_close(handle handle) {
    auto found = peers.find(handle);
    if (found == peers.end()) return;
    if (found->second.role == Role::AI && !found->second.name.empty()) {
        auto current = ai_handles.find(found->second.name);
        handle_less less;
        if (current != ai_handles.end() && !less(current->second, handle) && !less(handle, current->second)) {
            if (auto tank = engine.by_id(found->second.tank_id)) tank->connected = false;
            ai_handles.erase(current);
        }
    }
    peers.erase(found);
}

void ArenaServer::on_message(handle handle, server_t::message_ptr message) {
    auto found = peers.find(handle);
    if (found == peers.end()) return;
    try {
        auto data = json::parse(message->get_payload(), nullptr, false);
        if (data.is_discarded()) return;
        if (data.value("type", "") == "PING" && data.contains("client_time") && data["client_time"].is_number()) {
            send_json(handle, {{"type", "PONG"}, {"client_time", data["client_time"]},
                               {"frame_id", engine.frame_id}});
            return;
        }
        if (found->second.role == Role::VIEWER) {
        if (found->second.read_only) return;
        if (data.value("type", "") == "CONTROL") control(data);
        return;
    }
    if (data.value("type", "") == "HELLO") {
        const std::string name = data.value("ai_name", "");
        if (std::find(roster_names.begin(), roster_names.end(), name) == roster_names.end()) {
            send_json(handle, {{"type", "ERROR"}, {"error", "Unknown AI name"}}); return;
        }
        Tank *tank = nullptr;
        for (auto &candidate : engine.tanks) {
            if (!candidate.fortress && candidate.name == name) { tank = &candidate; break; }
        }
        auto previous = ai_handles.find(name);
        if (previous != ai_handles.end()) {
            handle_less less;
            if (less(previous->second, handle) || less(handle, previous->second)) {
                websocketpp::lib::error_code ec;
                server.close(previous->second, websocketpp::close::status::normal, "reconnected", ec);
            }
        }
        found->second.name = name; found->second.tank_id = tank ? tank->id : "";
        ai_handles[name] = handle; if (tank) tank->connected = true;
        send_json(handle, {{"type", "WELCOME"}, {"protocol", "tank-arena-v1"},
                           {"tank_id", tank ? json(tank->id) : json(nullptr)},
                           {"active", tank != nullptr}, {"ai_name", name},
                           {"strategy", strategies.value(name, default_strategy(name))}});
        send_strategy(name);
        } else if (data.value("type", "") == "ACTION_REPLY") {
            accept_action(handle, data);
        }
    } catch (const std::exception &error) {
        send_json(handle, {{"type", "ERROR"}, {"error", error.what()}});
    }
}

void ArenaServer::on_http(handle handle) {
    auto connection = server.get_con_from_hdl(handle);
    const auto resource = connection->get_uri()->get_resource();
    const auto path = resource.substr(0, resource.find('?'));
    const auto method = connection->get_request().get_method();
    connection->set_status(websocketpp::http::status_code::ok);
    connection->append_header("Cache-Control", path.rfind("/api/", 0) == 0 ? "no-store" : "no-cache");
    if (path == "/api/health") {
        json health = {{"status", "ok"}, {"service", "tank-arena"}, {"protocol", "tank-arena-v1"},
                       {"frame_id", engine.frame_id}, {"match_status", engine.status},
                       {"connected_ai", ai_handles.size()}, {"active_ai", engine.names.size()},
                       {"active_connected", active_connected()}, {"restart_in", roster_payload()["restart_in"]},
                       {"viewers", std::count_if(peers.begin(), peers.end(), [](const auto &entry) { return entry.second.role == Role::VIEWER; })}};
        connection->set_body(health.dump()); return;
    }
    if (path == "/api/replays/latest") {
        // latest.json used to duplicate the entire newest replay. Resolve the
        // catalog instead; keep the legacy file only as a migration fallback.
        fs::path file;
        if (!replay_ids.empty()) file = find_replay_file(*replay_ids.rbegin());
        if (file.empty() && fs::is_regular_file("replays/latest.json")) file = "replays/latest.json";
        if (file.empty()) {
            connection->set_status(websocketpp::http::status_code::not_found);
            connection->set_body("{\"error\":\"No replay is available yet\"}"); return;
        }
        try {
            connection->append_header("Content-Type", "application/json; charset=utf-8");
            connection->set_body(read_replay_text(file)); return;
        } catch (const std::exception &error) {
            connection->set_status(websocketpp::http::status_code::internal_server_error);
            connection->set_body(json{{"error", error.what()}}.dump()); return;
        }
    }
    if (path == "/api/rankings") {
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(history_payload().dump()); return;
    }
    if (path == "/api/history") {
        json response = history_payload();
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(json{{"history", response.value("history", json::array())}}.dump()); return;
    }
    if (path.rfind("/api/replays/", 0) == 0) {
        const std::string id = path.substr(std::string("/api/replays/").size());
        const bool numeric = !id.empty() && std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); });
        long long replay_id = 0;
        if (numeric) { try { replay_id = std::stoll(id); } catch (...) { replay_id = 0; } }
        const fs::path file = replay_id > 0 && replay_ids.count(replay_id) ? find_replay_file(replay_id) : fs::path{};
        if (!numeric || replay_id <= 0 || file.empty()) {
            connection->set_status(websocketpp::http::status_code::not_found);
            connection->append_header("Content-Type", "application/json; charset=utf-8");
            connection->set_body("{\"error\":\"Replay not found\"}"); return;
        }
        try {
            connection->append_header("Content-Type", "application/json; charset=utf-8");
            connection->set_body(read_replay_text(file)); return;
        } catch (const std::exception &error) {
            connection->set_status(websocketpp::http::status_code::internal_server_error);
            connection->set_body(json{{"error", error.what()}}.dump()); return;
        }
    }
    if (path == "/api/history/clear") {
        std::string error;
        auto body = json::parse(connection->get_request_body(), nullptr, false);
        bool ok = method == "POST" && body.value("confirm", "") == "CLEAR";
        if (!ok) {
            connection->set_status(websocketpp::http::status_code::bad_request);
            connection->append_header("Content-Type", "application/json; charset=utf-8");
            connection->set_body("{\"ok\":false,\"error\":\"POST with confirm=CLEAR is required\"}"); return;
        }
        rankings.clear_history();
        ++history_revision;
        json response = rankings.payload(); response["ok"] = true;
        response["cleared"] = "rankings and recent match history";
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(response.dump()); return;
    }
    if (path == "/api/roster") {
        if (method == "POST") {
            std::string error;
            auto body = json::parse(connection->get_request_body(), nullptr, false);
            bool ok = update_roster(body, error);
            connection->set_status(ok ? websocketpp::http::status_code::ok : websocketpp::http::status_code::bad_request);
            json response = roster_payload(); response["ok"] = ok;
            if (!ok) response["error"] = error;
            connection->set_body(response.dump());
        } else {
            connection->set_body(roster_payload().dump());
        }
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        return;
    }
    if (path == "/api/presets") {
        if (method != "POST" && method != "DELETE") {
            connection->set_status(websocketpp::http::status_code::method_not_allowed);
            connection->set_body("method not allowed\n"); return;
        }
        std::string error, preset_id;
        auto body = json::parse(connection->get_request_body(), nullptr, false);
        bool ok = method == "POST" ? save_custom_preset(body, error, preset_id)
                                   : delete_custom_preset(body, error);
        connection->set_status(ok ? websocketpp::http::status_code::ok : websocketpp::http::status_code::bad_request);
        json response = strategy_payload(); response["ok"] = ok;
        if (!preset_id.empty()) response["preset_id"] = preset_id;
        if (!ok) response["error"] = error;
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(response.dump()); return;
    }
    if (path == "/api/players/rename") {
        if (method != "POST") {
            connection->set_status(websocketpp::http::status_code::method_not_allowed);
            connection->set_body("method not allowed\n"); return;
        }
        std::string error;
        auto body = json::parse(connection->get_request_body(), nullptr, false);
        bool ok = rename_player(body, error);
        connection->set_status(ok ? websocketpp::http::status_code::ok : websocketpp::http::status_code::bad_request);
        json response = strategy_payload(); response["ok"] = ok;
        if (!ok) response["error"] = error;
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(response.dump()); return;
    }
    if (path == "/api/settings") {
        if (method == "POST") {
            std::string error;
            auto body = json::parse(connection->get_request_body(), nullptr, false);
            bool ok = update_match_settings(body, error);
            connection->set_status(ok ? websocketpp::http::status_code::ok : websocketpp::http::status_code::bad_request);
            json response = match_settings(); response["ok"] = ok;
            if (!ok) response["error"] = error;
            connection->set_body(response.dump());
        } else {
            connection->set_body(match_settings().dump());
        }
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        return;
    }
    if (path == "/api/strategies") {
        if (method == "POST") {
            std::string error;
            auto body = json::parse(connection->get_request_body(), nullptr, false);
            bool ok = update_strategy(body, error);
            connection->set_status(ok ? websocketpp::http::status_code::ok : websocketpp::http::status_code::bad_request);
            json response = strategy_payload(); response["ok"] = ok;
            if (!ok) response["error"] = error;
            connection->set_body(response.dump());
        } else {
            connection->set_body(strategy_payload().dump());
        }
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        return;
    }
    if (method != "GET" && method != "HEAD") {
        connection->set_status(websocketpp::http::status_code::method_not_allowed);
        connection->set_body("method not allowed\n"); return;
    }
    std::string relative = (path == "/" || path.empty()) ? "index.html" :
                           (path == "/spectator" || path == "/spectator/") ? "spectator.html" :
                           (path == "/history" || path == "/history/") ? "history.html" : path.substr(1);
    if (relative.find("..") != std::string::npos || relative.find('\\') != std::string::npos) {
        connection->set_status(websocketpp::http::status_code::bad_request); return;
    }
    auto file = fs::path(public_root) / relative;
    if (!fs::is_regular_file(file)) {
        connection->set_status(websocketpp::http::status_code::not_found);
        connection->set_body("page not found\n"); return;
    }
    connection->append_header("Content-Type", content_type(relative));
    connection->set_body(read_text(file));
}

void ArenaServer::save_replay() {
    if (no_replay) return;  // Training runs never touch disk; results come from the live snapshot.
    if (engine.status != "ended" || replay_saved) return;
    auto replay = engine.replay();  // One immutable snapshot, serialized off the game loop.
    const auto stamp = std::chrono::system_clock::now().time_since_epoch().count();
    replay["replay_id"] = stamp;
    rankings.record_match(engine, stamp);
    replay_ids.insert(stamp);
    ++history_revision;
    replay_saved = true;
    asio::post(replay_pool, [this, replay = std::move(replay), stamp]() mutable {
        try {
            const std::string content = replay.dump();
            fs::create_directories("replays");
            write_replay_gzip_atomic("replays/replay-" + std::to_string(stamp) + ".json.gz", content);
            // No latest.json duplicate: the HTTP endpoint resolves replay_ids.rbegin().
        } catch (const std::exception &error) {
            std::cerr << "Replay write failed: " << error.what() << '\n';
        }
        asio::post(io, [this]() { prune_replay_storage(); });  // Cap bookkeeping runs on the io thread.
    });
}

void ArenaServer::tick() {
    const auto now = std::chrono::steady_clock::now();
    json current;
    if (engine.status == "ended") {
        save_replay();
        if (!restart_pending) {
            restart_pending = true;
            restart_at = now + std::chrono::milliseconds(fast ? 50 : 10000);
        } else if (now >= restart_at) {
            reset_match();
            sync_ai_registrations();
        }
    }
    if (auto_start && engine.status == "waiting" && selected_clients_ready()) {
        engine.start(); broadcast_started = false;
    }
    if (engine.status == "running") {
        if (broadcast_started) {
            const int frame = engine.frame_id;
            auto actions = inbox[frame]; inbox.clear();
            current = engine.step(actions);
            save_replay();
        }
        int sent_states = 0;
        for (const auto &[name, handle] : ai_handles) {
            Tank *tank = nullptr;
            for (auto &candidate : engine.tanks) {
                if (!candidate.fortress && candidate.name == name) { tank = &candidate; break; }
            }
            if (tank) { send_json(handle, engine.state_for(tank->id), true); ++sent_states; }
        }
        broadcast_started = true;
        if (fast) { expected_replies = static_cast<std::size_t>(sent_states); got_replies = 0; awaiting_replies = sent_states > 0; }
    } else {
        broadcast_started = false;
        if (fast) awaiting_replies = false;
    }
    publish(current.is_null() ? viewer_snapshot() : viewer_snapshot(current));
    schedule_tick();
}

void ArenaServer::schedule_tick() {
    // Fast training mode: the next step runs from the last ACTION_REPLY; the timer
    // here is only a watchdog so a stalled client can never deadlock the arena.
    if (fast && awaiting_replies) {
        timer.expires_after(std::chrono::milliseconds(fast_watchdog_ms));
        timer.async_wait([this](const std::error_code &error) { if (!error) tick(); });
        return;
    }
    timer.expires_after(std::chrono::milliseconds(engine.config.tick_ms));
    timer.async_wait([this](const std::error_code &error) { if (!error) tick(); });
}

void ArenaServer::run(const std::string &host, int port) {
    server.clear_access_channels(websocketpp::log::alevel::all);
    server.clear_error_channels(websocketpp::log::elevel::all);
    server.init_asio(&io);
    server.set_open_handler([this](auto handle) { on_open(handle); });
    server.set_close_handler([this](auto handle) { on_close(handle); });
    server.set_message_handler([this](auto handle, auto message) { on_message(handle, message); });
    server.set_http_handler([this](auto handle) { on_http(handle); });
    server.set_reuse_addr(true);
    server.listen(asio::ip::tcp::endpoint(asio::ip::make_address(host), static_cast<unsigned short>(port)));
    server.start_accept();
    schedule_tick();
    std::cout << "Tank Arena C++ server listening on " << host << ':' << port << '\n';
    io.run();
}
}
