"""Things that grow: vines, trees of lightning and crystals."""

from __future__ import annotations

import numpy as np

from ..mesh import Mesh, crystal, merge
from .base import Take, simulation

VINE = {"texture": {"generator": "bark", "resolution": 256}, "brightness": 1.2,
        "palette": {"primary": "#3F7A2E", "secondary": "#86C255", "core": "#D8F5A8", "shadow": "#15300F"}}
BOLT = {"texture": {"generator": "gradient", "resolution": 32, "mask": "none"}, "brightness": 5.0,
        "palette": {"primary": "#6FA8FF", "secondary": "#CFE4FF", "core": "#FFFFFF", "shadow": "#3C5BFF"}}
GEM = {"texture": {"generator": "crystal", "resolution": 256}, "brightness": 1.5}


def _tube(points: np.ndarray, radius: np.ndarray, sides: int, start: float = 0.0) -> Mesh:
    """A tube along a line that gets thinner as `radius` says. v runs along it, u around it."""
    along = np.gradient(points, axis=0)
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
    side = np.cross(along[0], [0.0, 1, 0] if abs(along[0][1]) < 0.9 else [1.0, 0, 0])
    rows = []
    for p, d, r in zip(points, along, radius):
        side = side - d * (side @ d)
        side /= max(np.linalg.norm(side), 1e-9)
        up = np.cross(d, side)
        a = np.linspace(0, 2 * np.pi, sides + 1)[:, None]
        rows.append(p + r * (np.cos(a) * side + np.sin(a) * up))
    n = len(points)
    i = np.arange(n * (sides + 1)).reshape(n, sides + 1)
    a, b, c, d = i[:-1, :-1], i[1:, :-1], i[:-1, 1:], i[1:, 1:]
    faces = np.concatenate([np.stack([a, c, b], -1).reshape(-1, 3), np.stack([c, d, b], -1).reshape(-1, 3)])
    far = start + np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    uv = np.stack([np.tile(np.linspace(0, 1, sides + 1), n), np.repeat(np.abs((far * 0.35) % 2 - 1), sides + 1)], 1)
    return Mesh(np.concatenate(rows), uv, faces)


def _smooth(line: np.ndarray, times: int = 2) -> np.ndarray:
    for _ in range(times):
        line = np.concatenate([line[:1], 0.25 * line[:-2] + 0.5 * line[1:-1] + 0.25 * line[2:], line[-1:]])
    return line


