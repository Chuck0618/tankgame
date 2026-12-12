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
