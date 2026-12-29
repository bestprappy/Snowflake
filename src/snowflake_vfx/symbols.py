"""Texture generators for recognizable shapes: rings, clocks, screens, bubbles and brush strokes."""

from __future__ import annotations

import numpy as np

from .noise import fbm, smoothstep, worley
from .textures import _cells, _polar, generator


@generator
def gen_event_horizon(u, v, rng, s):
    """Dark sphere with a narrow rim and stratified light bent around its poles."""
    x, y = 2 * u - 1, 2 * v - 1
    radius = np.hypot(x, y)
    edge = np.abs(radius - 0.69)
    turbulence = fbm(u, v, _cells(8, s), _cells(24, s), rng, 3)
    latitude = y * (1 + 0.7 * x**2) + 0.025 * turbulence
    bands = np.exp(-((np.sin(latitude * 26 * s + 0.5 * np.sin(9 * x)) / 0.43) ** 2))
    bands *= np.clip(0.15 + np.abs(latitude) + 0.5 * turbulence, 0, 1)
    rim = np.exp(-((edge / 0.056) ** 2))
    inside = 1 - smoothstep(0.65, 0.71, radius)
    corona = np.exp(-edge * 11) * np.clip(0.7 + turbulence, 0, 1)
    light = np.clip(1.25 * rim + 0.72 * bands * inside + corona * (1 - inside), 0, 1)
    alpha = np.clip(inside + rim + corona, 0, 1) * (1 - smoothstep(0.88, 0.99, radius))
    return light, alpha


@generator
def gen_rapids(u, v, rng, s):
    """Broken spiral filaments with gaps and torn, bright edges."""
    r, angle = _polar(u, v)
    flow = angle + 3.6 * r
    x, y = r * np.cos(flow), r * np.sin(flow)
    noise = fbm(x, y, _cells(4, s), _cells(5, s), rng, 4)
    warped = r + 0.072 * noise
    foam = fbm(warped, np.sin(flow), _cells(24, s), _cells(3, s), rng, 4)
    ridges = np.exp(-((np.sin(36 * warped + 1.3 * noise) / 0.33) ** 2))
    light = np.clip(0.2 + foam + 0.55 * ridges + 0.4 * noise, 0, 1)
    envelope = smoothstep(0.06, 0.26, r) * (1 - smoothstep(0.62, 0.98, r))
    return light, envelope * np.clip(0.19 + 1.35 * light, 0, 1)


@generator
def gen_gaze(u, v, rng, s):
    """Mirrored tapered slashes and a diffuse penumbra."""
    x = np.abs(u - 0.5)
    d = v - 0.59 + 0.76 * x
    width = np.maximum(0, 1 - ((x - 0.175) / 0.143) ** 2)
    eye = np.exp(-((d / (0.055 * width + 0.001)) ** 2)) * smoothstep(0, 0.3, width)
    haze = np.exp(-((d / 0.12) ** 2) - ((x - 0.17) / 0.17) ** 2)
    return np.clip(eye + 0.48 * haze, 0, 1), np.clip(eye + 0.82 * haze, 0, 1)

@generator
def gen_splinter(u, v, rng, s):
    """A broken tapered brush stroke with a white spine and a hooked tip."""
    along = np.clip((u - 0.06) / 0.88, 0, 1)
    path = np.interp(along, [0, 0.23, 0.45, 0.75, 0.86, 1], [0.65, 0.53, 0.57, 0.39, 0.41, 0.29])
    width = np.maximum(np.sin(np.pi * along), 0) ** 0.9 * (0.028 + 0.1 * along**3)
    grain = fbm(u, v, _cells(7, s), 35, rng, 3)
    distance = np.abs(v - path + 0.014 * grain) / np.maximum(width, 0.0001)
    edge = (1 - smoothstep(0.58, 1.25, distance)) * smoothstep(0, 0.004, width)
    return np.clip(1.15 - 0.72 * distance + 0.17 * grain, 0, 1), edge


def _line(d, w, soft=0.010):
    return 1 - smoothstep(w, w + soft, np.abs(d))


def _to_segment(x, y, ax, ay, bx, by):
    t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / max((bx - ax) ** 2 + (by - ay) ** 2, 1e-9), 0, 1)
    return np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))


