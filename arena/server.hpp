#pragma once
#include "arena.hpp"
#include "stats.hpp"
#include <asio.hpp>
#include <websocketpp/config/asio_no_tls.hpp>
#include <websocketpp/server.hpp>
#include <chrono>
#include <map>
#include <set>

namespace arena {
class ArenaServer {
public:
    ArenaServer(Engine engine, std::string public_root, bool auto_start, bool fast = false, bool no_replay = false);
    void run(const std::string &host, int port);

private:
    using server_t = websocketpp::server<websocketpp::config::asio>;
    using handle = websocketpp::connection_hdl;
    using handle_less = std::owner_less<handle>;
    enum class Role { AI, VIEWER };
    struct Peer { Role role; std::string name; std::string tank_id; bool read_only = false; };

    Engine engine;
    server_t server;
    asio::io_service io;
    asio::thread_pool replay_pool{1};
    asio::steady_timer timer;
    std::string public_root;
    bool auto_start, broadcast_started = false;
    bool fast, no_replay;  // Training switches: lockstep stepping and no disk persistence.
    bool awaiting_replies = false;
    std::size_t expected_replies = 0, got_replies = 0;
    static constexpr int fast_watchdog_ms = 200;
    std::map<handle, Peer, handle_less> peers;
    std::unordered_map<std::string, handle> ai_handles;
    std::unordered_map<int, std::unordered_map<std::string, json>> inbox;
    json strategies;
    json custom_presets = json::object();
    PersistentStats rankings;
    unsigned long long history_revision = 0;
    bool replay_saved = false;
    int replay_storage_gb = 100;
    std::vector<std::string> roster_names;
    std::set<long long> replay_ids;
    bool restart_pending = false;
    std::chrono::steady_clock::time_point restart_at;
    static constexpr double auto_restart_seconds = 10.0;

    void schedule_tick();
    void tick();
    void on_open(handle handle);
    void on_close(handle handle);
    void on_message(handle handle, server_t::message_ptr message);
    void on_http(handle handle);
    void send_json(handle handle, const json &message, bool state = false);
    void send_text(handle handle, const std::string &message, bool state = false);
    void publish(const json &snapshot);
    void control(const json &message);
    void accept_action(handle source, const json &message);
    json default_strategy(const std::string &name) const;
    json strategy_payload() const;
    json all_presets() const;
    bool save_custom_preset(const json &body, std::string &error, std::string &preset_id);
    bool delete_custom_preset(const json &body, std::string &error);
    void load_strategies();
    void save_strategies();
    void send_strategy(const std::string &name);
    void save_replay();
    void load_replay_catalog();
    void prune_replay_storage();
    long long find_replay_id(const json &record) const;
    json history_payload() const;
    bool update_strategy(const json &body, std::string &error);
    json match_settings() const;
    void load_match_settings();
    bool update_match_settings(const json &body, std::string &error);
    void load_roster();
    void save_roster() const;
    bool rename_player(const json &body, std::string &error);
    bool update_roster(const json &body, std::string &error);
    json roster_payload() const;
    json viewer_snapshot() const;
    json viewer_snapshot(const json &base) const;
    void reset_match();
    void sync_ai_registrations();
    bool selected_clients_ready() const;
    int active_connected() const;
};
}
