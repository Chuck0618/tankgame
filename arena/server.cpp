#include "server.hpp"
#include "presets.hpp"
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>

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
static std::string content_type(const std::string &path) {
    if (ends_with(path, ".html")) return "text/html; charset=utf-8";
    if (ends_with(path, ".css")) return "text/css; charset=utf-8";
    if (ends_with(path, ".js")) return "text/javascript; charset=utf-8";
    if (ends_with(path, ".json")) return "application/json; charset=utf-8";
    if (ends_with(path, ".svg")) return "image/svg+xml";
    return "application/octet-stream";
}
static json normalize_strategy(const json &input, const json &base, std::string &error) {
    json result = base;
    if (!input.is_object()) { error = "Strategy config must be an object"; return nullptr; }
    for (const char *field : {"enabled", "fire"}) {
        if (input.contains(field)) {
            if (!input[field].is_boolean()) { error = std::string(field) + " must be boolean"; return nullptr; }
            result[field] = input[field];
        }
    }
    if (input.contains("code")) {
        if (!input["code"].is_string() || input["code"].get<std::string>().size() > 20000) {
            error = "code must be a string of at most 20000 bytes"; return nullptr;
        }
        result["code"] = input["code"];
    }
    if (input.contains("preset")) {
        if (!input["preset"].is_string() || preset_code(input["preset"].get<std::string>()).empty()) {
            error = "Unknown strategy preset"; return nullptr;
        }
        result["preset"] = input["preset"];
    }
    return result;
}

ArenaServer::ArenaServer(Engine engine_, std::string public_root_, bool auto_start_)
    : engine(std::move(engine_)), timer(io), public_root(std::move(public_root_)),
      auto_start(auto_start_) {
    load_roster();
    load_strategies();
    load_match_settings();
}

json ArenaServer::default_strategy(const std::string &) const {
    return {{"enabled", true}, {"fire", true}, {"preset", "hunter"},
            {"code", preset_code("hunter")}};
}

json ArenaServer::strategy_payload() const {
    return {{"players", strategies}, {"presets", strategy_presets()}};
}

void ArenaServer::load_strategies() {
    strategies = json::object();
    for (const auto &name : engine.names) strategies[name] = default_strategy(name);
    auto stored = read_json_file("config/strategies.json");
    if (!stored.is_object() || !stored.contains("players") || !stored["players"].is_object()) return;
    for (const auto &name : engine.names) {
        if (!stored["players"].contains(name)) continue;
        json incoming = stored["players"][name];
        // Older tree-only configurations fall back to the Hunter code preset.
        if (incoming.value("mode", "") == "tree" && incoming.contains("nodes")) incoming.erase("code");
        std::string error;
        auto normalized = normalize_strategy(incoming, strategies[name], error);
        if (!normalized.is_null()) strategies[name] = normalized;
        else std::cerr << "Ignoring stored strategy for " << name << ": " << error << '\n';
    }
}

void ArenaServer::save_strategies() {
    write_atomic("config/strategies.json", json({{"players", strategies}}).dump(2) + "\n");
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
    if (std::find(engine.names.begin(), engine.names.end(), name) == engine.names.end()) {
        error = "Unknown player"; return false;
    }
    if (body.value("reset", false)) {
        strategies[name] = default_strategy(name);
    } else {
        if (!body.contains("config")) { error = "config is required"; return false; }
        auto normalized = normalize_strategy(body["config"], strategies[name], error);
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
        {"bullet_damage", engine.config.bullet_damage}, {"ammo_limit", engine.config.ammo_limit},
        {"ammo_infinite", engine.config.ammo_infinite}, {"wall_damage_rate", engine.config.wall_damage_rate},
        {"wall_damage_range", engine.config.wall_damage_range},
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
    if (body.value("reset", false)) next = GameConfig{};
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
        !integer("ammo_limit", 0, 999, next.ammo_limit) ||
        !number("wall_damage_rate", 0, 100, next.wall_damage_rate) ||
        !number("wall_damage_range", 0, 150, next.wall_damage_range)) return false;
    if (body.contains("ammo_infinite")) {
        if (!body["ammo_infinite"].is_boolean()) { error = "ammo_infinite must be boolean"; return false; }
        next.ammo_infinite = body["ammo_infinite"];
    }
    engine.config = next;
    engine.time_left = next.match_seconds;
    for (auto &tank : engine.tanks) {
        tank.hp = std::min(tank.hp, next.max_hp);
        tank.ammo = next.ammo_infinite ? -1 : next.ammo_limit;
    }
    write_atomic("config/match.json", match_settings().dump(2) + "\n");
    return true;
}

