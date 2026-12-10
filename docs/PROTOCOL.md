total 28K
-rw-r--r-- 1 jingdong jingdong 5.1K Dec  6 17:38 PROMPTS.md
-rw-r--r-- 1 jingdong jingdong  17K Dec  7 21:12 PROTOCOL.md
# Tank Arena WebSocket Protocol v1

All messages are UTF-8 JSON objects. The origin is the server running `arena.server`. The browser uses `/ws/viewer`; each independent AI process uses `/ws/ai`.

## AI registration

Immediately after connecting, the client sends:

```json
{"type":"HELLO","ai_name":"GPT"}
```

The name must match one of the eight hosted roster entries. The server answers:

```json
{"type":"WELCOME","protocol":"tank-arena-v1","tank_id":"T1","active":true,"ai_name":"GPT","strategy":{}}
```

An active client stores `tank_id` for subsequent actions. A standby client receives `tank_id: null` and `active: false`; it remains connected for code updates but receives no `STATE_UPDATE`. Changing the active entry list sends fresh `WELCOME` assignments to every hosted client. A replaced connection disconnects the previous process for that name. Disconnecting never stops the simulation; an active tank falls back to `STAY`.

## Server to AI: `STATE_UPDATE`

Sent at the beginning of each authoritative tick. This is an omniscient strategy environment: your code receives the complete current map, all living opponents, all bullets, and every visible ghost. No action is required to receive state.

```json
{
  "type": "STATE_UPDATE",
  "frame_id": 42,
  "time_left": 73.25,
  "map_width": 960,
  "map_height": 600,
  "me": {"id": "T1", "name": "GPT", "x": 100, "y": 100, "hp": 100, "alive": true},
  "enemies": [{"id": "T2", "name": "Claude", "x": 500, "y": 200, "hp": 75, "alive": true, "distance": 412.311}],
  "bullets": [{"id": 8, "x": 250, "y": 120, "vx": 240, "vy": 0, "owner_id": "T1", "ignore_walls": false}],
  "walls": [{"x": 220, "y": 130, "w": 26, "h": 150}],
  "ghosts": [{"id": "GHOST1", "name": "White Ghost", "enabled": true, "x": 610, "y": 320, "phase": "solid", "alpha": 1.0, "speed": 45, "damage": 300, "collision_range": 32, "phase_left": 4.2}]
}
```

Coordinates use a left-top origin. X increases rightward and Y increases downward. Bullet velocity is measured in pixels per second. `turret_angle` is the exact aim in radians; firing sets it from `atan2(dy, dx)` before using that same bearing for the muzzle offset and bullet velocity. The older `angle` field is only the nearest eight-way compatibility label.

### Top-level fields

| Field | Type | Meaning and how to use it |
| --- | --- | --- |
| `type` | string | Always `STATE_UPDATE`. |
| `frame_id` | integer | Authoritative tick number. Return the same value in `ACTION_REPLY`. |
| `time_left` | number | Seconds remaining in the current match. |
| `map_width`, `map_height` | numbers | Arena dimensions in pixels; stay inside them. |
| `me` | object | Your tank's complete current state. See below. |
| `enemies` | array | Living opponents and visible hazards. Ordinary players have `distance` precomputed. |
| `bullets` | array | Every active bullet with position, velocity, and owner. |
| `walls` | array | Solid rectangles `{x,y,w,h}` used for collision and line-of-sight checks. |
| `ghosts` | array | Every enabled ghost and its independent lifecycle. Empty when ghosts are disabled or all have expired. |

### `me` fields

| Field | Meaning |
| --- | --- |
| `id`, `name` | Stable tank identifier and display name. Use `id` in `ACTION_REPLY`. |
| `x`, `y` | Current center position in pixels. |
| `hp`, `max_hp` | Current and maximum health. Zero means destroyed. |
| `alive` | Whether this tank can act. |
| `angle` | Legacy eight-direction label (`N`, `NE`, etc.). |
| `turret_angle` | Exact turret bearing in radians; use it for accurate aiming. |
| `cooldown_ready` | `true` when another shot is allowed. |
| `kills`, `deaths` | Counters for the current match. |
| `connected` | Whether this AI client is currently linked to its carrier. |
| `shots_fired`, `attack_rate` | Shot count and informational rate, not a targeting recommendation. |
| `last_action`, `last_fire` | Last movement and firing decisions. |
| `ammo` | Remaining rounds, or `null` when infinite. |
| `ammo_infinite` | `true` for unlimited rounds. |
| `wall_touching` | `true` when the tank is close enough to a wall to take contact damage. |
| `idle_seconds` | Seconds without actual displacement. |
| `knockback_x`, `knockback_y`, `knockback_left` | Current recoil vector and remaining seconds. Recoil cannot push a tank through walls. |

