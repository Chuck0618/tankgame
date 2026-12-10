# Tank Arena User and Integration Guide

This manual describes the current code-only Tank Arena project: eight hosted Python clients, selectable 2–8 player matches, sixteen preset files, randomized non-overlapping maps, the optional non-player central fortress, control-panel parameters, HTTP APIs, WebSocket messages, permanent rankings, recent settlement history, replay data, continuous background music, automatic restart, and server operation.

The public deployment used while writing this guide is `https://huchq.cn:10004`. On the Jingdong server, the project is `/home/jingdong/apps/tank`.

## 1. What the project contains

The C++ engine is authoritative. It owns tank state, movement, wall proximity damage, bullets, ammunition, collisions, score settlement, and replay recording. Python runs only in independent client processes. The browser renders snapshots and edits configuration; it does not decide physics or winners.

Important paths:

```text
arena/                    C++ engine, HTTP/WebSocket server, presets, and permanent statistics
clients/mock.py           Independent Python client and code executor
clients/launch.py         Eight-process launcher with roster loading
presets/                  Sixteen complete, editable Python strategy files
public/                   Viewer, spectator page, styles, renderer, and this manual
config/strategies.json    Current player code, preset IDs, and always-on enabled/fire values
config/match.json         Persisted simulation parameters
config/roster.json        Eight hosted names plus the active 2–8 player entry list
replays/                  Full replay JSON files
data/stats.json           Permanent rankings, outside the public mount
data/history.json         Thirty most recent structured settlements
third_party/              Vendored C++ dependencies and licenses
tests/                    C++, Python, integration, and browser tests
```

The former decision-tree interpreter has been removed. Every player is now driven by Python code.

## 2. Preset files: what they are and where they live

Each preset is a real `.py` file under `presets/` in the project root. The C++ server reads these files when constructing the preset catalogue and when restoring a preset. They are not documentation fragments; each file is a complete strategy module with a callable `decide(state)` function.

| File | Preset ID | Behavior |
| --- | --- | --- |
| `presets/hunter.py` | `hunter` | Aggressive Hunter: chase the nearest enemy and fire when ready |
| `presets/dodger.py` | `dodger` | Bullet Dodger: prioritize closest-approach evasion, then chase |
| `presets/hit-and-run.py` | `hit-and-run` | Hit and Run: retreat at close range, advance when safe, and dodge |
| `presets/orbit.py` | `orbit` | Orbit Sniper: move along the target's tangent while firing |
| `presets/random.py` | `random` | Random Explorer: change direction periodically while targeting enemies |
| `presets/sentinel.py` | `sentinel` | Sentinel: hold position and fire at the nearest living enemy |
| `presets/ambusher.py` | `ambusher` | Patient Ambusher: wait for a close opening, then commit |
| `presets/flanker.py` | `flanker` | Alternating Flanker: approach through changing diagonal flanks |
| `presets/wallflower.py` | `wallflower` | Perimeter Patrol: circle a safe inner perimeter while firing |
| `presets/brawler.py` | `brawler` | Weakness Brawler: focus the lowest-HP ordinary player |
| `presets/sniper.py` | `sniper` | Long-range Sniper: maintain a 280–430px firing band |
| `presets/evader.py` | `evader` | Survival Evader: dodge predicted bullet paths and escape walls |
| `presets/berserker.py` | `berserker` | Wounded Berserker: zigzag while healthy and charge when injured |
| `presets/quartermaster.py` | `quartermaster` | Ammo Quartermaster: conserve finite rounds and disengage at low ammo |
| `presets/avenger.py` | `avenger` | Kill-leader Avenger: hunt the current kill leader |
| `presets/conservative.py` | `conservative` | Conservative Quartermaster: time/ammo shot budget, clear-lane checks, and late reserve use |

Every file is self-contained and exports `decide(state)`. All sixteen presets exclude the central fortress from target selection by default, regardless of its distance, HP, or kill count; fortress bullets remain visible and can still be dodged. Twelve tactical/defensive presets do not react to wall geometry while `me.wall_touching` is false; they approach walls normally and use geometry to escape only after the actual damage warning activates. Hunter, Brawler, Berserker, and Avenger deliberately ignore wall damage, but check direct ballistic occlusion. A confirmed wall-blocked shot produces `fire: false` and a non-stationary lateral repositioning action; clear shots fire normally. This is shooting-position selection, not damage avoidance. The eight default slots use Hunter, Dodger, Hit and Run, Orbit, Random, Sentinel, Ambusher, and Conservative respectively. You can edit the files directly, copy them, or load them through the control panel and edit the code there.

The server returns the file contents in `GET /api/strategies`, under the `presets` array. Each preset object contains `id`, `label`, `description`, and the complete `code` string.

## 3. Running locally

### Requirements

- A C++17 compiler and `make` for the server;
- Python 3.10 or newer for clients and integration tests;
- `aiohttp==3.12.15` for the Python clients;
- A modern browser.

The C++ dependencies are vendored: WebSocket++, standalone Asio, and nlohmann/json. Boost is not required.

