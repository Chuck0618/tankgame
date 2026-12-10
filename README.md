# Tank Arena — AI Strategy Battle

A process-isolated AI tank arena with a **C++17 single-threaded authoritative engine**. Eight independent Python clients are hosted by default; the control panel selects any 2–8 actual entrants. Python `decide(state)` code supplies player behavior, while the server owns transport, physics, validation, settlement, and history.

The complete manual is **[`public/USER_GUIDE.md`](public/USER_GUIDE.md)**. The deployed control room is **https://huchq.cn:10004**, with read-only spectators at **https://huchq.cn:10004/spectator**.

## What works

- C++ fixed-tick engine, normalized eight-direction movement, wall sliding, targeted shooting, bullet-substep collision, HP, kills, and deaths
- Configurable 200 HP default collision damage to both units in tank-tank and tank-fortress contact; destruction occurs only at zero HP, so high-HP tanks can survive
- Eight hosted Python carriers; four default entrants; selectable two-, three-, …, eight-player matches without disconnecting standby clients
- No preparation phase: automatic start when every selected entrant is online
- Ten-second settlement countdown followed by an automatic fresh match on a new map
- Random rectangular walls with enforced non-overlap and safe random spawn positions
- Optional enlarged black central fortress with a larger hitbox, three visible spread barrels, independent HP, uniformly random living-target selection per attack cycle, smooth turret rotation, alignment-gated three-round spreads, configurable turn rate, wall-penetrating ammunition, and independently configurable initial/final burst cooldowns (default final 0.4s) with linear interpolation; all default strategies decline to target it
- Finite/unlimited ammunition and elapsed-time wall damage with a default near-contact margin of only 2px beyond the collision body; ordinary nearby movement is safe
- Sixteen complete, editable Python presets with distinct targeting, movement, evasion, range, and ammo policies; defensive styles avoid walls, while Hunter, Brawler, Berserker, and Avenger deliberately ignore wall damage
- Live player-code editor, save-as-custom-preset with persistent reload support, always-on autopilot/firing, slot-specific reset, and renaming
- Confirmed clearing of permanent rankings and recent match history from the control room, with spectator revision synchronization and replay preservation
- Persistent name-keyed rankings, player-colored win-rate row bands, and a newest-first archive of the latest 30 settlements
- Settlement overlay with winner, current entrants' career records, recent matches, and restart countdown
- Ten continuous synthesized background choices—Pulse, Ember, Glacier, Neon Circuit, Orbital, Forge, Mirage, Vanguard, Starlight, and Quantum—with separate music/effects volume sliders and persistent track/volume/mute preferences
- Canvas interpolation, exact turret/bullet bearings, shared control-room/spectator particles, coordinate-positioned wall-impact sparks, replay playback/seeking, and aspect-preserving mobile rendering with centered letterboxing
- Separate `/spectator` page and server-enforced read-only `/ws/spectator` channel
- C++ unit, Python preset, eight-process integration, real auto-restart, and real-browser tests

## Requirements

- A C++17 compiler and `make`
- Python 3.10+ and `aiohttp==3.12.15`
- A modern browser

WebSocket++, standalone Asio, and nlohmann/json are vendored in `third_party/`; Boost is not required.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
make all
PYTHON=.venv/bin/python bash run.sh
```

Open <http://127.0.0.1:8000/>. Eight clients connect; GPT, Claude, Gemini, and DeepSeek enter by default. The match starts without a preparation click. Set `TANK_AUTO_START=0` only if a manual **Start now** command is preferred after all selected clients connect.

For background operation:

```bash
bash start.sh
bash stop.sh
```

## Choose the real entrants

Under **Match entry**, select 2–8 hosted names and press **Apply players & restart**. The engine restarts with exactly that subset. Unselected clients stay online on standby, keep their Python code and permanent identity, and receive a `WELCOME` with `tank_id: null`. If later selected, they receive a fresh tank ID without a process restart.

The equivalent API is:

```bash
curl -X POST http://127.0.0.1:8000/api/roster \
  -H 'Content-Type: application/json' \
  -d '{"active":["GPT","Qwen","Kimi"]}'
