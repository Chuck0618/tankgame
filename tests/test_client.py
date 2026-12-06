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
        for path in sorted(Path('presets').glob('*.py')):
            with self.subTest(preset=path.name):
                result = run_strategy(state(), {"code": path.read_text(), "enabled": True, "fire": True})
                self.assertIn(result.get("move"), {"N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY"})

    def test_disabled_autopilot_uses_fallback(self):
        source = '''def decide(state):
    return {"move": "E", "fire": True, "target_id": "T2"}
'''
        result = run_strategy(state(), {"code": source, "enabled": False})
        self.assertEqual(result, {"move": "STAY", "fire": False, "target_id": None})


if __name__ == "__main__":
    unittest.main()