### Quick start

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
make all
PYTHON=.venv/bin/python bash run.sh
```

Open `http://127.0.0.1:8000/`. Eight independent clients connect automatically; the first four are the default actual entrants. There is no preparation phase. A match starts automatically when every selected entrant is online, and a completed match starts again after ten seconds.

Automatic start is the default. To require a manual **Start now** command after clients connect, use:

```bash
TANK_AUTO_START=0 PYTHON=.venv/bin/python bash run.sh
```

The ten-second settlement interval still applies. If a selected client is offline when that interval expires, the fresh match waits and starts when the entry list is ready.

For background operation:

```bash
bash start.sh
bash stop.sh
```

### Jingdong operation

```bash
cd /home/jingdong/apps/tank
bash start.sh          # start the C++ server and eight Python clients
bash stop.sh           # stop the launcher, server, and AI children
make all               # rebuild the C++ server
make test              # run integration tests
```

On the Jingdong copy, Python wheels are extracted into `.runtime/`; `run.sh` adds this directory to `PYTHONPATH`. Do not upload `.runtime/`, `build/`, `logs/`, replay files, or generated `data/` records as source code. During deployment, preserve the existing `data/stats.json` and `data/history.json` so rankings and settlement history survive.

## 4. Using the control panel

### Client connection overview

The former marketing headline is replaced by a live **Player server status** area. It always shows:

- Total connected carriers out of eight and the number of actual entrants;
- Every player's tank ID when active, or `STANDBY` when not entered;
- `ONLINE` or `OFFLINE` for each client, independently of active status;
- Online and entered indicators on all eight player-code tabs.

Standby clients still receive strategy updates and fresh `WELCOME` assignments, but receive no tank state and cannot submit actions. The fortress is not included in any client or player count.

### Competitor win-rate bands

Each ordinary player's Competitors row has a color band in that player's tank color; its width is the permanent `win_rate` percentage loaded from `/api/rankings`. The band is presentational and does not affect standings or game rules. There is no separate W column. The fortress never receives a player record or win-rate band. Both the control room and spectator page refresh these records at settlement.

### Selecting the actual participants

Under **Match entry**, select any 2–8 of the eight hosted players and click **Apply players & restart**. This immediately creates a fresh map and match with exactly those entrants. All eight Python processes remain connected; unselected players become standby carriers and retain their code, names, and permanent records. **Select first four** edits the local selection only; confirm with the apply button.

### Automatic start, restart, and music

No preparation click is required in the default configuration. After settlement, the overlay displays a ten-second countdown, career records for the current entrants, and up to four recent settlements. **Restart now** skips the remaining delay. A manual **Restart** uses the same active entry list and creates a new map.

The **Audio** button controls both event effects and continuous synthesized background music. **Background track** offers thirteen choices: the default **Pixel Sprint** (152 BPM), **Coin Dash** (164), **Turbo Castle** (168), Pulse (104), Ember (96), Glacier (82), Neon Circuit (122), Orbital (92), Forge (112), Mirage (88), Vanguard (128), Starlight (76), and Quantum (116). The three fast chiptunes use original melodies, square-wave leads, and optional percussion rather than copying a game theme. **Background volume** defaults to 85%, while **Effects volume** remains independent. Both sliders adjust their gain channels immediately without changing mute state, and existing saved track/volume preferences are respected. Both interfaces default to sound on and attempt playback immediately at page load. If browser autoplay policy blocks Web Audio, the first pointer interaction retries automatically. Mute state, track, and both volumes persist in browser `localStorage`.

The C++ engine generates a new rectangular-wall map and new spawn positions on every reset. Wall rectangles have a ten-pixel generation gap and cannot overlap. Spawns avoid walls and use at least 90px of initial separation when space permits. When the fortress is enabled, wall generation and spawn selection preserve a central safety area. Map geometry and positions are included in snapshots and replays.

### Editing a player

1. Select a player tab.
2. Choose a preset in the drop-down.
3. Click **Load preset into editor**.
4. Edit the complete Python source in the textarea.
5. Click **Save and apply**.
6. Use **Restore slot preset** to restore that player's distinctive default preset.

Autopilot and firing are permanently enabled. There are no disable checkboxes, and the server normalizes legacy `enabled: false` or `fire: false` configuration values to `true`.

To reuse editor code, enter **Preset name** and click **Save as preset**. The server creates a unique, readable ID from the label and a UTC timestamp, preserving UTF-8 text such as Chinese names, then writes the complete source to `presets/<preset-id>.py`. The drop-down groups built-in and custom presets and shows both custom labels and IDs. Leaving the name blank generates a player-and-base-preset copy name. `config/strategies.json` stores only label, description, file path, and other catalogue metadata. Custom presets appear in the drop-down after reload and server restart. This does not automatically replace the current player's assignment; use **Save and apply** separately. `POST /api/presets` creates a preset and `DELETE /api/presets` removes both metadata and the `.py` source file while retaining code already assigned to players. Older JSON-only custom presets are migrated automatically.

The selected client receives a `STRATEGY_CONFIG` message immediately after a successful save. Its code is compiled once per source revision and cached. A syntax or runtime error produces a client log message and a safe fallback; it does not stop the C++ engine or other clients.

### Renaming a player