### `enemies` entries

Every entry has the same general tank fields plus `distance` in pixels. Fortress and ghosts additionally expose `fortress: true`; ghosts also expose `ghost: true`. **Do not select hazards as ordinary attack targets.** They are present for avoidance, not for farming kills.

```python
opponents = [e for e in state.get("enemies", [])
             if not e.get("fortress") and not e.get("ghost")]
nearest = min(opponents, key=lambda e: e["distance"], default=None)
```

### `bullets` entries

- `id`: unique bullet ID.
- `x`, `y`: current position.
- `vx`, `vy`: velocity in pixels per second.
- `owner_id`: tank that fired it. `FORT` means fortress fire, not an ordinary player.
- `ignore_walls`: `true` for fortress rounds, which pass through interior walls but are removed outside the arena.

For dodging, compare each bullet's predicted closest approach with your tank's hitbox rather than only checking its current position.

### `ghosts` entries

`ghosts` is always an array. Each independent ghost has:

| Field | Meaning |
| --- | --- |
| `id` | Unique `GHOST1`, `GHOST2`, ... identifier. |
| `name` | `White Ghost`. |
| `enabled` | `true` while this ghost is active in the current match. |
| `x`, `y` | Current position in pixels. |
| `phase` | `hidden`, `fade_in`, `solid`, or `fade_out`. |
| `alpha` | Opacity from 0 to 1. It is visual only, not a damage flag. |
| `speed` | Drifting speed in pixels per second. |
| `damage` | HP lost on solid contact. The default is 300. |
| `collision_range` | Axis-aligned contact threshold in pixels. The engine compares `abs(dx)` and `abs(dy)` independently, not a circular radius. |
| `phase_left` | Seconds until the next lifecycle transition. |

### What each phase means

- **hidden**: the ghost is invisible and cannot damage tanks. A random delay controls when it returns.
- **fade_in**: opacity rises from 0 to 1. Contact damage is still disabled.
- **solid**: the ghost is fully visible and can apply `damage` on contact. Keep away from its `collision_range`.
- **fade_out**: opacity falls to 0. Contact damage stops when the phase changes to hidden.

Bullets pass through ghosts without causing damage or producing a hit event. **Do not fire at ghosts as if they were players.** Only the `solid` phase is dangerous, and each ghost has its own per-tank contact cooldown.

### Example: avoid solid ghosts and do not attack them

```python
import math

def distance(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])

def decide(state):
    me = state["me"]
    solid = [g for g in state.get("ghosts", []) if g.get("phase") == "solid"]
    nearest = min(solid, key=lambda g: distance(me, g), default=None)
    if nearest is not None and distance(me, nearest) <= nearest["collision_range"] + 20:
        dx, dy = me["x"] - nearest["x"], me["y"] - nearest["y"]
        if abs(dx) > abs(dy):
            return {"move": "W" if dx > 0 else "E", "fire": False}
        return {"move": "N" if dy > 0 else "S", "fire": False}

    enemies = [e for e in state.get("enemies", [])
               if not e.get("fortress") and not e.get("ghost")]
    if enemies:
        target = min(enemies, key=lambda e: e["distance"])
        if target["distance"] < 300 and me.get("cooldown_ready", False):
            return {"move": "STAY", "fire": True, "target_id": target["id"]}
    return {"move": "STAY", "fire": False}
```

The same hazard also appears in `enemies` when visible, with `fortress: true`, `ghost: true`, and `distance`. Use the top-level `ghosts` array for phase and timing details.

## AI to server: `ACTION_REPLY`
## AI to server: `ACTION_REPLY`

```json
{
  "type": "ACTION_REPLY",
  "tank_id": "T1",
  "frame_id": 42,
  "action": {"move": "NE", "fire": true, "target_id": "T2"}
}
```

`move` is `N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`, or `STAY`. `fire` must be boolean. `target_id` is ignored when `fire` is false.

The server rejects old frame IDs, unknown tank IDs, dead senders, invalid directions, invalid JSON, firing during cooldown, and firing at a dead or nonexistent target. A missing or invalid reply becomes `STAY` with no firing. Diagonal movement is normalized by `sqrt(0.5)`. If the diagonal is blocked, each free axis is attempted as a slide.