void ArenaServer::load_roster() {
    auto stored = read_json_file("config/roster.json");
    if (!stored.is_object() || !stored.contains("names") || !stored["names"].is_array()) return;
    std::vector<std::string> names;
    for (const auto &entry : stored["names"]) {
        if (!entry.is_string()) return;
        std::string name = entry.get<std::string>();
        if (name.empty() || name.size() > 40) return;
        names.push_back(std::move(name));
    }
    if (names.size() != engine.names.size()) return;
    if (std::set<std::string>(names.begin(), names.end()).size() != names.size()) return;
    engine.names = names;
    for (size_t i = 0; i < names.size(); ++i) engine.tanks[i].name = names[i];
}

void ArenaServer::save_roster() const {
    write_atomic("config/roster.json", json({{"names", engine.names}}).dump(2) + "\n");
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
    auto position = std::find(engine.names.begin(), engine.names.end(), old_name);
    if (position == engine.names.end()) { error = "Unknown player"; return false; }
    if (std::find(engine.names.begin(), engine.names.end(), new_name) != engine.names.end()) {
        error = "That name is already in use"; return false;
    }
    if (!rankings.rename_player(old_name, new_name, error)) return false;
    const size_t index = std::distance(engine.names.begin(), position);
    json strategy = strategies[old_name];
    strategies.erase(old_name); strategies[new_name] = std::move(strategy);
    *position = new_name; engine.tanks[index].name = new_name;
    auto ai = ai_handles.find(old_name);
    if (ai != ai_handles.end()) {
        auto handle = ai->second; ai_handles.erase(ai); ai_handles[new_name] = handle;
        for (auto &entry : peers) if (entry.second.name == old_name) entry.second.name = new_name;
        send_json(handle, {{"type", "WELCOME"}, {"protocol", "tank-arena-v1"},
                           {"tank_id", engine.tanks[index].id}, {"ai_name", new_name},
                           {"strategy", strategies[new_name]}});
    }
    save_roster(); save_strategies(); send_strategy(new_name);
    return true;
}

void ArenaServer::send_json(handle handle, const json &message, bool state) {
    auto connection = server.get_con_from_hdl(handle);
    if (!connection) return;
    // Drop stale state under pressure instead of blocking the game loop.
    if (state && connection->get_buffered_amount() > 256 * 1024) return;
    websocketpp::lib::error_code ec;
    server.send(handle, message.dump(), websocketpp::frame::opcode::text, ec);
    if (ec) {
        std::cerr << "WebSocket send failed: " << ec.message() << '\n';
        server.close(handle, websocketpp::close::status::going_away, "send failure", ec);
    }
}