@generator
def gen_ring(u, v, rng, s):
    # One clean ring of light. scale sets how thin it is.
    r, _ = _polar(u, v)
    d = np.abs(r - 0.80)
    core = np.exp(-((d * s / 0.022) ** 2))
    i = np.clip(core + 0.45 * np.exp(-d * s / 0.05), 0, 1) * (1 - smoothstep(0.90, 0.99, r))
    return i, i


@generator
def gen_void(u, v, rng, s):
    # A black hole: nothing in the middle, a burning rim and torn light around it.
    r, th = _polar(u, v)
    ring = 0.40
    turn = th / (2 * np.pi) + 0.5
    torn = 0.5 + 0.8 * fbm((turn + r * 0.35) % 1.0, r, _cells(9, s), 3, rng, 4)
    out = np.clip((r - ring) / (1 - ring), 0, 1)
    rim = np.exp(-(((r - ring) / 0.045) ** 2))
    light = np.exp(-out * 5.5) * (0.45 + 0.8 * torn) * (r > ring)
    i = np.clip(rim * 1.1 + light, 0, 1)
    hole = 1 - smoothstep(ring - 0.05, ring, r)
    return i * (1 - hole * (1 - rim)), np.clip(np.maximum(hole, i), 0, 1) * (1 - smoothstep(0.80, 0.99, r))


@generator
def gen_swirl(u, v, rng, s):
    # Brush strokes that circle the middle, as if the ground were stirred.
    r, th = _polar(u, v)
    turn = (th / (2 * np.pi) + 0.5 + r * 0.18) % 1.0
    strokes = np.zeros_like(r)
    for _ in range(_cells(22, s)):
        at, start, length = 0.22 + 0.72 * rng.random() ** 0.7, rng.random(), rng.uniform(0.15, 0.6)
        along = ((turn - start) % 1.0) / length
        width = rng.uniform(0.006, 0.026) * np.clip(np.sin(np.clip(along, 0, 1) * np.pi), 0, 1)
        line = np.exp(-(((r - at - 0.02 * np.sin(along * 5)) / np.maximum(width, 1e-4)) ** 2)) * (along < 1)
        strokes = np.maximum(strokes, line * rng.uniform(0.45, 1.0))
    haze = np.clip(0.5 + fbm(turn, r, 5, 9, rng, 3), 0, 1) * smoothstep(0.1, 0.5, r) * (1 - smoothstep(0.6, 0.98, r))
    i = np.clip(strokes + 0.22 * haze, 0, 1) * (1 - smoothstep(0.92, 0.99, r))
    return i, i


@generator
def gen_clock(u, v, rng, s):
    # A clock face with Roman numerals and two hands.
    r, th = _polar(u, v)
    x, y = u * 2 - 1, v * 2 - 1
    out = np.maximum.reduce([_line(r - 0.93, 0.012), _line(r - 0.87, 0.003), _line(r - 0.58, 0.004), _line(r - 0.10, 0.010)])
    minute = np.abs(((th / (2 * np.pi)) * 60) % 1.0 - 0.5)
    out = np.maximum(out, (minute > 0.42) * (r > 0.87) * (r < 0.93) * 0.9)
    numerals = ["XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI"]
    for k, text in enumerate(numerals):
        a = k / 12 * 2 * np.pi
        # Every numeral stands on the ring with its feet toward the middle.
        side, height = x * np.cos(a) + y * np.sin(a), x * np.sin(a) - y * np.cos(a) - 0.725
        if np.abs(side).min() > 0.2:
            continue
        gap = 0.052
        widths = [gap if c == "I" else gap * 1.8 for c in text]
        at = -sum(widths) / 2
        for c, w in zip(text, widths, strict=True):
            left, right, h = at + 0.012, at + w - 0.012, 0.085
            if c == "I":
                strokes = [((left + right) / 2, -h, (left + right) / 2, h)]
            elif c == "V":
                strokes = [(left, h, (left + right) / 2, -h), (right, h, (left + right) / 2, -h)]
            else:
                strokes = [(left, h, right, -h), (right, h, left, -h)]
            for ax, ay, bx, by in strokes:
                out = np.maximum(out, _line(_to_segment(side, height, ax, ay, bx, by), 0.007) * (height > -0.14))
            at += w
    for angle, length, wide in ((rng.uniform(0, 6.28), 0.50, 0.016), (rng.uniform(0, 6.28), 0.34, 0.024)):
        bx, by = np.cos(angle) * length, np.sin(angle) * length
        d = _to_segment(x, y, 0, 0, bx, by)
        out = np.maximum(out, _line(d, wide * np.clip(1 - np.hypot(x, y) / (length * 1.05), 0.15, 1)))
    glow = 0.16 * (1 - smoothstep(0.2, 0.93, r))
    return np.clip(out * 0.95 + glow, 0, 1), np.clip(out + glow, 0, 1) * (1 - smoothstep(0.95, 0.99, r))