Enter a new name in **Player name** and click **Rename player**. Names are trimmed and limited to 40 characters. The tank ID and current connection remain unchanged. The server updates the client name for future reconnects, the strategy key, and `config/roster.json`. Permanent ranking history is transferred to the new name. Names that collide with another current player or an unrelated permanent record are rejected.

### Changing simulation parameters

The parameter panel applies changes to the current C++ engine and writes `config/match.json`. It does not reset scores. Controls are grouped into **Match basics**, **Bullets & arena rules**, **Central fortress**, and **White ghost**. On page load, the browser captures the current server configuration as the default preset. **Reset parameters** restores those server-captured values rather than forcing the built-in factory defaults.

| Control | JSON field | Default | Allowed range | Effect |
| --- | --- | ---: | --- | --- |
| Match seconds | `match_seconds` | 90 | 1–600 | Sets the current match clock in seconds |
| Tick milliseconds | `tick_ms` | 50 | 10–1000 | Fixed simulation step in milliseconds |
| Maximum HP | `max_hp` | 100 | 1–1000 | Maximum health; current HP is clamped if the maximum falls |
| Movement speed | `tank_speed` | 125 | 10–500 | Tank pixels per second before diagonal normalization |
| Bullet speed | `bullet_speed` | 340 | 20–2000 | Speed used by newly fired bullets |
| Fire cooldown | `bullet_cooldown` | 0.55 | 0–10 | Minimum seconds between accepted shots |
| Bullet damage | `bullet_damage` | 25 | 1–100 | HP removed by a bullet hit |
| Knockback (px) | `bullet_knockback` | 6 | 0–200 | Short recoil impulse over about 120 ms; 0 disables it |
| Collision damage | `collision_damage` | 200 | 1–10000 | HP removed from both units in tank-tank or tank-fortress contact |
| Bullets per tank | `ammo_limit` | 30 | 0–999 | Initial/current finite ammunition; firing stops at zero |
| Unlimited ammo | `ammo_infinite` | false | boolean | Never decrement ammunition; display `∞` |
| Wall damage / second | `wall_damage_rate` | 5 | 0–100 | HP lost per second near a wall or map boundary |
| Wall damage range | `wall_damage_range` | 2 | 0–150 | Extra distance beyond the collision body; default requires near-contact, even when stationary |
| Central fortress | `fortress_enabled` | false | boolean | Immediately adds or removes the engine-controlled `FORT` unit |
| Fortress HP | `fortress_hp` | 10000 | 100–100000 | Independent fortress health; not clamped to ordinary maximum HP |
| Fortress initial burst cooldown | `fortress_cooldown` | 0.28 | 0.05–5 | Initial interval \(t\), interpolated to the final interval |
| Fortress final burst cooldown | `fortress_final_cooldown` | 0.4 | 0.05–5 | Final interval \(f\), reached at match end |
| Fortress turret turn rate | `fortress_turn_rate` | 2.4 | 0.2–12 | Maximum turret rotation in radians per second |
| Ghost count | `ghost_count` | 1 | 0–10 | Number of independent ghosts; 0 disables the hazard |
| Ghost speed | `ghost_speed` | 45 | 0–200 | Ghost movement in pixels per second |
| Ghost contact damage | `ghost_damage` | 300 | 1–10000 | Damage applied only by solid ghost contact |
| Ghost fade seconds | `ghost_fade_seconds` | 1.5 | 0.1–10 | Duration of each fade-in and fade-out |
| Ghost solid seconds | `ghost_solid_seconds` | 6 | 0.2–60 | Time the ghost remains fully solid and dangerous |
| Hidden min/max seconds | `ghost_hidden_min_seconds`, `ghost_hidden_max_seconds` | 8–15 | 0–120 each; min ≤ max | Random delay before each new appearance |
| Ghost collision range | `ghost_collision_range` | 32 | 5–100 | Solid-contact range in pixels |
| Ghost hit cooldown | `ghost_hit_cooldown` | 1 | 0.05–10 | Minimum seconds between hits on the same tank |

A bullet hit also applies the configured **bullet_knockback** impulse in the normalized bullet direction. The default is a subtle 6px displacement spread over about 120 ms. Recoil uses the same wall-sliding and map-boundary collision checks as ordinary movement, so it cannot push a tank through a wall. The fixed fortress never moves, and a destroyed tank does not continue moving. `HIT` events include the configured distance, while tank snapshots expose the remaining impulse and direction for rendering and replay. Set the parameter to 0 to disable recoil entirely.

The default rule requires near-contact: the tank has a 15px collision half-width and receives damage only when its outer collision edge is within **2px** of a wall or map boundary. Ordinary nearby movement is safe; a stationary tank also loses HP if it remains in that narrow band. Larger custom ranges can be selected deliberately. Twelve tactical/defensive Python presets move normally near walls without an active warning and prioritize escape only when `wall_touching` becomes true. Hunter, Brawler, Berserker, and Avenger intentionally ignore wall damage, but relocate instead of wasting ammunition when a wall blocks the direct shot. Custom strategies should choose and document their damage behavior explicitly, and may use visible wall rectangles for line-of-sight checks.

### Random maps and central fortress