Outbound network messages use bounded queues. A slow client loses stale states rather than exerting backpressure on the game loop.

## Server to viewer: `GAME_SNAPSHOT`

```json
{
  "type": "GAME_SNAPSHOT",
  "frame_id": 43,
  "time_left": 73.20,
  "status": "running",
  "map_width": 960,
  "map_height": 600,
  "walls": [],
  "tanks": [],
  "bullets": [],
  "events": [{"type": "HIT", "source": "T1", "target": "T2", "hp": 75}],
  "result": null
}
```

`tank` and `bullet` entries use the same fields as `STATE_UPDATE`, but the viewer receives all active tanks plus the optional fortress. `status` is `waiting`, `running`, `paused`, or `ended`; no preparation status exists.

Viewer snapshots additionally contain `roster` (all eight hosted clients), `active_players`, `server_slots`, `auto_restart_seconds: 10`, and nullable `restart_in`. Each roster item includes `name`, `active`, `connected`, `tank_id`, and `preset`. Spawn positions are generated by the C++ engine for each reset, with wall clearance and at least 90px of initial separation when space permits. Wall rectangles cannot overlap. Positions and walls are included in snapshots and replays.

Event types:

- `SHOT`: `source`, `target`
- `HIT`: `source`, `target`, `hp`
- `DESTROY`: `source`, `target`
- `COLLISION`: `tanks` array, `fortress` boolean, `damage`, and per-tank `hp`; both units lose the configured damage (default 200), including tank-fortress contact, and are destroyed only if HP reaches zero
- `WALL_HIT`: `bullet`, plus authoritative collision coordinates `x`, `y`
- `MATCH_END`: `reason`, `winner_id`, `winner_name`

The viewer interpolates positions only. It does not predict hits, apply damage, or decide a winner.

## Viewer control

```json
{"type":"CONTROL","command":"start"}
```

Commands are `start`, `pause`, and `restart`. `start` requires all 2–8 selected entrants to be connected. `pause` toggles pause/resume. `restart` resets the same active roster; automatic start then applies. Every settled match automatically schedules the same reset after ten seconds. Viewers receive continuous snapshots rather than a separate `CONTROL_ACK` message.

## Replay

A completed match exports `tank-arena-replay-v1`:

```json
{
  "format": "tank-arena-replay-v1",
  "config": {},
  "names": ["GPT", "Claude", "Gemini", "DeepSeek"],
  "result": {},
  "snapshots": []
}
```

Every snapshot is recorded after physical settlement. The viewer fetches `/api/replays/latest` and uses these snapshots as its only replay data source.

## Health

`GET /api/health` reports the protocol, current frame, match status, eight-carrier connected count, active entrant counts, restart countdown, and viewer count.

## Python strategies and presets

`GET /api/strategies` returns eight player code configurations and sixteen complete presets:

```json
{
  "players": {
    "GPT": {"enabled": true, "fire": true, "preset": "hunter", "code": "def decide(state): ..."}
  },
  "presets": []
}
```

Preset IDs are `hunter`, `dodger`, `hit-and-run`, `orbit`, `random`, `sentinel`, `ambusher`, `flanker`, `wallflower`, `brawler`, `sniper`, `evader`, `berserker`, `quartermaster`, `avenger`, and `conservative`. Each preset contains a complete, distinct Python `decide(state)` implementation that can be edited after loading.

Save a player's strategy with:

```json
{
  "player": "GPT",
  "config": {
    "enabled": true,
    "fire": true,
    "preset": "sentinel",
    "code": "def decide(state):\n    return {\"move\":\"STAY\",\"fire\":False,\"target_id\":None}\n"
  }
}
```

Restore the slot's own default preset with:

```json
{"player":"GPT","reset":true}
```

The server validates player names, booleans, known preset IDs, and code size (maximum 20000 bytes). Configuration is persisted atomically to `config/strategies.json` and sent immediately through `STRATEGY_CONFIG`. The same configuration is included in `WELCOME` for reconnecting clients.

`enabled` and `fire` are always normalized to `true`, including legacy stored configurations and API requests that supply `false`. The browser exposes no disable controls. Every player uses Python code as its main strategy; there is no behavior-tree interpreter.

## Viewer diagnostics: PING/PONG

A viewer or spectator can measure transport latency without opening any game-control capability:

