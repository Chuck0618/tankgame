#pragma once
#include "arena.hpp"
#include <string>

namespace arena {
class PersistentStats {
public:
    PersistentStats();
    void record_match(const Engine &engine, long long replay_id = 0);
    void clear_history();
    bool rename_player(const std::string &old_name, const std::string &new_name, std::string &error);
    json payload() const;
private:
    json players;
    json history = json::array();
    void save() const;
};
}
