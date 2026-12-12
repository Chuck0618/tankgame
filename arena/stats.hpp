#pragma once
#include "arena.hpp"
#include <cstddef>
#include <string>

namespace arena {
class PersistentStats {
public:
    // Maximum number of recent match records retained; older records are dropped.
    static constexpr size_t max_history = 20;

    PersistentStats();
    void record_match(const Engine &engine, long long replay_id = 0);
    void clear_history();
    bool rename_player(const std::string &old_name, const std::string &new_name, std::string &error);
    json payload() const;
private:
    json players;
    json history = json::array();
    void trim_history();
    void save() const;
};
}