Every reset generates a fresh set of non-overlapping rectangular walls and new safe spawn positions. With the fortress enabled, map generation leaves a central safety area. The fortress appears at the map center as tank ID `FORT`, uses a black 1.4× visual body with light outline details, a larger 27px bullet-hit box and 40px collision range, three visible spread barrels, its configured high HP, unlimited ammunition, and is marked `fortress: true`. It is an arena hazard, not a ninth AI client or player, and never appears in the eight-client connection overview.

During play, each ordinary tank accumulates `idle_seconds` whenever its actual displacement in a tick is below 0.5px. At the start of each attack cycle, the fortress uniformly selects one random living ordinary player and retains that target while aiming. If the target dies, it draws another. After a shot completes, the target is released so the next cycle draws again; the same player may be selected consecutively by chance. `shots_fired` and `attack_rate` remain informational fields but no longer affect target choice. Its turret rotates toward the target bearing by at most `fortress_turn_rate * tick_seconds` per tick, including during cooldown. It fires only after the turret has actually reached that bearing and cooldown is zero; there is no instant aim-and-fire jump. Canvas interpolates the shortest angular arc between snapshots. Each burst fires three rounds at `-0.13`, `0`, and `+0.13` radians around the aligned bearing. All sixteen default strategies exclude the fortress from target selection and include a closest-approach evasion wrapper for `owner_id=FORT` rounds. When such a bullet threatens within 0.9 seconds, the wrapper overrides movement with a perpendicular dodge while preserving the underlying firing decision. A separate body-collision layer activates within 95px of the fortress: it evaluates eight movement directions, rejects wall and map-boundary candidates, and chooses the move that increases distance from the lethal 40px collision zone. Body avoidance takes priority over bullet dodging when both threats coincide. Fortress bullets have `ignore_walls: true` and cross interior walls, but are removed when they leave the map. Ordinary player bullets still collide with walls normally.

The fortress does not enter permanent rankings, recent player lists, the living-player count, or the elimination condition. If it destroys every ordinary player, the match is a draw: the fortress cannot win. When an ordinary winner survives, the control page displays a tank model using the authoritative winner's ID, color, and name; this animation does not calculate the result.

### White ghost lifecycle and damage

The independent white ghost starts hidden for a random delay, fades in, becomes fully solid, fades out, and repeats. `ghost_count` selects 0–10 ghosts; 0 disables the hazard. Each ghost has a unique ID, spawn point, phase timer, movement direction, and per-tank contact cooldown, so they do not share a lifecycle. It drifts slowly with wall/boundary checks. Ordinary bullets pass through it without causing damage or producing a hit event. Only the **solid** phase can damage an ordinary tank on contact, with a per-tank cooldown to prevent damage on every tick. `GHOST_HIT` events report the individual ghost ID, target, and damage; no kill is awarded to the ghost. It is not a player, does not appear in `snapshot.tanks`, and never changes client, living-player, winner, or ranking counts. Its replay record contains every ghost's ID, phase, opacity, position, speed, collision range, and all timing parameters. Existing hazard-avoidance strategies see it as a hazard, not a firing target.

## 5. Python strategy format

### Required function

Each player source must define:

```python
def decide(state: dict) -> dict:
    ...
```

The source is limited to 20000 bytes. The function should return an action dictionary:

```python
{
    "move": "N" | "NE" | "E" | "SE" | "S" | "SW" | "W" | "NW" | "STAY",
    "fire": True or False,
    "target_id": "T2" or None,
}
```

The C++ engine validates frame number, living sender, direction, firing cooldown, target existence, target health, and available ammunition. Invalid or missing actions become `STAY` without firing.

### Coordinate and direction convention

- Origin: upper-left corner.
- X increases to the right.
- Y increases downward.
- `N=(0,-1)`, `NE=(1,-1)`, `E=(1,0)`, `SE=(1,1)`.
- `S=(0,1)`, `SW=(-1,1)`, `W=(-1,0)`, `NW=(-1,-1)`.
- `STAY=(0,0)`.
- Diagonal movement is normalized by `sqrt(0.5)`.
- Bullet `vx` and `vy` are pixels per second.

### State fields

Every state contains `frame_id`, `time_left`, `map_width`, `map_height`, `me`, `enemies`, `bullets`, and `walls`.

`me` and each enemy tank contain:

| Field | Meaning |
| --- | --- |
| `id`, `name` | Stable tank ID and current player name |
| `x`, `y` | Current center position |
| `hp`, `max_hp` | Current and maximum health |
| `angle` | Compatible eight-direction turret label |
| `turret_angle` | Exact firing bearing in radians; renderer, muzzle, and bullet velocity use the same aim |
| `alive` | Whether the tank can act or be targeted |
| `cooldown_ready` | Whether a shot may be accepted |
| `kills`, `deaths` | Current-match counters |
| `shots_fired`, `attack_rate` | Accepted shots and observed shots per elapsed second |
| `connected` | Whether the current player client is connected |
| `last_action`, `last_fire` | Previous settled movement and fire state |
| `ammo`, `ammo_infinite` | Remaining ammunition or `null` for unlimited |
| `wall_touching` | Whether the wall-proximity damage range is active |
| `fortress` | Whether this is the engine-controlled central fortress |
| `idle_seconds` | Continuous time with actual displacement below 0.5px per tick |