```

`GET /api/roster` returns all eight carriers, connection/active states, tank IDs, preset IDs, and automatic-restart metadata.

## Python strategies and sixteen presets

### Where player strategies are stored

| Path | Role |
| --- | --- |
| `presets/*.py` | The 16 canonical, complete preset source files; each exports `decide(state)` |
| `config/strategies.json` | Current player assignments plus custom-preset metadata; Python code lives in `presets/` |
| `arena/presets.cpp` | Preset labels, descriptions, and catalogue order only—not player behavior |
| `clients/mock.py` | Independent client process that compiles and executes the assigned Python code |

On the Jingdong deployment, the canonical files are under `/home/jingdong/apps/tank/presets/`. The control room's **Player code** editor writes the selected player's current code to `config/strategies.json` and sends it to that client immediately. Editing a file under `presets/` updates the preset catalogue, but an existing player assignment changes only after loading/applying that preset or posting the code through `/api/strategies`. `GET /api/strategies` returns both the preset sources and current player assignments.

### Browser-saved custom presets

**Save as preset** writes a real Python source file at `presets/<preset-id>.py`. New IDs preserve readable UTF-8 text (including Chinese), use readable slug text plus a UTC timestamp, and add a numeric suffix only for true collisions. The drop-down separates built-in and custom presets and displays both custom labels and IDs. The `.py` file is the canonical code source, exactly like the built-in presets. `config/strategies.json` stores only custom-preset metadata and current player assignments—no duplicate code copy:

```json
{
  "players": {},
  "custom_presets": {
    "my-strategy": {
      "id": "my-strategy",
      "label": "My Strategy",
      "description": "Custom strategy saved from Player code",
      "file": "presets/my-strategy.py",
      "custom": true
    }
  }
}
```

On Jingdong, custom source files are under `/home/jingdong/apps/tank/presets/` and metadata is `/home/jingdong/apps/tank/config/strategies.json`. Custom presets survive reloads and restarts. Existing JSON-only custom presets are migrated to `.py` files automatically. `DELETE /api/presets` removes both the catalogue entry and source file; code already assigned to a player is retained as `preset: "custom"`.

Select any of the eight player tabs, choose a preset, press **Load preset into editor**, edit the complete `decide(state)` source, and press **Save and apply**. Execution occurs only in that player's independent OS process. **Restore slot preset** restores that slot's own default rather than forcing every slot to Hunter.

| Preset | Distinct behavior |
| --- | --- |
| Aggressive Hunter | Chase the nearest enemy and fire whenever ready |
| Bullet Dodger | Prioritize closest-approach bullet evasion |
| Hit and Run | Retreat at close range and advance when safe |
| Orbit Sniper | Circle the nearest target while firing |
| Random Explorer | Change direction periodically |
| Sentinel | Hold position and fire |
| Patient Ambusher | Wait for a close opening, then commit |
| Alternating Flanker | Use changing diagonal approach paths |
| Perimeter Patrol | Patrol a safe inner perimeter |
| Weakness Brawler | Focus the lowest-HP ordinary player |
| Long-range Sniper | Maintain a 280–430px firing band |
| Survival Evader | Dodge predicted bullet paths and escape wall damage |
| Wounded Berserker | Zigzag while healthy and charge when injured |
| Ammo Quartermaster | Conserve finite rounds and disengage at low ammo |
| Kill-leader Avenger | Prioritize the current kill leader |
| Conservative Quartermaster | Budget shots by remaining time/ammo, reject blocked lanes, and use reserves in the final eight seconds |

All sixteen presets exclude `fortress=true` from target selection, even when the fortress is closer, has more HP, or has more kills. Every preset also computes closest approach for `owner_id=FORT` bullets and overrides only its movement direction for a perpendicular dodge. Within 95px of the fortress body, an eight-direction body-avoidance layer chooses a safe move that increases distance while rejecting wall/out-of-bounds candidates. Legal firing at ordinary players can continue. The corresponding source files are real modules under `presets/`. Twelve tactical/defensive modules move normally near walls while `me.wall_touching` is false and calculate an escape direction only when that warning becomes true. Hunter, Brawler, Berserker, and Avenger ignore wall-damage warnings, but use exact segment/rectangle tests for ballistic line of sight. When a wall makes the direct shot impossible, they stop firing and select a reachable lateral position that can restore the firing lane; they still do not avoid wall damage itself. The C++ server reads the complete contents for `GET /api/strategies`; no decision-tree interpreter exists.

## Match rules and audio

The parameter panel configures match duration, tick interval, HP, movement, bullets, ammunition, wall damage, and the fortress. Controls are grouped into Match basics, Bullets & arena rules, Central fortress, and White ghost. Values are validated and persisted in `config/match.json`. The browser captures the live server configuration on page load and uses it as the default preset; Reset parameters restores those current values instead of forcing factory defaults. `bullet_knockback` adds a short recoil impulse in the bullet direction: the default is 6px over about 120 ms, with 0–200px accepted and 0 disabling the effect. Recoil uses normal wall/boundary collision handling, never moves the fixed fortress, and is included in replay configuration.

The fortress is excluded from connected-client counts, living-player elimination, winners, permanent rankings, and settlement-history player lists. If no ordinary player survives, the result is a draw. Wall rectangles are generated with clearance so they cannot overlap.

The independent **White Ghost** cycles through random hidden delay, fade-in, solid contact, fade-out, and another hidden delay. Bullets pass through it without damage, while only solid contact applies high damage. Its default parameters are 45px/s movement, 300 contact damage, 1.5s fades, 6s solid time, 8–15s random hidden time, 32px collision range, and 1s per-tank hit cooldown. `ghost_count` sets the number of independent ghosts: 0 disables the hazard and up to 10 are supported. Each ghost has its own ID, spawn point, phase timer, direction, and contact cooldown. Every timing/speed/damage/range/cooldown value is editable in Match parameters. Ghosts never enter player, client, winner, or ranking counts; AI sees them only as a hazard to avoid. Replay configuration and snapshots include each ghost's phase, opacity, position, and parameters. Python `STATE_UPDATE` includes a `ghosts` array with those same fields; `docs/PROTOCOL.md` and `docs/PROMPTS.md` explain the full schema, avoidance examples, and review checklist for writing strategies.

**Audio on/off** controls effects and background music. A **Background track** selector provides thirteen compositions with different tempos, scales, melodies, and rhythms (76–168 BPM). The default is the original **Pixel Sprint · 152 BPM** chiptune, with **Coin Dash · 164 BPM** and **Turbo Castle · 168 BPM** for faster alternatives; Pulse and the other ten original tracks remain available. The default background volume is **85%**. Separate **Background volume** and **Effects volume** sliders apply immediately through independent audio gain channels and persist locally. Existing saved track and volume preferences are respected. Both interfaces default to sound on and attempt playback at page load. Where browser autoplay policy blocks Web Audio, the first pointer interaction retries automatically; no external audio file or service is needed.

## Rankings, scoring, and settlement history

Each settled match awards **4 / 2 / 1 points** to placements 1 / 2 / 3 and zero thereafter. Placement sorts living players first, then kills descending, HP descending, and deaths ascending. Exact ties share the same placement and points, with competition-style skipped ranks (for example 1, 1, 3). If every ordinary player is destroyed, the match is a draw and nobody receives placement points. The fortress is never ranked. Points accumulate by player name, transfer on rename, and appear in both control-room and spectator rankings, settlement cards, and history awards.

`data/stats.json` stores matches, wins, losses, win rate, kills, and deaths by player name. `data/history.json` stores the latest 30 matches, newest first, with timestamp, winner, reason, frame count, duration, and each entrant's final statistics. Renaming transfers both career and historical names. The fortress never appears as a player.

`GET /api/rankings` returns:

```json
{
  "permanent": true,
  "identity": "name",
  "players": [],
  "history": []
}
```

Both datasets survive server restarts. They are outside the public mount and excluded from source control. **Clear history** requires confirmation and clears both datasets without deleting replay files. `POST /api/history/clear` additionally requires `{"confirm":"CLEAR"}`.

## Replays and spectators

Completed matches write `replays/replay-TIMESTAMP.json` and `replays/latest.json`. **Watch replay** loads the latest authoritative frames and supports pause, seeking, and exit. Replaying never controls the live engine.

Open `/history` for the full replay archive and a newest-first list of the latest 30 settlements. Entries marked **Play** open `/history?id=<replay-id>` with play/pause, frame stepping, seeking, 0.5×/1×/2×/4× speed, settlement standings, and a **Copy replay link** button for sharing the exact match. The main history tables and settlement items link to the same URL. `GET /api/history` returns those records with `replay_id` and `replay_available`; `GET /api/replays/<replay-id>` returns the immutable replay JSON or HTTP 404. IDs are strings in API responses because nanosecond timestamps exceed JavaScript's safe-integer range. New matches persist the ID explicitly, while legacy records are matched to their nearest existing replay timestamp without rewriting history.

Open `/spectator` for a read-only audience view with independent Audio mute, ten-track selector, background/effects volume sliders, match sound effects, and separate `tankArenaSpectator.*` preferences. It includes win-rate bands, the full **Multi-match rankings** and **Recent match history** tables, and a settlement overlay with the winner or draw, current entrants' career records, and the ten-second restart countdown. The server ignores every control message on `/ws/spectator`; hiding buttons is not the only protection.

## Custom AI code

A custom module exports:

```python
def decide(state: dict) -> dict:
    return {"move": "STAY", "fire": False, "target_id": None}
```

Run trusted code in a matching hosted client:

```bash
.venv/bin/python -m clients.mock --name GPT --module /absolute/path/to/gpt_strategy.py
```

The host handles registration, active/standby assignment, frame IDs, deep copying, fallback actions, and reconnection. Use `docs/PROMPTS.md` for generation/review prompts and `docs/PROTOCOL.md` for exact messages.

## Test

```bash
make unit
PYTHON=.venv/bin/python make integration
.venv/bin/python -m unittest tests.test_client
```

With the server running, optional real-browser verification is:

```bash
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser.py
```

The integration suite uses an isolated temporary configuration/data directory. Browser tests exercise the running server and restore default entrants, parameters, and edited slot strategies afterward; permanent match records remain appended.

## Performance implementation

The viewer caches connection and standings DOM by their visible content, avoids rebuilding unchanged settlement records, caches static map layers between map resets, and uses entity maps for O(1) interpolation lookups. The server serializes each viewer snapshot once for all connected viewers and uses bounded stale-state dropping. Replay frames are stored as compact JSON strings instead of object trees, then parsed and atomically written by a single background worker, avoiding large replay-memory growth and offloading replay I/O from the fixed-tick game loop.

## Performance implementation

Both interfaces include live diagnostics: **VIEW FPS** (browser `requestAnimationFrame` rate), **STREAM TPS** (authoritative snapshots per second), **RTT** (median of six WebSocket PING/PONG round trips), **JITTER** (median absolute deviation), and a **LINK** quality label. Hidden tabs show **BACKGROUND** instead of a misleading poor rating; foreground resumes reset stale samples and ignore pre-suspension PONG replies. Ratings combine RTT with the configured engine tick rate, add no third-party traffic, and are permitted on read-only spectator sockets. Updating diagnostics once per second keeps monitoring overhead negligible.

## Project structure

```text
arena/engine.cpp / arena.hpp  Physics, validation, state, and replay
arena/server.cpp / server.hpp Eight carriers, active roster, timers, HTTP, WebSocket
arena/stats.cpp / stats.hpp   Permanent rankings and recent settlement archive
arena/presets.cpp             Sixteen-file preset catalogue
clients/mock.py               Reconnecting client and trusted Python executor
clients/launch.py             Eight independent processes
config/roster.json            Hosted names and active 2–8 player subset
presets/                      Sixteen complete Python strategy files
public/                       Control room, continuous audio, spectator page, manual
tests/                        C++, Python, integration, and browser tests
docs/                         Protocol and external-model prompts
```

## Docker

```bash
docker build -t tank-arena .
docker run --rm -p 8000:8000 tank-arena
```

The container starts the C++ server and all eight Python clients as separate processes, with automatic start and ten-second restart enabled.

## License

MIT. Art is generated by Canvas and music/effects are synthesized with Web Audio. Vendored third-party licenses are included in `third_party/`.
