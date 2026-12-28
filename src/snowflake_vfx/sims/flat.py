"""Flat simulations that become flipbooks. Each returns (brightness, alpha) as (frames, size, size)."""

from __future__ import annotations

import numpy as np

from ..noise import fbm, grid, smoothstep
from ..simulation import _advect, _confine, _project, _resize, simulate
from .base import simulation

EMBER = {"primary": "#FF5A12", "secondary": "#FFB83D", "core": "#FFF6D8", "shadow": "#241C1A"}
ASH = {"primary": "#8D939E", "secondary": "#C3C8D0", "core": "#F2F4F7", "shadow": "#2B2E35"}
Frames = tuple[np.ndarray, np.ndarray]


def _space(n: int):
    u, v = grid(n, n)
    x, y = u * 2 - 1, 1 - v * 2
    return u, v, x, y, np.hypot(x, y)


def _blur(a: np.ndarray, times: int) -> np.ndarray:
    for _ in range(times):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5
    return a


def _finish(i: list, a: list, resolution: int) -> Frames:
    i, a = np.clip(np.stack(i), 0, 1).astype(np.float32), np.clip(np.stack(a), 0, 1).astype(np.float32)
    return (i, a) if i.shape[1] == resolution else (_resize(i, resolution), _resize(a, resolution))


@simulation("smoke", "flipbook", "A puff of smoke that grows and thins out", brightness=1.0, palette=ASH)
def smoke(frames: int = 16, resolution: int = 256, turbulence: float = 1.0, buoyancy: float = 1.0, seed: int = 0) -> Frames:
    return simulate("smoke", frames, resolution, seed, turbulence, buoyancy)


@simulation("fire", "flipbook", "A flame that burns upward and goes out", brightness=2.0, palette=EMBER)
def fire(frames: int = 16, resolution: int = 256, turbulence: float = 1.0, buoyancy: float = 1.0, seed: int = 0) -> Frames:
    return simulate("fire", frames, resolution, seed, turbulence, buoyancy)


@simulation("explosion", "flipbook", "A fireball that bursts, rolls up and turns into dark smoke", palette=EMBER, brightness=2.0)
def explosion(frames: int = 25, resolution: int = 200, turbulence: float = 1.0, rise: float = 1.0, seed: int = 0) -> Frames:
    n = min(resolution, 176)
    rng = np.random.default_rng([seed, 71])
    u, v, x, y, r = _space(n)
    speed = n / 60.0
    # Many puffs that fly apart, each hot inside, roll up into the cauliflower shape of a real fireball.
    heat, smoke = np.zeros((n, n)), np.zeros((n, n))
    vx, vy = (fbm(u, v, 6, 6, rng, 5) * speed * 2.6 * turbulence for _ in range(2))
    for k in range(15):
        a, far = k * 2.39996 + rng.uniform(-0.3, 0.3), 0.24 * np.sqrt(k / 15)
        wide = rng.uniform(0.07, 0.13)
        near = np.exp(-(((x - np.cos(a) * far) ** 2 + (y - np.sin(a) * far) ** 2) / wide**2))
        heat, smoke = heat + near * rng.uniform(0.7, 1.5), smoke + near
        push = rng.uniform(1.0, 5.0) * speed
        vx, vy = vx + near * np.cos(a) * push, vy - near * np.sin(a) * push
    grain = 1 + 0.8 * fbm(u, v, 12, 12, rng, 4)
    # Start below the middle: the ball climbs while it grows.
    down = round(0.10 * n * rise)
    heat, smoke, vx, vy = (np.roll(q, down, 0) for q in (heat, smoke, vx, vy))
    heat, smoke = np.minimum(heat, 1.8) * grain, np.minimum(smoke, 1.3) * grain
    low = np.roll(r, down, 0)
    out_x, out_y, blast = x / (low + 0.15), np.roll(-y, down, 0) / (low + 0.15), 6.0 * speed
    wall = 1 - smoothstep(0.78, 0.97, r)
    pictures, shapes = [], []
    for f in range(frames):
        t = f / (frames - 1)
        h, s = np.maximum(heat, 0) * wall, np.maximum(smoke, 0) * wall
        gx, gy = np.gradient(_blur(s + h, 5))[::-1]
        lit = np.clip(0.5 - 1.5 * (0.5 * gx + gy), 0.1, 1)  # light from the upper left
        glow = 1 - np.exp(-1.25 * h**1.3)
        pictures.append(np.maximum(glow, (0.03 + 0.20 * lit) * (1 - glow)))
        shapes.append((1 - np.exp(-2.6 * h - 3.0 * s)) * (1 - smoothstep(0.62, 1.0, np.float32(t))))
        for _ in range(4):
            dt = 0.25 * 25 / max(frames, 12)
            vy = vy - dt * (heat * 0.20 + smoke * 0.02) * speed * rise
            vx, vy = _confine(vx, vy, 1.0 * turbulence, dt * speed)
            vx, vy = _project(vx, vy)
            vx, vy, heat, smoke = _advect([vx, vy, heat, smoke], vx + out_x * blast, vy + out_y * blast, dt)
            heat, smoke = heat * wall, smoke * wall
            blast *= np.exp(-dt * 0.42)
            cool = np.exp(-dt * (0.10 + 0.22 * t))
            heat, smoke = heat * cool - 0.012 * dt, smoke * np.exp(-dt * 0.02) + np.maximum(heat, 0) * (1 - cool) * 0.5
            vx, vy = vx * np.exp(-dt * 0.10), vy * np.exp(-dt * 0.10)
    return _finish(pictures, shapes, resolution)


