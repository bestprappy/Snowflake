"""Texture generators for torn space: rifts, what lies behind them, dark blades and cracked hide.

They suit a palette whose shadow is almost black, whose primary is a deep violet and whose secondary is red: the dark
parts become the void, the middle its colder light and the bright parts its burning edges.
"""

from __future__ import annotations

import numpy as np

from .mesh import lens_half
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
def gen_abyss_rift(u, v, rng, s):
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
    n = _cells(4, s)
    bend = (0.9 * fbm(u, v, n, n, rng, 4) + 0.35 * fbm(u, v, 4 * n, 4 * n, rng, 3)) * smoothstep(0.0, 0.25, r)
    i, a = np.zeros_like(r), np.zeros_like(r)
    for _ in range(_cells(64, s)):
        at, start, length, width = rng.uniform(0, 2 * np.pi), rng.uniform(0.02, 0.66), rng.uniform(0.14, 0.46), rng.uniform(0.03, 0.22)
        tone = rng.choice([0.22, 0.36, 0.60, 0.84], p=[0.34, 0.30, 0.22, 0.14])  # most of it is dim, a few tongues burn
        t = (r - start) / length
        d = np.abs((wind + bend - at + np.pi) % (2 * np.pi) - np.pi) / np.maximum(width * np.clip(t * (1 - t) * 4, 0, 1) ** 0.8, 1e-4)
        # A sharp edge on one side and a soft inside make it a flame and not a line.
        flame = (1 - smoothstep(0.55, 1.0, d)) * ((t > 0) & (t < 1))
        i = np.maximum(i, flame * tone * (0.35 + 0.65 * smoothstep(0.0, 0.9, d)))
        a = np.maximum(a, flame)
    core = np.exp(-r / 0.085) * np.clip(0.75 + 2.2 * fbm(u, v, 14, 14, rng, 3), 0.1, 1.1)
    out = np.clip(np.maximum(i, core) + 0.12 * np.exp(-r / 0.22), 0, 1)
    solid = np.maximum(a, np.exp(-r / 0.16))  # between the flames the depth behind them shows
    return out, solid * (1 - smoothstep(0.62, 0.97, r + 0.12 * fbm(u, v, 7, 7, rng, 3)))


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


# ------------------------------------------------------------------------------------- openings with a depth, for `window`


def _teeth(u, rng, count: int, lean: float = 0.35, sharp: float = 1.0):
    """How far flames reach at u, 0 to 1, as smooth pointed tongues of every size. It repeats."""
    out = np.zeros_like(u)
    for _ in range(count):
        at, half, tall = rng.random(), rng.uniform(0.35, 1.0) * 1.6 / count, rng.uniform(0.25, 1.0) ** 1.4
        d = ((u - at + 0.5) % 1 - 0.5) / half + lean
        side = np.where(d < 0, 1 + lean, 1 - lean) if abs(lean) < 1 else 1
        out = np.maximum(out, tall * np.clip(1 - np.abs(d) / side, 0, 1) ** (1.5 * sharp))
    return out


def _blades(u, v, rng, count: int, wide: tuple[float, float], long: tuple[float, float], bend: float):
    """Curved, tapered strokes that repeat in both directions: (which of them covers most, its light side)."""
    cover, light = np.zeros_like(u), np.zeros_like(u)
    for _ in range(count):
        x, y = (u - rng.random() + 0.5) % 1 - 0.5, (v - rng.random() + 0.5) % 1 - 0.5
        a, half, width = rng.normal(0, 0.5), rng.uniform(*long) / 2, rng.uniform(*wide)
        along, across = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
        t = along / half
        d = (across - bend * rng.uniform(-1, 1) * half * (t**2 - 0.35)) / np.maximum(width * np.clip(1 - t**2, 0, 1) ** 0.9, 1e-4)
        on = (1 - smoothstep(0.55, 1.0, np.abs(d))) * (np.abs(t) < 1)
        light = np.where(on > cover, smoothstep(-1.0, 0.9, d), light)
        cover = np.maximum(cover, on)
    return cover, light


def _shaded(i, edge, reach: float, soft: float):
    """A wall where `edge` is above 0, which casts a soft shadow on whatever lies deeper."""
    solid = smoothstep(-soft / 2, soft, edge)
    shadow = 0.85 * np.exp(np.minimum(edge, 0) / reach)
    return np.clip(np.where(edge > -soft / 2, i, 0.015), 0, 1), np.maximum(solid, shadow)


