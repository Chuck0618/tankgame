"""Dataset I/O compatibility for plain and gzip-compressed replay archives."""
import gzip
import json
import tempfile
import unittest
from pathlib import Path

from training.dataset import load_replay, replay_id


class ReplayDatasetIOTest(unittest.TestCase):
    def test_plain_and_gzip_roundtrip(self):
        replay = {"format": "tank-arena-replay-v1", "snapshots": [{"frame_id": 1}]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plain = root / "replay-123.json"
            compressed = root / "replay-456.json.gz"
            plain.write_text(json.dumps(replay), encoding="utf-8")
            with gzip.open(compressed, "wt", encoding="utf-8") as stream:
                json.dump(replay, stream)
            self.assertEqual(replay_id(plain), 123)
            self.assertEqual(replay_id(compressed), 456)
            self.assertEqual(load_replay(plain), replay)
            self.assertEqual(load_replay(compressed), replay)

    def test_invalid_names_are_rejected(self):
        for name in ("latest.json", "replay-abc.json", "other-123.json", "replay-123.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                replay_id(name)


if __name__ == "__main__":
    unittest.main()