@simulation("energy", "flipbook", "A ball of energy with threads that whirl inside it; repeats without a seam", brightness=3.0)
def energy(frames: int = 16, resolution: int = 256, threads: float = 1.0, seed: int = 0) -> Frames:
    n = min(resolution, 256)
    rng = np.random.default_rng([seed, 72])
    u, v, _, _, r = _space(n)
    fields = [fbm(u, v, 4, 4, rng, 4) for _ in range(6)]
    pictures, shapes = [], []
    for f in range(frames):
        t = 2 * np.pi * f / frames
        a = fields[0] * np.cos(t) + fields[1] * np.sin(t) + 0.4 * fields[4]
        b = fields[2] * np.cos(t + 1.3) + fields[3] * np.sin(t + 1.3) + 0.4 * fields[5]
        ball = np.sqrt(np.clip(1 - (r / 0.78) ** 2, 0, 1))
        lines = np.exp(-(np.abs(a) / (0.045 * threads)) ** 1.0) + 0.8 * np.exp(-(np.abs(b) / (0.035 * threads)) ** 1.0)
        edge = 0.78 + 0.10 * a
        rim = np.exp(-(((r - edge) / 0.035) ** 2))
        inside = smoothstep(0.02, -0.02, r - edge)
        hot = np.exp(-((r / 0.24) ** 2)) * (1 + 0.25 * np.sin(2 * t))
        halo = np.exp(-np.clip(r - edge, 0, 1) * 11) * (1 - smoothstep(0.86, 0.99, r)) * 0.45
        i = inside * (0.20 + 0.65 * lines * (0.45 + 0.55 * ball)) + 0.8 * rim + hot
        pictures.append(np.maximum(i, 0.30 * halo))
        shapes.append(np.clip(inside * (0.30 + 0.8 * lines + hot) + rim + halo * (1 - inside), 0, 1))
    return _finish(pictures, shapes, resolution)


