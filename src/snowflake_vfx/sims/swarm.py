"""Many small things that move together: storms, flocks, galaxies, leaves and sparks."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..mesh import Mesh
from .base import Take, looped, simulation, steady

SPARKLE: dict[str, Any] = {"texture": {"generator": "glow", "resolution": 64}, "brightness": 4.0}


def _take(fps: float, loop: bool, where: np.ndarray, size: np.ndarray, meshes: list[Mesh] | None = None,
          turned: np.ndarray | None = None) -> Take:
    frames, n = where.shape[:2]
    q = np.tile([0.0, 0, 0, 1], (frames, n, 1)) if turned is None else steady(turned)
    return Take(fps, loop, meshes or [], np.concatenate([where, q, np.broadcast_to(size, (frames, n))[..., None]], -1))


def _swell(age: np.ndarray, start: float = 0.12, end: float = 0.3) -> np.ndarray:
    """Grows a thing at the beginning of its life and shrinks it at the end. Never quite 0, so it is not left out."""
    return np.clip(np.minimum(age / start, (1 - age) / end), 0.004, 1)


def _spinning(axis: np.ndarray, angle: np.ndarray) -> np.ndarray:
    half = angle / 2
    return np.concatenate([axis * np.sin(half)[..., None], np.cos(half)[..., None]], -1)


@simulation("tornado", "points", "Dust that is pulled around and up in a funnel", **{
    **SPARKLE, "texture": {"generator": "smoke", "resolution": 128}, "brightness": 1.0,
    "palette": {"primary": "#8E8A84", "secondary": "#C4BEB4", "core": "#E8E3DA", "shadow": "#37342F"},
    "animation": {"opacity": [[0, 0.55], [1, 0.55]]}})
def tornado(height: float = 14.0, radius: float = 4.5, foot: float = 0.7, count: int = 130, size: float = 2.2,
            turns: float = 3.0, sway: float = 0.8, seconds: float = 3.0, fps: float = 12, seed: int = 0) -> Take:
    """`foot` is the radius at the ground and `turns` how often dust goes around while it rises."""
    rng = np.random.default_rng([seed, 51])
    frames = max(2, round(seconds * fps))
    t = np.arange(frames)[:, None] / frames
    age = (rng.random(count) + t) % 1
    y = age ** 0.9
    wide = foot + (radius - foot) * y**1.7
    r = wide * (0.80 + 0.35 * rng.random(count)) + 0.6 * np.exp(-y * 9) * radius * 0.6
    a = rng.random(count) * 2 * np.pi + age * 2 * np.pi * turns * (0.8 + 0.4 * rng.random(count))
    bend = np.stack([np.sin(2 * np.pi * (t + y * 0.7)), np.cos(2 * np.pi * (t + y * 0.5))], -1) * sway * y[..., None] ** 1.2
    where = np.stack([np.sin(a) * r + bend[..., 0], y * height, np.cos(a) * r + bend[..., 1]], -1)
    return _take(fps, True, where, size * (0.5 + 0.9 * y) * (0.7 + 0.6 * rng.random(count)) * _swell(age))


@simulation("swarm", "points", "A flock that flies around a point; each one follows its neighbors", **SPARKLE)
def swarm(count: int = 110, radius: float = 3.0, speed: float = 8.0, size: float = 0.5, together: float = 1.0,
          loop: bool = True, seconds: float = 4.0, fps: float = 15, seed: int = 0) -> Take:
    """`together` is how strongly they keep to their neighbors."""
    rng = np.random.default_rng([seed, 52])
    x, v = rng.normal(0, radius * 0.5, (count, 3)), rng.normal(0, speed * 0.6, (count, 3))
    frames, dt = max(2, round(seconds * fps)), 1 / 60
    extra = frames // 3 if loop else 0
    seen, time = [], -2.0
    while len(seen) < frames + extra:
        if time >= len(seen) / fps - 1e-9:
            seen.append(x.copy())
        apart = x[:, None] - x[None]
        far = np.maximum(np.linalg.norm(apart, axis=2), 1e-6)
        near = np.exp(-((far / (radius * 0.45)) ** 2))
        np.fill_diagonal(near, 0)
        total = np.maximum(near.sum(1, keepdims=True), 1e-6)
        middle, heading = near @ x / total, near @ v / total
        keep_off = (apart / far[..., None] ** 2 * (far < radius * 0.22)[..., None]).sum(1)
        home = -x * np.maximum(np.linalg.norm(x, axis=1, keepdims=True) / radius - 0.6, 0) * 30
        aim = radius * 0.5 * np.array([np.sin(time * 1.7), 0.6 * np.sin(time * 2.3), np.cos(time * 1.3)])
        v = v + dt * (together * (5 * (middle - x) + 3.5 * (heading - v)) + 9 * keep_off + home + 4 * (aim - x)
                      + rng.normal(0, speed * 2.5, v.shape))
        pace = np.linalg.norm(v, axis=1, keepdims=True)
        v *= np.clip(pace, speed * 0.6, speed * 1.3) / np.maximum(pace, 1e-6)
        x = x + v * dt
        time += dt
    where = np.array(seen)
    return _take(fps, loop, looped(where, frames) if loop else where, size * rng.uniform(0.6, 1.3, count))


@simulation("galaxy", "points", "A disc of stars with spiral arms; the inside turns faster", **SPARKLE)
def galaxy(radius: float = 6.0, arms: int = 2, count: int = 220, size: float = 0.32, thickness: float = 0.5,
           wound: float = 2.6, turns: float = 1.0, seconds: float = 6.0, fps: float = 8, seed: int = 0) -> Take:
    """`wound` is how far the arms are wound up and `turns` how often the outside goes around in one loop."""
    rng = np.random.default_rng([seed, 53])
    frames = max(2, round(seconds * fps))
    share = rng.random(count) ** 0.75
    core = rng.random(count) < 0.25
    share = np.where(core, share * 0.22, 0.12 + 0.88 * share)
    # Whole rounds for every star, more of them near the middle, so that the loop closes.
    whole = np.maximum(1, np.round(max(turns, 1) * (1 + 2.2 * (1 - share) ** 3)))
    arm = rng.integers(0, arms, count) / arms * 2 * np.pi + rng.normal(0, 0.24, count) * (1.4 - share)
    a0 = np.where(core, rng.random(count) * 2 * np.pi, arm - wound * np.log(share + 0.2))
    t = np.arange(frames)[:, None] / frames
    a = a0 + 2 * np.pi * whole * t
    # Stars that turn at another speed would leave their arm, so they fade while they are between two arms.
    drift = np.where(whole > max(turns, 1), 0.55 + 0.45 * np.cos(2 * np.pi * t * (whole - max(turns, 1))), 1.0)
    y = rng.normal(0, thickness / 2, count) * (1.3 - share) + 0.12 * thickness * np.sin(2 * np.pi * (t + share))
    where = np.stack([np.sin(a) * share * radius, y, np.cos(a) * share * radius], -1)
    bright = rng.uniform(0.5, 1.5, count) * np.where(core, 1.6, 1.0)
    return _take(fps, True, where, np.maximum(size * bright * drift, 0.01))


def _leaf() -> Mesh:
    # Bent along the middle, so it catches the light on both halves.
    x = np.linspace(-0.5, 0.5, 5)
    top = np.stack([x, 0.22 * np.abs(x), np.full(5, -0.5)], 1)
    low = top * [1, 1, -1]
    vertices = np.concatenate([top, low])
    uv = np.stack([np.tile(x + 0.5, 2), np.repeat([0.0, 1.0], 5)], 1)
    faces = [f for i in range(4) for f in ([i, i + 5, i + 1], [i + 1, i + 5, i + 6])]
    return Mesh(vertices, uv, np.array(faces))


LEAF = {"texture": {"generator": "leaf", "resolution": 128}, "brightness": 0.9,
        "palette": {"primary": "#D9531E", "secondary": "#F2A03D", "core": "#FFE08A", "shadow": "#5C1A08"}}


@simulation("leaves", "pieces", "Leaves or petals that flutter down", **LEAF)
def leaves(area: float = 10.0, height: float = 9.0, count: int = 36, size: float = 0.8, wind: float = 1.5,
           speed: float = 3.0, loop: bool = True, seconds: float = 4.0, fps: float = 12, seed: int = 0) -> Take:
    """They fall from `height` to y = 0. `wind` is how far they drift along +X."""
    rng = np.random.default_rng([seed, 54])
    frames = max(2, round(seconds * fps))
    t = np.arange(frames)[:, None] / fps
    lasts = height / speed * rng.uniform(0.8, 1.25, count)
    born = rng.random(count) * seconds
    if loop:
        lasts = np.minimum(lasts, seconds)
        since = (t - born) % seconds
    else:
        since = t - born * 0.5
    age = np.clip(since / lasts, 0, 1)
    beat, start = rng.uniform(0.5, 0.9, count), rng.uniform(0, 6.28, count)
    swing = np.sin(2 * np.pi * beat * since + start)
    heading = rng.uniform(0, 2 * np.pi, count)
    wide = rng.uniform(0.5, 1.3, count)
    # A leaf slides sideways while it tips over, and drops fastest between two slides.
    x = rng.uniform(-0.5, 0.5, count) * area + np.sin(heading) * swing * wide + wind * speed * since * 0.3
    z = rng.uniform(-0.5, 0.5, count) * area + np.cos(heading) * swing * wide
    y = height * (1 - age) + 0.25 * wide * np.cos(4 * np.pi * beat * since + 2 * start)
    axis = np.stack([np.cos(heading), 0 * heading, -np.sin(heading)], 1)
    tip = _spinning(np.broadcast_to(axis, (frames, count, 3)), swing * 0.9)
    turn = _spinning(np.broadcast_to([0.0, 1, 0], (frames, count, 3)), heading + since * rng.uniform(-2, 2, count))
    ax, ay, az, aw = np.moveaxis(tip, -1, 0)
    bx, by, bz, bw = np.moveaxis(turn, -1, 0)
    q = np.stack([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                  aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz], -1)
    there = _swell(age, 0.06, 0.08) * ((since >= 0) & (since <= lasts))
    where = np.stack([x, np.maximum(y, 0.05), z], -1)
    # What starts over from the top must not be seen flying back up.
    return _take(fps, loop, where, size * rng.uniform(0.7, 1.3, count) * np.where(there > 0.02, there, 0), [_leaf()], q)


@simulation("fireworks", "points", "A rocket that bursts into sparks which slow down and fall", **SPARKLE)
def fireworks(height: float = 14.0, radius: float = 7.0, count: int = 300, size: float = 0.75, rings: int = 0,
              tails: int = 3, gravity: float = 9.0, seconds: float = 2.4, fps: float = 15, seed: int = 0) -> Take:
    """`rings` 0 is a ball of sparks, more rings are flat circles. Every spark draws `tails` fading ones behind it."""
    rng = np.random.default_rng([seed, 55])
    lead = max(1, count // (tails + 1))
    if rings:
        a = np.arange(lead) / lead * 2 * np.pi * rings
        which = np.arange(lead) * rings // lead
        way = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
        for k in range(rings):
            turn = np.linalg.qr(rng.normal(size=(3, 3)))[0]
            way[which == k] = way[which == k] @ turn.T
        ball = rng.normal(size=(lead, 3))
        way = np.where((np.arange(lead) % 3 == 0)[:, None], ball / np.linalg.norm(ball, axis=1, keepdims=True) * 0.75, way)
    else:
        way = rng.normal(size=(lead, 3))
        way /= np.linalg.norm(way, axis=1, keepdims=True)
    way = way * rng.uniform(0.88, 1.05, (lead, 1))
    frames, fuse, drag = max(2, round(seconds * fps)), 0.28 * seconds, 2.6
    where, sizes = [], []
    for f in range(frames):
        time = f / fps
        row, small = [], []
        for k in range(tails + 1):
            t = time - k * 0.035
            up = np.clip(t / fuse, 0, 1)
            burst = max(t - fuse, 0)
            spread = way * radius * (1 - np.exp(-drag * burst))
            fall = -0.5 * gravity * burst**2 / (1 + 0.6 * burst)
            rocket = [0.25 * np.sin(up * 9), height * (1 - (1 - up) ** 2), 0]
            row.append(rocket + spread + [0, fall, 0])
            age = np.clip(burst / (seconds - fuse), 0, 1)
            fade = np.where(burst > 0, (1 - age) ** 0.7, 0.55) * 0.78**k
            twinkle = 1 + 0.5 * np.sin(f * 2.4 + np.arange(lead) * 2.1) * (age > 0.45)
            # Before the burst, one spark per tail is enough.
            small.append(np.where((burst > 0) | (np.arange(lead) == 0), fade * twinkle * (1.8 if burst == 0 else 1), 0) * (t >= 0))
        where.append(np.concatenate(row))
        sizes.append(np.concatenate(small))
    return _take(fps, False, np.array(where), size * np.array(sizes))


@simulation("absorb", "points", "Light from all around that spirals into one point", **SPARKLE)
def absorb(radius: float = 6.0, count: int = 120, size: float = 0.4, turns: float = 1.2, flat: float = 0.4,
           loop: bool = True, seconds: float = 1.6, fps: float = 15, seed: int = 0) -> Take:
    """`flat` 0 comes from a ball around the point, 1 from a flat disc."""
    rng = np.random.default_rng([seed, 56])
    frames = max(2, round(seconds * fps))
    way = rng.normal(size=(count, 3)) * [1, 1 - flat, 1]
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    t = np.arange(frames)[:, None] / frames
    age = (rng.random(count) + t) % 1 if loop else np.clip(t * 1.5 - rng.random(count) * 0.5, 0, 1)
    r = radius * rng.uniform(0.7, 1.0, count) * (1 - age**2.2)
    a = np.arctan2(way[:, 0], way[:, 2]) + 2 * np.pi * turns * age**2.5
    side = np.hypot(way[:, 0], way[:, 2])
    where = np.stack([np.sin(a) * side * r, way[:, 1] * r, np.cos(a) * side * r], -1)
    return _take(fps, loop, where, size * rng.uniform(0.6, 1.4, count) * _swell(age, 0.25, 0.08))


@simulation("vortex_ring", "points", "A smoke ring that rolls while it flies forward", **{
    **SPARKLE, "texture": {"generator": "smoke", "resolution": 128}, "brightness": 1.3,
    "animation": {"opacity": [[0, 0], [0.1, 0.7], [0.7, 0.5], [1, 0]]}})
def vortex_ring(radius: float = 2.2, tube: float = 0.55, count: int = 110, size: float = 1.1, distance: float = 14.0,
                rolls: float = 3.0, grow: float = 0.5, seconds: float = 1.6, fps: float = 15, seed: int = 0) -> Take:
    """Flies toward -Z."""
    rng = np.random.default_rng([seed, 57])
    frames = max(2, round(seconds * fps))
    t = np.arange(frames)[:, None] / (frames - 1)
    a, b = rng.random(count) * 2 * np.pi, rng.random(count) * 2 * np.pi
    r = radius * (1 + grow * t) * (1 + 0.05 * np.sin(5 * a + 6 * t))
    thin = tube * (0.6 + 0.6 * rng.random(count)) * (1 + 0.8 * t)
    roll = b + 2 * np.pi * rolls * t
    out = r + thin * np.cos(roll)
    z = -distance * (1 - np.exp(-1.6 * t)) / (1 - np.exp(-1.6)) + thin * np.sin(roll)
    where = np.stack([np.cos(a) * out, np.sin(a) * out, z], -1)
    return _take(fps, False, where, size * (0.7 + 0.6 * t) * rng.uniform(0.7, 1.3, count))


@simulation("magnet", "points", "Particles that run along the field lines between two poles", **SPARKLE)
def magnet(length: float = 5.0, bow: float = 3.0, lines: int = 12, count: int = 150, size: float = 0.35,
           seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """The poles stand `length` apart on the Y axis, the lower one at y = 0."""
    rng = np.random.default_rng([seed, 58])
    frames = max(2, round(seconds * fps))
    t = np.arange(frames)[:, None] / frames
    line = rng.integers(0, lines, count)
    around, reach = line / lines * 2 * np.pi, bow * (0.35 + 0.65 * ((line * 7) % 5) / 4)
    along = (rng.random(count) + t) % 1
    angle = np.pi * along
    out = reach * np.sin(angle) ** 1.4
    y = length / 2 - np.cos(angle) * (length / 2 + reach * 0.28 * np.abs(np.cos(angle)) * np.sin(angle) * 2)
    where = np.stack([np.sin(around) * out, y, np.cos(around) * out], -1)
    return _take(fps, True, where, size * rng.uniform(0.6, 1.3, count) * _swell(along, 0.08, 0.08))