void ArenaServer::publish(const json &snapshot) {
    for (const auto &[handle, peer] : peers) {
        if (peer.role == Role::VIEWER) send_json(handle, snapshot, true);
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
}

void ArenaServer::control(const json &message) {
    const std::string command = message.value("command", "");
    if (command == "start") {
        const auto connected = std::count_if(engine.tanks.begin(), engine.tanks.end(), [](const Tank &tank) { return tank.connected; });
        if (static_cast<size_t>(connected) >= std::min<size_t>(2, engine.tanks.size())) {
            engine.start(); broadcast_started = false;
        }
    } else if (command == "pause") {
        engine.toggle_pause();
    } else if (command == "restart") {
        save_replay();
        std::unordered_map<std::string, bool> connected;
        for (const auto &tank : engine.tanks) connected[tank.name] = tank.connected;
        engine.reset();
        for (auto &tank : engine.tanks) tank.connected = connected[tank.name];
        replay_saved = false;
        if (static_cast<size_t>(std::count_if(engine.tanks.begin(), engine.tanks.end(), [](const Tank &tank) { return tank.connected; })) >= std::min<size_t>(2, engine.tanks.size())) engine.start();
        broadcast_started = false;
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
        send_json(handle, engine.snapshot());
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
        if (found->second.role == Role::VIEWER) {
        if (found->second.read_only) return;
        if (data.value("type", "") == "CONTROL") control(data);
        return;
    }
    if (data.value("type", "") == "HELLO") {
        const std::string name = data.value("ai_name", "");
        auto tank = engine.by_id("");
        for (auto &candidate : engine.tanks) if (candidate.name == name) tank = &candidate;
        if (!tank) { send_json(handle, {{"type", "ERROR"}, {"error", "Unknown AI name"}}); return; }
        auto previous = ai_handles.find(name);
        if (previous != ai_handles.end()) {
            handle_less less;
            if (less(previous->second, handle) || less(handle, previous->second)) {
                websocketpp::lib::error_code ec;
                server.close(previous->second, websocketpp::close::status::normal, "reconnected", ec);
            }
        }
        found->second.name = name; found->second.tank_id = tank->id;
        ai_handles[name] = handle; tank->connected = true;
        send_json(handle, {{"type", "WELCOME"}, {"protocol", "tank-arena-v1"},
                           {"tank_id", tank->id}, {"ai_name", name}, {"strategy", strategies[name]}});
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
                       {"connected_ai", ai_handles.size()}, {"viewers", std::count_if(peers.begin(), peers.end(), [](const auto &entry) { return entry.second.role == Role::VIEWER; })}};
        connection->set_body(health.dump()); return;
    }
    if (path == "/api/replays/latest") {
        if (!fs::exists("replays/latest.json")) {
            connection->set_status(websocketpp::http::status_code::not_found);
            connection->set_body("{\"error\":\"No replay is available yet\"}"); return;
        }
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(read_text("replays/latest.json")); return;
    }
    if (path == "/api/rankings") {
        connection->append_header("Content-Type", "application/json; charset=utf-8");
        connection->set_body(rankings.payload().dump()); return;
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
                           (path == "/spectator" || path == "/spectator/") ? "spectator.html" : path.substr(1);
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
    if (engine.status != "ended" || replay_saved) return;
    fs::create_directories("replays");
    const auto stamp = std::chrono::system_clock::now().time_since_epoch().count();
    write_atomic("replays/replay-" + std::to_string(stamp) + ".json", engine.replay().dump());
    write_atomic("replays/latest.json", engine.replay().dump());
    rankings.record_match(engine);
    replay_saved = true;
}

void ArenaServer::tick() {
    if (auto_start && engine.status == "preparing" && !engine.tanks.empty() &&
        std::all_of(engine.tanks.begin(), engine.tanks.end(), [](const Tank &tank) { return tank.connected; })) {
        engine.start(); broadcast_started = false;
    }
    if (engine.status == "running") {
        if (broadcast_started) {
            const int frame = engine.frame_id;
            auto actions = inbox[frame]; inbox.clear();
            engine.step(actions);
            save_replay();
        }
        for (const auto &[name, handle] : ai_handles) {
            auto tank = engine.by_id("");
            for (auto &candidate : engine.tanks) if (candidate.name == name) tank = &candidate;
            if (tank) send_json(handle, engine.state_for(tank->id), true);
        }
        broadcast_started = true;
    } else {
        broadcast_started = false;
    }
    publish(engine.snapshot());
    schedule_tick();
}

void ArenaServer::schedule_tick() {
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