@simulation("portal", "flipbook", "A gate whose rim is stirred around a dark middle; repeats without a seam", brightness=2.5)
def portal(frames: int = 20, resolution: int = 200, arms: int = 5, hole: float = 0.42, seed: int = 0) -> Frames:
    n = min(resolution, 256)
    rng = np.random.default_rng([seed, 73])
    _, _, x, y, r = _space(n)
    th = np.arctan2(y, x) / (2 * np.pi)
    pictures, shapes = [], []
    layers = []
    for k in range(3):  # each layer turns by one of its own repeats per loop
        many = arms + 2 * k
        state = rng.bit_generator.state
        layers.append((many, state, 0.35 + 0.18 * k))
    for f in range(frames):
        t = f / frames
        i = np.zeros((n, n))
        for many, state, wound in layers:
            again = np.random.default_rng([seed, 74, many])
            again.bit_generator.state = state
            turn = ((th * many + wound * many * np.log(r + 0.15) - t) / many) % 1.0
            # The same noise in every sector, so that a turn by one sector ends where it began.
            sector = (turn * many) % 1.0
            band = fbm(sector, np.clip(r, 0, 0.999), 3, 7, again, 4)
            i = i + np.exp(-(np.abs(band) / 0.10)) * 0.6 + 0.35 * np.clip(band, 0, 1)
        wobble = 0.03 * np.sin(2 * np.pi * (th * arms - t)) + 0.02 * np.sin(2 * np.pi * (th * arms * 2 + 2 * t))
        ring = smoothstep(hole - 0.10, hole + 0.06, r + wobble) * (1 - smoothstep(0.80, 0.97, r - wobble))
        edge = np.exp(-(((r + wobble - hole) / 0.045) ** 2))
        dark = 1 - smoothstep(hole - 0.05, hole + 0.02, r + wobble)
        pictures.append(np.clip(i * ring + edge, 0, 1) * (1 - 0.9 * dark * (1 - edge)))
        shapes.append(np.clip(ring * (0.18 + 0.9 * i) + edge + dark * 0.94, 0, 1))
    return _finish(pictures, shapes, resolution)


@simulation("frost", "flipbook", "Ice flowers that grow over a surface (phase field solidification)", brightness=1.6)
def frost(frames: int = 16, resolution: int = 256, seeds: int = 4, arms: int = 6, seed: int = 0) -> Frames:
    """Kobayashi, "Modeling and numerical simulations of dendritic crystal growth", 1993."""
    n = 200
    rng = np.random.default_rng([seed, 75])
    _, _, x, y, r = _space(n)
    phase, warm = np.zeros((n, n)), np.zeros((n, n))
    lean = np.zeros((n, n))
    a = np.arange(seeds) * 2.39996 + rng.uniform(0, 6)
    far = 0.55 * np.sqrt(np.arange(seeds) / max(seeds - 1, 1))
    spots = np.stack([np.cos(a), np.sin(a)], 1) * far[:, None] + rng.uniform(-0.06, 0.06, (seeds, 2)) * (seeds > 1)
    tilt = rng.uniform(0, 2 * np.pi / arms, len(spots))
    away = np.stack([np.hypot(x - a, y - b) for a, b in spots])
    lean = tilt[away.argmin(0)]
    phase[away.min(0) < 0.03] = 1
    dx, dt, eps, tau = 0.03, 1.6e-4, 0.0105, 3e-4
    kept, frozen = [phase.copy()], np.zeros((n, n))
    grain = rng.random((n, n)) - 0.5

    def slope(a):
        return (np.roll(a, -1, 1) - np.roll(a, 1, 1)) / (2 * dx), (np.roll(a, -1, 0) - np.roll(a, 1, 0)) / (2 * dx)

    def spread(a):
        return (np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1) - 4 * a) / dx**2

    steps = 0
    while (phase > 0.5).mean() < 0.52 and steps < 3200:
        px, py = slope(phase)
        angle = np.arctan2(py, px)
        e = eps * (1 + 0.045 * np.cos(arms * (angle - lean)))
        de = -eps * 0.045 * arms * np.sin(arms * (angle - lean))
        e2x, e2y = slope(e * e)
        term = slope(e * de * px)[1] - slope(e * de * py)[0]
        m = 0.9 / np.pi * np.arctan(10 * (1 - warm) - 0.0)
        change = (term + e * e * spread(phase) + e2x * px + e2y * py
                  + phase * (1 - phase) * (phase - 0.5 + m + 0.02 * grain)) / tau
        old, phase = phase, np.clip(phase + dt * change, 0, 1)
        warm = warm + dt * spread(warm) + 1.6 * (phase - old)
        steps += 1
        frozen[(old < 0.5) & (phase >= 0.5)] = steps
        if steps % 40 == 0:
            grain = rng.random((n, n)) - 0.5
            kept.append(phase.copy())
    pictures, shapes = [], []
    edge = 1 - smoothstep(0.78, 0.98, r)
    # The order in which the ice froze leaves fine feathers inside it.
    fx, fy = np.gradient(_blur(frozen, 1))
    feather = 0.5 + 0.5 * np.sin(np.arctan2(fy, fx) * arms) * np.clip(np.hypot(fx, fy) / 12, 0, 1)
    bands = np.abs(np.sin(frozen / 45))
    for f in range(frames):
        at = f / (frames - 1) * (len(kept) - 1)
        p = kept[int(at)] + (kept[min(int(at) + 1, len(kept) - 1)] - kept[int(at)]) * (at % 1)
        gx, gy = np.gradient(p)
        rim = np.clip(np.hypot(gx, gy) * 4, 0, 1)
        pictures.append((0.16 + 0.26 * feather + 0.14 * bands) * p + 0.75 * rim)
        shapes.append(np.clip(p * 0.72 + rim * 0.6, 0, 1) * edge)
    return _finish(pictures, shapes, resolution)


