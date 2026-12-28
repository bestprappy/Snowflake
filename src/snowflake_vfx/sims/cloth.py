"""Cloth: a grid of points held together by distances (XPBD with small steps)."""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..mesh import Mesh
from .base import Take, looped, simulation

STEPS = 480  # solver steps per second
SETTLE = 2.0  # seconds before the recording starts
GRAVITY = 32.0  # studs per second squared; Roblox's 196 looks frantic on cloth


def solve(width: float = 4.0, height: float = 5.0, segments: int = 14, duration: float = 2.0, fps: float = 15,
             pin: str = "top", wind: tuple[float, float, float] = (0.0, 0.0, 10.0), gusts: float = 0.6,
             stiffness: float = 0.5, body: bool = False, loop: bool = True, seed: int = 0) -> Take:
    """`pin` is the side that is held: top, left, corners or none. The cloth hangs from the origin along -Y."""
    rng = np.random.default_rng([seed, 11])
    cols = segments + 1
    rows = max(2, round(segments * height / width)) + 1
    u, v = np.meshgrid(np.linspace(0, 1, cols), np.linspace(0, 1, rows))
    left = 0.0 if pin == "left" else -width / 2
    x = np.stack([left + u * width, -v * height, 0.02 * np.sin(u * 9 + v * 5)], -1).reshape(-1, 3)
    index = np.arange(rows * cols).reshape(rows, cols)
    held = {"top": index[0], "left": index[:, 0], "corners": index[0, [0, -1]], "none": np.array([], int)}[pin]
    free = np.ones(len(x))
    free[held] = 0
    faces = np.concatenate([
        np.stack([index[:-1, :-1], index[1:, :-1], index[:-1, 1:]], -1).reshape(-1, 3),
        np.stack([index[:-1, 1:], index[1:, :-1], index[1:, 1:]], -1).reshape(-1, 3)])

    # Springs in groups that share no point, so that a whole group can be solved at once.
    groups = []
    softness = [(0.0, [(0, 1), (1, 0)]), (4e-4 * (1 - stiffness) + 1e-6, [(1, 1), (1, -1)]),
                (4e-2 * (1 - stiffness) ** 2 + 2e-4, [(0, 2), (2, 0)])]
    for soft, offsets in softness:
        for dy, dx in offsets:
            a = index[: rows - dy, max(0, -dx): cols - max(0, dx)]
            b = index[dy:, max(0, dx): cols - max(0, -dx)]
            line = np.arange(a.shape[0])[:, None] if dy else np.arange(a.shape[1])[None]
            step = (line // max(dy, dx if dy == 0 else dy)) % 2
            for part in (0, 1):
                chosen = np.broadcast_to(step == part, a.shape)
                if chosen.any():
                    i, j = a[chosen], b[chosen]
                    groups.append((i, j, np.linalg.norm(x[i] - x[j], axis=1), soft))

    speed = np.zeros_like(x)
    dt = 1 / STEPS
    area = width * height / len(x)
    push = np.array(wind, float)
    tones = [(rng.uniform(0.3, 2.2), rng.uniform(0, 6.28), rng.uniform(-1.6, 1.6, 2)) for _ in range(5)]
    frames = max(2, round(duration * fps))
    fade = max(2, frames // 3) if loop else 0
    start = SETTLE if pin != "none" else 0.0
    recorded = []
    step = 0
    while len(recorded) < frames + fade:
        time = step * dt
        if time >= start + len(recorded) / fps:
            recorded.append(x.copy())
        corners = x[faces]
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        wide = np.zeros_like(x)
        for k in range(3):
            np.add.at(wide, faces[:, k], normal)
        wide /= np.maximum(np.linalg.norm(wide, axis=1, keepdims=True), 1e-9)
        gust = sum(np.sin(f * time * 6.28 + p + u.ravel() * d[0] * 3 + v.ravel() * d[1] * 3) for f, p, d in tones) / 5
        air = push * (1 + gusts * 2.2 * gust)[:, None] - speed
        force = (air * wide).sum(1, keepdims=True) * wide * 3.0 + air * 0.35
        speed += dt * (force * min(area * 4, 1.0) + [0, -GRAVITY, 0]) * free[:, None]
        old = x
        x = x + speed * dt
        for i, j, rest, soft in groups:
            apart = x[i] - x[j]
            length = np.maximum(np.linalg.norm(apart, axis=1), 1e-9)
            weight = free[i] + free[j]
            fix = (length - rest) / np.maximum(weight + soft / dt**2 * 1e-3, 1e-9) * (weight > 0)
            move = apart * (fix / length)[:, None]
            x[i] -= move * free[i, None]
            x[j] += move * free[j, None]
        if body:
            _outside_box(x, free)
        speed = (x - old) / dt * (1 - 0.6 * dt)
        step += 1
    recorded = np.array(recorded)
    if loop:
        recorded = looped(recorded, frames)
    uvs = np.stack([u.ravel(), v.ravel()], 1)
    return Take(fps, loop, [Mesh(p, uvs, faces) for p in recorded[:frames]])


def _outside_box(x: np.ndarray, free: np.ndarray) -> None:
    """Keeps a cape behind the body it hangs from: a block of 2 x 4.2 studs whose back is the cape's plane."""
    inside = (np.abs(x[:, 0]) < 1.05) & (x[:, 1] > -4.2) & (x[:, 2] < 0) & (free > 0)
    x[inside, 2] = 0


FABRIC = {"texture": {"generator": "noise", "resolution": 256, "mask": "none", "scale": 1.6}, "brightness": 0.7}


@simulation("flag", "mesh", "A flag on a pole at its left side, blown by the wind", **FABRIC)
def flag(width: float = 5.5, height: float = 3.4, wind: float = 45.0, gusts: float = 0.6, stiffness: float = 0.5,
         segments: int = 16, loop: bool = True, seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """The pole stands at x = 0 and the flag hangs from y = 0 downward, along +X."""
    return solve(width, height, segments, seconds, fps, "left", (wind, 0.0, wind * 0.22), gusts, stiffness, False, loop, seed)


@simulation("cape", "mesh", "A cape that hangs from the shoulders and is blown away from the back", **FABRIC)
def cape(width: float = 2.4, height: float = 4.2, wind: float = 11.0, gusts: float = 0.8, stiffness: float = 0.4,
         segments: int = 12, loop: bool = True, seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """Attach it to the torso, 1 stud up and 0.55 back. The back of the body is kept free."""
    return solve(width, height, segments, seconds, fps, "top", (0.0, 0.0, wind), gusts, stiffness, True, loop, seed)


@simulation("curtain", "mesh", "Cloth that is held along its top edge or at its two upper corners", **FABRIC)
def curtain(width: float = 6.0, height: float = 5.0, wind: float = 9.0, gusts: float = 1.0, stiffness: float = 0.4,
            held: Literal["top", "corners"] = "top", segments: int = 16, loop: bool = True, seconds: float = 2.0,
            fps: float = 15, seed: int = 0) -> Take:
    return solve(width, height, segments, seconds, fps, held, (0.0, 0.0, wind), gusts, stiffness, False, loop, seed)