@generator
def gen_hologram(u, v, rng, s):
    # A floating screen: corner brackets, a title bar and lines of unreadable code.
    x, y = np.abs(u * 2 - 1), np.abs(v * 2 - 1)
    box = np.maximum(x - 0.86, y - 0.66)
    inside = (box < 0).astype(np.float32)
    out = _line(box, 0.008) * np.maximum((x > 0.62) * (y > 0.45), 0.35)
    out = np.maximum(out, inside * (v < 0.265) * (v > 0.185) * 0.55)
    rows = _cells(9, s)
    row = np.floor((v - 0.31) / 0.48 * rows).astype(int)
    within = ((v - 0.31) / 0.48 * rows) % 1.0
    for k in range(rows):
        at = 0.11 + 0.05 * rng.integers(0, 3)
        for _ in range(rng.integers(2, 6)):
            length = rng.uniform(0.04, 0.2)
            if at + length > 0.88:
                break
            out = np.maximum(out, (row == k) * (within > 0.3) * (within < 0.7) * (u > at) * (u < at + length)
                             * rng.uniform(0.5, 1.0))
            at += length + 0.03
    scan = 0.10 + 0.05 * np.sin(v * 200)
    return np.clip(out + inside * scan, 0, 1), np.clip(out + inside * (0.22 + scan), 0, 1)


@generator
def gen_bubble(u, v, rng, s):
    # A thin sphere: bright at the rim, with a highlight and its reflection.
    r, th = _polar(u, v)
    x, y = u * 2 - 1, v * 2 - 1
    shell = np.clip(r / 0.9, 0, 1) ** 5 * (1 - smoothstep(0.88, 0.93, r))
    shimmer = 0.7 + 0.3 * np.sin(th * 3 + rng.random() * 6.28)
    light = np.exp(-(((x + 0.38) / 0.16) ** 2 + ((y + 0.42) / 0.11) ** 2)) + 0.4 * np.exp(
        -(((x - 0.42) / 0.12) ** 2 + ((y - 0.45) / 0.08) ** 2))
    i = np.clip(shell * shimmer + light, 0, 1)
    return i, np.clip(i + 0.10 * (r < 0.9), 0, 1)


@generator
def gen_crescent(u, v, rng, s):
    # A brush stroke bent into a half moon, thick in the middle, frayed at the ends.
    r, th = _polar(u, v)
    along = np.clip(np.abs(th) / 2.0, 0, 1.2)  # 0 in the middle of the stroke, 1 at its tips
    fray = fbm(u, v, _cells(5, s), _cells(5, s), rng, 4)
    hairs = 0.5 + 0.8 * fbm((th / (2 * np.pi) + 0.5) % 1.0, r, 3, _cells(26, s), rng, 3)
    width = 0.40 * np.clip(1 - along**1.6, 0, 1)
    d = (0.86 - r) / np.maximum(width, 1e-3)  # 0 at the outer edge, 1 at the inner edge
    body = smoothstep(-0.02, 0.10, d) * (1 - smoothstep(0.35, 1.0, d + fray * 0.5))
    edge = np.exp(-(((d - 0.12) / 0.14) ** 2)) * (width > 0.01)
    i = np.clip(edge + body * hairs * 0.8, 0, 1)
    return i, np.clip(edge + body * (0.4 + 0.8 * hairs), 0, 1) * (width > 0.004)


