"""Texture generators for torn space: rifts, what lies behind them, dark blades and cracked hide.

They suit a palette whose shadow is almost black, whose primary is a deep violet and whose secondary is red: the dark
parts become the void, the middle its colder light and the bright parts its burning edges.
"""

from __future__ import annotations

import numpy as np

from .noise import fbm, smoothstep, worley
from .textures import _cells, _polar, generator


def _strokes(along, across, rng, count: int, thin: tuple[float, float], long: tuple[float, float], bow: float = 0.0):
    """Tapered brush strokes in a unit square, as the strongest one at every pixel."""
    out = np.zeros_like(along)
    for _ in range(count):
        middle, at, half, width = rng.random(), rng.random(), rng.uniform(*long) / 2, rng.uniform(*thin)
        t = (along - middle) / half
        taper = np.clip(1 - t**2, 0, 1)
        line = 1 - smoothstep(0.55, 1.0, np.abs(across - at - bow * (t**2 - 0.4)) / np.maximum(width * taper, 1e-5))
        out = np.maximum(out, line * (np.abs(t) < 1) * rng.uniform(0.55, 1.0))
    return out


@generator
def gen_rift(u, v, rng, s):
    """A pointed tear in space, lying from left to right: a white-hot rim, torn red flames and a dark violet inside."""
    x, y = 2 * u - 1, 2 * v - 1
    # The upper side is fullest left of the middle and the lower side right of it, so that it looks cut and not drawn.
    side = np.where(y < 0, x + 0.16, x - 0.16)
    half = 0.80 * np.clip(1 - (np.abs(side) / np.where(side * np.sign(y + 1e-9) < 0, 1.12, 0.80)) ** 1.7, 0, 1)
    half *= np.clip((0.985 - np.abs(x)) / 0.12, 0, 1) ** 0.6
    out = np.abs(y) - half  # below 0 is inside
    inside = 1 - smoothstep(-0.012, 0.012, out)
    # Inside: broad strokes that whirl around the middle, some pale scratches
    turn = y + 0.55 * x * np.abs(x) + 0.10 * fbm(u, v, 3, 3, rng, 3)
    violet = _strokes(u, turn * 0.5 + 0.5, rng, _cells(26, s), (0.012, 0.05), (0.2, 0.7), 0.06) * 0.42
    light = _strokes(u, turn * 0.5 + 0.5, rng, _cells(7, s), (0.004, 0.008), (0.06, 0.16), 0.03) * 0.98
    # Flames: teeth that lean inward from the rim
    _, _, cell = worley(u + 0.05 * y, v, _cells(26, s), _cells(5, s), rng)
    depth = 0.13 + 0.20 * cell + 0.10 * fbm(u, v, _cells(18, s), 3, rng, 2)
    flames = 1 - smoothstep(0.55, 1.0, -out / np.maximum(depth, 0.02))
    body = np.maximum(violet, flames * (0.52 + 0.20 * cell))
    body = np.maximum(body * (1 - smoothstep(0.75, 1.0, light)), light)
    rim = np.exp(-((out / np.where(out > 0, 0.040, 0.026)) ** 2))
    glow = np.exp(-np.clip(out, 0, None) / 0.075) * (half > 0.002)
    shine = np.where(out > 0, 0.66 + 0.34 * rim, np.maximum(body, rim))
    edge = smoothstep(1.0, 0.93, np.abs(x)) * smoothstep(1.0, 0.9, np.abs(y))
    return np.clip(shine, 0, 1), np.clip(np.maximum(inside, 0.85 * glow), 0, 1) * edge


@generator
def gen_abyss(u, v, rng, s):
    """The inside of a cut through the world: a dark wall with hanging streaks and splinters along both edges."""
    streak = np.clip(0.5 + 0.9 * fbm(u, v, _cells(60, s), 2, rng, 3), 0, 1)
    broad = np.clip(0.5 + 1.1 * fbm(u, v, _cells(9, s), 2, rng, 3), 0, 1)
    i = 0.02 + 0.30 * streak * broad**1.5
    scratch = _strokes(v, u, rng, _cells(70, s), (0.0008, 0.0022), (0.10, 0.45), 0.004)
    i = np.maximum(i, scratch * 0.60)
    tongue = _strokes(v, u, rng, _cells(26, s), (0.005, 0.018), (0.45, 1.1), 0.02)  # flames that hang far behind
    i = np.maximum(i, tongue * (0.22 + 0.62 * streak * broad))
    for at, way in ((0.0, 1), (1.0, -1)):  # splinters that grow from the edges
        _, border, cell = worley(u, np.zeros_like(v) + 0.5, _cells(64, s), 1, rng)
        reach = 0.05 + 0.16 * cell**2
        tooth = (at + way * reach * np.clip(border * 3.2, 0, 1) - v) * way > 0
        i = np.where(tooth, 0.22 + 0.34 * cell * np.clip(border * 2, 0, 1), i)
    ember = np.exp(-np.minimum(v, 1 - v) / 0.035)
    return np.clip(i + 0.42 * ember, 0, 1), np.ones_like(u)


