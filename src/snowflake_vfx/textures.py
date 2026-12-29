"""Procedural texture generators.

A generator returns (intensity, alpha), each 0..1. Intensity is mapped through the effect's palette,
so one generator can serve ice, fire or poison. Texture space: u runs left to right, v top to bottom.
On arcs, u follows the sweep (1 = leading tip) and v goes from the outer edge (0) to the inner edge (1).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from PIL import Image, ImageDraw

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
def gen_slash(u, v, rng, s, soft_tip=False):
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
    tip = (1 - smoothstep(0.72, 0.985, u + 0.22 * v * (1 - v) + 0.16 * v)
           if soft_tip else 1 - smoothstep(0.93, 0.995, u))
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


@generator
def gen_bolt(u, v, rng, s):
    # Lightning from top to bottom: one jagged main stroke with a few thinner branches.
    def stroke(x0, x1, v0, v1, rough, thin):
        n = 2 ** int(np.clip(round(4 + np.log2(max(s, 0.25))), 3, 6)) + 1
        x = np.linspace(x0, x1, n)
        step, amp = (n - 1) // 2, rough
        while step >= 1:  # midpoint displacement
            x[step:-1:2 * step] += rng.uniform(-amp, amp, len(x[step:-1:2 * step]))
            step, amp = step // 2, amp * 0.55
        center = np.interp(v, np.linspace(v0, v1, n), x)
        inside = smoothstep(v0 - 0.02, v0 + 0.02, v) * (1 - smoothstep(v1 - 0.03, v1 + 0.01, v))
        taper = 1 - 0.6 * np.clip((v - v0) / max(v1 - v0, 1e-3), 0, 1)
        d = np.abs(u - center) / (thin * taper)
        return (np.exp(-(d**2)) + 0.35 * np.exp(-d * 0.55)) * inside, center

    total, main = stroke(0.5, 0.5, 0.03, 0.97, 0.16, 0.016)
    for k in range(int(np.clip(round(3 * s), 1, 6))):
        v0 = rng.uniform(0.12, 0.65)
        x0 = float(main[np.argmin(np.abs(v[:, 0] - v0)), 0])
        side = -1 if k % 2 else 1
        branch, _ = stroke(x0, np.clip(x0 + side * rng.uniform(0.12, 0.3), 0.08, 0.92), v0,
                           min(v0 + rng.uniform(0.15, 0.32), 0.95), 0.05, 0.009)
        total = np.maximum(total, branch * 0.8)
    i = np.clip(total * 1.1, 0, 1) * smoothstep(0, 0.08, u) * smoothstep(0, 0.08, 1 - u)
    return i, i


@generator
def gen_wisp(u, v, rng, s):
    # One tongue of flame: wide and soft at the bottom, licking up to a point.
    n = _cells(3, s)
    warp = fbm(u, v, n, _cells(4, s), rng, 4)
    x = (u * 2 - 1) + (warp * 0.75 + 0.18 * np.sin(v * 7 + rng.random() * 6.28)) * (1 - v) ** 0.8
    width = 0.10 + 0.58 * np.clip(v, 0, 1) ** 0.75 * (1 - smoothstep(0.72, 1.0, v) * 0.75)
    body = 1 - smoothstep(0.15, 1.0, np.abs(x) / width)
    ends = smoothstep(0.02, 0.35, v) * (1 - smoothstep(0.80, 0.99, v))
    a = np.clip(body * ends * (1 + 0.5 * warp), 0, 1)
    return np.clip(a * (0.35 + 0.85 * v) + 0.2 * warp * a, 0, 1), a * smoothstep(0, 0.06, u) * smoothstep(0, 0.06, 1 - u)


@generator
def gen_rune(u, v, rng, s):
    # A magic circle: rings, a star polygon and a band of invented glyphs.
    r, th = _polar(u, v)
    x, y = u * 2 - 1, v * 2 - 1

    def line(d, w=0.008):
        return 1 - smoothstep(w, w + 0.010, np.abs(d))

    out = np.maximum.reduce([line(r - 0.92, 0.010), line(r - 0.72), line(r - 0.69, 0.004), line(r - 0.24)])
    corners = int(np.clip(round(6 * s), 5, 9))
    angles = np.arange(corners) / corners * 2 * np.pi - np.pi / 2
    points = np.stack([np.cos(angles), np.sin(angles)], 1) * 0.69
    for k in range(corners):
        (ax, ay), (bx, by) = points[k], points[(k + 2) % corners]
        t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
        out = np.maximum(out, line(np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)), 0.005))
    glyphs = 24
    sector = (th / (2 * np.pi) + 0.5) * glyphs
    cell = np.floor(sector).astype(int) % glyphs
    gx, gy = sector - np.floor(sector) - 0.5, (r - 0.82) / 0.07
    marks = rng.integers(0, 2, (glyphs, 5))
    marks[marks.sum(1) == 0, 0] = 1
    strokes = [line(gx + 0.18, 0.045), line(gx - 0.18, 0.045), line(gy - 0.55, 0.13), line(gy + 0.55, 0.13),
               line(gy - gx * 3, 0.16)]
    glyph = np.zeros_like(r)
    for k, stroke in enumerate(strokes):
        glyph = np.maximum(glyph, stroke * marks[cell, k])
    out = np.maximum(out, glyph * (np.abs(gx) < 0.27) * (np.abs(gy) < 0.75))
    out = out * (1 - smoothstep(0.94, 0.99, r))
    return np.clip(out * 0.95, 0, 1), out


@generator
def gen_streak(u, v, rng, s):
    # For beams and trails: u runs along the ribbon and repeats, v goes across it.
    n = _cells(4, s)
    d = np.abs(v * 2 - 1)
    flow = 0.5 + 0.7 * fbm(u, v, n, _cells(6, s), rng, 3)
    core = np.exp(-((d / 0.16) ** 2))
    soft = np.clip(1 - d, 0, 1) ** 2
    i = np.clip(core + soft * flow * 0.7, 0, 1)
    return i, np.clip(core + soft * (0.35 + 0.65 * flow), 0, 1) * (1 - smoothstep(0.85, 1.0, d))


def outside(outline: list[list[float]], w: int, h: int) -> np.ndarray:
    """1 outside a polygon given in texture coordinates and 0 inside it, with smooth edges."""
    fine = 4
    canvas = Image.new("L", (w * fine, h * fine), 255)
    ImageDraw.Draw(canvas).polygon([(x * w * fine, y * h * fine) for x, y in outline], fill=0)
    return np.asarray(canvas.resize((w, h), Image.BOX), np.float32) / 255


def mask(kind: str, u: np.ndarray, v: np.ndarray, rng: np.random.Generator, outline=None) -> np.ndarray | float:
    if kind == "outside":
        return outside(outline, u.shape[1], u.shape[0])
    if kind == "slash":
        return gen_slash(u, v, rng, 1.0)[1]
    if kind == "radial":
        return 1 - smoothstep(0.55, 0.98, _polar(u, v)[0])
    if kind == "band":
        return smoothstep(0, 0.12, v) * (1 - smoothstep(0.45, 1, v))
    return 1.0


# Generators that already shape their own alpha; "auto" leaves them alone.
SELF_MASKED = {"slash", "shockwave", "glow", "flare", "spark", "smoke", "frost", "snowflake", "bolt", "wisp", "rune",
               "streak", "ring", "void", "swirl", "clock", "hologram", "bubble", "crescent", "jellyfish", "flames",
               "strokes", "lash", "liquid", "lava", "matte", "water", "leaf", "bark", "brass", "dial", "gleam",
               "event_horizon", "rapids", "gaze", "splinter", "rim_metal", "ember_sky", "rift", "abyss_rift", "abyss", "maelstrom", "rend", "hide", "rim", "nebula",
               "shreds", "throat", "jaws", "smolder", "fibers", "starfield", "cloudbank", "shaft"}
AUTO_MASK = {"arc": "slash", "plane": "radial", "contour": "radial", "sprite": "radial", "ring": "band",
             "cone": "band", "cylinder": "band", "bolt": "band", "lash": "band"}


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
             intensity: float = 1.0, mask_kind: str = "none", cuda: bool = False,
             soft_tip: bool = False, outline=None) -> np.ndarray:
    """Render a texture as an (h, w, 4) uint8 array."""
    w, h = (size, size) if isinstance(size, int) else size
    u, v = grid(w, h)
    rng = np.random.default_rng([seed, 1])
    if cuda:
        from . import accelerator

        def kernel():
            xp = accelerator.device()
            light, alpha = GENERATORS[kind](xp.asarray(u), xp.asarray(v), rng, scale)
            return xp.asnumpy(light), xp.asnumpy(alpha)

        i, a = accelerator.compute(kernel)
    elif soft_tip and kind == "slash":
        i, a = gen_slash(u, v, rng, scale, True)
    else:
        i, a = GENERATORS[kind](u, v, rng, scale)
    a = a * mask(mask_kind, u, v, np.random.default_rng([seed, 2]), outline)
    if intensity != 1.0:
        i, a = np.clip(i * intensity, 0, 1), np.clip(a * intensity, 0, 1)
    return to_rgba(ramp(i, palette), a)


def _blur(a: np.ndarray, sigma_x: float, sigma_y: float, wrap: bool) -> np.ndarray:
    """Gaussian blur; outside the image counts as empty, or as the other side when u wraps around."""
    for axis, sigma in ((1, sigma_x), (0, sigma_y)):
        if sigma < 0.3:
            continue
        reach = min(max(1, int(sigma * 3)), a.shape[axis])
        k = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
        k /= k.sum()
        pad = [(0, 0), (0, 0)]
        pad[axis] = (reach, reach)
        wide = np.pad(a, pad, mode="wrap" if wrap and axis == 1 else "constant")
        a = np.apply_along_axis(np.convolve, axis, wide, k, "valid")
    return a


def widened(shape: tuple[int, int], pad: tuple[float, float, float, float], limit: int = 1024):
    """Canvas size, size of the original inside it and its corner, each as (x, y)."""
    h, w = shape
    left, right, top, bottom = pad
    full_w, full_h = 1 + left + right, 1 + top + bottom
    out_w = min(limit, int(np.ceil(w * full_w / 8)) * 8)
    out_h = min(limit, int(np.ceil(h * full_h / 8)) * 8)
    inner = (max(1, round(out_w / full_w)), max(1, round(out_h / full_h)))
    corner = min(round(out_w * left / full_w), out_w - inner[0]), min(round(out_h * top / full_h), out_h - inner[1])
    return (out_w, out_h), inner, corner


def widen(values: np.ndarray, pad: tuple[float, float, float, float]) -> np.ndarray:
    """A plain map that fits a texture with a halo of the same `pad`."""
    (w, h), inner, (x, y) = widened(values.shape, pad)
    out = np.zeros((h, w), np.float32)
    out[y : y + inner[1], x : x + inner[0]] = np.asarray(Image.fromarray(values).resize(inner, Image.BILINEAR))
    return out


def add_halo(rgba: np.ndarray, color: str, strength: float, pad: tuple[float, float, float, float],
             reach: tuple[float, float], wrap: bool = False, limit: int = 1024) -> np.ndarray:
    """Surround a texture with a glow of its own shape.

    `pad` widens the canvas on the left, right, top and bottom, and `reach` is how far the light spreads along u and
    v; both are shares of the original size. The caller enlarges the geometry by the same shares.
    """
    full_w, full_h = 1 + pad[0] + pad[1], 1 + pad[2] + pad[3]
    (out_w, out_h), inner, (x0, y0) = widened(rgba.shape[:2], pad, limit)
    source = rgba.astype(np.float32) / 255
    source[..., :3] *= source[..., 3:]
    canvas = np.zeros((out_h, out_w, 4), np.float32)
    canvas[y0 : y0 + inner[1], x0 : x0 + inner[0]] = np.stack([
        np.asarray(Image.fromarray(source[..., c]).resize(inner, Image.BILINEAR)) for c in range(4)], -1)
    # Light comes from what is bright, not only from what is opaque.
    light = canvas[..., 3] * (0.35 + 0.65 * canvas[..., :3].max(-1) / np.maximum(canvas[..., 3], 1e-4))
    small = (min(out_w, 160), min(out_h, 160))
    seed = np.asarray(Image.fromarray(light).resize(small, Image.BOX))
    sx, sy = reach[0] * small[0] / full_w, reach[1] * small[1] / full_h
    halo = np.zeros_like(seed)
    for share, weight in ((0.16, 0.9), (0.42, 0.9)):
        blurred = _blur(seed, sx * share, sy * share, wrap)
        halo += weight * blurred / max(float(blurred.max()), 1e-4) * min(1.0, float(seed.max()) * 1.2)
    halo = np.asarray(Image.fromarray(halo.astype(np.float32)).resize((out_w, out_h), Image.BICUBIC))
    # Nothing may touch the edge of the canvas, or the geometry's outline would show.
    u, v = (np.arange(out_w) + 0.5) / out_w, ((np.arange(out_h) + 0.5) / out_h)[:, None]
    edge = np.ones((out_h, out_w), np.float32)
    if not wrap:
        edge *= smoothstep(0, 0.10, u) * smoothstep(0, 0.10, 1 - u)
    edge *= smoothstep(0, 0.12, v) * smoothstep(0, 0.12, 1 - v)
    halo = (1 - np.exp(-np.clip(halo, 0, None) * strength * 0.8)) * edge
    total = canvas[..., 3] + halo * (1 - canvas[..., 3])
    rgb = (canvas[..., :3] + (halo * (1 - canvas[..., 3]))[..., None] * hex_rgb(color)) / np.maximum(total, 1e-4)[..., None]
    return to_rgba(rgb, total)


from . import abyss, symbols, torn  # noqa: F401  Registers generators after their helpers are defined.
