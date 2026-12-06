#include "presets.hpp"

namespace arena {
static const std::string COMMON = R"PY(import math

def living_enemies(state):
    return [e for e in state.get("enemies", []) if e.get("alive")]

def nearest(state):
    enemies = living_enemies(state)
    return min(enemies, key=lambda e: e.get("distance", float("inf"))) if enemies else None

def toward(me, point):
    dx, dy = point["x"] - me["x"], point["y"] - me["y"]
    ns = "N" if dy < 0 else "S"
    ew = "E" if dx > 0 else "W"
    if abs(dx) > abs(dy) * 2.2:
        return ew
    if abs(dy) > abs(dx) * 2.2:
        return ns
    return ns + ew

def away(me, target):
    return toward(me, {"x": me["x"] - (target["x"] - me["x"]),
                       "y": me["y"] - (target["y"] - me["y"])})

def result(me, target, move):
    return {"move": move, "fire": bool(me.get("cooldown_ready")) and target is not None,
            "target_id": target["id"] if target else None}

def dodge(state):
    me = state["me"]
    for bullet in state.get("bullets", []):
        rx, ry = me["x"] - bullet["x"], me["y"] - bullet["y"]
        vx, vy = bullet["vx"], bullet["vy"]
        speed2 = vx * vx + vy * vy
        if speed2 <= 0:
            continue
        t = (rx * vx + ry * vy) / speed2
        if not 0 <= t <= 0.7:
            continue
        cx, cy = bullet["x"] + vx * t, bullet["y"] + vy * t
        if math.hypot(me["x"] - cx, me["y"] - cy) < 65:
            return toward(me, {"x": me["x"] - vy, "y": me["y"] + vx})
    return None
)PY";

static const std::string HUNTER = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    return result(me, target, toward(me, target))
)PY";

static const std::string DODGER = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    evasive = dodge(state)
    return result(me, target, evasive or toward(me, target))
)PY";

static const std::string HIT_AND_RUN = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    evasive = dodge(state)
    if evasive:
        return result(me, target, evasive)
    if target.get("distance", 9999) < 230:
        move = away(me, target)
    else:
        move = toward(me, target)
    return result(me, target, move)
)PY";

static const std::string ORBIT = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    tangent = {"x": me["x"] - dy, "y": me["y"] + dx}
    return result(me, target, toward(me, tangent))
)PY";

static const std::string RANDOM = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    choices = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY"]
    move = choices[(state.get("frame_id", 0) // 18) % len(choices)]
    return result(me, target, move)
)PY";

static const std::string SENTINEL = COMMON + R"PY(
def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    return result(me, target, "STAY")
)PY";

json strategy_presets() {
    return json::array({
        {{"id", "hunter"}, {"label", "Aggressive Hunter"}, {"description", "Chase the nearest enemy and fire whenever ready."}, {"code", HUNTER}},
        {{"id", "dodger"}, {"label", "Bullet Dodger"}, {"description", "Prioritize closest-approach bullet evasion, then chase."}, {"code", DODGER}},
        {{"id", "hit-and-run"}, {"label", "Hit and Run"}, {"description", "Retreat when close, advance when safe, and dodge bullets."}, {"code", HIT_AND_RUN}},
        {{"id", "orbit"}, {"label", "Orbit Sniper"}, {"description", "Circle the nearest target while maintaining fire."}, {"code", ORBIT}},
        {{"id", "random"}, {"label", "Random Explorer"}, {"description", "Change direction periodically while targeting enemies."}, {"code", RANDOM}},
        {{"id", "sentinel"}, {"label", "Sentinel"}, {"description", "Hold the spawn position and fire at the nearest enemy."}, {"code", SENTINEL}},
    });
}

std::string preset_code(const std::string &id) {
    for (const auto &preset : strategy_presets()) {
        if (preset["id"] == id) return preset["code"];
    }
    return "";
}
}