Enemy entries additionally include `distance`, calculated by the engine from the current player to that enemy. Only living enemies are included in `enemies`, including the fortress when it is enabled.

Bullets contain `id`, `x`, `y`, `vx`, `vy`, `owner_id`, and `ignore_walls`. The last field is true for fortress rounds, which cross interior walls. Walls are rectangles with `x`, `y`, `w`, and `h`, randomized on every reset.

### Safe custom example

```python
def decide(state):
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive")]
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}
    target = min(enemies, key=lambda e: e.get("distance", float("inf")))
    return {
        "move": "STAY",
        "fire": bool(me.get("cooldown_ready")),
        "target_id": target["id"],
    }
```

Use only trusted code. Python executes in the selected player's independent client process, not in the C++ engine. A blocking or crashing function can damage that client's participation, so the engine still applies timeout/fallback behavior, but production use should add a separate sandbox or worker timeout for untrusted code.

The complete prompts for asking another AI model to generate or repair a strategy are in `docs/PROMPTS.md`.

## 6. HTTP API reference

All API examples below are relative to the server origin. Public equivalents start with `https://huchq.cn:10004`.

### `GET /api/health`

Returns service status, protocol version, frame, match status, hosted/connected AI counts, active entrant counts, restart countdown, and viewer count.

```json
{
  "status": "ok",
  "service": "tank-arena",
  "protocol": "tank-arena-v1",
  "frame_id": 1,
  "match_status": "running",
  "connected_ai": 8,
  "active_ai": 4,
  "active_connected": 4,
  "restart_in": null,
  "viewers": 0
}
```

Example:

```bash
curl https://huchq.cn:10004/api/health
```

### `GET /api/settings`

Returns every persisted match parameter listed in the parameter table.

### `POST /api/settings`

Changes one or more parameters. Omitted fields keep their current values.

```json
{
  "tick_ms": 50,
  "match_seconds": 120,
  "max_hp": 150,
  "tank_speed": 160,
  "bullet_speed": 420,
  "bullet_cooldown": 0.4,
  "bullet_damage": 20,
  "collision_damage": 200,
  "ammo_limit": 40,
  "ammo_infinite": false,
  "wall_damage_rate": 6,
  "wall_damage_range": 2,
  "fortress_enabled": true,
  "fortress_hp": 10000,
  "fortress_cooldown": 0.28,
  "fortress_final_cooldown": 0.4,
  "fortress_turn_rate": 2.4
}
```

Restore all defaults with:

```json
{"reset": true}
```

Invalid types or out-of-range values return HTTP 400 with an `error` field. A successful response includes the complete updated settings and `ok: true`.

### `GET /api/strategies`

Returns `players` and `presets`. Each player configuration includes `enabled`, `fire`, `preset`, and the complete `code`. Each preset includes `id`, `label`, `description`, and `code`.

### `POST /api/strategies`

Save a player's Python strategy:

```json
{
  "player": "GPT",
  "config": {
    "enabled": true,
    "fire": true,
    "preset": "dodger",
    "code": "def decide(state):\n    return {\"move\":\"STAY\",\"fire\":False,\"target_id\":None}\n"
  }
}
```

Restore the slot's default preset (Hunter for GPT, Dodger for Claude, and so on):

```json
{"player":"GPT","reset":true}
```

The server rejects unknown players, unknown presets, invalid booleans, and code larger than 20000 bytes. A valid save is persisted and immediately sent to the current client. The response contains `ok`, the full `players` object, and `presets`.

### `GET /api/roster`

Returns all eight hosted players and the active entry list. Each item in `players` contains `name`, `active`, `connected`, `tank_id` (or `null` on standby), and `preset`. The response also contains `names`, `active`, `server_slots`, `active_connected`, `auto_restart_seconds`, and `restart_in`.

### `POST /api/roster`

Select the exact participants and restart with a fresh map:

```json
{"active":["GPT","Qwen","Kimi"]}
```

Names must be unique members of the hosted roster, and the list must contain 2–8 entries. Invalid selections return HTTP 400 without changing the current match. A valid response includes the complete roster and `ok: true`; all connected clients receive fresh active or standby `WELCOME` assignments. Restore the first four with:

```json
{"reset":true}
```

### `POST /api/players/rename`

```json
{"player":"GPT","name":"GPT Prime"}
```

The tank ID and current connection are preserved. The new name is sent to the client, stored in the roster, and transferred in the permanent rankings. Errors are returned for empty names, names over 40 characters, unknown players, and conflicting existing identities.

### `GET /api/rankings`

Returns permanent, name-keyed statistics sorted by win rate, wins, kills, and name:

```json
{
  "permanent": true,
  "identity": "name",
  "players": [
    {
      "name": "GPT",
      "matches": 4,
      "wins": 3,
      "losses": 1,
      "win_rate": 0.75,
      "kills": 7,
      "deaths": 2
    }
  ],
  "history": [
    {
      "id": 1796534428568,
      "ended_at": 1796534428568,
      "winner_name": "GPT",
      "reason": "elimination",
      "frames": 110,
      "duration_seconds": 5.45,
      "players": [{"name":"GPT","kills":1,"deaths":0,"hp":37,"alive":true}]
    }
  ]
}
```