@generator
def gen_jellyfish(u, v, rng, s):
    x, y = (u * 2 - 1) / 0.62, (v - 0.36) / 0.27
    bell = np.hypot(x, np.minimum(y, 0))
    dome = (y < 0.12) * (1 - smoothstep(0.90, 0.98, bell))
    rim = np.exp(-(((bell - 0.90) / 0.09) ** 2)) * (y < 0.12) + _line(y - 0.10, 0.05, 0.08) * (np.abs(x) < 0.92)
    out = np.clip(rim, 0, 1) + 0.28 * dome * (1 + np.cos(x * 9))
    for k in range(_cells(7, s)):
        at, phase = -0.75 + 1.5 * k / max(_cells(7, s) - 1, 1), rng.random() * 6.28
        length = rng.uniform(0.36, 0.56)
        t = np.clip((v - 0.39) / length, 0, 1)
        wave = at * (1 - 0.25 * t) + 0.12 * np.sin(t * 8 + phase) * t
        out = np.maximum(out, np.exp(-(((x - wave) / 0.035) ** 2)) * (v > 0.39) * (1 - t) ** 0.7 * 0.9)
    i = np.clip(out, 0, 1)
    return i, np.clip(i + 0.15 * dome, 0, 1)


@generator
def gen_flames(u, v, rng, s):
    # A curtain of fire that joins at its sides: one solid base, torn into sharp tongues at the top.
    n = _cells(7, s)
    up = 1 - v
    lick = fbm(u, v * 0.6, n, 2, rng, 3)
    fine = fbm(u, v * 0.7, n * 2, 4, rng, 4)
    lean = u + 0.05 * fbm(u, v, 3, 3, rng, 3) * up * 2
    tongues = np.zeros_like(u)
    for k in range(n + 2):
        at = (k + rng.uniform(-0.25, 0.25)) / (n + 2)
        height, wide = rng.uniform(0.40, 0.98), rng.uniform(0.8, 1.5) / (n + 2)
        d = np.abs((lean - at + 0.5) % 1.0 - 0.5) / wide
        tongues = np.maximum(tongues, height * np.clip(1 - d**1.35, 0, 1))
    inside = np.maximum(tongues, 0.20) + 0.26 * lick + 0.15 * fine - up  # how far below the edge of the flame
    holes = smoothstep(0.02, 0.22, 0.42 + fine + 0.6 * lick - 0.55 * up)
    a = smoothstep(0.0, 0.07, inside) * (0.25 + 0.75 * holes) * (0.55 + 0.45 * smoothstep(0.0, 0.35, inside))
    a = a * smoothstep(0.0, 0.05, up) * (1 - smoothstep(0.90, 0.99, up))
    i = 0.22 + 0.55 * smoothstep(0.0, 0.62, inside + 0.25 * fine) * (0.55 + 0.45 * holes)
    return np.clip(i, 0, 1), np.clip(a, 0, 1)


@generator
def gen_strokes(u, v, rng, s):
    # Sharp brush strokes that circle the middle, each one broken, thick in the middle and pointed at its ends.
    r, th = _polar(u, v)
    turn = th / (2 * np.pi) + 0.5
    ink, tone = np.zeros_like(r), np.zeros_like(r)
    hairs = fbm(turn, r, 7, _cells(38, s), rng, 3)
    for _ in range(_cells(26, s)):
        at, start, length = 0.20 + 0.72 * rng.random() ** 0.75, rng.random(), rng.uniform(0.08, 0.42)
        along = ((turn - start) % 1.0) / length
        width = rng.uniform(0.006, 0.030) * np.clip(np.sin(np.clip(along, 0, 1) * np.pi), 0, 1) ** 1.4
        bend = rng.uniform(-0.10, 0.10) * (along - 0.5)  # strokes cross each other's circles
        d = np.abs(r - at - bend) + 0.012 * np.clip(-hairs, 0, 1) * (along > 0.55)
        stroke = (1 - smoothstep(0.6, 1.0, d / np.maximum(width, 1e-4))) * (along < 1) * (width > 1e-3)
        light = rng.uniform(0.45, 1.0) * (1 - 0.55 * np.clip(d / np.maximum(width, 1e-4), 0, 1) ** 2)
        tone = np.where(stroke > ink, light, tone)
        ink = np.maximum(ink, stroke)
    haze = np.clip(0.15 + fbm(turn, r, 5, 9, rng, 3), 0, 1) * smoothstep(0.12, 0.5, r) * (1 - smoothstep(0.55, 0.95, r))
    edge = 1 - smoothstep(0.93, 0.99, r)
    return np.clip(np.where(ink > 0.02, tone, 0.18), 0, 1), np.clip(ink + 0.22 * haze, 0, 1) * edge


