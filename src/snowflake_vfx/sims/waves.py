"""Water seen as a surface: sea, rings on a pond, a breaking wave and a whirlpool."""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..mesh import Mesh
from .base import Take, looped, simulation
from .material import WATER

SEA = {**WATER, "texture": {"generator": "water", "resolution": 512}, "brightness": 1.2,
       "animation": {"opacity": [[0, 0.95], [1, 0.95]]}}


MIRROR = {**SEA, "texture": {"generator": "liquid", "resolution": 256}}


def _grid(rows: int, cols: int) -> np.ndarray:
    i = np.arange(rows * cols).reshape(rows, cols)
    a, b, c, d = i[:-1, :-1], i[1:, :-1], i[:-1, 1:], i[1:, 1:]
    return np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([c, b, d], -1).reshape(-1, 3)])


def _disc(radius: float, rings: int, around: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points of a flat disc as (rings, around) arrays of radius and angle, and its triangles."""
    r, a = np.meshgrid(np.linspace(0.02, 1, rings) * radius, np.linspace(0, 2 * np.pi, around + 1), indexing="ij")
    return r, a, _grid(rings, around + 1)


@simulation("ocean", "mesh", "A piece of open sea whose waves repeat without a seam", **SEA)
def ocean(size: float = 24.0, height: float = 1.2, choppy: float = 0.8, wind: float = 0.0, length: float = 9.0,
          segments: int = 26, shape: Literal["square", "round"] = "round", seconds: float = 4.0, fps: float = 12,
          seed: int = 0) -> Take:
    """`height` is from trough to crest, `length` the distance between big waves, `wind` its direction in degrees."""
    rng = np.random.default_rng([seed, 41])
    n = segments + 1
    u, v = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n))
    x, z = (u - 0.5) * size, (v - 0.5) * size
    frames = max(2, round(seconds * fps))
    waves = []
    for k in range(18):
        long = length * 0.80**k * rng.uniform(0.85, 1.15)
        turn = np.radians(wind) + rng.normal(0, 0.35 + 0.03 * k)
        number = 2 * np.pi / long
        rounds = max(1, round((9.8 * 2.2 * number) ** 0.5 * seconds / (2 * np.pi)))  # whole rounds, so the end meets the start
        waves.append((np.sin(turn) * number, -np.cos(turn) * number, rounds * 2 * np.pi / seconds, rng.uniform(0, 6.28), long**1.15))
    share = height / 2 / (sum(w[4] ** 2 for w in waves) ** 0.5 * 1.5)
    faces, edge = _grid(n, n), np.ones_like(u)
    if shape == "round":
        r, a, faces = _disc(size / 2, segments, 48)
        x, z = r * np.sin(a), r * np.cos(a)
        u, v, edge = x / size + 0.5, z / size + 0.5, np.clip((1 - 2 * r / size) * 4, 0, 1)
    smallest = 2.6 * size / segments  # shorter waves would only make the grid jagged
    meshes = []
    for f in range(frames):
        t, dx, dy, dz = f / fps, 0.0, 0.0, 0.0
        for kx, kz, speed, phase, size_of in waves:
            number = np.hypot(kx, kz)
            if 2 * np.pi / number < smallest:
                continue
            at = kx * x + kz * z - speed * t + phase
            a = size_of * share
            dy = dy + a * np.cos(at)
            dx, dz = dx - kx / number * a * choppy * np.sin(at), dz - kz / number * a * choppy * np.sin(at)
        p = np.stack([x + dx * edge, dy * edge, z + dz * edge], -1)
        uv = np.stack([u, v], -1)
        meshes.append(Mesh(p.reshape(-1, 3), uv.reshape(-1, 2), faces))
    return Take(fps, True, meshes)


@simulation("ripples", "mesh", "Rings that run over still water when something falls in", **MIRROR)
def ripples(radius: float = 7.0, height: float = 1.3, drops: int = 1, speed: float = 6.0, segments: int = 22,
            loop: bool = False, seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """With more than one drop, they fall at different places and times. A loop needs at least two drops."""
    rng = np.random.default_rng([seed, 42])
    n = 96
    cell = 2 * radius / (n - 1)
    axis = np.linspace(-radius, radius, n)
    gx, gz = np.meshgrid(axis, axis, indexing="ij")
    away = np.hypot(gx, gz) / radius
    calm = 1 - 0.16 * np.clip((away - 0.75) / 0.25, 0, 1) ** 2  # the edge swallows waves instead of reflecting them
    frames = max(2, round(seconds * fps))
    extra = frames // 2 if loop else 0
    total = (frames + extra) / fps
    # One stone makes several rings: the hole it leaves closes, shoots up and falls back.
    falls = [(0.0, 0.0, 0.0, 1.0), (0.4, 0.0, 0.0, 0.7), (0.8, 0.0, 0.0, 0.45)] if drops == 1 and not loop else [
        (total * (k + rng.uniform(0, 0.6)) / max(drops, 2), *(rng.uniform(-0.5, 0.5, 2) * radius), rng.uniform(0.6, 1)) for k in range(max(drops, 2 if loop else 1))]
    dt = min(0.5 * cell / speed, 1 / fps / 2)
    y, vy, time, seen = np.zeros((n, n)), np.zeros((n, n)), 0.0, []
    wide = radius * 0.10
    falls = sorted(falls)
    while len(seen) < frames + extra:
        while falls and time >= falls[0][0]:
            _, a, b, strong = falls.pop(0)
            d = ((gx - a) ** 2 + (gz - b) ** 2) / wide**2
            vy -= strong * height * speed / wide * 1.6 * (1 - d) * np.exp(-d)
        if time >= len(seen) / fps - 1e-9:
            seen.append(y.copy())
        p = np.pad(y, 1, mode="edge")
        curve = (p[2:, 1:-1] + p[:-2, 1:-1] + p[1:-1, 2:] + p[1:-1, :-2] - 4 * y) / cell**2
        vy = (vy + dt * speed**2 * curve) * calm * (1 - 0.7 * dt)
        y = (y + dt * vy) * calm
        time += dt
    heights = np.array(seen)
    heights *= height / 2 / max(np.abs(heights[1:]).max(), 1e-9)
    # Rings get lower as they get wider; let them keep more of their height than real water does.
    heights = height / 2 * np.tanh(3 * heights / height * 2) / np.tanh(6)
    if loop:
        heights = looped(heights, frames)
    r, a, faces = _disc(radius, segments, 40)
    px, pz = r * np.sin(a), r * np.cos(a)
    fx, fz = (px + radius) / cell, (pz + radius) / cell
    i, k = np.minimum(fx.astype(int), n - 2), np.minimum(fz.astype(int), n - 2)
    tx, tz = fx - i, fz - k
    meshes = []
    for h in heights:
        py = (h[i, k] * (1 - tx) + h[i + 1, k] * tx) * (1 - tz) + (h[i, k + 1] * (1 - tx) + h[i + 1, k + 1] * tx) * tz
        py = py * np.clip((1 - r / radius) * 6, 0, 1)
        m = Mesh(np.stack([px, py, pz], -1).reshape(-1, 3), np.zeros((r.size, 2)), faces)
        # The picture is a mirror image of the sky, so every slope shows.
        m.uvs = np.clip(0.5 + np.tanh(m.normals[:, [0, 2]] * 3) * 0.47, 0.02, 0.98)
        meshes.append(m)
    return Take(fps, loop, meshes)


@simulation("tidal_wave", "mesh", "A tall wave that rises, curls over and breaks while it runs forward", **SEA)
def tidal_wave(width: float = 12.0, height: float = 6.0, run: float = 14.0, curl: float = 1.0, segments: int = 20,
               seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """Runs from the origin toward -Z, `run` studs far."""
    rng = np.random.default_rng([seed, 43])
    frames, n, m = max(2, round(seconds * fps)), segments + 1, 34
    s = np.linspace(0, 1, m)  # along the profile, from the back of the wave over its crest to its foot
    across = np.linspace(-1, 1, n)
    phases = rng.uniform(0, 6.28, 6)
    meshes = []
    for f in range(frames):
        t = f / (frames - 1)
        rise = np.clip(t / 0.35, 0, 1) ** 0.7 * (1 - np.clip((t - 0.72) / 0.28, 0, 1) ** 1.6)
        # The middle leads, and each part of the crest curls at its own moment.
        lead = 0.10 * np.cos(across * np.pi / 2) + 0.04 * np.sin(across * 5 + phases[0])
        late = np.clip((t + lead - 0.22) / 0.5, 0, 1)
        tall = height * rise * (0.55 + 0.45 * np.cos(across * np.pi / 2) ** 0.6) * (1 + 0.07 * np.sin(across * 7 + phases[1] + t * 5))
        points = np.zeros((n, m, 3))
        for i in range(n):
            back = np.clip(s / 0.52, 0, 1)
            y = np.sin(back * np.pi / 2) ** 2.2
            z = 0.95 * (1 - back)
            # Past the crest the profile follows an arc that winds up as the wave breaks.
            over = np.clip((s - 0.52) / 0.48, 0, 1)
            bend = late[i] * curl
            front_y = 1 - over ** (1.5 - 0.6 * bend)
            front_z = -0.10 * np.sin(over * np.pi) * bend - 0.16 * over * (1 - bend)
            lip = bend * np.exp(-(((over - 0.17) / 0.13) ** 2))
            tube = bend * np.exp(-(((over - 0.62) / 0.26) ** 2))
            y = np.where(over > 0, front_y - 0.16 * lip * bend, y)
            z = np.where(over > 0, front_z - 0.62 * lip + 0.26 * tube, z)
            points[i, :, 1] = np.maximum(y, 0) * tall[i]
            points[i, :, 2] = z * max(tall[i], 0.35 * height * rise) - run * t - 1.4 * (lead[i] - 0.10) * -height
            points[i, :, 0] = across[i] * width / 2
        rough = 0.05 * height * rise * np.sin(points[..., 0] * 2.3 + phases[2] + s * 14 - t * 16) * np.sin(points[..., 0] * 1.1 + phases[3] + t * 9)
        points[..., 1] += rough * (points[..., 1] > 0.05 * height)
        uv = np.stack([np.tile((across / 2 + 0.5)[:, None], (1, m)), np.tile(s, (n, 1))], -1)
        meshes.append(Mesh(points.reshape(-1, 3), uv.reshape(-1, 2), _grid(n, m)))
    return Take(fps, False, meshes)


@simulation("whirlpool", "mesh", "Water that turns around a hole and is pulled down into it", **SEA)
def whirlpool(radius: float = 7.0, depth: float = 2.6, arms: int = 3, turns: float = 1.0, segments: int = 22,
              seconds: float = 2.0, fps: float = 15, seed: int = 0) -> Take:
    """`turns` is how often it turns in one loop."""
    rng = np.random.default_rng([seed, 44])
    r, a, faces = _disc(radius, segments, 44)
    share = r / radius
    frames, steps = max(2, round(seconds * fps)), max(1, round(turns))
    funnel = -depth * (0.10 / (share + 0.10) - 0.10 / 1.10) / (1 - 0.10 / 1.10)
    wobble = rng.uniform(0, 6.28)
    wind = 5.5 * np.log(share + 0.12)  # arms that wind up toward the middle
    meshes = []
    for f in range(frames):
        t = 2 * np.pi * f / frames * steps
        stirred = a + wind * 0.42 - t
        uv = np.stack([0.5 + np.sin(stirred) * share / 2, 0.5 + np.cos(stirred) * share / 2], -1).reshape(-1, 2)
        ridge = np.sin(arms * stirred) + 0.35 * np.sin(2 * arms * stirred + wobble)
        y = funnel + 0.055 * depth * ridge * np.clip(share * 5, 0, 1) * np.clip((1 - share) * 4, 0, 1)
        meshes.append(Mesh(np.stack([r * np.sin(a), y, r * np.cos(a)], -1).reshape(-1, 3), uv, faces))
    return Take(fps, True, meshes)