`history` is newest-first and capped at 30 matches. `ended_at` is Unix time in milliseconds. A draw has `winner_name: null`. The player details contain only real entrants, never the fortress. These records power both the settlement overlay and the **Recent match history** table.

### `GET /api/replays/latest`

Returns the latest completed replay in `tank-arena-replay-v1` format. If no completed replay exists, the response is HTTP 404.

```bash
curl -o replay.json https://huchq.cn:10004/api/replays/latest
```

### `GET /api/history` and `GET /api/replays/<replay-id>`

`/api/history` returns the newest 30 settlements with `replay_id` and `replay_available`. `/api/replays/<replay-id>` serves that exact replay or HTTP 404. IDs are strings so 19-digit nanosecond timestamps remain exact in browsers. New settlements store the ID explicitly; older records are matched to the nearest existing replay timestamp without modifying the archive.

Open `/history` for the interactive archive, or `/history?id=<replay-id>` for a shareable match link. The player supports play/pause, frame stepping, seeking, 0.5×/1×/2×/4× speed, and **Copy replay link**. **Recent match history** tables and settlement entries on both interfaces link to the same replay URL.

## 7. WebSocket protocol

### Channels

| Path | Purpose | Control allowed |
| --- | --- | --- |
| `/ws/ai` | Independent AI registration, state delivery, actions, and strategy updates | AI actions only |
| `/ws/viewer` | Control-room snapshots and start/pause/restart | Yes |
| `/ws/spectator` | Read-only audience snapshots | No; control messages are ignored |

### AI registration: `HELLO`

Immediately after connecting, a client sends:

```json
{"type":"HELLO","ai_name":"GPT"}
```

The name must match a current roster entry. A successful response is `WELCOME`:

```json
{
  "type": "WELCOME",
  "protocol": "tank-arena-v1",
  "tank_id": "T1",
  "active": true,
  "ai_name": "GPT",
  "strategy": {}
}
```

For a standby carrier, `tank_id` is `null` and `active` is `false`. Entry-list changes send a new `WELCOME` to every hosted client. Only active clients receive state updates and may return actions.

### State delivery: `STATE_UPDATE`

Each tick includes the global frame, map, own tank, living enemies with precomputed distance, all bullets, all walls, and the ghost array. See `docs/PROTOCOL.md` for the complete field reference and a modifiable strategy example.

Important fields for strategy code:

- `me`: your tank's position, HP, exact turret bearing, cooldown, ammunition, `wall_touching`, and recoil vector (`knockback_x`, `knockback_y`, `knockback_left`).
- `enemies`: living ordinary players and visible hazards with `distance`. Fortress entries have `fortress: true`; ghosts additionally have `ghost: true`. Filter both out of ordinary attack selection.
- `bullets`: each bullet's position, `vx`/`vy`, owner, and `ignore_walls`. Use predicted closest approach when dodging.
- `walls`: solid `{x,y,w,h}` rectangles for collision and line-of-sight checks.
- `ghosts`: every enabled ghost's ID, position, `phase`, `alpha`, `speed`, `damage`, `collision_range`, and `phase_left`.

The ghost phases are `hidden`, `fade_in`, `solid`, and `fade_out`. Only `solid` permits contact damage. `alpha` controls opacity only. Ghosts are immune to bullets and must not be selected as ordinary attack targets. `collision_range` is an axis-aligned threshold: the engine compares `abs(dx)` and `abs(dy)` separately. `phase_left` is the number of seconds to the next transition.

A small decision template is:

```python
def decide(state):
    me = state["me"]
    dangerous = [g for g in state.get("ghosts", []) if g.get("phase") == "solid"]
    if dangerous:
        ghost = min(dangerous, key=lambda g: (me["x"]-g["x"])**2 + (me["y"]-g["y"])**2)
        distance = ((me["x"]-ghost["x"])**2 + (me["y"]-ghost["y"])**2) ** 0.5
        if distance <= ghost["collision_range"] + 15:
            dx, dy = me["x"] - ghost["x"], me["y"] - ghost["y"]
            if abs(dx) > abs(dy):
                return {"move": "W" if dx > 0 else "E", "fire": False}
            return {"move": "N" if dy > 0 else "S", "fire": False}
    enemies = [e for e in state.get("enemies", []) if not e.get("fortress") and not e.get("ghost")]
    if enemies:
        target = min(enemies, key=lambda e: e["distance"])
        if me.get("cooldown_ready", False) and target["distance"] < 300:
            return {"move": "STAY", "fire": True, "target_id": target["id"]}
    return {"move": "STAY", "fire": False}
```

Use `state.get("ghosts", [])` so the strategy also works when ghosts are disabled or absent. `docs/PROMPTS.md` adds testing and review checklists for new strategies.

### Action reply: `ACTION_REPLY`

```json
{
  "type": "ACTION_REPLY",
  "tank_id": "T1",
  "frame_id": 42,
  "action": {
    "move": "NE",
    "fire": true,
    "target_id": "T2"
  }
}
```