@generator
def gen_lash(u, v, rng, s):
    # A blade of light: thick in the middle, needle tips, a white thread inside a saturated body. u runs along it.
    along = np.clip(np.sin(np.pi * u), 0, 1) ** 1.6
    fray = fbm(u, v, _cells(9, s), 3, rng, 3)
    d = np.abs(v - 0.5 - 0.06 * np.sin(u * 9 + rng.uniform(0, 6))) * 2 / np.maximum(along * (0.86 + 0.35 * fray), 1e-3)
    body = 1 - smoothstep(0.62, 1.0, d)
    core = np.exp(-((d / 0.24) ** 2)) * smoothstep(0.15, 0.6, along)
    return np.clip(0.34 + 0.62 * core, 0, 1), np.clip(body, 0, 1)


# The next three are for simulated materials. Their picture lies on the mesh by direction, like the light on a ball: the
# top of the picture is what faces up, the middle what faces the viewer.


def _ball(u, v):
    x, y = (u - 0.5) / 0.47, (0.5 - v) / 0.47
    r = np.sqrt(x * x + y * y)
    return x, y, np.clip(r, 0, 1)


@generator
def gen_liquid(u, v, rng, s):
    # Clear in the middle, bright at the rim, with a sharp reflection of the sky.
    x, y, r = _ball(u, v)
    ripple = 0.05 * fbm(u, v, _cells(5, s), _cells(5, s), rng, 3)
    rim = smoothstep(0.55, 1.0, r + ripple)
    sky = smoothstep(0.30, 1.0, y + ripple * 2) * 0.14
    shine = np.exp(-(((x + 0.32) / 0.16) ** 2 + ((y - 0.48) / 0.10) ** 2)) + 0.5 * np.exp(-(((x - 0.35) / 0.08) ** 2 + ((y - 0.2) / 0.06) ** 2))
    i = np.clip(0.22 + 0.16 * (1 - r) + sky + 0.40 * rim * (0.55 + 0.35 * y) + shine, 0, 1)
    return i, np.clip(0.50 + 0.45 * rim + shine, 0, 1)


@generator
def gen_lava(u, v, rng, s):
    # Plates of dark crust that float on something glowing.
    n = _cells(9, s)
    bend = 0.03 * fbm(u, v, n, n, rng, 3)
    _, seam, _ = worley((u + bend) % 1, (v - bend) % 1, n, n, rng)
    seam = 2 * seam + 0.10 * fbm(u, v, n * 3, n * 3, rng, 3)
    hot = np.clip(0.5 + 0.9 * fbm(u, v, 3, 3, rng, 3), 0, 1)
    glow = 1 - smoothstep(0.02, 0.20 + 0.30 * hot, seam)
    crust = 0.10 + 0.12 * fbm(u, v, n * 4, n * 4, rng, 3) + 0.26 * hot
    return np.clip(np.maximum(crust, glow * (0.62 + 0.38 * hot)), 0, 1), np.ones_like(u)


@generator
def gen_matte(u, v, rng, s):
    # Dry material: lit from above, dark below, with fine grain.
    x, y, r = _ball(u, v)
    grain = fbm(u, v, _cells(40, s), _cells(40, s), rng, 2)
    light = np.clip(0.45 + 0.38 * y - 0.16 * x - 0.12 * r, 0.05, 0.9)
    return np.clip(light + 0.12 * grain, 0, 1), np.ones_like(u)


@generator
def gen_water(u, v, rng, s):
    # The net of light that the sun draws on moving water.
    n = _cells(9, s)
    bend_u, bend_v = 0.035 * fbm(u, v, n, n, rng, 3), 0.035 * fbm(u, v, n, n, rng, 3)
    net = 0.0
    for k, share in ((n, 0.75), (n * 2, 0.4)):
        _, seam, _ = worley((u + bend_u) % 1, (v + bend_v) % 1, k, k, rng)
        net = net + share * (1 - smoothstep(0.0, 0.30, 2 * seam)) ** 2.2
    deep = 0.34 + 0.22 * fbm(u, v, 3, 3, rng, 3)
    foam = smoothstep(0.18, 0.45, fbm(u, v, _cells(6, s), _cells(6, s), rng, 5)) * 0.18
    i = np.clip(deep + 0.55 * net + foam, 0, 1)
    return i, np.clip(0.74 + 0.4 * net + foam, 0, 1)


