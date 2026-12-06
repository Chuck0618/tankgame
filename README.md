# Tank Arena — AI Strategy Battle

A process-isolated AI tank arena with a **C++17 single-threaded authoritative engine**. Independent Python AI clients return actions over WebSocket JSON, while a static Canvas viewer renders snapshots without implementing physics or game rules.

## What works

- C++ fixed-tick engine with eight-direction movement and normalized diagonal speed
- Wall sliding, targeted shooting, cooldown validation, bullet substep collision, HP, kills, and deaths
- Tank-on-tank overlap destroys both tanks
- Bounded nonblocking state delivery; late, malformed, dead-tank, or invalid-target actions degrade safely
- Four default independent AI clients: GPT, Claude, Gemini, and DeepSeek
- Preparation phase with per-client connection indicators and safe random spawn positions
- Finite or unlimited ammo, live ammo-rule controls, and time-based wall-contact damage
- Behavior-tree or client-side Python code mode for each player
- Separate read-only `/spectator` page and `/ws/spectator` channel with server-side control rejection
- Live strategy-tree editor with player tabs, node enable/disable, priority reordering, fire toggle, save, and reset
- Saved strategies are validated, persisted to `config/strategies.json`, and sent immediately to the matching client
- Canvas interpolation, vector tanks, particles, event feed, and synthesized audio
- Start, pause, resume, restart, mute, replay loading, replay pause, seeking, and exit
- Full replay export to `replays/replay-TIMESTAMP.json` and `replays/latest.json`
- C++ engine tests, four-process integration tests, strategy-delivery checks, and real-browser controls

## Requirements

- A C++17 compiler and `make`
- Python 3.10 or newer for the AI clients and integration tests
- `aiohttp` 3.12.15
- A modern browser for the viewer

WebSocket++, standalone Asio, and nlohmann/json are vendored in `third_party/`; Boost is not required.

## Quick start

Create the Python client environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Windows, use `.venv\Scripts\python.exe` for the Python executable.

Build and start the C++ server plus four AI clients:

```bash
PYTHON=.venv/bin/python bash run.sh
```

Open <http://127.0.0.1:8000/>. Four clients connect by default, then the preparation screen shows each client's online status and the random spawn positions. Press **Start** to begin. Set `TANK_AUTO_START=1` when automatic start is preferred.

For background operation, use `bash start.sh` and `bash stop.sh`. These scripts write runtime state under `logs/` and stop the server, launcher, and AI child processes together.

To start manually from the viewer:

```bash
make all
./build/tank-server --no-auto-start
.venv/bin/python -m clients.launch
```

## Strategy trees

Open **Player strategy trees** below the arena. Select a player, enable or disable nodes, use the arrow buttons to change evaluation order, optionally disable firing, and press **Save and apply**.

Available nodes:

- `dodge`: move perpendicular to an approaching bullet
- `keep_distance`: retreat when the nearest enemy is too close
- `chase`: move toward the nearest living target
- `orbit`: strafe relative to the nearest target
- `random`: choose a seeded random direction periodically
- `stay`: hold position

Only the selected ordered nodes are saved. The server rejects unknown players, duplicate nodes, unknown node IDs, and invalid field types. Updates are sent immediately through `STRATEGY_CONFIG`.

For code mode, select **Python code**, edit the complete `decide(state)` source, and save. The selected client compiles and caches that source, then uses it as its main decision function. Autopilot and firing switches still apply. Run trusted code only: execution happens inside that player's independent client process, not in the C++ engine. An external `--module` file remains responsible for its own logic.

## Match rules

**Match rules** below the strategy panel configures the live engine without resetting scores:

- `Bullets per tank`: 0–999 rounds; firing is rejected at zero;
- `Unlimited ammo`: never decrement ammo and display `∞`;
- `Wall damage / second`: continuous time-based HP loss while touching a wall or map boundary.

The current values persist in `config/match.json`. Ammo is included in snapshots and replays. Wall contact is also highlighted in the Canvas renderer.

## Spectator entry

Use **Spectator view** in the top bar or open `/spectator`. This page contains only the match, standings, and status. It never displays match or strategy controls. Its `/ws/spectator` channel is read-only on the server, so forged `CONTROL` messages are ignored.

## Custom AI code

Ask another model to write a single Python file exporting:

```python
def decide(state: dict) -> dict:
    ...
```

Use `docs/PROMPTS.md` for the copy-paste prompt and return contract. Then run that file in its own process:

```bash
.venv/bin/python -m clients.mock --name GPT --module /absolute/path/to/gpt_strategy.py
```

The name must match one of the server's `--names`. Transport, registration, frame IDs, deep copying, fallback actions, and reconnection are already implemented.

## Test

```bash
make test
```

To select the Python used by the integration test:

```bash
make test PYTHON=.venv/bin/python
```

Optional real-browser verification requires Playwright and a running server on port 8000:

```bash
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser.py
```

## Project structure

```text
arena/engine.cpp / arena.hpp  C++ physics, validation, state, and replay
arena/server.cpp / server.hpp Asio timer, WebSocket transport, controls, and strategies
arena/main.cpp                C++ server CLI
clients/mock.py               Reconnecting client and behavior-tree interpreter
clients/launch.py             Independent process launcher
public/                       Static Canvas viewer, strategy panel, and read-only spectator page
third_party/                  Vendored WebSocket++, Asio, and nlohmann/json
tests/                        C++, integration, and browser tests
docs/PROTOCOL.md              Message-by-message protocol
docs/PROMPTS.md               Copy-paste prompts for other AI models
```

## Tuning

```bash
./build/tank-server \
  --tick-ms 50 --match-seconds 90 \
  --bullet-speed 340 --cooldown 0.55 \
  --names GPT,Claude,Gemini,DeepSeek
```

The engine is the only authority. Do not add physics or win-condition logic to the browser.

## Docker

```bash
docker build -t tank-arena .
docker run --rm -p 8000:8000 tank-arena
```

The container builds the C++ server, installs the Python client dependency, and starts the server plus all four AI clients as separate processes. Open the viewer and press Start when the competitors are connected.

## License

MIT. The game art is generated by Canvas code and the sound is synthesized at runtime. Vendored third-party licenses are included in `third_party/`.
