"""Easing functions and keyframe tracks.

Tracks are sampled to a fixed number of evenly spaced values at compile time. The Luau runtime and
the offline renderer both interpolate those samples linearly, so they cannot drift apart.
"""

from __future__ import annotations

import itertools
import math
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


def sample(keys: Sequence[Sequence]) -> list[float]:
    return [round(float(evaluate(keys, i / (SAMPLES - 1))), 4) for i in range(SAMPLES)]


def sample_vec(keys: Sequence[Sequence]) -> list[float]:
    """Flattened x, y, z triples."""
    out: list[float] = []
    for i in range(SAMPLES):
        out += [round(float(c), 4) for c in _vec(evaluate(keys, i / (SAMPLES - 1)))]
    return out


def lookup(samples: Sequence[float], t: float, width: int = 1, channel: int = 0) -> float:
    """Mirror of `sampleTrack` in runtime/Runtime.luau."""
    n = len(samples) // width
    x = min(max(t, 0.0), 1.0) * (n - 1)
    i = min(int(x), n - 2)
    a, b = samples[i * width + channel], samples[(i + 1) * width + channel]
    return a + (b - a) * (x - i)
