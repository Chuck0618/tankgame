# Strategy-writing guide for Tank Arena

This document is for writing or reviewing a Python `decide(state)` function. It explains the input, the required output, and the details that most often cause strategy bugs.

## 1. Required function shape

```python
def decide(state):
    return {
        "move": "STAY",
        "fire": False,
        "target_id": None,
    }
```

- `state` is a deep-copied JSON-compatible dictionary supplied on every authoritative tick.
- `move` must be one of `N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`, or `STAY`.
- `fire` must be a real Boolean (`True` or `False`).
- `target_id` is a tank ID such as `"T2"`, or `None` when no shot is intended.
- Keep the function deterministic if you need reproducible behavior. `math` and `random` are available; other imports are unnecessary.
- Do not use network calls, subprocesses, threads, files, `eval`, or `exec` in a strategy. The client compiles and runs your function in its own process, but simple, pure decisions are easier to test and safer to deploy.

The client caches code by its SHA-256 digest. Editing a strategy changes it on the next save; you do not need to restart the engine.

## 2. What is in `state`

Always use `state.get("field", default)` when a field may be absent. See `docs/PROTOCOL.md` for the full table.

| Field | Contains | Practical use |
| --- | --- | --- |
| `frame_id` | Current tick | Must match the reply's frame. |
| `time_left` | Seconds left in the match | Time-pressure decisions. |
| `map_width`, `map_height` | Arena size | Boundary avoidance. |
| `me` | Your complete tank state | Position, HP, cooldown, ammo, recoil, wall contact. |
| `enemies` | Living opponents and visible hazards | Target selection, distances, hazard filtering. |
| `bullets` | Every active bullet | Dodge prediction and trajectory analysis. |
| `walls` | Solid wall rectangles | Collision and line-of-sight checks. |
| `ghosts` | Every enabled ghost and its phase | Avoid solid ghost contact; do not treat ghosts as targets. |

Your tank is in `me`, not in `enemies`. Ordinary opponents have `fortress: false` or no fortress flag. The fortress has `fortress: true`; ghosts additionally have `ghost: true`.

## 3. Ghost-specific rules

`state["ghosts"]` is always a list. It can be empty. Every ghost has an ID, position, `phase`, `alpha`, `speed`, `damage`, `collision_range`, and `phase_left`.

- `hidden`: invisible and harmless.
- `fade_in`: becoming visible, but still harmless.
- `solid`: visible and dangerous on contact.
- `fade_out`: disappearing; damage stops after it becomes hidden.

Only `phase == "solid"` permits contact damage. `alpha` only affects rendering and should not be used as a damage test. Ghosts are immune to bullets, so firing at them is a waste of ammunition. `damage` is the HP removed by contact, not a recommendation to attack.

```python
solid_ghosts = [g for g in state.get("ghosts", [])
                if g.get("enabled") and g.get("phase") == "solid"]
```

The same visible ghost also appears in `enemies` with `fortress: true`, `ghost: true`, and `distance`. Use the top-level `ghosts` array when you need lifecycle or damage information.

## 4. A reliable decision order

1. **Survive first.** If `me.hp` is low, avoid contact and walls before attacking.
2. **Dodge bullets.** Predict closest approach using each bullet's position and velocity.
3. **Avoid solid ghosts.** Do not enter the ghost's collision range. Move away from the nearest solid ghost if it is close.
4. **Choose a reachable target.** Filter out `fortress` and `ghost`, then select the closest living ordinary opponent.
5. **Check line of sight and cooldown.** Do not fire through a wall or while `cooldown_ready` is false.
6. **Move with a purpose.** Chase, retreat, orbit, or hold according to the selected strategy rather than alternating randomly at every tick.

## 5. Minimal complete example

```python
import math


def dist(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def decide(state):
    me = state["me"]

    # The ghost is a hazard, not an attack target.
    hazards = [g for g in state.get("ghosts", [])
               if g.get("phase") == "solid"]
    if hazards:
        ghost = min(hazards, key=lambda g: dist(me, g))
        if dist(me, ghost) <= ghost["collision_range"] + 15:
            dx = me["x"] - ghost["x"]
            dy = me["y"] - ghost["y"]
            if abs(dx) > abs(dy):
                return {"move": "W" if dx > 0 else "E", "fire": False}
            return {"move": "N" if dy > 0 else "S", "fire": False}

    enemies = [e for e in state.get("enemies", [])
               if not e.get("fortress") and not e.get("ghost")]
    if not enemies:
        return {"move": "STAY", "fire": False}

    target = min(enemies, key=lambda e: e["distance"])
    if me.get("cooldown_ready", False) and target["distance"] < 320:
        return {"move": "STAY", "fire": True, "target_id": target["id"]}

    return {"move": "STAY", "fire": False}
```

## 6. Testing and review checklist

Before saving a strategy, check:

- Does the function return all three keys (`move`, `fire`, `target_id`) on every path?
- Is `fire` Boolean, and is `target_id` valid whenever it is used?
- Are ghosts excluded from ordinary targets?
- Is damage avoidance restricted to `solid` ghosts?
- Are fortress and ghost hazards excluded from rankings and player counts?
- Are bullets evaluated using closest approach, not just their current position?
- Does the strategy handle no enemies, no bullets, low HP, empty ammo, and a ghost-free state?
- Does it handle maps with walls, boundaries, and wall-contact damage?
- Are there no file, network, process, or thread side effects?

## 7. Prompt for generating a new strategy

Use this prompt when asking an AI to write or modify a strategy:

> Write a pure Python `decide(state)` for Tank Arena. Return `move`, `fire`, and `target_id` on every path. Use `state.get` for optional fields. Filter out `fortress` and `ghost` from attack targets. Ghosts are bullet-immune and only matter when `phase == "solid"`; move away from their `collision_range` instead of shooting them. Add bullet-dodging using predicted closest approach, wall and boundary avoidance, cooldown and line-of-sight checks, and a reachable nearest ordinary target. Include a short comment for each rule and a test checklist for empty enemies, no bullets, low HP, solid ghosts, and blocked shots.

When reviewing generated code, test it against a state containing two ordinary opponents, a fortress, one `solid` ghost, one hidden ghost, several bullets, and a wall. This catches most incorrect assumptions about the interface.