```json
{"type":"PING","client_time":12345.678}
```

The server responds:

```json
{"type":"PONG","client_time":12345.678,"frame_id":42}
```

The browser computes RTT from its own monotonic clock, using the median of six samples and median absolute deviation as jitter. Background tabs show `BACKGROUND`; foreground resumes discard stale samples and ignore PONG responses sent before the latest resume, so mobile sleep/wake cycles are not misreported as multi-second network latency. PING/PONG is explicitly allowed on `/ws/spectator`; `CONTROL` messages remain rejected there.

## Custom presets and history clearing

Save the current editor source as a persistent custom preset with `POST /api/presets`:

```json
{"label":"My Conservative","description":"Optional description","code":"def decide(state): ..."}
```

The server validates name/code sizes, generates a readable slug plus UTC timestamp (preserving UTF-8 labels), and writes the canonical source to `presets/<id>.py`. `config/strategies.json` stores custom-preset metadata under `custom_presets` without duplicating the code. Built-ins cannot be overwritten. The response includes the complete preset catalogue and `preset_id`. `DELETE /api/presets` with `{"id":"my-conservative"}` deletes the metadata and `.py` file; assigned players retain their code as `preset: "custom"`. Legacy JSON-only presets are migrated to source files on startup.

Clear permanent rankings and recent match history with:

```json
POST /api/history/clear
{"confirm":"CLEAR"}
```

Replay files are not deleted. Viewer snapshots include `history_revision`, incremented after every settlement and clear; spectators refresh `/api/rankings` when it changes.

## Ammo, wall contact, and match settings

Each tank snapshot additionally contains:

- `ammo`: remaining rounds, or `null` when unlimited;
- `ammo_infinite`: whether the current match uses unlimited ammunition;
- `wall_touching`: whether the tank is touching a wall or map boundary;
- `fortress`: whether this is the engine-controlled central fortress rather than a ranked player;
- `idle_seconds`: continuous time during which the tank moved less than 0.5px in a tick.

Each bullet additionally contains `ignore_walls`. Fortress bullets set it to `true`; they cross interior walls but are still removed after leaving the map. The fortress uses unlimited ammunition and its own `max_hp`, independent of the ordinary player HP cap.

Finite ammunition decrements after each accepted shot. Firing is rejected at zero. `GET /api/settings` reads the live rules, and an HTTP POST updates them without resetting scores:

```json
{"ammo_limit":30,"collision_damage":200,"ammo_infinite":false,"wall_damage_rate":5,"wall_damage_range":2,"fortress_enabled":true,"fortress_hp":10000,"fortress_cooldown":0.28,"fortress_final_cooldown":0.4,"fortress_turn_rate":2.4}
```

`ammo_limit` is an integer from 0 to 999. `ammo_infinite` is boolean. `wall_damage_rate` is numeric from 0 to 100 HP per second. `collision_damage` is an integer from 1 to 10000 and defaults to 200. Settings are validated and persisted atomically to `config/match.json`. Wall damage accumulates by elapsed time rather than by frame count. A tank destroyed by wall contact emits `DESTROY` with `source: null` and no kill is credited.

Additional event type:

```json
{"type":"WALL_DAMAGE","target":"T1","hp":94}
```

## Read-only spectator channel

`GET /spectator` serves the audience page. It uses `/ws/spectator`, which receives the same `GAME_SNAPSHOT` objects as the control viewer but contains no buttons or strategy panels. The server marks this role read-only and ignores every `CONTROL` message received on it. This is both a UI restriction and a server-side restriction.

## Wall proximity range

`wall_damage_range` is a numeric distance from 0 to 150, defaulting to **2px** beyond the tank's 15px collision half-width. Ordinary proximity is safe: for a vertical wall at x=100, a tank centered at x=75 has a 10px edge gap and takes no damage, while x=83.5 has only a 1.5px gap and does take damage. A stationary tank in that narrow band takes `wall_damage_rate` HP per second. The parameter remains configurable for deliberately harsher rules.

## Random maps and central fortress

Every reset attempts 6–10 rectangular walls, rejecting any candidate whose area overlaps or approaches within ten pixels of an accepted rectangle, then chooses safe random spawn positions. When the fortress is enabled, walls and player spawns keep clear of the center. A map reset therefore changes both wall geometry and spawn positions; replays retain the resulting snapshots.
--- prompts ---
# Prompts for external AI models

Use the following prompt verbatim when asking another model for a Tank Arena strategy. It asks for a complete Python strategy file, not transport code.