@generator
def gen_leaf(u, v, rng, s):
    # One leaf that points up, with a middle rib and veins.
    x, y = (u - 0.5) * 2, 1 - v
    wide = 0.62 * np.sin(np.pi * np.clip(y - 0.08, 0, 1) ** 0.8) ** 0.8 * (y > 0.08)
    wide = wide * (1 + 0.10 * np.sin(y * 60 * s))
    d = np.abs(x) / np.maximum(wide, 1e-3)
    body = 1 - smoothstep(0.88, 1.0, d)
    rib = np.exp(-((x / 0.025) ** 2)) * (y < 0.94)
    veins = np.exp(-(((np.abs(x) * 0.8 - y * 1.0) * 7 % 1 - 0.5) / 0.08) ** 2) * smoothstep(1.0, 0.3, d)
    tone = 0.42 + 0.20 * (1 - d) + 0.12 * fbm(u, v, 6, 6, rng, 3)
    stem = (np.abs(x) < 0.03) * (y < 0.12)
    return np.clip(tone + 0.28 * rib + 0.12 * veins, 0, 1), np.clip(np.maximum(body, stem), 0, 1)


@generator
def gen_bark(u, v, rng, s):
    # Fibres that run along a stem, lighter on top.
    n = _cells(10, s)
    fibre = fbm(u, v * 0.5, n, 2, rng, 4)
    knots = fbm(u, v, _cells(4, s), _cells(6, s), rng, 3)
    light = 0.5 + 0.5 * np.cos(2 * np.pi * (u - 0.3))
    return np.clip(0.30 + 0.26 * light + 0.45 * fibre + 0.18 * knots, 0, 1), np.ones_like(u)


@generator
def gen_rift(u, v, rng, s):
    """A tapered fissure with warped mineral veins and a thin, incandescent cut."""
    fault = fbm(u, v, _cells(7, s), 2, rng, 5)
    flow = fbm(u + 0.1 * fault, v, _cells(16, s), 4, rng, 4)
    width = np.sin(np.pi * u) ** 0.78
    y = (v - 0.5) / (0.36 * width + 0.001) + 0.20 * fault
    distance = 1 - np.abs(y)
    rim = np.exp(-np.abs(distance) * 24)
    vein = np.sin(11 * y + 6 * fault + 2.8 * flow)
    fire = np.exp(-((vein / 0.19) ** 2)) * (0.28 + 0.34 * flow)
    light = rim + fire + 0.08 + 0.16 * flow + 0.16 * np.abs(y)
    return np.clip(light, 0, 1), smoothstep(-0.06, 0.01, distance)


@generator
def gen_ember_sky(u, v, rng, s):
    """Wind-sheared storm bank. The horizon glows through gaps in the low clouds."""
    bank = fbm(u, v, _cells(9, s), 5, rng, 5)
    curl = fbm(u + bank * 0.06, v + bank * 0.14, _cells(21, s), 11, rng, 5)
    distance = abs(v - 0.77 - bank * 0.09)
    heat = np.exp(-distance * 4.8)
    light = heat * (0.52 + 0.65 * curl) + 0.13 * bank + 0.08 * curl
    fade = smoothstep(0, 0.09, np.minimum(u, 1 - u)) * smoothstep(0, 0.15, np.minimum(v, 1 - v))
    return np.clip(light, 0, 1), fade


