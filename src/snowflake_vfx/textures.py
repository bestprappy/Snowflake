"""Procedural texture generators.

A generator returns (intensity, alpha), each 0..1. Intensity is mapped through the effect's palette,
so one generator can serve ice, fire or poison. Texture space: u runs left to right, v top to bottom.
On arcs, u follows the sweep (1 = leading tip) and v goes from the outer edge (0) to the inner edge (1).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .noise import fbm, grid, smoothstep, worley

Generator = Callable[[np.ndarray, np.ndarray, np.random.Generator, float], tuple[np.ndarray, np.ndarray]]
GENERATORS: dict[str, Generator] = {}


def generator(fn: Generator) -> Generator:
    GENERATORS[fn.__name__.removeprefix("gen_")] = fn
    return fn


def _cells(base: float, scale: float) -> int:
    return max(1, round(base * scale))


def _polar(u, v):
    x, y = u * 2 - 1, v * 2 - 1
    return np.hypot(x, y), np.arctan2(y, x)


@generator
def gen_ice_crack(u, v, rng, s):
    warp = fbm(u, v, _cells(4, s), _cells(4, s), rng, 3) * 0.03
    n = _cells(5, s)
    _, f, cell = worley(u + warp, v - warp, n, n, rng)
    m = _cells(12, s)
    _, g, _ = worley(u - warp, v + warp, m, m, rng)
    big = 1 - smoothstep(0.0, 0.10, 2 * f)
    glow = np.exp(-2 * f * 7)
    fine = (1 - smoothstep(0.0, 0.10, 2 * g)) * 0.45
    body = 0.22 + 0.22 * cell + 0.16 * fbm(u, v, n, n, rng, 4)
    i = np.clip(body + 0.35 * glow + 0.6 * big + fine, 0, 1)
    return i, np.clip(0.55 + 0.45 * i, 0, 1)


@generator
def gen_voronoi(u, v, rng, s):
    n = _cells(8, s)
    _, f, _ = worley(u, v, n, n, rng)
    i = 1 - smoothstep(0.0, 0.12, 2 * f)
    return i, np.clip(i + 0.15, 0, 1)


@generator
def gen_noise(u, v, rng, s):
    n = _cells(4, s)
    i = np.clip(0.5 + 0.8 * fbm(u, v, n, n, rng, 5), 0, 1)
    return i, i


@generator
def gen_gradient(u, v, rng, s):
    return 1 - v, 1 - v


@generator
def gen_slash(u, v, rng, s):
    # Streaks: noise stretched along the swing, more broken up toward the tail and the inner edge.
    warp = fbm(u, v, 3, 2, rng, 2) * 0.03
    fine = 0.5 + 0.75 * fbm(u, v + warp, 2, _cells(28, s), rng, 3)
    broad = 0.5 + 0.8 * fbm(u, v + warp, 2, _cells(9, s), rng, 3)
    tail = smoothstep(0.0, 0.85, u)
    # The blade narrows toward the tail, so the crescent tapers instead of ending in a block.
    depth = v / (0.10 + 0.90 * tail**0.9)
    edge = np.exp(-(((v - 0.045) / 0.028) ** 2))
    halo = np.exp(-(((v - 0.05) / 0.10) ** 2))
    fall = np.clip(1 - depth, 0, 1) ** 1.1
    streak = np.clip(broad * 0.65 + fine * 0.6 - 0.12 - 0.40 * (1 - tail), 0, 1.3)
    i = np.clip(edge * (0.35 + 0.65 * tail) + 0.35 * halo * tail + fall * streak * 0.9, 0, 1)
    a = np.clip(edge * tail + 0.75 * halo * tail + 1.7 * fall * streak, 0, 1)
    # The leading end is slanted and soft, so a swing does not stop at a straight cut.
    tip = 1 - smoothstep(0.72, 0.985, u + 0.22 * v * (1 - v) + 0.16 * v)
    return i, a * tip * smoothstep(0.0, 0.04, u) * smoothstep(0.0, 0.03, v)


@generator
def gen_shockwave(u, v, rng, s):
    streak = 0.5 + 0.8 * fbm(u, v, _cells(24, s), 2, rng, 3)
    broad = 0.5 + 0.8 * fbm(u, v, _cells(7, s), 1, rng, 3)
    edge = np.exp(-(((v - 0.10) / 0.05) ** 2))
    fall = np.clip(1 - v, 0, 1) ** 1.8
    body = fall * np.clip(streak * 0.7 + broad * 0.6 - 0.35, 0, 1.1)
    i = np.clip(edge * 0.85 + body, 0, 1)
    return i, np.clip(edge + body, 0, 1) * smoothstep(0, 0.05, v) * (1 - smoothstep(0.85, 1, v))


@generator
def gen_glow(u, v, rng, s):
    r, _ = _polar(u, v)
    fall = np.clip(1 - r, 0, 1)
    return np.clip(fall**2.2 * 1.35, 0, 1), np.clip(fall**1.8, 0, 1)


@generator
def gen_flare(u, v, rng, s):
    r, th = _polar(u, v)
    x, y = np.abs(u * 2 - 1), np.abs(v * 2 - 1)
    fall = np.clip(1 - r, 0, 1)
    cross = np.exp(-y * 55) * np.clip(1 - x, 0, 1) ** 1.5 + np.exp(-x * 55) * np.clip(1 - y, 0, 1) ** 1.5
    n = rng.integers(0, 2**31)
    ray_rng = np.random.default_rng(n)
    rays = np.zeros_like(r)
    for k, amp in ((7, 0.5), (13, 0.35), (23, 0.25)):
        rays += amp * np.abs(np.sin(th * k / 2 + ray_rng.random() * 6.28)) ** 14
    i = np.clip(np.exp(-r * 7) * 1.3 + cross * 0.9 + rays * fall**2.2, 0, 1)
    return i, np.clip(i * 1.1 + 0.25 * fall**3, 0, 1) * smoothstep(0, 0.12, fall)


@generator
def gen_spark(u, v, rng, s):
    r, _ = _polar(u, v)
    x, y = np.abs(u * 2 - 1), np.abs(v * 2 - 1)
    star = np.clip(1 - (np.sqrt(x) + np.sqrt(y)), 0, 1)
    i = np.clip(np.exp(-r * 6) + star * 1.6, 0, 1)
    return i, i * smoothstep(0, 0.1, 1 - r)


@generator
def gen_smoke(u, v, rng, s):
    r, _ = _polar(u, v)
    n = _cells(4, s)
    d = fbm(u, v, n, n, rng, 5)
    body = smoothstep(0.0, 0.7, 1 - r + d * 0.55)
    return np.clip(0.45 + 0.6 * d + 0.3 * (1 - v), 0, 1), body * smoothstep(0, 0.15, 1 - r)


@generator
def gen_crystal(u, v, rng, s):
    # Bright at the tip (v = 0), with refraction-like diagonal bands and a few internal fractures.
    bands = 0.5 + 0.5 * np.sin((u * 2 + v * 5 * s) * np.pi + 3 * fbm(u, v, 3, 3, rng, 3))
    _, f, cell = worley(u, v, _cells(3, s), _cells(5, s), rng)
    crack = 1 - smoothstep(0.0, 0.07, 2 * f)
    i = np.clip(0.20 + 0.36 * (1 - v) ** 1.5 + 0.14 * bands + 0.14 * cell + 0.45 * crack, 0, 1)
    return i, np.ones_like(i)


@generator
def gen_frost(u, v, rng, s):
    # Radial ground frost: feathery branches that thin out toward the rim.
    r, th = _polar(u, v)
    tu = th / (2 * np.pi) + 0.5
    warp = fbm(u, v, 5, 5, rng, 4)
    spokes = _cells(11, s)
    _, f, _ = worley(tu + warp * 0.02, r * 0.5 + warp * 0.03, spokes, 3, rng)
    _, g, _ = worley(u + warp * 0.02, v, _cells(14, s), _cells(14, s), rng)
    vein = 1 - smoothstep(0, 0.10, 2 * f)
    fine = 1 - smoothstep(0, 0.12, 2 * g)
    rim = 0.80 + 0.22 * warp + 0.10 * np.abs(np.sin(tu * np.pi * spokes))
    fall = 1 - smoothstep(0.25, 1.0, r / rim)
    i = np.clip(0.18 + 0.75 * vein + 0.40 * fine + 0.25 * warp + 0.25 * np.exp(-r * 5), 0, 1)
    a = np.clip(fall * (0.40 + 0.75 * vein + 0.45 * fine + 0.3 * warp), 0, 1)
    return i, a * (1 - smoothstep(0.92, 1.0, r))


@generator
def gen_snowflake(u, v, rng, s):
    # One arm, folded into six-fold symmetry with mirrored halves.
    r, th = _polar(u, v)
    sector = np.pi / 3
    a = np.abs((th + sector / 2) % sector - sector / 2)
    x, y = r * np.cos(a), r * np.sin(a)
    d = np.where(x < 0.86, y, np.hypot(x - 0.86, y))  # main spine
    n = int(np.clip(round(4 * s), 2, 9))
    for k in range(n):
        base = 0.20 + 0.60 * k / n + rng.uniform(-0.02, 0.02)
        length = (0.30 - 0.20 * k / n) * rng.uniform(0.8, 1.15)
        ang = np.deg2rad(60)
        px, py = x - base, y
        t = np.clip(px * np.cos(ang) + py * np.sin(ang), 0, length)
        d = np.minimum(d, np.hypot(px - t * np.cos(ang), py - t * np.sin(ang)) + 0.004)
    hexagon = np.abs(x * np.cos(sector / 2) + y * np.sin(sector / 2) - 0.15)
    d = np.minimum(d, np.where(r < 0.26, hexagon, 9))
    line = 1 - smoothstep(0.010, 0.022, d)
    glow = np.exp(-d * 26) * 0.55
    fade = 1 - smoothstep(0.86, 0.99, r)
    return np.clip(line + glow, 0, 1) * fade, np.clip(line + glow, 0, 1) * fade


def mask(kind: str, u: np.ndarray, v: np.ndarray, rng: np.random.Generator) -> np.ndarray | float:
    if kind == "slash":
        return gen_slash(u, v, rng, 1.0)[1]
    if kind == "radial":
        return 1 - smoothstep(0.55, 0.98, _polar(u, v)[0])
    if kind == "band":
        return smoothstep(0, 0.12, v) * (1 - smoothstep(0.45, 1, v))
    return 1.0


# Generators that already shape their own alpha; "auto" leaves them alone.
SELF_MASKED = {"slash", "shockwave", "glow", "flare", "spark", "smoke", "frost", "snowflake"}
AUTO_MASK = {"arc": "slash", "plane": "radial", "contour": "radial", "sprite": "radial", "ring": "band",
             "cone": "band", "cylinder": "band"}


def resolve_mask(requested: str, generator_name: str, shape: str) -> str:
    if requested != "auto":
        return requested
    return "none" if generator_name in SELF_MASKED else AUTO_MASK.get(shape, "none")


def hex_rgb(c: str) -> np.ndarray:
    return np.array([int(c[i : i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def ramp(intensity: np.ndarray, palette: dict[str, str | None]) -> np.ndarray:
    primary = hex_rgb(palette["primary"])
    shadow = hex_rgb(palette["shadow"]) if palette.get("shadow") else primary * [0.30, 0.42, 0.62]
    stops = np.stack([shadow, primary, hex_rgb(palette["secondary"]), hex_rgb(palette["core"])])
    x = np.array([0.0, 0.42, 0.74, 0.96], np.float32)
    return np.stack([np.interp(intensity, x, stops[:, c]) for c in range(3)], -1).astype(np.float32)


def to_rgba(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """8-bit RGBA. Invisible pixels get the mean edge color, which avoids dark fringes when filtered."""
    out = np.empty((*alpha.shape, 4), np.uint8)
    out[..., :3] = np.clip(rgb * 255 + 0.5, 0, 255)
    out[..., 3] = np.clip(alpha * 255 + 0.5, 0, 255)
    faint = (out[..., 3] > 0) & (out[..., 3] < 48)
    if faint.any():
        out[out[..., 3] == 0, :3] = out[faint][:, :3].mean(0).astype(np.uint8)
    return out


def generate(kind: str, size: int | tuple[int, int], seed: int, palette: dict, scale: float = 1.0,
             intensity: float = 1.0, mask_kind: str = "none") -> np.ndarray:
    """Render a texture as an (h, w, 4) uint8 array."""
    w, h = (size, size) if isinstance(size, int) else size
    u, v = grid(w, h)
    i, a = GENERATORS[kind](u, v, np.random.default_rng([seed, 1]), scale)
    a = a * mask(mask_kind, u, v, np.random.default_rng([seed, 2]))
    if intensity != 1.0:
        i, a = np.clip(i * intensity, 0, 1), np.clip(a * intensity, 0, 1)
    return to_rgba(ramp(i, palette), a)
