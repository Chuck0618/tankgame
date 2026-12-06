# Tank Arena WebSocket Protocol v1

All messages are UTF-8 JSON objects. The origin is the server running `arena.server`. The browser uses `/ws/viewer`; each independent AI process uses `/ws/ai`.

## AI registration

Immediately after connecting, the client sends:

```json
{"type":"HELLO","ai_name":"GPT"}
```

The name must match a server roster entry. The server answers:

```json
{"type":"WELCOME","protocol":"tank-arena-v1","tank_id":"T1","ai_name":"GPT"}
```

The client stores `tank_id` for all subsequent actions. A replaced connection disconnects the previous process for that name. Disconnecting never stops the simulation; that tank falls back to `STAY`.

## Server to AI: `STATE_UPDATE`

Sent at the beginning of each authoritative tick:

```json
{
  "type": "STATE_UPDATE",
  "frame_id": 42,
  "time_left": 73.25,
  "map_width": 960,
  "map_height": 600,
  "me": {
    "id": "T1", "name": "GPT", "x": 100, "y": 100,
    "hp": 100, "max_hp": 100, "angle": "NE", "alive": true,
    "cooldown_ready": true, "kills": 0, "deaths": 0,
    "connected": true, "last_action": "N", "last_fire": false
  },
  "enemies": [{
    "id": "T2", "name": "Claude", "x": 500, "y": 200,
    "hp": 75, "max_hp": 100, "angle": "S", "alive": true,
    "cooldown_ready": false, "kills": 1, "deaths": 0,
    "connected": true, "last_action": "W", "last_fire": false,
    "distance": 412.311
  }],
  "bullets": [{"id": 8, "x": 250, "y": 120, "vx": 240, "vy": 0, "owner_id": "T1"}],
  "walls": [{"x": 220, "y": 130, "w": 26, "h": 150}]
}
```

Coordinates use a left-top origin. X increases rightward and Y increases downward. Bullet velocity is measured in pixels per second. `distance` is precomputed by the engine. All living enemies and all bullets are visible: this is an omniscient strategy environment.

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

`tank` and `bullet` entries use the same fields as `STATE_UPDATE`, but the viewer receives all tanks. `status` is `waiting`, `running`, `paused`, or `ended`.

Event types:

- `SHOT`: `source`, `target`
- `HIT`: `source`, `target`, `hp`
- `DESTROY`: `source`, `target`
- `COLLISION`: `tanks` array; both tanks are destroyed
- `WALL_HIT`: `bullet`
- `MATCH_END`: `reason`, `winner_id`, `winner_name`

The viewer interpolates positions only. It does not predict hits, apply damage, or decide a winner.

## Viewer control

```json
{"type":"CONTROL","command":"start"}
```

Commands are `start`, `pause`, and `restart`. `pause` toggles pause/resume. `restart` resets the same roster and starts when at least two AI clients are connected. The server replies with `CONTROL_ACK` containing the command and current status or an `ok` boolean.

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

`GET /api/health` reports the protocol, current frame, match status, connected AI count, and viewer count.

## Live strategy configuration

`GET /api/strategies` returns the current player configurations and the available behavior-node definitions:

```json
{
  "players": {
    "GPT": {"enabled": true, "fire": true, "nodes": ["dodge", "random", "chase"]}
  },
  "definitions": []
}
```

To save a player's tree, the viewer sends an HTTP POST:

```json
{
  "player": "GPT",
  "config": {"enabled": true, "fire": false, "nodes": ["dodge", "stay"]}
}
```

To restore the default tree for one player:

```json
{"player":"GPT","reset":true}
```

Allowed nodes are `dodge`, `keep_distance`, `chase`, `orbit`, `random`, and `stay`. The server requires unique node IDs and persists the configuration atomically to `config/strategies.json`.

After a successful update, the server immediately sends the matching AI connection:

```json
{
  "type": "STRATEGY_CONFIG",
  "ai_name": "GPT",
  "config": {"enabled": true, "fire": false, "nodes": ["dodge", "stay"]}
}
```

The same configuration is included in `WELCOME` so a reconnecting client receives the latest tree. `enabled=false` disables the built-in autopilot. `fire=false` suppresses firing without disabling movement.

These settings control the built-in behavior-tree client. A custom `--module` strategy owns its own decisions and is not replaced by this configuration.
