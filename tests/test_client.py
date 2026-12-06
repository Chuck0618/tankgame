import unittest
from pathlib import Path
from clients.mock import run_strategy


def state():
    return {
        "me": {"id": "T1", "x": 100, "y": 100, "alive": True, "cooldown_ready": True},
        "enemies": [{"id": "T2", "x": 200, "y": 100, "alive": True, "distance": 100}],
        "bullets": [], "map_width": 960, "map_height": 600, "frame_id": 1,
    }


class ClientCodeTests(unittest.TestCase):
    def test_python_code_is_the_main_strategy(self):
        source = '''def decide(state):
    return {"move": "STAY", "fire": False, "target_id": None}
'''
        result = run_strategy(state(), {"code": source, "enabled": True, "fire": True})
        self.assertEqual(result["move"], "STAY")
        self.assertFalse(result["fire"])

    def test_fire_switch_is_respected(self):
        source = '''def decide(state):
    return {"move": "STAY", "fire": True, "target_id": "T2"}
'''
        result = run_strategy(state(), {"code": source, "enabled": True, "fire": False})
        self.assertFalse(result["fire"])

    def test_all_preset_files_execute(self):
        paths = sorted(Path('presets').glob('*.py'))
        self.assertEqual(len(paths), 16)
        offensive = {'hunter.py', 'brawler.py', 'berserker.py', 'avenger.py'}
        for path in paths:
            with self.subTest(preset=path.name):
                source = path.read_text()
                result = run_strategy(state(), {"code": source, "enabled": True, "fire": True})
                self.assertIn(result.get("move"), {"N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY"})
                self.assertEqual(result.get("target_id"), "T2")
                with_fortress = state()
                with_fortress["enemies"] = [
                    {"id": "FORT", "x": 130, "y": 100, "alive": True,
                     "distance": 30, "fortress": True, "kills": 99, "hp": 10000},
                    {"id": "T2", "x": 400, "y": 100, "alive": True,
                     "distance": 300, "fortress": False, "kills": 0, "hp": 100},
                ]
                targeted = run_strategy(with_fortress, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(targeted["target_id"], "T2")
                only_fortress = state()
                only_fortress["enemies"] = [with_fortress["enemies"][0]]
                safe = run_strategy(only_fortress, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(safe, {"move": "W", "fire": False, "target_id": None})
                distant_fortress = state()
                distant_fortress["enemies"] = [dict(with_fortress["enemies"][0], x=400, y=400, distance=424)]
                distant = run_strategy(distant_fortress, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(distant, {"move": "STAY", "fire": False, "target_id": None})
                incoming = state()
                incoming["bullets"] = [{"id": 1, "x": 50, "y": 100, "vx": 200,
                                        "vy": 0, "owner_id": "FORT", "ignore_walls": True}]
                dodged = run_strategy(incoming, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(dodged["move"], "S")  # Perpendicular escape from the eastbound round.
                empty = state(); empty["enemies"] = []
                safe = run_strategy(empty, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(safe, {"move": "STAY", "fire": False, "target_id": None})
                dead = state(); dead["me"]["alive"] = False
                safe = run_strategy(dead, {"code": source, "enabled": True, "fire": True})
                self.assertFalse(safe["fire"])

                if path.name in offensive:
                    clear = state()
                    clear["me"].update(x=100, y=100, wall_touching=False)
                    clear["walls"] = []
                    damage_only = state()
                    damage_only["me"].update(x=100, y=100, wall_touching=True)
                    damage_only["walls"] = []
                    self.assertEqual(
                        run_strategy(damage_only, {"code": source, "enabled": True, "fire": True}),
                        run_strategy(clear, {"code": source, "enabled": True, "fire": True}))
                    normal = run_strategy(clear, {"code": source, "enabled": True, "fire": True})
                    self.assertTrue(normal["fire"])
                    blocked = state()
                    blocked["me"].update(x=100, y=100, wall_touching=False)
                    blocked["walls"] = [{"x": 140, "y": 50, "w": 20, "h": 100}]
                    repositioned = run_strategy(blocked, {"code": source, "enabled": True, "fire": True})
                    self.assertFalse(repositioned["fire"])
                    self.assertNotEqual(repositioned["move"], "STAY")
                    continue

                # Tactical styles leave only after the actual damage warning activates.
                hazard = state()
                hazard["me"].update(x=100, y=100, wall_touching=True)
                hazard["walls"] = [{"x": 115, "y": 0, "w": 20, "h": 600}]
                avoided = run_strategy(hazard, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(avoided["move"], "W")

                # With no active warning, identical nearby geometry must not repel tanks.
                clear = state()
                clear["me"].update(x=100, y=100, wall_touching=False)
                clear["walls"] = []
                nearby = state()
                nearby["me"].update(x=100, y=100, wall_touching=False)
                nearby["walls"] = [{"x": 60, "y": 120, "w": 20, "h": 20}]
                normal = run_strategy(clear, {"code": source, "enabled": True, "fire": True})
                near_wall = run_strategy(nearby, {"code": source, "enabled": True, "fire": True})
                self.assertEqual(near_wall, normal)

    def test_conservative_budgets_and_spends_late_reserve(self):
        source = Path('presets/conservative.py').read_text()
        def scenario(frame, time_left, ammo, walls=None):
            return {"me": {"id": "T1", "x": 100, "y": 100, "alive": True,
                           "cooldown_ready": True, "ammo": ammo},
                    "enemies": [{"id": "T2", "x": 200, "y": 100, "alive": True,
                                 "distance": 100, "hp": 100}],
                    "bullets": [], "walls": walls or [], "map_width": 960,
                    "map_height": 600, "frame_id": frame, "time_left": time_left}
        strategy = {"code": source, "enabled": True, "fire": True}
        self.assertTrue(run_strategy(scenario(60, 90, 30), strategy)["fire"])
        self.assertFalse(run_strategy(scenario(61, 90, 30), strategy)["fire"])
        self.assertTrue(run_strategy(scenario(1, 5, 4), strategy)["fire"])
        blocked = run_strategy(scenario(60, 90, 30, [{"x": 140, "y": 50, "w": 20, "h": 100}]), strategy)
        self.assertFalse(blocked["fire"])
        self.assertNotEqual(blocked["move"], "STAY")
        self.assertFalse(run_strategy(scenario(60, 90, 0), strategy)["fire"])

    def test_disabled_autopilot_uses_fallback(self):
        source = '''def decide(state):
    return {"move": "E", "fire": True, "target_id": "T2"}
'''
        result = run_strategy(state(), {"code": source, "enabled": False})
        self.assertEqual(result, {"move": "STAY", "fire": False, "target_id": None})


if __name__ == "__main__":
    unittest.main()