@generator
def gen_rim(u, v, rng, s):
    """The burning edge of a lens, with nothing inside: a white-hot line, red tongues that lick inward, and a soft glow around it."""
    x, y = 2 * u - 1, 2 * v - 1
    up, down = lens_half(np.clip(x, -1, 1))
    half = np.where(y < 0, up, down)
    out = np.abs(y) - half  # below 0 is inside
    warp = u + 0.10 * (np.abs(y) - half) * np.sign(x) + 0.006 * fbm(u, v, 6, 6, rng, 2)
    reach = np.where(y < 0, _teeth(warp, rng, _cells(26, s)), _teeth(warp, rng, _cells(26, s), -0.35))
    depth = (0.035 + 0.24 * reach) * np.clip(half / 0.5, 0.05, 1)
    k = -out / np.maximum(depth, 1e-3)
    tongue = 1 - smoothstep(0.72, 1.0, k)
    line = np.exp(-((out / np.where(out > 0, 0.030, 0.034)) ** 2))
    glow = np.exp(-np.clip(out, 0, None) / 0.085) * np.clip(half / 0.05, 0, 1)
    body = 0.52 + 0.22 * np.exp(-np.clip(k, 0, None) * 1.6)
    i = np.where(out > 0, 0.66 + 0.34 * line, np.maximum(body, line))
    # The light of the edge falls inward too, so the walls behind it seem to burn.
    inner = 0.85 * np.exp(-np.clip(-out, 0, None) / 0.10) * np.clip(half / 0.12, 0, 1)
    a = np.where(out > 0, np.maximum(0.8 * glow, line), np.maximum(np.maximum(tongue, line), inner))
    return np.clip(i, 0, 1), np.clip(a, 0, 1) * smoothstep(1.0, 0.985, np.abs(x)) * smoothstep(1.0, 0.92, np.abs(y))


@generator
def gen_nebula(u, v, rng, s):
    """The far end of a dark dimension: folded clouds, thin burning seams and a few stars. It repeats in both directions."""
    n = _cells(3, s)
    a, b = fbm(u, v, n, n, rng, 4), fbm(u, v, n, n, rng, 4)
    x, y = u + 0.16 * a, v + 0.16 * b
    cloud = np.clip(0.5 + 1.15 * fbm(x, y, n, n, rng, 5), 0, 1)
    fold = 1 - np.abs(fbm(x + 0.05 * b, y, 2 * n, 2 * n, rng, 4)) * 2.6
    i = 0.02 + 0.40 * cloud**2.2 + 0.10 * np.clip(fold, 0, 1) * cloud
    seam = np.clip(1 - np.abs(fbm(x, y + 0.05 * a, n, n, rng, 4)) * 9, 0, 1) ** 2 * smoothstep(0.45, 0.8, cloud)
    i = np.maximum(i, 0.74 * seam)
    spot, _, cell = worley(u, v, _cells(16, s), _cells(16, s), rng)
    star = np.exp(-((spot / (0.035 + 0.05 * cell)) ** 2)) * (cell > 0.86)
    return np.clip(np.maximum(i, star), 0, 1), np.ones_like(u)


@generator
def gen_shreds(u, v, rng, s):
    """Torn, curved blades that float in the dark: violet, some red and a few pale. It repeats in both directions."""
    i, a = np.zeros_like(u), np.zeros_like(u)
    for count, wide, long, low, high in ((_cells(13, s), (0.018, 0.055), (0.30, 0.75), 0.14, 0.46), (_cells(9, s), (0.010, 0.030), (0.25, 0.60), 0.44, 0.72),
                                         (_cells(6, s), (0.003, 0.007), (0.12, 0.30), 0.90, 0.99)):
        cover, light = _blades(u, v, rng, count, wide, long, 0.28)
        i, a = i * (1 - cover) + cover * (low + (high - low) * light), np.maximum(a, cover)
    return np.clip(i, 0, 1), np.clip(a, 0, 1)