@generator
def gen_maelstrom(u, v, rng, s):
    """Red flames that are pulled into a burning middle, with black between them."""
    r, th = _polar(u, v)
    wind = th + 2.4 * np.log(r + 0.10)
    bend = 0.35 * fbm(u, v, _cells(4, s), _cells(4, s), rng, 3)
    i = np.zeros_like(r)
    for _ in range(_cells(38, s)):
        at, start, length, width = rng.uniform(0, 2 * np.pi), rng.uniform(0.02, 0.62), rng.uniform(0.18, 0.50), rng.uniform(0.05, 0.34)
        tone = rng.choice([0.28, 0.42, 0.62, 0.80], p=[0.3, 0.3, 0.25, 0.15])  # most of it is dim, a few tongues burn
        t = (r - start) / length
        d = np.abs((wind + bend - at + np.pi) % (2 * np.pi) - np.pi) / np.maximum(width * np.clip(t * (1 - t) * 4, 0, 1) ** 0.8, 1e-4)
        # A sharp edge on one side and a soft inside make it a flame and not a line.
        i = np.maximum(i, (1 - smoothstep(0.75, 1.0, d)) * tone * (0.55 + 0.45 * smoothstep(0.1, 1.0, d)) * ((t > 0) & (t < 1)))
    core = np.exp(-((r / 0.075) ** 2)) + 0.75 * np.exp(-r / 0.10) * np.clip(0.6 + 1.2 * fbm(u, v, 14, 14, rng, 3), 0, 1)
    haze = 0.10 * np.exp(-r / 0.30)
    out = np.clip(np.maximum(i, core) + haze, 0, 1)
    return out, 1 - smoothstep(0.62, 0.97, r + 0.12 * fbm(u, v, 7, 7, rng, 3))


@generator
def gen_rend(u, v, rng, s):
    """The blade of a dark slash, for an arc: hair-thin bright lines along it, a violet back and a burning front."""
    taper = np.clip(np.sin(np.pi * np.clip(u, 0, 1)), 0, 1) ** 0.55
    wave = 0.012 * fbm(u, v, 3, 2, rng, 2)
    y = 0.5 + (v + wave - 0.5) / np.maximum(taper, 0.02)  # 0 is the outer edge, 1 the inner one
    i = 0.02 + 0.10 * np.clip(0.5 + fbm(u * 0.25, y, 2, _cells(20, s), rng, 3), 0, 1)
    for _ in range(_cells(64, s)):  # broad, dull bands and thin, bright ones
        at, width = rng.random(), rng.choice([rng.uniform(0.002, 0.005), rng.uniform(0.008, 0.024)], p=[0.6, 0.4])
        begin, end = np.sort(rng.uniform(-0.2, 1.2, 2))
        on = smoothstep(begin, begin + 0.12, u) * (1 - smoothstep(max(end, begin + 0.2) - 0.12, max(end, begin + 0.2), u))
        tone = 0.30 if at < 0.38 else rng.uniform(0.55, 0.80)
        tone = tone + 0.18 if width < 0.005 and at > 0.38 else tone
        i = np.maximum(i, (1 - smoothstep(0.5, 1.0, np.abs(y - at) / width)) * tone * on)
    violet = np.exp(-(((y - 0.17) / 0.045) ** 2)) + 0.7 * np.exp(-(((y - 0.30) / 0.015) ** 2))
    i = np.maximum(i, 0.46 * violet * smoothstep(0.05, 0.35, u))
    outer, inner = np.exp(-((y - 0.035) / 0.022) ** 2), np.exp(-((y - 0.95) / 0.035) ** 2)
    i = np.maximum(i, np.maximum(outer * 0.97, np.maximum(inner * 0.97, 0.72 * np.exp(-np.abs(y - 0.95) / 0.13))))
    ragged = 0.985 - 0.10 * np.clip(fbm(u, v * 0, _cells(26, s), 1, rng, 2), 0, 1) * smoothstep(0.5, 0.0, np.minimum(u, 1 - u))
    a = smoothstep(0.0, 0.02, y) * (1 - smoothstep(ragged - 0.02, ragged, y)) * smoothstep(0.0, 0.03, taper)
    return np.clip(i, 0, 1), a


@generator
def gen_hide(u, v, rng, s):
    """Dark, rough skin with a few glowing cracks, for claws and horns. It repeats from left to right."""
    rough = fbm(u, v, _cells(8, s), _cells(14, s), rng, 5)
    ridge = 1 - np.abs(fbm(u, v, _cells(5, s), _cells(9, s), rng, 4)) * 2.2
    i = np.clip(0.20 + 0.26 * rough + 0.12 * np.clip(ridge, 0, 1), 0.02, 0.46)
    bend = 0.05 * fbm(u, v, 6, 6, rng, 3)
    _, border, _ = worley((u + bend) % 1, (v + bend) % 1, _cells(3, s), _cells(3, s), rng)
    open_ = smoothstep(-0.22, 0.12, fbm(u, v, 3, 4, rng, 3))  # most of a crack is closed
    crack = np.exp(-((border / 0.020) ** 2)) * open_
    heat = np.exp(-border / 0.11) * open_
    return np.clip(np.maximum(i, np.maximum(0.90 * crack, 0.66 * heat)), 0, 1), np.ones_like(u)
