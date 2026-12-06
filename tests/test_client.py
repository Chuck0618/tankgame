import unittest
from clients.mock import decide


def state():
    return {
        "me": {"id": "T1", "x": 100, "y": 100, "alive": True, "cooldown_ready": True},
        "enemies": [{"id": "T2", "x": 200, "y": 100, "alive": True, "distance": 100}],
        "bullets": [], "map_width": 960, "map_height": 600, "frame_id": 1,
    }


class ClientStrategyTests(unittest.TestCase):
    def test_code_mode_uses_code_as_main_strategy(self):
        source = '''def decide(state):
    return {"move": "STAY", "fire": False, "target_id": None}
'''
        result = decide(state(), strategy={"mode": "code", "code": source, "enabled": True, "fire": True})
        self.assertEqual(result["move"], "STAY")
        self.assertFalse(result["fire"])

    def test_tree_hold_position(self):
        result = decide(state(), strategy={"mode": "tree", "nodes": ["stay"], "enabled": True, "fire": True})
        self.assertEqual(result["move"], "STAY")

    def test_disabled_autopilot_uses_fallback(self):
        result = decide(state(), strategy={"mode": "tree", "nodes": ["chase"], "enabled": False})
        self.assertEqual(result, {"move": "STAY", "fire": False, "target_id": None})


if __name__ == "__main__":
    unittest.main()