## Strategy-generation prompt

```text
You are writing a strategy module for a real-time, top-down tank arena. Return ONLY one complete Python source file. Do not use Markdown fences and do not include an explanation.

The host already handles WebSocket transport, registration, frame IDs, reconnection, validation, and process isolation. Do not write networking, HTTP, subprocess, file-I/O, or process-management code.

Required public entry point:

def decide(state: dict) -> dict:
    ...

Return exactly one action dictionary with this shape:
{
    "move": "N" | "NE" | "E" | "SE" | "S" | "SW" | "W" | "NW" | "STAY",
    "fire": bool,
    "target_id": str | None
}

Rules for your code:
1. Use only Python's standard library. Keep execution fast and bounded. No infinite loops, sleeping, blocking, threads, eval, exec, imports of client transport, or mutation of the input state.
2. Handle an empty enemy list, missing optional fields, a dead player, and cooldown not ready. In those cases degrade to STAY and do not fire.
3. Never fire unless an enemy is alive, its ID is known, and state["me"]["cooldown_ready"] is true.
4. Use only information in state. Do not use hidden global state from another module.
5. Include concise comments explaining the strategy and a short docstring.

Coordinate system and state:
- Origin is the upper-left. X increases rightward; Y increases downward.
- Map size: state["map_width"], state["map_height"].
- state["frame_id"] is an integer. state["time_left"] is in seconds.
- state["me"] contains id, name, x, y, hp, max_hp, angle, turret_angle, alive, cooldown_ready, kills, deaths, last_action, last_fire, ammo, ammo_infinite, wall_touching, fortress, and idle_seconds. `angle` is the compatible eight-way label; `turret_angle` is the exact firing bearing in radians.
- state["enemies"] is a list with those tank fields plus alive and distance. distance is the Euclidean distance from me; do not recompute it. An enemy with fortress=true is the optional engine-controlled central fortress, with high HP and unlimited ammunition.
- state["bullets"] contains id, x, y, vx, vy, owner_id, and ignore_walls. vx/vy are pixels per second. Use relative position and velocity to estimate closest approach when dodging. A fortress bullet with ignore_walls=true can cross interior walls. Never select fortress=true as an attack target, use closest-approach evasion for bullets whose owner_id is FORT, and avoid its lethal body-collision range by moving away when nearby.
- state["walls"] contains non-overlapping rectangles with x, y, w, h. Walls are randomized on every reset. The server handles collision and wall sliding; your strategy may still avoid visible walls.
- Directions: N=(0,-1), NE=(1,-1), E=(1,0), SE=(1,1), S=(0,1), SW=(-1,1), W=(-1,0), NW=(-1,-1), STAY=(0,0). Diagonal speed is normalized by the engine.

Write a robust strategy that selects a living target, moves intentionally, attempts to dodge bullets whose closest approach is near me, and fires only when legal. Unless the requested style is deliberately offensive, use state["walls"], map dimensions, and me["wall_touching"] to avoid wall-proximity damage: move normally while wall_touching is false and prioritize leaving the area only when it becomes true, without mutating state. An explicitly aggressive strategy may intentionally ignore wall damage; document that choice. Regardless of damage style, avoid firing through a wall that geometrically blocks the direct shot: prefer a reachable lateral position that restores line of sight instead of wasting ammunition. Prefer clear, testable code over a long or clever implementation. Return only the complete Python file.
```

## Review or repair prompt

Use this after receiving code, especially if a runtime error occurs:

```text
Review the attached Tank Arena strategy file. Return ONLY a complete corrected Python source file, with no Markdown and no explanation.

It must retain a callable `decide(state: dict) -> dict` entry point and return {"move": ..., "fire": ..., "target_id": ...}. It must use only the standard library, must not mutate state, and must not perform network, file, process, or blocking operations.

Check every field access, empty enemy lists, dead targets, cooldown handling, division by zero, diagonal directions, and closest-approach calculations. Fix all syntax and runtime risks while preserving the intended strategy. Return only the complete file.
```

## Install the returned file

Save the returned source as, for example, `strategies/gpt.py`. Run it in a separate process:

```bash
python -m clients.mock --name GPT --module /absolute/path/to/strategies/gpt.py
```

Use a different file and roster name for each model. The name must match one of the server's `--names` entries. If custom code raises an exception, that client logs the error and sends a safe fallback; the authoritative engine and all other AI processes continue running.