A late frame, dead sender, invalid direction, unavailable cooldown, dead target, or empty ammunition is rejected or downgraded by the engine. Missing actions become `STAY` without firing.

### Live strategy update: `STRATEGY_CONFIG`

```json
{
  "type": "STRATEGY_CONFIG",
  "ai_name": "GPT",
  "config": {
    "enabled": true,
    "fire": true,
    "preset": "dodger",
    "code": "def decide(state): ..."
  }
}
```

The client compiles and caches the code by its SHA-256 source digest. The same current configuration is included in `WELCOME` after reconnection or renaming.

### Viewer control: `CONTROL`

```json
{"type":"CONTROL","command":"start"}
```

Commands are `start`, `pause`, and `restart`. `start` is accepted only when all selected entrants are connected. `pause` toggles pause and resume. `restart` resets the map, randomizes safe spawn positions, and preserves the active entry list and all strategy configurations. Settlement automatically schedules the same reset after ten seconds.

### Spectator snapshots: `GAME_SNAPSHOT`

A snapshot contains `frame_id`, `time_left`, `status`, map dimensions, walls, active tanks, all bullets, events, and the final result when ended. Server-enriched viewer snapshots also contain the eight-entry `roster`, `active_players`, `server_slots`, `auto_restart_seconds: 10`, and nullable `restart_in`. Status is `waiting`, `running`, `paused`, or `ended`; there is no `preparing` status. The snapshot is the viewer's only authoritative match input.

### Engine flow and backpressure

The engine never waits for an AI response. It sends state, accepts asynchronous replies for that frame, and settles the frame at the fixed deadline. Outbound state uses bounded queues and drops stale state under pressure. A disconnected or crashed client does not stop the other clients or the main loop. Each viewer snapshot is serialized once for all viewers. Replay frames are stored as compact JSON strings instead of nested object trees, and completed replay serialization/writes run on one background worker. Browser DOM caches update connection, standings, and settlement elements only when their visible content changes; static map layers are rebuilt only on a new map.

## 8. Permanent rankings and renaming

`data/stats.json` is written after each completed match and loaded at process startup. Records are keyed by **player name**, not by client process, WebSocket connection, or tank ID. `data/history.json` separately stores the newest 30 structured settlements, including winner, reason, frame count, duration, and each entrant's final HP, kills, deaths, and survival state.

Each settled match awards 4 points to first place, 2 to second, 1 to third, and 0 thereafter. Living players rank first, followed by kills descending, HP descending, and deaths ascending. Exact ties share placement and points, with skipped competition ranks such as 1, 1, 3. An all-destroyed draw awards no placement points. The fortress is excluded. Points accumulate permanently by player name and transfer on rename.

The rankings table includes cumulative Points; settlement cards show career points plus the current award, and Recent match history includes an Awards column on both interfaces.

Each entry includes:

- `matches`: completed matches;
- `wins` and `losses`;
- `win_rate`: wins divided by matches;
- `points`: cumulative 4/2/1 placement points;
- `kills` and `deaths`: cumulative current-match counters.

The control room's **Clear history** button asks for confirmation and clears both `data/stats.json` and `data/history.json`; replay files remain untouched. The server requires `POST /api/history/clear` with `{"confirm":"CLEAR"}`. A snapshot `history_revision` increments after settlements and clears, so the spectator tables refresh automatically. Renaming transfers the record and historical participant names to the new name. The API refuses to merge a name with a different existing history. Clearing either file while the server is running does not clear its in-memory data; restart the service if deliberately resetting the permanent record, and back up both files first.

The spectator page exposes the live match and the same complete **Multi-match rankings** and newest-first **Recent match history** tables as the control room. Both tables refresh after every settlement. The engine-controlled Central Fortress is deliberately excluded from these records.

## 9. Replay files

Completed matches create:

```text
replays/replay-TIMESTAMP.json
replays/latest.json
```

The replay format contains:

| Field | Meaning |
| --- | --- |
| `format` | `tank-arena-replay-v1` |
| `config` | Complete simulation parameters |
| `names` | Player names used by the match |
| `result` | Winner and settlement reason |
| `snapshots` | Authoritative frames after physical settlement |

The viewer's replay button fetches `/api/replays/latest`, then supports play, pause, seeking, and exit. Replay frames include the randomized walls, positions, health, ammunition, wall-contact state, fortress identity, inactivity timers, wall-penetration flags, events, and the result. The replay `config` object includes fortress enablement, HP, burst cooldown, and turret turn rate.

## 10. Spectator entry

Open `/spectator`, or use the **Spectator view** link in the control-room header. The public URL is:

```text
https://huchq.cn:10004/spectator
```

