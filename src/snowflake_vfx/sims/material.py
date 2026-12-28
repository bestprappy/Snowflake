"""Water, lava, slime, jelly and sand: one solver (MLS-MPM), in which only the inner forces differ.

Particles carry the material; a grid that is new in every step makes them push on each other.
Hu et al., "A Moving Least Squares Material Point Method", 2018.
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from .base import Take, simulation
from .surface import wrap

NODES = np.stack(np.meshgrid(*[np.arange(3)] * 3, indexing="ij"), -1).reshape(-1, 3)


class Stuff:
    """`stiff` is the speed of sound in studs per second: how hard the material resists being squeezed."""

    def __init__(self, x: np.ndarray, v: np.ndarray, kind: str, cell: float, spacing: float, stiff: float = 55.0,
                 thick: float = 0.0, floor: float | None = 0.0, grip: float = 0.0):
        self.x, self.v, self.kind, self.cell, self.floor, self.grip = x.copy(), v.copy(), kind, cell, floor, grip
        n = len(x)
        self.c = np.zeros((n, 3, 3))
        self.f = np.tile(np.eye(3), (n, 1, 1))
        self.j = np.ones(n)
        self.volume = spacing**3
        self.stiff, self.thick = stiff, thick
        fastest = np.linalg.norm(v, axis=1).max() if n else 0
        self.dt = min(0.28 * cell / (stiff + fastest * 0.6), 0.12 * cell**2 / max(thick, 1e-9), 0.01)

    def add(self, x: np.ndarray, v: np.ndarray) -> None:
        n = len(x)
        self.x, self.v = np.concatenate([self.x, x]), np.concatenate([self.v, v])
        self.c = np.concatenate([self.c, np.zeros((n, 3, 3))])
        self.f = np.concatenate([self.f, np.tile(np.eye(3), (n, 1, 1))])
        self.j = np.concatenate([self.j, np.ones(n)])

    def _stress(self) -> np.ndarray:
        """Stress per unit of density, so masses cancel out."""
        eye, k = np.eye(3), self.stiff**2
        if self.kind == "liquid":
            press = k * (1 - self.j ** -4) / 4
            out = press[:, None, None] * eye
            if self.thick:
                out = out + self.thick * (self.c + self.c.transpose(0, 2, 1))
            return out
        u, s, vt = np.linalg.svd(self.f)
        flip = np.sign(np.linalg.det(u @ vt))
        u[:, :, 2] *= flip[:, None]
        s[:, 2] *= flip
        mu, lam = 0.36 * k, 0.28 * k
        if self.kind == "sand":
            # `extra` remembers how far loose sand has drifted apart, so that it takes up that room again when pressed.
            extra = np.log(self.j)
            e = np.log(np.maximum(np.abs(s), 0.05)) + extra[:, None] / 3
            trace = e.sum(1)
            dev = e - trace[:, None] / 3
            size = np.linalg.norm(dev, axis=1)
            slip = size + (3 * lam + 2 * mu) / (2 * mu) * trace * 0.33
            loose = trace >= 0
            e = np.where((slip > 0)[:, None], e - (slip / np.maximum(size, 1e-9))[:, None] * dev, e)
            e = np.where(loose[:, None], 0, e)
            self.j = np.exp(np.clip(np.where(loose, trace, 0), 0, 0.4))
            s = np.exp(e)
            self.f = (u * s[:, None]) @ vt
            tau = 2 * mu * e + lam * e.sum(1, keepdims=True)
            return (u * tau[:, None]) @ u.transpose(0, 2, 1)
        r = u @ vt
        jac = s.prod(1)[:, None, None]
        return 2 * mu * (self.f - r) @ self.f.transpose(0, 2, 1) + lam * (jac - 1) * jac * eye

    def step(self, gravity: float, before=None) -> None:
        dt, cell = self.dt, self.cell
        low = self.x.min(0) - 3 * cell
        shape = np.ceil((self.x.max(0) - low) / cell).astype(int) + 4
        at = (self.x - low) / cell
        base = np.floor(at - 0.5).astype(int)
        fx = at - base
        w = np.stack([0.5 * (1.5 - fx) ** 2, 0.75 - (fx - 1) ** 2, 0.5 * (fx - 0.5) ** 2], 1)
        affine = -dt * 4 / cell**2 * self._stress() + self.c
        index = (base[:, None] + NODES)  # (n, 27, 3)
        flat = (index[..., 0] * shape[1] + index[..., 1]) * shape[2] + index[..., 2]
        weight = w[:, NODES[:, 0], 0] * w[:, NODES[:, 1], 1] * w[:, NODES[:, 2], 2]
        away = (NODES[None] - fx[:, None]) * cell
        push = self.v[:, None] + away @ affine.transpose(0, 2, 1)
        size = int(shape.prod())
        keys, w1 = flat.ravel(), weight.ravel()
        mass = np.bincount(keys, w1, size)
        speed = np.stack([np.bincount(keys, w1 * push[..., k].ravel(), size) for k in range(3)], 1)
        there = mass > 1e-10
        speed[there] /= mass[there, None]
        speed[:, 1] -= gravity * dt
        if self.floor is not None:
            height = low[1] + (np.arange(size) // shape[2] % shape[1]) * cell
            under = height <= self.floor + cell * 0.5
            down = under & (speed[:, 1] < 0)
            press = -speed[down, 1]
            speed[down, 1] = 0
            if self.grip:
                slide = np.linalg.norm(speed[down][:, [0, 2]], axis=1)
                keep = np.maximum(1 - (self.grip * press + self.grip * 8 * dt) / np.maximum(slide, 1e-9), 0)
                speed[np.ix_(down, [0, 2])] *= keep[:, None]
        got = speed[flat]
        self.v = (weight[..., None] * got).sum(1)
        self.c = 4 / cell**2 * np.einsum("np,npi,npj->nij", weight, got, away)
        self.x = self.x + dt * self.v
        if self.floor is not None:
            self.x[:, 1] = np.maximum(self.x[:, 1], self.floor + 0.02)
        if self.kind == "liquid":
            self.j = np.clip(self.j * (1 + dt * np.trace(self.c, axis1=1, axis2=2)), 0.75, 1.0)
        else:
            self.f = (np.eye(3) + dt * self.c) @ self.f


def _fill(low, high, spacing: float, rng, inside=None) -> np.ndarray:
    axes = [np.arange(a + spacing / 2, max(b, a + spacing * 0.6), spacing) for a, b in zip(low, high)]
    x = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    x += rng.uniform(-0.25, 0.25, x.shape) * spacing
    return x if inside is None else x[inside(x)]


MOST_TRIANGLES = 36_000  # over all frames; a coarser skin is used when a finer one needs more


def _record(stuff: Stuff, spacing: float, seconds: float, fps: float, gravity: float, skin: float = 1.15, smooth: int = 1,
            feed=None, picture: float = 0.0) -> Take:
    frames, seen, time = max(2, round(seconds * fps)), [], 0.0
    while len(seen) < frames:
        if feed:
            feed(stuff, time)
        if time >= len(seen) / fps - 1e-9:
            seen.append(stuff.x)
        stuff.step(gravity)
        time += stuff.dt
    cell = spacing * skin
    sample = sum(wrap(x, spacing, cell, stuff.floor, smooth).triangles for x in seen[:: max(1, frames // 6)])
    expected = sample * frames / len(seen[:: max(1, frames // 6)])
    cell *= max(1.0, (expected / MOST_TRIANGLES) ** 0.5)
    return Take(fps, False, [wrap(x, spacing, cell, stuff.floor, smooth, picture) for x in seen])


WATER = {"texture": {"generator": "liquid", "resolution": 256}, "brightness": 1.3,
         "palette": {"primary": "#2E9BFF", "secondary": "#A9E4FF", "core": "#FFFFFF", "shadow": "#0B3C8C"},
         "animation": {"opacity": [[0, 0.9], [0.8, 0.9], [1, 0]]}}
LAVA = {"texture": {"generator": "lava", "resolution": 256}, "brightness": 2.0,
        "palette": {"primary": "#FF4A0A", "secondary": "#FFB02E", "core": "#FFF2B0", "shadow": "#2A0702"},
        "animation": {"opacity": [[0, 1], [0.9, 1], [1, 0]]}}
SLIME = {"texture": {"generator": "liquid", "resolution": 256}, "brightness": 1.2,
         "palette": {"primary": "#3BE05A", "secondary": "#B9FFB0", "core": "#FFFFFF", "shadow": "#0C5A2A"},
         "animation": {"opacity": [[0, 0.95], [0.9, 0.95], [1, 0]]}}
SAND = {"texture": {"generator": "matte", "resolution": 128}, "brightness": 0.8,
        "palette": {"primary": "#D9A85B", "secondary": "#F0CF8E", "core": "#FFF0C8", "shadow": "#7A5326"},
        "animation": {"opacity": [[0, 1], [0.9, 1], [1, 0]]}}


def _jet(stuff: Stuff, source: np.ndarray, speed: np.ndarray, gap: float, until: float, rough: float, rng,
         fade: float = 0.0):
    """Feeds the solver with layers of `source` that leave the ground with `speed`, one gap apart. With `fade`, later
    layers are slower, so that the water is drawn out into a wall."""
    up = max(float(speed[:, 1].max()), 1e-6)
    due = 0.0

    def feed(_, time):
        nonlocal due
        while time < until and due <= time:
            late, slower = time - due, 1 - fade * due / until
            due += gap / (up * slower)
            x = source + rng.uniform(-0.2, 0.2, source.shape) * gap + speed * slower * late
            stuff.add(x * [1, 0, 1] + [0, 0.05, 0] + speed * slower * late * [0, 1, 0],
                      speed * slower + rng.normal(0, up * rough, speed.shape))
    return feed


@simulation("splash", "mesh", "A crown of water that is thrown up around an impact and falls back", **WATER)
def splash(radius: float = 1.3, height: float = 4.5, spread: float = 0.34, thickness: float = 0.40, amount: float = 1.0,
           fingers: int = 11, thick: float = 0.0, gravity: float = 60.0, seconds: float = 1.2, fps: float = 18,
           detail: float = 1.0, seed: int = 0) -> Take:
    """`height` is how high the crown rises, `amount` how much water there is. `thick` 0 is water; 3 is syrup."""
    rng = np.random.default_rng([seed, 31])
    gap = 0.22 / detail * max(radius / 1.3, 0.4) ** 0.8
    out = radius + thickness
    x = _fill((-out, 0, -out), (out, gap, out), gap, rng, lambda x: abs(np.hypot(x[:, 0], x[:, 2]) - radius) < thickness / 2 + gap / 3)
    turn, r = np.arctan2(x[:, 0], x[:, 2]), np.hypot(x[:, 0], x[:, 2])
    wave = 0.84 + 0.10 * np.sin(turn * fingers + rng.uniform(0, 6)) + 0.06 * np.sin(turn * (fingers // 2 + 1) + rng.uniform(0, 6))
    up = (2 * gravity * height) ** 0.5 * wave
    speed = np.stack([x[:, 0] / r * up * spread, up, x[:, 2] / r * up * spread], 1)
    puddle = _fill((-radius, 0, -radius), (radius, gap, radius), gap, rng, lambda x: np.hypot(x[:, 0], x[:, 2]) < radius)
    stuff = Stuff(puddle, puddle * [1.5, 0, 1.5], "liquid", gap * 2, gap, 50, thick, grip=0.1)
    return _record(stuff, gap, seconds, fps, gravity, 1.2, 1, _jet(stuff, x, speed, gap, 0.24 * amount, 0.012, rng, 0.8))


@simulation("flood", "mesh", "A mass of water breaks loose and rolls forward as a wave", **WATER)
def flood(width: float = 6.0, height: float = 3.5, depth: float = 4.0, push: float = 10.0, thick: float = 0.8,
          gravity: float = 60.0, seconds: float = 1.4, fps: float = 18, detail: float = 1.0, seed: int = 0) -> Take:
    """Runs from the origin toward -Z."""
    rng = np.random.default_rng([seed, 32])
    gap = 0.36 / detail * (width * height * depth / 72) ** (1 / 3)

    def slope(x):  # higher at the back, uneven at the front
        return x[:, 1] < height * np.clip(0.35 + x[:, 2] / depth + 0.12 * np.sin(x[:, 0] * 2.1 + seed), 0, 1)

    x = _fill((-width / 2, 0, 0), (width / 2, height, depth), gap, rng, slope)
    v = np.zeros_like(x) + [0, 0, -push] * (0.5 + x[:, 1:2] / height)
    return _record(Stuff(x, v, "liquid", gap * 2, gap, 50, thick, grip=0.25), gap, seconds, fps, gravity)


@simulation("fountain", "mesh", "Water that shoots out of the ground and falls back around itself", **WATER)
def fountain(height: float = 6.0, radius: float = 0.55, spread: float = 0.10, thick: float = 0.0, gravity: float = 60.0,
             flow: float = 1.0, seconds: float = 1.8, fps: float = 16, detail: float = 1.0, seed: int = 0) -> Take:
    """`flow` is how long the water keeps coming, as a share of the time."""
    rng = np.random.default_rng([seed, 33])
    gap = 0.27 / detail * (height / 6) ** 0.5
    up = (2 * gravity * height) ** 0.5
    disc = _fill((-radius, 0, -radius), (radius, gap, radius), gap, rng, lambda x: np.hypot(x[:, 0], x[:, 2]) < radius)
    speed = np.stack([disc[:, 0] / radius * spread, np.ones(len(disc)), disc[:, 2] / radius * spread], 1) * up
    stuff = Stuff(disc + [0, gap, 0], speed, "liquid", gap * 2, gap, 50, thick)
    return _record(stuff, gap, seconds, fps, gravity, 1.2, 1, _jet(stuff, disc, speed, gap, seconds * flow, 0.02, rng))


@simulation("goo", "mesh", "A blob of something thick, such as slime or lava, that lands and spreads", **SLIME)
def goo(radius: float = 1.6, drop: float = 3.0, thick: float = 6.0, speed: float = 6.0, gravity: float = 50.0,
        seconds: float = 2.0, fps: float = 15, detail: float = 1.0, seed: int = 0) -> Take:
    rng = np.random.default_rng([seed, 34])
    gap = 0.30 / detail * radius / 1.6
    middle = np.array([0, drop + radius, 0])
    x = _fill(middle - radius, middle + radius, gap, rng, lambda x: ((x - middle) ** 2).sum(1) < radius**2)
    return _record(Stuff(x, np.zeros_like(x) - [0, speed, 0], "liquid", gap * 2, gap, 40, thick, grip=0.6), gap, seconds, fps,
                   gravity)


@simulation("lava", "mesh", "Lava that wells up out of the ground and creeps outward", **LAVA)
def lava(radius: float = 0.9, speed: float = 11.0, thick: float = 2.5, gravity: float = 50.0, seconds: float = 2.4,
         fps: float = 14, detail: float = 1.0, seed: int = 0) -> Take:
    rng = np.random.default_rng([seed, 35])
    gap = 0.34 / detail
    disc = _fill((-radius, 0, -radius), (radius, gap, radius), gap, rng, lambda x: np.hypot(x[:, 0], x[:, 2]) < radius)
    v = np.zeros_like(disc) + [0, speed, 0]
    stuff = Stuff(disc + [0, gap, 0], v, "liquid", gap * 2, gap, 40, thick, grip=0.25)
    return _record(stuff, gap, seconds, fps, gravity, 1.15, 2, _jet(stuff, disc, v, gap, seconds * 0.8, 0.12, rng), radius * 11)


@simulation("jelly", "mesh", "A soft block or ball that falls, squashes and wobbles", **SLIME)
def jelly(shape: Literal["block", "ball"] = "block", size: float = 3.0, drop: float = 3.0, stiffness: float = 0.35,
          tilt: float = 18.0, speed: float = 8.0, gravity: float = 60.0, seconds: float = 2.0, fps: float = 18,
          detail: float = 1.0, seed: int = 0) -> Take:
    rng = np.random.default_rng([seed, 36])
    gap = 0.33 / detail * size / 3
    h = size / 2
    x = _fill((-h, -h, -h), (h, h, h), gap, rng, (lambda x: (x**2).sum(1) < h * h) if shape == "ball" else None)
    a = np.radians(tilt)
    x = x @ np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
    x[:, 1] += drop - x[:, 1].min()
    return _record(Stuff(x, np.zeros_like(x) - [0, speed, 0], "jelly", gap * 2, gap, 22 + 50 * stiffness, grip=0.4), gap, seconds,
                   fps, gravity)


@simulation("sand", "mesh", "Sand that pours down and piles up into a heap", **SAND)
def sand(radius: float = 0.55, height: float = 5.0, flow: float = 0.75, speed: float = 8.0, gravity: float = 60.0,
         seconds: float = 2.0, fps: float = 15, detail: float = 1.0, seed: int = 0) -> Take:
    """`flow` is how long it keeps pouring, as a share of the time."""
    rng = np.random.default_rng([seed, 38])
    gap = 0.27 / detail * (radius / 0.55) ** 0.7
    disc = _fill((-radius, 0, -radius), (radius, gap, radius), gap, rng, lambda x: np.hypot(x[:, 0], x[:, 2]) < radius)
    disc[:, 1] = 0
    sent = 0

    def pour(stuff, time):
        nonlocal sent
        while time < seconds * flow and sent * gap < time * speed:
            late = time - sent * gap / speed
            x = disc + rng.uniform(-0.2, 0.2, disc.shape) * gap + [0, height - speed * late, 0]
            stuff.add(x, np.zeros_like(x) - [0, speed, 0])
            sent += 1

    stuff = Stuff(disc + [0, height - gap, 0], np.zeros_like(disc) - [0, speed, 0], "sand", gap * 2, gap, 45, grip=0.8)
    return _record(stuff, gap, seconds, fps, gravity, 1.1, 2, pour)
