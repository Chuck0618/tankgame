"""Small set-input policy network shared by BC, PPO and deployment.

Layout: ego MLP plus per-entity MLPs over enemies/bullets/walls with masked mean+max
pooling, an optional stacked window of recent frames for bullet/ghost tracking, then a
shared trunk with move(9)/fire(2)/value(1) heads. Sized for CPU-only training and
<1 ms inference per frame, matching the 50 ms tick budget with margin.
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn

from training.features import (BULLET_DIM, ENEMY_DIM, MAX_BULLETS, MAX_ENEMIES, MAX_WALLS,
                               ME_DIM, OBS_DIM, WALL_DIM, WINDOW, WindowBuffer)

FEATURE_VERSION = "v2-window" if WINDOW > 1 else "v1"


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for width, nxt in zip(sizes, sizes[1:]):
        layers += [nn.Linear(width, nxt), nn.ReLU()]
    return nn.Sequential(*layers[:-1])


class TankNet(nn.Module):
    def __init__(self, hidden: int = 64, entity: int = 32, window: int = WINDOW):
        super().__init__()
        self.hidden, self.entity, self.window = hidden, entity, window
        self.me = mlp([ME_DIM, hidden, hidden])
        self.enemy = mlp([ENEMY_DIM, entity, hidden])
        self.bullet = mlp([BULLET_DIM, entity, hidden])
        self.wall = mlp([WALL_DIM, entity, hidden])
        self.frame_dim = hidden * 7
        self.trunk = mlp([self.frame_dim * window, hidden * 2, hidden * 2])
        self.move_head = nn.Linear(hidden * 2, 9)
        self.fire_head = nn.Linear(hidden * 2, 2)
        self.value_head = nn.Linear(hidden * 2, 1)

    @staticmethod
    def split(obs: torch.Tensor):
        offset = ME_DIM
        me = obs[:, :offset]
        enemies = obs[:, offset:offset + MAX_ENEMIES * ENEMY_DIM].view(-1, MAX_ENEMIES, ENEMY_DIM)
        offset += MAX_ENEMIES * ENEMY_DIM
        bullets = obs[:, offset:offset + MAX_BULLETS * BULLET_DIM].view(-1, MAX_BULLETS, BULLET_DIM)
        offset += MAX_BULLETS * BULLET_DIM
        walls = obs[:, offset:offset + MAX_WALLS * WALL_DIM].view(-1, MAX_WALLS, WALL_DIM)
        # Every group stores a "valid" marker in its final channel; padded slots are all-zero.
        return me, enemies, enemies[..., -1] > 0, bullets, bullets[..., -1] > 0, walls, walls[..., -1] > 0

    def _pool(self, net: nn.Module, items: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        embedded = net(items)
        kept = mask.unsqueeze(-1)
        mean = (embedded * kept).sum(1) / kept.sum(1).clamp(min=1.0)
        maximum = embedded.masked_fill(~mask.unsqueeze(-1), -1e4).max(1).values
        maximum = torch.where(mask.any(1, keepdim=True), maximum, torch.zeros_like(mean))
        return torch.cat([mean, maximum], dim=-1)

    def encode_frame(self, obs: torch.Tensor) -> torch.Tensor:
        me, enemies, enemy_mask, bullets, bullet_mask, walls, wall_mask = self.split(obs)
        return torch.cat([self.me(me),
                          self._pool(self.enemy, enemies, enemy_mask),
                          self._pool(self.bullet, bullets, bullet_mask),
                          self._pool(self.wall, walls, wall_mask)], dim=-1)

    def forward(self, obs: torch.Tensor):
        batch = obs.shape[0]
        frames = self.encode_frame(obs.reshape(-1, OBS_DIM))
        trunk = self.trunk(frames.view(batch, self.frame_dim * self.window))
        return self.move_head(trunk), self.fire_head(trunk), self.value_head(trunk).squeeze(-1)


def load_policy(checkpoint_path: str):
    """Rebuild TankNet from a checkpoint and return a state->action policy (windowed ok)."""
    bundle = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    net = TankNet(hidden=bundle.get("hidden", 64), entity=bundle.get("entity", 32),
                  window=bundle.get("window", 1))
    net.load_state_dict(bundle["model"])
    net.eval()
    from training.features import MOVES, fire_target

    buffer = WindowBuffer(net.window)

    def policy(state: dict) -> dict:
        obs = torch.from_numpy(buffer.push(state)[None, :])
        with torch.no_grad():
            move_logits, fire_logits, _ = net(obs)
        fire = bool(int(fire_logits.argmax(-1)) == 1)
        return {"move": MOVES[int(move_logits.argmax(-1))], "fire": fire,
                "target_id": fire_target(state) if fire else None}

    return net, policy