It contains no start, pause, restart, strategy, parameter, or rename controls. Its audio-only mute button and background/effects volume sliders control spectator sound, including match effects, and never send game commands. Preferences use `tankArenaSpectator.muted`, `tankArenaSpectator.musicTrack`, `tankArenaSpectator.musicVolume`, and `tankArenaSpectator.effectsVolume`, independently of the control room's `tankArena.*` values. Its `/ws/spectator` channel is also marked read-only on the server, so forged `CONTROL` messages are ignored. The spectator page uses the same `ArenaRenderer.addEvents` pipeline as the control room, including muzzle particles, wall-damage particles, destruction effects, and coordinate-positioned wall-impact sparks. Below the arena it includes the full permanent rankings and latest-30-match history tables from `/api/rankings`. At settlement it refreshes both tables and displays a read-only overlay with the authoritative winner or draw, settlement reason and frame count, each current entrant's career wins/win rate/matches, and the automatic-restart countdown. The overlay hides when the fresh match starts, and no control button is added.

## 11. Testing and verification

```bash
make unit
PYTHONPATH="$PWD/.runtime" make integration
```

Optional browser verification requires Playwright and a running server on port 8000:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tests/browser.py
```

To test a public deployment:

```bash
ARENA_URL=https://huchq.cn:10004 python3 tests/browser.py
```

The tests cover C++ physics, independently configurable initial/final fortress cooldowns with linear interpolation to default 0.4s, configurable 200-damage tank-tank and tank-fortress contact with high-HP survival, exact turret/bullet bearing agreement, wall-impact coordinates, proximity damage while stationary, ammunition exhaustion, unlimited ammunition, 25 rounds of non-overlapping eight-player map generation, safe spawn changes, fortress exclusion from players/winners/rankings/history and all default target selection, universal fortress-bullet evasion and body-collision avoidance, enlarged hitbox and three-barrel rendering, sixteen executable presets and Conservative time/ammo budgeting, two/four/six/eight-player selection with eight carriers online, Python code delivery, custom preset save/persistence/delete, confirmed history clearing and spectator refresh, active and standby renaming, permanent rankings, 4/2/1 scoring, exact ties, all-destroyed draws and cumulative point persistence, structured settlement history, the real ten-second automatic restart, all ten soundtrack choices and continuous advancement, independent background/effects gain controls and mute, real-time VIEW/STREAM/RTT/JITTER/LINK diagnostics, replay export, match controls, spectator read-only behavior, warning-invariant tactical movement without damage and warning-triggered escape, plus wall-insensitive offensive presets that suppress blocked shots and reposition, matching `WALL_HIT`/`WALL_DAMAGE` visual-event processing on both entries, win-rate band widths without a W column, permanently enabled autopilot/firing, read-only spectator settlement, independent spectator audio/mute/music-volume/effects-volume state, matching full ranking/history tables and settlement refresh, and automatic hide, uniform X/Y Canvas scaling with centered letterboxing, 320–430px layouts, high-DPR displays, and mobile overflow.

## 12. Troubleshooting

### Background music does not start

Both interfaces also show **VIEW FPS**, **STREAM TPS**, **RTT**, **JITTER**, and **LINK**. Use VIEW to detect browser rendering problems, STREAM to detect authoritative snapshot starvation, and RTT/JITTER to detect transport delay or instability. RTT uses the median of six samples and MAD to limit outlier influence. Background tabs show `BACKGROUND`; foreground resumes discard stale samples and ignore pre-suspension PONG replies, preventing sleep/wake cycles from inflating network measurements. PING/PONG is supported on read-only spectator sockets.

### Background music does not start

Browsers block Web Audio until a user gesture. Click or tap anywhere once, then check **Audio on**. If the button shows **Audio off**, click it to enable both the continuous music loop and effects. Headless tests additionally verify that the audio-clock sequencer advances.

### A client is shown as `OFFLINE`

Check the process and roster name:

```bash
ps -ef | grep clients.mock
cat config/roster.json
tail -n 80 logs/clients.log
```

The name used by `clients.mock --name` must match the roster. A renamed client receives the new name through `WELCOME`; a fresh launcher reads `config/roster.json` automatically.

### A saved code change does not move a tank

Check the Python `decide(state)` function and the client log. Autopilot and firing cannot be disabled through the current interface or stored configuration. Syntax and runtime errors are logged by that client and do not stop the C++ engine.

### A tank loses HP near a wall without moving

That is intentional. `wall_damage_range` controls proximity damage, and the damage accumulator uses elapsed time rather than frame count.

### No replay is available

Complete a match first. `/api/replays/latest` returns HTTP 404 until a replay has been written.

### Rankings or history appear unchanged after a match

Check `data/stats.json`, `data/history.json`, service logs, and whether the match actually reached `ended`. Records are written at settlement, not at every frame. The overlay refreshes when a new settlement arrives. Restarting the process loads the same files and does not reset records.

### A standby client does not move

This is intentional. Only names in `config/roster.json`'s `active` array receive tank assignments and state updates. Select the player under **Match entry** and apply the new entry list.

## 13. Security and operational notes

- Run only trusted Python strategy code. The current client-side code executor is not a security sandbox for hostile code.
- Keep `data/stats.json`, `data/history.json`, logs, private configuration, and credentials out of public Git repositories.
- Do not expose the internal C++ listener on a public interface unless that is intentional. The supplied deployment uses Caddy HTTPS on 10004 and an internal port 8000.
- Preserve a wired management path when changing network or firewall configuration.
- Back up `config/`, both files under `data/`, and replay files before migration or a deliberate reset.