@simulation("crack", "flipbook", "Cracks that shoot out from an impact and branch", brightness=2.0)
def crack(frames: int = 12, resolution: int = 256, branches: int = 9, width: float = 1.0, seed: int = 0) -> Frames:
    from PIL import Image, ImageDraw

    rng = np.random.default_rng([seed, 76])
    n = min(512, max(256, resolution * 2))
    lines = []  # points, when each is reached, width

    def grow(at, angle, begin, wide, reach, depth):
        points, when = [at], [begin]
        while len(points) < 40 and np.hypot(*points[-1]) < 0.94 and when[-1] - begin < reach:
            angle += rng.normal(0, 0.30)
            step = rng.uniform(0.035, 0.085)
            points.append(points[-1] + step * np.array([np.cos(angle), np.sin(angle)]))
            when.append(when[-1] + step)
            if depth < 3 and rng.random() < 0.26:
                grow(points[-1], angle + rng.choice([-1, 1]) * rng.uniform(0.5, 1.1), when[-1], wide * 0.6,
                     (reach - when[-1] + begin) * rng.uniform(0.4, 0.8), depth + 1)
        lines.append((np.array(points), np.array(when), wide))

    for k in range(branches):
        grow(np.zeros(2), (k + rng.uniform(-0.3, 0.3)) / branches * 2 * np.pi, 0.0, rng.uniform(0.7, 1.2), rng.uniform(0.65, 1.0), 0)
    longest = max(w[-1] for _, w, _ in lines)
    pictures, shapes = [], []
    for f in range(frames):
        front = longest * (1 - (1 - (f + 1) / frames) ** 2.2)
        image = Image.new("L", (n, n))
        draw = ImageDraw.Draw(image)
        for points, when, wide in lines:
            for a, b, ta, tb in zip(points, points[1:], when, when[1:]):
                if ta < front:
                    end = a + (b - a) * min((front - ta) / (tb - ta), 1)
                    thick = wide * width * n / 256 * 5.0 * max(1 - ta / (front + 0.12), 0.05) ** 0.8
                    draw.line([*((np.array([*a]) * [1, -1] + 1) * n / 2), *((end * [1, -1] + 1) * n / 2)], 255, max(1, round(thick)))
        solid = np.asarray(image.resize((resolution, resolution), Image.LANCZOS), np.float32) / 255
        small = image.resize((resolution // 4, resolution // 4), Image.BILINEAR).resize((resolution, resolution), Image.BICUBIC)
        glow = np.asarray(small, np.float32) / 255
        pictures.append(np.clip(0.25 + 0.75 * solid, 0, 1))
        shapes.append(np.clip(solid + 0.55 * glow, 0, 1))
    return _finish(pictures, shapes, resolution)


@simulation("pattern", "flipbook", "Living spots and stripes that spread and divide (reaction and diffusion)", brightness=2.0)
def pattern(frames: int = 16, resolution: int = 256, feed: float = 0.037, kill: float = 0.060, seed: int = 0) -> Frames:
    """`feed` 0.037 and `kill` 0.060 give stripes; 0.030 and 0.062 give dots that divide. Gray-Scott model."""
    n = 128
    rng = np.random.default_rng([seed, 77])
    _, _, x, y, r = _space(n)
    a, b = np.ones((n, n)), np.zeros((n, n))
    for _ in range(5):
        cx, cy = rng.uniform(-0.35, 0.35, 2)
        b[np.hypot(x - cx, y - cy) < 0.09] = 0.6
    b += rng.random((n, n)) * 0.02

    def spread(c):
        return (0.2 * (np.roll(c, 1, 0) + np.roll(c, -1, 0) + np.roll(c, 1, 1) + np.roll(c, -1, 1))
                + 0.05 * (np.roll(c, (1, 1), (0, 1)) + np.roll(c, (1, -1), (0, 1)) + np.roll(c, (-1, 1), (0, 1))
                          + np.roll(c, (-1, -1), (0, 1))) - c)

    pictures, shapes = [], []
    edge = 1 - smoothstep(0.80, 0.98, r)
    for _ in range(frames):
        c = np.clip(b * 3.2, 0, 1)
        gx, gy = np.gradient(c)
        pictures.append(0.25 + 0.55 * c + 0.9 * np.hypot(gx, gy))
        shapes.append(smoothstep(0.18, 0.55, c) * edge)
        for _ in range(4800 // frames):
            grow = a * b * b
            a = a + spread(a) - grow + feed * (1 - a)
            b = b + 0.5 * spread(b) + grow - (kill + feed) * b
    return _finish(pictures, shapes, resolution)


@simulation("burn", "flipbook", "Fire that eats through a sheet from one spot, with a glowing edge", palette=EMBER, brightness=2.0)
def burn(frames: int = 16, resolution: int = 256, ragged: float = 1.0, seed: int = 0) -> Frames:
    n = min(resolution, 256)
    rng = np.random.default_rng([seed, 78])
    u, v, x, y, _ = _space(n)
    far = np.hypot(x * 0.9, y * 0.9) + ragged * (0.45 * fbm(u, v, 4, 4, rng, 5) + 0.10 * fbm(u, v, 18, 18, rng, 3))
    far = (far - far.min()) / np.ptp(far)
    ash = fbm(u, v, 24, 24, rng, 3)
    border = smoothstep(1.0, 0.97, np.maximum(np.abs(x), np.abs(y)))
    pictures, shapes = [], []
    for f in range(frames):
        front = -0.06 + 1.10 * f / (frames - 1)
        d = far - front  # below 0 is gone
        ember = np.exp(-((d / 0.022) ** 2)) + 0.55 * np.exp(-np.clip(d, 0, 1) / 0.035) * (ash > 0.12)
        char = smoothstep(0.16, 0.02, d)
        pictures.append(np.clip(0.42 * (1 - char) + 0.05 + ember, 0, 1))
        shapes.append(smoothstep(-0.012, 0.004, d) * border)
    return _finish(pictures, shapes, resolution)


@simulation("shockwave", "flipbook", "A ring of pressed air with dust that is torn along behind it", brightness=2.0)
def shockwave(frames: int = 16, resolution: int = 256, dust: float = 1.0, ragged: float = 1.0, seed: int = 0) -> Frames:
    """The front slows down like a real blast wave: its radius grows with the square root of time (Sedov, in 2D)."""
    n = min(resolution, 256)
    rng = np.random.default_rng([seed, 79])
    _, _, x, y, r = _space(n)
    turn = (np.arctan2(y, x) / (2 * np.pi)) % 1
    bumps = fbm(turn, np.full_like(r, 0.5), 9, 1, rng, 4)
    state = rng.bit_generator.state
    pictures, shapes = [], []
    for f in range(frames):
        t = (f + 0.6) / (frames - 0.4)
        front = 0.90 * np.sqrt(t) * (1 + 0.10 * ragged * bumps * t)
        d = (front - r) / 0.9  # above 0 is behind the front
        again = np.random.default_rng(0)
        again.bit_generator.state = state
        # Dust is stretched along the way it flew, and thins out toward the middle.
        streak = fbm(turn, np.clip(r / np.maximum(front, 0.05) * 0.5, 0, 0.99), 40, 3, again, 4)
        left = 1 - t
        edge = np.exp(-np.abs(d) / (0.02 + 0.05 * t)) * left**0.6
        trail = np.where(d > 0, np.exp(-np.clip(d, 0, 2) / (0.16 + 0.30 * t)), 0) * np.clip(0.5 + 2.0 * streak, 0, 1) * left**0.6 * dust
        flash = np.exp(-((r / 0.30) ** 2)) * np.clip(1 - t * 3.5, 0, 1)
        pictures.append(np.clip(0.9 * edge + 0.45 * trail + flash, 0, 1))
        shapes.append(np.clip(edge + 0.8 * trail + flash, 0, 1) * (1 - smoothstep(0.90, 1.0, r)))
    return _finish(pictures, shapes, resolution)


@simulation("caustics", "flipbook", "Light that dances on the bottom of clear water; repeats without a seam", brightness=2.0)
def caustics(frames: int = 20, resolution: int = 200, waves: int = 26, focus: float = 1.0, round_edge: bool = True,
             seed: int = 0) -> Frames:
    """Rays of light are bent by moving waves and counted where they land. The picture also tiles."""
    n = min(resolution, 192)
    rng = np.random.default_rng([seed, 80])
    _, _, _, _, r = _space(n)
    many = n * 2
    a, b = np.meshgrid((np.arange(many) + 0.5) / many, (np.arange(many) + 0.5) / many)
    k = np.stack([rng.integers(-5, 6, waves), rng.integers(-5, 6, waves)], 1)
    k[(k == 0).all(1)] = [2, 1]
    size = np.hypot(*k.T)
    turns, phase = np.maximum(1, np.round(size**0.5 * 0.8)), rng.uniform(0, 2 * np.pi, waves)
    pictures, shapes = [], []
    edge = (1 - smoothstep(0.70, 0.98, r)) if round_edge else np.ones_like(r)
    for f in range(frames):
        dx, dy = np.zeros_like(a), np.zeros_like(a)
        for (kx, ky), s, m, p in zip(k, size, turns, phase):
            wave = np.cos(2 * np.pi * (kx * a + ky * b - m * f / frames) + p) * 0.018 * focus / s**0.6
            dx, dy = dx + wave * kx / s, dy + wave * ky / s
        px, py = ((a + dx) % 1 * n).astype(int) % n, ((b + dy) % 1 * n).astype(int) % n
        light = _blur(np.bincount((py * n + px).ravel(), minlength=n * n).reshape(n, n) / 4.0, 2)
        c = np.clip((light - 0.75) / 3.2, 0, 1) ** 0.75
        pictures.append(0.25 + 0.75 * c)
        shapes.append(np.clip(c * 1.25, 0, 1) * edge)
    return _finish(pictures, shapes, resolution)


@simulation("ink", "flipbook", "Ink that is dropped into water and curls apart", brightness=1.4)
def ink(frames: int = 25, resolution: int = 200, turbulence: float = 1.0, drops: int = 4, seed: int = 0) -> Frames:
    n = min(resolution, 176)
    rng = np.random.default_rng([seed, 81])
    u, v, x, y, r = _space(n)
    speed = n / 60.0
    stuff = np.zeros((n, n))
    vx, vy = (fbm(u, v, 3, 3, rng, 4) * speed * 1.6 * turbulence for _ in range(2))
    for k in range(drops):
        a, far = rng.uniform(0, 6.28), 0.32 * (drops > 1)
        cx, cy = np.cos(a + k * 2.4) * far, np.sin(a + k * 2.4) * far
        near = np.exp(-(((x - cx) ** 2 + (y - cy) ** 2) / 0.15**2))
        stuff += near * 1.6
        b = rng.uniform(0, 6.28)
        vx, vy = vx + near * np.cos(b) * speed * 6, vy + near * np.sin(b) * speed * 6
    stuff *= 1 + fbm(u, v, 10, 10, rng, 4)
    wall = 1 - smoothstep(0.80, 0.98, r)
    pictures, shapes = [], []
    for f in range(frames):
        t = f / (frames - 1)
        s = np.maximum(stuff, 0) * wall
        gx, gy = np.gradient(s)
        pictures.append(np.clip(0.22 + 0.45 * (1 - np.exp(-1.4 * s)) + 2.2 * np.hypot(gx, gy), 0, 1))
        shapes.append((1 - np.exp(-3.2 * s)) * (1 - smoothstep(0.65, 1.0, np.float32(t))))
        for _ in range(4):
            dt = 0.25 * 25 / max(frames, 12)
            vx, vy = _confine(vx, vy, 1.1 * turbulence, dt * speed)
            vx, vy = _project(vx, vy)
            vx, vy, stuff = _advect([vx, vy, stuff], vx, vy, dt * 1.6)
            vx, vy = vx * np.exp(-dt * 0.05), vy * np.exp(-dt * 0.05)
    return _finish(pictures, shapes, resolution)