@generator
def gen_rim_metal(u, v, rng, s):
    """Dark hammered strip with hot bevels and recessed, broken graduations."""
    grain = fbm(u, v, _cells(45, s), 4, rng, 3)
    edge = np.minimum(v, 1 - v)
    bevel = np.exp(-((edge - 0.075) / 0.045) ** 2)
    glint = 0.5 + 0.5 * np.sin(13 * u + 7 * grain)
    marks = _line((u * _cells(36, s)) % 1 - 0.5, 0.042)
    marks *= smoothstep(0.14, 0.17, v) * (1 - smoothstep(0.36, 0.39, v))
    light = 0.12 + 0.16 * grain + bevel * (0.64 + 0.26 * glint) + marks * 0.54
    # Separate shear cuts at the ends, with narrow incandescent lips along the breaks.
    left, right = [np.interp(v, np.linspace(0, 1, 13), rng.uniform(0.002, 0.046, 13)) for _ in range(2)]
    cut = np.minimum(u - left, 1 - u - right)
    light += 0.80 * np.exp(-((cut - 0.005) / 0.005) ** 2)
    return np.clip(light, 0, 1), smoothstep(0, 0.004, cut)


@generator
def gen_brass(u, v, rng, s):
    # Turned and polished metal: light gathers in a few rays from the middle, across fine circular scratches.
    r, th = _polar(u, v)
    rays = 0.5 + 0.5 * np.cos(2 * th + 0.7) ** 3 * np.sign(np.cos(2 * th + 0.7) + 0.2)
    rays = 0.65 * np.clip(rays, 0, 1) ** 2 + 0.35 * (0.5 + 0.5 * np.cos(5 * th - 1.1)) ** 4
    turn = (th / (2 * np.pi)) % 1
    scratches = fbm(np.clip(r, 0, 0.999) * 0.999, turn, _cells(90, s), 3, rng, 3)
    worn = fbm(u, v, _cells(5, s), _cells(5, s), rng, 5)
    i = 0.20 + 0.46 * rays + 0.16 * scratches + 0.30 * worn
    i = i * (0.75 + 0.25 * smoothstep(0.0, 0.5, r)) + 0.22 * _line(r - 0.955, 0.012) + 0.12 * _line(r - 0.70, 0.006)
    return np.clip(i, 0, 0.94), np.ones_like(u)


@generator
def gen_dial(u, v, rng, s):
    # An engraved clock face without numerals or hands: minute marks at the rim and a woven rosette inside.
    r, th = _polar(u, v)
    turn = (th / (2 * np.pi)) % 1
    minute = np.abs((turn * 60 + 0.5) % 1.0 - 0.5) / 60 * 2 * np.pi * r
    hour = np.abs((turn * 12 + 0.5) % 1.0 - 0.5) / 12 * 2 * np.pi * r
    band = lambda a, b: (r > a) & (r < b)
    out = np.maximum.reduce([
        _line(r - 0.965, 0.010, 0.006), _line(r - 0.86, 0.004, 0.005), _line(r - 0.60, 0.006, 0.005), _line(r - 0.57, 0.002, 0.004),
        _line(r - 0.28, 0.005, 0.005), _line(minute, 0.004, 0.004) * band(0.875, 0.95), _line(hour, 0.012, 0.004) * band(0.875, 0.95)])
    wave = 0.035 * np.cos(24 * th)
    weave = np.maximum.reduce([_line((r + wave * k) * 22 % 1 - 0.5, 0.05, 0.10) for k in (1, -1)])
    out = np.maximum(out, 0.42 * weave * band(0.29, 0.565))
    rays = _line(hour, 0.004, 0.006) * band(0.61, 0.86) * 0.55
    diamond = np.abs(r - 0.73) / 0.05 + hour / 0.022
    out = np.maximum(np.maximum(out, rays), 0.8 * (1 - smoothstep(0.85, 1.0, diamond)))
    worn = fbm(u, v, _cells(6, s), _cells(6, s), rng, 5)
    sheen = (0.5 + 0.5 * np.cos(2 * th + 0.7)) ** 3
    i = 0.10 + 0.13 * sheen + 0.20 * worn + out * (0.62 + 0.25 * sheen + 0.3 * worn)
    return np.clip(i, 0, 0.92), np.ones_like(u)


@generator
def gen_gleam(u, v, rng, s):
    # Light around a clock hand or a blade that points up from the middle of the picture, with a short tail.
    x, y = np.abs(u * 2 - 1), np.abs(v * 2 - 1)
    i = (0.55 * np.exp(-((x / 0.10) ** 2)) + 0.45 * np.exp(-x / 0.22)) * (1 - smoothstep(0.55, 1.0, y)) * (1 - smoothstep(0.50, 0.60, v)) * (1 - smoothstep(0.7, 1.0, x))
    return i, i
