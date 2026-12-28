"""Easing functions and keyframe tracks.

Tracks are sampled to evenly spaced values at compile time, more of them when a long layer needs it. The Luau runtime and
the offline renderer both interpolate those samples linearly, so they cannot drift apart.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Callable, Sequence

SAMPLES = 33

EASINGS: dict[str, Callable[[float], float]] = {
    "linear": lambda t: t,
    "step": lambda t: 1.0 if t >= 1 else 0.0,
    "smooth": lambda t: t * t * (3 - 2 * t),
    "in_quad": lambda t: t * t,
    "out_quad": lambda t: 1 - (1 - t) ** 2,
    "in_cubic": lambda t: t**3,
    "out_cubic": lambda t: 1 - (1 - t) ** 3,
    "in_out_cubic": lambda t: 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "out_expo": lambda t: 1.0 if t >= 1 else 1 - 2 ** (-10 * t),
    "out_back": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "in_sine": lambda t: 1 - math.cos(t * math.pi / 2),
    "out_sine": lambda t: math.sin(t * math.pi / 2),
}


PRESETS: dict[str, tuple[str, Callable[[float, int], float] | None]] = {
    # name: (what it does, curve from 0..1 to roughly 0..1)
    "fade_in": ("rises smoothly", lambda t, n: EASINGS["smooth"](t)),
    "fade_out": ("falls smoothly", lambda t, n: 1 - EASINGS["smooth"](t)),
    "fade": ("rises, holds and falls", lambda t, n: EASINGS["smooth"](min(1, t / 0.2, (1 - t) / 0.35))),
    "pulse": ("swells and shrinks `count` times; repeats without a seam", lambda t, n: (1 - math.cos(2 * math.pi * n * t)) / 2),
    "blink": ("switches on and off `count` times", lambda t, n: 1.0 if (t * n) % 1 < 0.5 and t < 1 else 0.0),
    "flicker": ("jumps between random values like a flame; repeats without a seam", None),
    "spring": ("shoots past the end value and swings `count` times until it rests there",
               lambda t, n: 1 - math.exp(-5 * t) * math.cos(2 * math.pi * n * t) * (1 - t)),
    "bounce": ("falls onto the end value and bounces `count` times", None),
    "pop": ("bursts open and shrinks to nothing",
            lambda t, n: EASINGS["out_back"](t / 0.35) if t < 0.35 else 1 - EASINGS["in_quad"]((t - 0.35) / 0.65)),
}


def _bounce(t: float, count: int) -> float:
    """1 minus the height of a ball that loses half its height with every bounce."""
    lengths = [1.0, *(2 * 0.7**i for i in range(1, count + 1))]
    x = t * sum(lengths)
    for i, length in enumerate(lengths):
        if x <= length:
            peak = 0.5**i
            return x * x if i == 0 else 1 - peak * (1 - (2 * x / length - 1) ** 2)
        x -= length
    return 1.0


def preset(name: str, low: float = 0.0, high: float = 1.0, count: int = 3, seed: int = 0) -> list[tuple[float, float]]:
    """Keyframes of a ready-made curve, one for every sample a compiled track has."""
    if name == "flicker":
        rng = random.Random(seed)
        points = [rng.random() for _ in range(max(count, 2) * 2)]
        points.append(points[0])
        keys = [(i / (len(points) - 1), p) for i, p in enumerate(points)]

        def curve(t: float, n: int) -> float:
            return evaluate(keys, t)
    else:
        curve = _bounce if name == "bounce" else PRESETS[name][1]
    times = [i / (SAMPLES - 1) for i in range(SAMPLES)]
    return [(round(t, 5), round(low + (high - low) * curve(t, count), 4)) for t in times]


def evaluate(keys: Sequence[Sequence], t: float) -> tuple[float, ...] | float:
    """Value of a keyframe track at normalized time t. A key's easing applies on the way into it."""
    if t <= keys[0][0]:
        return keys[0][1]
    for a, b in itertools.pairwise(keys):
        if t <= b[0]:
            if b[0] == a[0]:
                return b[1]
            f = EASINGS[b[2] if len(b) == 3 else "linear"]((t - a[0]) / (b[0] - a[0]))
            va, vb = a[1], b[1]
            if isinstance(va, (tuple, list)) or isinstance(vb, (tuple, list)):
                va, vb = _vec(va), _vec(vb)
                return tuple(x + (y - x) * f for x, y in zip(va, vb))
            return va + (vb - va) * f
    return keys[-1][1]


def _vec(v) -> tuple[float, float, float]:
    return tuple(v) if isinstance(v, (tuple, list)) else (v, v, v)


def sample(keys: Sequence[Sequence], seconds: float = 0) -> list[float]:
    return [row[0] for row in _rows(keys, seconds)]


def sample_vec(keys: Sequence[Sequence], seconds: float = 0) -> list[float]:
    """Flattened x, y, z triples."""
    return [c for row in _rows(keys, seconds) for c in row]


def _rows(keys: Sequence[Sequence], seconds: float) -> list[tuple[float, ...]]:
    """The track's samples: 33, or up to 257 when it lasts longer than two seconds and 33 would blur it."""

    def rows(count: int) -> list[tuple[float, ...]]:
        return [tuple(round(float(c), 4) for c in _vec(evaluate(keys, i / (count - 1)))) for i in range(count)]

    parts = min(8, 2 ** max(0, math.ceil(math.log2(max(seconds, 1e-6) / 2))))
    if parts == 1:
        return rows(SAMPLES)
    fine = rows((SAMPLES - 1) * parts + 1)
    spread = max(max(c) - min(c) for c in zip(*fine))
    while parts > 1:
        # Half as many samples will do if the ones between them lie on straight lines.
        off = max(abs(b - (a + c) / 2) for x, y, z in zip(fine[::2], fine[1::2], fine[2::2]) for a, b, c in zip(x, y, z))
        if off > 0.004 * spread + 1e-4:
            break
        fine, parts = fine[::2], parts // 2
    return fine


def lookup(samples: Sequence[float], t: float, width: int = 1, channel: int = 0) -> float:
    """Mirror of `sampleTrack` in runtime/Runtime.luau."""
    n = len(samples) // width
    x = min(max(t, 0.0), 1.0) * (n - 1)
    i = min(int(x), n - 2)
    a, b = samples[i * width + channel], samples[(i + 1) * width + channel]
    return a + (b - a) * (x - i)


def sparkline(keys: Sequence[Sequence]) -> str:
    """The curve as one line of block characters."""
    values = [float(k[1]) for k in keys]
    low, high = min(values), max(values)
    return "".join("▁▂▃▄▅▆▇█"[round((v - low) / ((high - low) or 1) * 7)] for v in values)
