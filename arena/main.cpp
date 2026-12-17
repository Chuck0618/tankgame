#include "server.hpp"
#include <iostream>
#include <sstream>

using namespace arena;

int main(int argc, char **argv) {
    try {
        GameConfig config;
        std::vector<std::string> names = {"GPT", "Claude", "Gemini", "DeepSeek", "Qwen", "Kimi", "Grok", "Copilot"};
        std::string host = "127.0.0.1";
        int port = 8000;
        bool auto_start = true;
        unsigned long long seed = 0;
        bool fast = false, no_replay = false;
        for (int i = 1; i < argc; ++i) {
            const std::string arg = argv[i];
            auto next = [&]() -> std::string {
                if (i + 1 >= argc) throw std::invalid_argument("missing value for " + arg);
                return argv[++i];
            };
            if (arg == "--host") host = next();
            else if (arg == "--port") port = std::stoi(next());
            else if (arg == "--tick-ms") config.tick_ms = std::stoi(next());
            else if (arg == "--match-seconds") config.match_seconds = std::stod(next());
            else if (arg == "--bullet-speed") config.bullet_speed = std::stod(next());
            else if (arg == "--cooldown") config.bullet_cooldown = std::stod(next());
            else if (arg == "--names") {
                names.clear(); std::stringstream input(next()); std::string name;
                while (std::getline(input, name, ',')) if (!name.empty()) names.push_back(name);
            } else if (arg == "--auto-start") auto_start = true;
            else if (arg == "--no-auto-start") auto_start = false;
            else if (arg == "--seed") seed = std::stoull(next());
            else if (arg == "--fast") fast = true;
            else if (arg == "--no-replay") no_replay = true;
            else throw std::invalid_argument("unknown argument: " + arg);
        }
        if (names.size() < 2 || names.size() > 8 || port < 1 || port > 65535 || config.tick_ms < 10 ||
            config.tick_ms > 1000 || config.match_seconds <= 0 || config.bullet_speed <= 0 ||
            config.bullet_cooldown < 0) throw std::invalid_argument("invalid server configuration");
        ArenaServer server(Engine(config, names, seed), "public", auto_start, fast, no_replay);
        server.run(host, port);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "tank-server: " << error.what() << '\n';
        return 2;
    }
}