@simulation("vines", "mesh", "Vines or roots that branch and grow toward free space", **VINE)
def vines(height: float = 6.0, radius: float = 2.6, thickness: float = 0.32, branches: int = 14, stems: int = 3, twist: float = 1.0,
          thorns: float = 0.45, seconds: float = 1.8, fps: float = 15, seed: int = 0) -> Take:
    """They climb around an upright cylinder, for example a character or a pillar. `thorns` is their length, 0 for none."""
    rng = np.random.default_rng([seed, 61])
    lines: list[tuple[np.ndarray, float, float]] = []  # points, when it starts (0..1), thickness
    n = 26
    for k in range(stems):
        t = np.linspace(0, 1, n)
        a = k / stems * 2 * np.pi + rng.uniform(-0.3, 0.3) + t * twist * 2 * np.pi * rng.uniform(0.7, 1.1)
        r = radius * (1 + 0.35 * np.exp(-t * 6) - 0.25 * t) + np.cumsum(rng.normal(0, 0.05, n))
        y = height * t**1.1 * rng.uniform(0.85, 1.05)
        line = np.stack([np.sin(a) * r, y, np.cos(a) * r], 1) + rng.normal(0, 0.10, (n, 3)) * [1, 0.4, 1]
        lines.append((_smooth(line), 0.12 * k / stems, thickness))
    # Free points around the cylinder pull at the nearest vine, which sends a branch there (space colonization).
    free = np.stack([rng.uniform(0, 2 * np.pi, 400), rng.uniform(0.08, 1.05, 400) * height], 1)
    free = np.stack([np.sin(free[:, 0]) * radius * 1.12, free[:, 1], np.cos(free[:, 0]) * radius * 1.12], 1)
    for _ in range(branches):
        taken = np.concatenate([line for line, _, _ in lines])
        far = np.linalg.norm(free[:, None] - taken[None], axis=2)
        goal = free[far.min(1).argmax()]
        best = min(range(len(lines)), key=lambda i: np.linalg.norm(lines[i][0] - goal, axis=1).min())
        parent, begin, wide = lines[best]
        at = int(np.clip(np.linalg.norm(parent - goal, axis=1).argmin(), 2, len(parent) - 3))
        t = np.linspace(0, 1, 11)[:, None]
        way = parent[at + 1] - parent[at - 1]
        way = way / max(np.linalg.norm(way), 1e-9) * np.linalg.norm(goal - parent[at]) * 0.5
        line = (1 - t) ** 2 * parent[at] + 2 * t * (1 - t) * (parent[at] + way) + t**2 * goal
        curl = goal + np.array([np.sin(6 * t[:, 0]), np.cos(6 * t[:, 0]), 0 * t[:, 0]]).T * 0.25
        line = np.where(t > 0.8, line * 0.6 + curl * 0.4, line)
        lines.append((_smooth(line + rng.normal(0, 0.04, line.shape), 1), begin + at / len(parent) * 0.55, wide * 0.55))
    frames = max(2, round(seconds * fps))
    meshes = []
    for f in range(frames):
        now = 1 - (1 - (f + 1) / frames) ** 1.4
        parts = []
        for line, begin, wide in lines:
            grown = np.clip((now - begin) / max(0.62 * (len(line) / n) ** 0.5, 0.2), 0, 1)
            if grown <= 0.02 and parts:
                continue
            grown = max(grown, 0.02)
            m = max(3, int(np.ceil(grown * (len(line) - 1))) + 1)
            at = np.linspace(0, grown * (len(line) - 1), m)
            points = np.stack([np.interp(at, np.arange(len(line)), line[:, i]) for i in range(3)], 1)
            left = 1 - np.linspace(0, 1, m)
            parts.append(_tube(points, wide / 2 * (0.12 + 0.88 * left**0.6) * (0.35 + 0.65 * grown), 6))
            for k in range(3, int(grown * (len(line) - 1)) - 1, 3) if thorns else ():
                old = np.clip((grown * (len(line) - 1) - k) / 6, 0.05, 1)
                along = line[k + 1] - line[k]
                along /= max(np.linalg.norm(along), 1e-9)
                out = np.cross(along, [np.sin(k * 2.4), np.cos(k * 2.4), 0.3])
                out = out / max(np.linalg.norm(out), 1e-9) + 0.5 * along
                reach = np.array([0, 0.5, 1])[:, None] * out * thorns * old * (0.5 + wide)
                parts.append(_tube(line[k] + reach, np.array([0.3, 0.16, 0.01]) * wide * old, 4))
        meshes.append(merge(parts))
    return Take(fps, False, meshes)