@generator
def gen_smolder(u, v, rng, s):
    """Rolling smoke with embers glowing in its folds, to drift behind an opening. It repeats in both directions."""
    n = _cells(3, s)
    a, b = fbm(u, v, n, n, rng, 4), fbm(u, v, n, n, rng, 4)
    x, y = u + 0.10 * a, v + 0.10 * b
    puffs = np.zeros_like(u)
    for cells, share in ((_cells(5, s), 1.0), (_cells(10, s), 0.5), (_cells(20, s), 0.25)):  # round heads on round heads
        near = worley(x % 1, y % 1, cells, cells, rng)[0]
        puffs += share * np.clip(1 - 1.25 * near, 0, 1)
    body = np.clip(0.5 + 1.3 * fbm(x, y, n, n, rng, 3), 0, 1)
    thick = body * 0.75 + puffs * 0.42
    a = smoothstep(0.46, 0.78, thick)
    ember = smoothstep(0.35, 0.85, np.clip(0.5 + 1.4 * fbm(u, v, n, n, rng, 3), 0, 1)) * (1 - smoothstep(0.30, 0.75, puffs))
    return np.clip(0.03 + 0.22 * puffs * a + 0.62 * ember * a, 0, 1), a * 0.96


@generator
def gen_throat(u, v, rng, s):
    """The walls behind a lens-shaped opening: solid all around, with ragged tongues along the hole. The hole is as large as the lens
    when the window is 1.6 times as large as the geometry."""
    x, y = (2 * u - 1) * 1.6, (2 * v - 1) * 1.6
    up, down = lens_half(np.clip(x, -1, 1))
    half = np.where(y < 0, up, down)
    out = np.where(np.abs(x) < 1, np.abs(y) - half, np.hypot(np.abs(x) - 1, y))
    warp = u * 1.6 + 0.12 * (np.abs(y) - half) * np.sign(x)
    reach = np.where(y < 0, _teeth(warp, rng, _cells(17, s), 0.4), _teeth(warp, rng, _cells(17, s), -0.4)) * np.clip(half / 0.4, 0, 1)
    edge = out + 0.30 * reach  # below 0 is open
    streak = np.clip(0.5 + 0.8 * fbm(u, v, _cells(22, s), 3, rng, 3), 0, 1)
    i = 0.05 + 0.30 * streak * np.exp(-np.clip(edge, 0, None) / 0.30) + 0.36 * np.exp(-np.clip(edge, 0, None) / 0.055)
    return _shaded(i, edge, 0.16, 0.012)


def _ledge(u, rng, count: int):
    """A broken rock edge at u: long straight breaks with sudden steps, and a shade for each of them. It repeats."""
    at = np.sort((np.arange(count) + rng.uniform(0.05, 0.95, count)) / count)
    tall = np.where(rng.random(count) > 0.66, rng.uniform(0.5, 1.0, count), rng.uniform(0.0, 0.32, count))
    shade = rng.uniform(0.35, 1.0, count)
    w = u % 1
    k = np.searchsorted(at, w.ravel()).reshape(w.shape)
    high = np.interp(w, np.r_[at[-1] - 1, at, at[0] + 1], np.r_[tall[-1], tall, tall[0]])
    return high, shade[k % count]


@generator
def gen_jaws(u, v, rng, s):
    """The walls of a long cut: broken rock above and below, in facets with a lit and a dark side. The gap is half as high as the
    texture, which repeats from left to right."""
    y = np.abs(v - 0.5) * 2 - 0.5  # below 0 is the gap
    lean = u + np.where(v < 0.5, 0.05, -0.04) * y
    (a, sa), (b, sb) = _ledge(lean, rng, _cells(15, s)), _ledge(lean, rng, _cells(17, s))
    reach, slab = np.where(v < 0.5, a, b), np.where(v < 0.5, sa, sb)
    edge = y + 0.17 * reach
    n = _cells(13, s)
    _, crack, one = worley(u, v, n, _cells(9, s), rng)
    two = worley(u, v, 2 * n, _cells(17, s), rng)[2]
    facet = 0.45 * slab + 0.35 * one + 0.20 * two
    deep = np.clip(edge, 0, None)
    i = 0.05 + 0.85 * facet**1.7 * np.exp(-deep / 0.26) * (0.55 + 0.45 * smoothstep(0.0, 0.05, crack))
    lip = np.exp(-deep / 0.010) * np.clip(1.6 * slab - 0.55, 0, 1)  # an uneven hot edge, only on some of the breaks
    return _shaded(np.maximum(i, 0.74 * lip), edge, 0.13, 0.006)
