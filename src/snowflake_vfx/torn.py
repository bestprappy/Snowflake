"""Textures for a torn portal: streaks along thick strands, and a night sky in layers to look into through a window."""

from __future__ import annotations

import numpy as np

from .noise import fbm, smoothstep
from .textures import _cells, generator


@generator
def gen_fibers(u, v, rng, s):
    """Hard streaks along v, mostly dark with a few that burn. It repeats around u, so it closes around a tube."""
    n, rows = _cells(26, s), _cells(14, s)
    tone = rng.choice([0.05, 0.24, 0.46, 0.68, 0.99], n, p=[0.32, 0.25, 0.20, 0.12, 0.11])
    tones = np.repeat(tone[None], rows, 0)
    swap = rng.random((rows, n)) < 0.14  # a streak breaks off here and there
    tones[swap] = rng.choice([0.05, 0.40, 0.99], int(swap.sum()), p=[0.5, 0.35, 0.15])
    x = u * n + 0.22 * fbm(u, v, 3, 5, rng, 2)
    column = np.floor(x).astype(int)
    lean = v * rows + rng.random(n)[column % n]
    row = np.floor(lean).astype(int)
    edge = smoothstep(0.0, 0.10, x - column) * smoothstep(0.0, 0.10, 1 - (x - column))
    i = tones[row % rows, column % n] * (0.80 + 0.20 * edge)
    return np.clip(i, 0, 1), np.ones_like(i)


def _stars(u, v, rng, count: int, share: float, size: float):
    """Round stars of different sizes, one at most in each cell. It repeats."""
    at, big, there = rng.uniform(0.2, 0.8, (count, count, 2)), rng.uniform(0.35, 1.0, (count, count)), rng.random((count, count)) < share
    x, y = u * count, v * count
    i, j = np.floor(x).astype(int) % count, np.floor(y).astype(int) % count
    r = np.hypot(x - np.floor(x) - at[j, i, 0], y - np.floor(y) - at[j, i, 1])
    return there[j, i] * np.exp(-((r / (size * big[j, i])) ** 2))


def _clouds(u, v, rng, s, cut: float):
    """How thick clouds are, and how bright: they glow in the middle and end in the dark."""
    n = _cells(4, s)
    warp = 0.10 * fbm(u, v, n, n, rng, 3)
    q = 0.5 + 0.62 * fbm(u + warp, v - warp, n, n, rng, 5)
    return np.clip((q - cut) * 7, 0, 1), np.clip((q - cut) * 4, 0, 1) ** 1.5


@generator
def gen_shaft(u, v, rng, s):
    """The walls of a deep hole, for a window with the mask `outside`. Whoever looks across the hole sees far past its edge, so what
    leads away from the middle here looks upright there: glowing cracks, and light that comes up from the bottom."""
    x, y = 2 * u - 1, 2 * v - 1
    r, th = np.hypot(x, y), np.arctan2(y, x)
    n = _cells(40, s)
    shade = 0.5 + 0.8 * fbm(th / (2 * np.pi) + 0.5, 0.15 * r, 2 * n, 1, rng, 3)
    i = 0.03 + 0.10 * np.clip(shade, 0, 1) + 0.34 * np.exp(-np.clip(r - 0.10, 0, None) / 0.30)
    for at in (np.arange(n) + rng.uniform(-0.4, 0.4, n)) / n * 2 * np.pi:
        a = (th - at + np.pi) % (2 * np.pi) - np.pi
        line = np.exp(-((r * np.sin(a) / rng.uniform(0.004, 0.009)) ** 2)) * (np.abs(a) < 1)
        i = np.maximum(i, line * rng.uniform(0.45, 0.95) * (1 - smoothstep(*np.sort(rng.uniform(0.4, 1.3, 2)), r)))
    return np.clip(i, 0, 1), np.ones_like(i)


@generator
def gen_starfield(u, v, rng, s):
    """A night sky, nearly black, with a few clouds and many small stars. It repeats in both directions."""
    thick, light = _clouds(u, v, rng, s, 0.505)
    i = 0.02 + thick * (0.10 + 0.60 * light)
    star = np.maximum(_stars(u, v, rng, _cells(26, s), 0.42, 0.085), _stars(u, v, rng, _cells(9, s), 0.30, 0.055))
    return np.clip(np.maximum(i, star), 0, 1), np.ones_like(i)


@generator
def gen_cloudbank(u, v, rng, s):
    """Glowing clouds with nothing between them but a few stars, to put in front of a starfield. It repeats in both directions."""
    thick, light = _clouds(u, v, rng, s, 0.53)
    star = _stars(u, v, rng, _cells(15, s), 0.24, 0.075)
    i = np.maximum(0.10 + 0.62 * light, star)
    return np.clip(i, 0, 1), np.clip(np.maximum(thick * (0.55 + 0.35 * light), star), 0, 1)