@simulation("lightning_tree", "mesh", "Lightning that finds its way through the air and splits, as real strikes do", **BOLT)
def lightning_tree(height: float = 12.0, spread: float = 0.8, width: float = 0.32, branches: int = 12, strikes: int = 3,
                   seconds: float = 0.6, fps: float = 24, seed: int = 0) -> Take:
    """From `height` down to y = 0. Every strike takes a new way: it creeps down, flashes and fades."""
    rng = np.random.default_rng([seed, 62])
    frames, meshes = max(2, round(seconds * fps)), []
    per = frames / strikes

    def jagged(a, b, steps, rough):
        points = np.array([a, b])
        while len(points) < steps:
            half = (points[1:] + points[:-1]) / 2 + rng.normal(0, rough, (len(points) - 1, 3)) * [1, 0.35, 1]
            out = np.empty((len(points) * 2 - 1, 3))
            out[::2], out[1::2] = points, half
            points, rough = out, rough * 0.55
        return points

    for k in range(strikes):
        end = rng.normal(0, 0.5 * spread, 3) * [1, 0, 1]
        main = jagged(np.array([rng.normal(0, spread), height, rng.normal(0, spread)]), end, 33, height * 0.09 * spread)
        bolts = [(main, 0.0, 1.0)]
        for _ in range(branches):
            which = int(rng.integers(0, len(bolts))) if rng.random() < 0.4 else 0
            line, begin, wide = bolts[which]
            at = int(rng.integers(2, max(3, int(len(line) * 0.8))))
            down = line[min(at + 4, len(line) - 1)] - line[at]
            reach = height * rng.uniform(0.10, 0.30) * (0.6 if which else 1)
            way = down / max(np.linalg.norm(down), 1e-9) + rng.normal(0, 0.75, 3) * [1, 0.3, 1]
            goal = line[at] + way / np.linalg.norm(way) * reach
            goal[1] = max(goal[1], 0.1)
            bolts.append((jagged(line[at], goal, 9, reach * 0.12), begin + at / len(line) * 0.8, wide * 0.5))
        first, last = round(k * per), round((k + 1) * per)
        for f in range(first, last):
            t = (f - first) / max(last - first, 1)
            down = min((t + 0.12) / 0.34, 1)
            flash = 1.0 if t > 0.34 else 0.4
            thin = flash * (1 - np.clip((t - 0.55) / 0.45, 0, 1)) ** 0.8 * (1.25 if 0.34 < t < 0.5 else 1)
            parts = []
            for line, begin, wide in bolts:
                shown = np.clip((down - begin) / max(1 - begin, 0.05), 0, 1) if down < 1 else 1.0
                m = int(np.ceil(shown * (len(line) - 1))) + 1
                if m >= 3:
                    taper = np.linspace(1, 0.35 if wide == 1.0 else 0.08, m)
                    part = _tube(line[:m], np.maximum(width / 2 * wide * thin * taper, 0.004), 3)
                    part.uvs[:, 1] = 0.06 + 0.45 * (1 - wide)  # white hot stem, colored branches
                    parts.append(part)
            meshes.append(merge(parts) if parts else _tube(main[:3], np.full(3, 0.004), 3))
    return Take(fps, False, meshes[:frames])


@simulation("crystal_growth", "mesh", "Crystals that shoot up out of the ground, one after the other", **GEM)
def crystal_growth(radius: float = 3.0, height: float = 4.0, count: int = 16, lean: float = 32.0, outward: bool = True,
                   seconds: float = 1.0, fps: float = 20, seed: int = 0) -> Take:
    """`lean` is how far, in degrees, the outer crystals tip over."""
    rng = np.random.default_rng([seed, 63])
    a = np.arange(count) * 2.39996 + rng.uniform(-0.4, 0.4, count)
    share = ((np.arange(count) + 0.3) / count) ** 0.6
    tall = height * (1 - 0.62 * share) * rng.uniform(0.75, 1.15, count)
    gems = []
    for i in range(count):
        m = crystal(tall[i] * rng.uniform(0.09, 0.14), tall[i], 6, rng=rng)
        points = m.vertices - [0, m.vertices[:, 1].min(), 0]
        tip = np.radians(lean * share[i] * rng.uniform(0.7, 1.25)) * (1 if outward else -1)
        c, s = np.cos(tip), np.sin(tip)
        points = points @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]]).T  # tips toward +Z
        turn = np.array([[np.cos(a[i]), 0, np.sin(a[i])], [0, 1, 0], [-np.sin(a[i]), 0, np.cos(a[i])]])
        gems.append((m, points @ turn.T, np.array([np.sin(a[i]), 0, np.cos(a[i])]) * radius * share[i]))
    frames, meshes = max(2, round(seconds * fps)), []
    for f in range(frames):
        t = (f + 1) / frames
        parts = []
        for i, (m, points, foot) in enumerate(gems):
            age = np.clip((t - 0.55 * share[i]) / 0.42, 0, 1)
            if age > 0 or not parts:
                age = max(age, 0.02)
                grown = 1 - (1 - age) ** 3 + 0.10 * np.sin(age * np.pi) * (1 - age)
                parts.append(Mesh(points * [0.35 + 0.65 * grown, grown, 0.35 + 0.65 * grown] + foot - [0, 0.10 * tall[i], 0], m.uvs, m.faces))
        meshes.append(merge(parts))
    return Take(fps, False, meshes)
