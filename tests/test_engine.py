import unittest

from arena.engine import Bullet, Engine, GameConfig, Wall


def action(engine, tank, move="STAY", fire=False, target=None):
    return {tank.id: {"frame_id": engine.frame_id, "action": {
        "move": move, "fire": fire, "target_id": target}}}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(GameConfig(tick_ms=100, match_seconds=20), names=("A", "B"))
        self.engine.status = "running"

    def test_diagonal_speed_is_normalized(self):
        self.engine.walls = []
        tank = self.engine.tanks[0]
        x, y = tank.x, tank.y
        self.engine.step(action(self.engine, tank, "NE"))
        distance = ((tank.x - x) ** 2 + (tank.y - y) ** 2) ** 0.5
        self.assertAlmostEqual(distance, self.engine.config.tank_speed * 0.1)

    def test_wall_slide_uses_free_component(self):
        tank = self.engine.tanks[0]
        tank.x, tank.y = 80, 100
        self.engine.walls = [Wall(100, 0, 20, 600)]
        y = tank.y
        self.engine.step(action(self.engine, tank, "NE"))
        self.assertEqual(tank.x, 80)
        self.assertLess(tank.y, y)

    def test_old_frame_action_is_ignored(self):
        tank = self.engine.tanks[0]
        x, y = tank.x, tank.y
        self.engine.step({tank.id: {"frame_id": self.engine.frame_id - 1,
                                    "action": {"move": "E", "fire": False}}})
        self.assertEqual((tank.x, tank.y), (x, y))

    def test_fast_bullet_cannot_tunnel_through_wall(self):
        self.engine.config.bullet_speed = 2000
        first, second = self.engine.tanks
        first.x, first.y = 50, 100
        second.x, second.y = 200, 100
        self.engine.walls = [Wall(100, 0, 10, 600)]
        self.engine.step(action(self.engine, first, fire=True, target=second.id))
        self.assertEqual(self.engine.bullets, [])
        self.assertTrue(any(event["type"] == "WALL_HIT" for event in self.engine.events))

    def test_tank_collision_destroys_both(self):
        first, second = self.engine.tanks
        first.x, first.y = 100, 100
        second.x, second.y = 115, 100
        self.engine.step({})
        self.assertFalse(first.alive)
        self.assertFalse(second.alive)
        self.assertEqual(self.engine.status, "ended")

    def test_dead_target_and_cooldown_prevent_fire(self):
        first, second = self.engine.tanks
        second.alive = False
        self.engine.step(action(self.engine, first, fire=True, target=second.id))
        self.assertEqual(len(self.engine.bullets), 0)
        second.alive = True
        first.cooldown = 1
        self.engine.step(action(self.engine, first, fire=True, target=second.id))
        self.assertEqual(len(self.engine.bullets), 0)

    def test_replay_contains_settled_snapshots(self):
        self.engine.step({})
        self.assertEqual(len(self.engine.replay()["snapshots"]), 1)
        self.assertEqual(self.engine.replay()["format"], "tank-arena-replay-v1")


if __name__ == "__main__":
    unittest.main()
