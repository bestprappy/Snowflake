"""Things that break, fall and swing. Every body is a handful of balls that keep their shape (shape matching)."""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..mesh import Mesh
from .base import Take, neighbors, quaternions, simulation, steady

STEPS = 180  # solver steps per second


# --- Breaking a block into convex pieces ---


def _clip(faces: list[np.ndarray], normal: np.ndarray, offset: float) -> list[np.ndarray]:
    """The part of a convex body where normal . x <= offset."""
    out, cut = [], []
    for face in faces:
        d = face @ normal - offset
        if (d <= 1e-9).all():
            out.append(face)
            continue
        if (d > -1e-9).all():
            continue
        points = []
        for a, b, da, db in zip(face, np.roll(face, -1, 0), d, np.roll(d, -1)):
            if da <= 0:
                points.append(a)
            if (da <= 0) != (db <= 0):
                p = a + (b - a) * (da / (da - db))
                points.append(p)
                cut.append(p)
        if len(points) >= 3:
            out.append(np.array(points))
    if len(cut) >= 3:
        cut = np.array(cut)
        middle = cut.mean(0)
        side = np.cross(normal, [1.0, 0, 0] if abs(normal[0]) < 0.8 else [0, 1.0, 0])
        side /= np.linalg.norm(side)
        up = np.cross(normal, side)
        order = np.argsort(np.arctan2((cut - middle) @ up, (cut - middle) @ side))
        ring = cut[order]
        ring = ring[np.linalg.norm(ring - np.roll(ring, 1, 0), axis=1) > 1e-7]
        if len(ring) >= 3:
            out.append(ring)
    return out


def _box(size: np.ndarray) -> list[np.ndarray]:
    h = size / 2
    out = []
    for axis in range(3):
        for sign in (-1, 1):
            a, b = (axis + 1) % 3, (axis + 2) % 3
            quad = np.zeros((4, 3))
            quad[:, axis] = sign * h[axis]
            ring = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            for k, (x, y) in enumerate(ring if sign > 0 else ring[::-1]):
                quad[k, a], quad[k, b] = x * h[a], y * h[b]
            out.append(quad)
    return out


def _voronoi(body: list[np.ndarray], seeds: np.ndarray) -> list[list[np.ndarray]]:
    cells = []
    for i, s in enumerate(seeds):
        cell = body
        for j in np.argsort(((seeds - s) ** 2).sum(1))[1:]:
            reach = max(np.linalg.norm(f - s, axis=1).max() for f in cell)
            away = np.linalg.norm(seeds[j] - s)
            if away > 2 * reach:
                break
            n = (seeds[j] - s) / away
            cell = _clip(cell, n, n @ (seeds[j] + s) / 2)
            if len(cell) < 4:
                break
        if len(cell) >= 4:
            cells.append(cell)
    return cells


def _piece(faces: list[np.ndarray], size: np.ndarray) -> tuple[Mesh, np.ndarray]:
    """A flat-shaded mesh around its own middle, painted as if the whole block were one picture."""
    corners = np.concatenate(faces)
    middle = (corners.min(0) + corners.max(0)) / 2
    vertices, uvs, tris, normals, count = [], [], [], [], 0
    for f in faces:
        n = np.cross(f[1] - f[0], f[2] - f[0])
        for k in range(3, len(f)):
            n = n + np.cross(f[k - 1] - f[0], f[k] - f[0])
        n /= max(np.linalg.norm(n), 1e-12)
        axis = int(np.abs(n).argmax())
        a, b = {0: (2, 1), 1: (0, 2), 2: (0, 1)}[axis]
        span = max(size[a], size[b])
        uvs.append(np.stack([0.5 + f[:, a] / span, 0.5 - f[:, b] / span], 1))
        vertices.append(f - middle)
        normals.append(np.tile(n, (len(f), 1)))
        tris += [[count, count + k, count + k + 1] for k in range(1, len(f) - 1)]
        count += len(f)
    return Mesh(np.concatenate(vertices), np.clip(np.concatenate(uvs), 0, 1), np.array(tris), np.concatenate(normals)), middle


def _balls(faces: list[np.ndarray], gap: float) -> np.ndarray:
    """Points inside a convex body on a grid, or its corners pulled inward when it is too thin for that."""
    corners = np.unique(np.round(np.concatenate(faces), 6), axis=0)
    middle = corners.mean(0)
    planes = []
    for f in faces:
        n = np.cross(f[1] - f[0], f[2] - f[0])
        length = np.linalg.norm(n)
        if length > 1e-12:
            planes.append((*(n / length), n @ f[0] / length))
    planes = np.array(planes)
    low, high = corners.min(0), corners.max(0)
    axes = [np.linspace(a + gap / 2, b - gap / 2, max(1, int((b - a) / gap))) if b - a > gap else [(a + b) / 2]
            for a, b in zip(low, high)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    grid = grid[(grid @ planes[:, :3].T <= planes[:, 3] - gap * 0.15).all(1)]
    pull = middle + (corners - middle) * max(0.3, 1 - gap / max(np.ptp(corners, axis=0).max(), gap))
    if len(grid) < 6:
        grid = np.concatenate([grid, pull[:: max(1, len(pull) // 8)]])
    return grid[:: max(1, len(grid) // 40)]


# --- The solver ---


class Bodies:
    """Balls in groups. Each step moves the balls, pushes them apart, and puts every group back into its shape."""

    def __init__(self, groups: list[np.ndarray], radius: float, friction: float = 0.6, bounce: float = 0.2):
        self.radius, self.friction, self.bounce = radius, friction, bounce
        self.group = np.repeat(np.arange(len(groups)), [len(g) for g in groups])
        self.x = np.concatenate(groups)
        self.v = np.zeros_like(self.x)
        self.count = np.bincount(self.group)[:, None]
        self.middle = self._mean(self.x)
        self.rest = self.x - self.middle[self.group]
        self.r = np.tile(np.eye(3), (len(groups), 1, 1))
        self.fixed = np.zeros(len(groups), bool)
        self.links: tuple[np.ndarray, ...] | None = None
        # Groups that touch at the start are packed closer than two balls; that is not a collision.
        i, j = neighbors(self.x, radius * 2)
        self.near = {(a, b): d for a, b, d in zip(i, j, np.linalg.norm(self.x[i] - self.x[j], axis=1))
                     if self.group[a] != self.group[b]}
        self.packed = np.array(sorted(a * len(self.x) + b for a, b in self.near), np.int64)
        self.packed_reach = np.array([self.near[k // len(self.x), k % len(self.x)] for k in self.packed])

    def _mean(self, values: np.ndarray) -> np.ndarray:
        return np.stack([np.bincount(self.group, values[:, k]) for k in range(3)], 1) / self.count

    def step(self, dt: float, gravity: float, floor: float | None, drag: float = 0.15) -> None:
        moving = ~self.fixed[self.group]
        self.v[moving] += [0, -gravity * dt, 0]
        old = self.x.copy()
        self.x = self.x + self.v * dt * moving[:, None]
        i, j = neighbors(self.x, self.radius * 2)
        other = self.group[i] != self.group[j]
        i, j = i[other], j[other]
        reach = np.full(len(i), self.radius * 2)
        if len(self.packed) and len(i):
            key = np.minimum(i, j).astype(np.int64) * len(self.x) + np.maximum(i, j)
            at = np.minimum(np.searchsorted(self.packed, key), len(self.packed) - 1)
            reach = np.where(self.packed[at] == key, self.packed_reach[at], reach)
        free = moving.astype(float)
        for _ in range(3):
            if len(i):
                apart = self.x[i] - self.x[j]
                gap = np.maximum(np.linalg.norm(apart, axis=1), 1e-9)
                deep = np.maximum(reach - gap, 0) / np.maximum(free[i] + free[j], 1) * 0.6
                push = apart * (deep / gap)[:, None]
                # Rubbing: balls that touch take over part of each other's sideways motion.
                slide = (self.x[i] - old[i]) - (self.x[j] - old[j])
                n = apart / gap[:, None]
                slide -= (slide * n).sum(1, keepdims=True) * n
                rub = slide * np.minimum(1, self.friction * deep / np.maximum(np.linalg.norm(slide, axis=1), 1e-9))[:, None] * 0.5
                many = np.maximum(np.bincount(i, deep > 0, len(self.x)) + np.bincount(j, deep > 0, len(self.x)), 1)
                for k in range(3):
                    self.x[:, k] += (np.bincount(i, push[:, k] - rub[:, k], len(self.x))
                                     - np.bincount(j, push[:, k] - rub[:, k], len(self.x))) * free / many**0.5
            if floor is not None:
                deep = floor + self.radius - self.x[:, 1]
                hit = deep > 0
                self.x[hit, 1] += deep[hit]
                slide = (self.x - old)[hit][:, [0, 2]]
                far = np.maximum(np.linalg.norm(slide, axis=1), 1e-9)
                self.x[np.ix_(hit, [0, 2])] -= slide * np.minimum(1, self.friction * deep[hit] / far)[:, None]
            if self.links is not None:
                a, b, length = self.links
                apart = self.x[a] - self.x[b]
                gap = np.maximum(np.linalg.norm(apart, axis=1), 1e-9)
                pull = apart * ((gap - length) / gap / np.maximum(free[a] + free[b], 1))[:, None]
                np.add.at(self.x, a, -pull * free[a, None])
                np.add.at(self.x, b, pull * free[b, None])
            self._shape()
        speed = (self.x - old) / dt
        if floor is not None:
            hit = (self.x[:, 1] < floor + self.radius * 1.02) & (self.v[:, 1] < -4)
            speed[hit, 1] -= self.v[hit, 1] * self.bounce
        self.v = speed * (1 - drag * dt)

    def _shape(self) -> None:
        middle = self._mean(self.x)
        local = self.x - middle[self.group]
        a = np.stack([np.bincount(self.group, local[:, i] * self.rest[:, j]) for i in range(3) for j in range(3)], 1)
        a = a.reshape(-1, 3, 3) + self.r * 1e-6  # keeps the last rotation where a line of balls leaves it open
        u, _, vt = np.linalg.svd(a)
        flip = np.sign(np.linalg.det(u @ vt))
        u[:, :, 2] *= flip[:, None]
        r = u @ vt
        self.r = np.where(self.fixed[:, None, None], self.r, r)
        self.middle = np.where(self.fixed[:, None], self.middle, middle)
        self.x = self.middle[self.group] + np.einsum("nij,nj->ni", self.r[self.group], self.rest)


def _record(bodies: Bodies, offsets: np.ndarray, seconds: float, fps: float, gravity: float, floor: float | None,
            before=None) -> np.ndarray:
    """Runs the solver. `offsets` lead from the middle of a body's balls to the middle of its mesh."""
    frames, dt = max(2, round(seconds * fps)), 1 / STEPS
    where, turned, time = [], [], 0.0
    while len(where) < frames:
        if time >= len(where) / fps - 1e-9:
            where.append(bodies.middle + np.einsum("nij,nj->ni", bodies.r, offsets))
            turned.append(quaternions(bodies.r))
        if before:
            before(bodies, time, dt)
        bodies.step(dt, gravity, floor)
        time += dt
    q = steady(np.array(turned))
    return np.concatenate([np.array(where), q, np.ones((*q.shape[:2], 1))], -1)


def _break(cells: list[list[np.ndarray]], size: np.ndarray, radius: float, friction: float, bounce: float, shift: np.ndarray):
    meshes, middles, groups = [], [], []
    for cell in cells:
        m, middle = _piece(cell, size)
        meshes.append(m)
        middles.append(middle)
        groups.append(_balls(cell, radius * 2) + shift)
    bodies = Bodies(groups, radius, friction, bounce)
    return meshes, bodies, np.array(middles) + shift - bodies.middle


STONE = {"texture": {"generator": "ice_crack", "resolution": 256, "mask": "none"}, "brightness": 0.6,
         "palette": {"primary": "#6B6F7A", "secondary": "#9A9FAA", "core": "#C9CDD6", "shadow": "#2B2E36"},
         "animation": {"opacity": [[0, 1], [0.85, 1], [1, 0]]}}
ICE = {"texture": {"generator": "ice_crack", "resolution": 256, "mask": "none"}, "brightness": 1.4,
       "animation": {"opacity": [[0, 0.95], [0.8, 0.95], [1, 0]]}}


@simulation("shatter", "pieces", "A block breaks into pieces when something hits it, and the pieces fall", **ICE)
def shatter(width: float = 6.0, height: float = 6.0, depth: float = 0.8, pieces: int = 36, force: float = 19.0,
            hit: tuple[float, float, float] = (0.0, 0.5, 0.0), direction: tuple[float, float, float] = (0.0, 0.2, -1.0),
            reach: float = 4.0, bounce: float = 0.25, friction: float = 0.6, gravity: float = 60.0,
            seconds: float = 2.0, fps: float = 20, seed: int = 0) -> Take:
    """The block stands on the ground at y = 0. `hit` is relative to its middle, as a share of its size."""
    rng = np.random.default_rng([seed, 21])
    size = np.array([width, height, depth])
    at = np.array(hit) * size / 2
    # More and smaller pieces where it was hit.
    near = at + rng.normal(0, 0.22, (pieces // 2, 3)) * size
    seeds = np.concatenate([near, rng.uniform(-0.5, 0.5, (pieces - len(near), 3)) * size])
    seeds = np.clip(seeds, -size * 0.49, size * 0.49)
    cells = _voronoi(_box(size), seeds)
    radius = float(np.clip((size.prod() / pieces) ** (1 / 3) / 6, 0.06, depth / 2.2))
    shift = np.array([0, height / 2, 0])
    meshes, bodies, offsets = _break(cells, size, radius, friction, bounce, shift)
    away = bodies.x - (at + shift)
    far = np.linalg.norm(away, axis=1, keepdims=True)
    main = np.array(direction) / max(np.linalg.norm(direction), 1e-9)
    kick = (main + 0.6 * away / np.maximum(far, 0.3)) * force * np.exp(-((far / reach) ** 2))
    bodies.v += kick * (0.75 + 0.5 * rng.random(len(cells)))[bodies.group, None]
    return Take(fps, False, meshes, _record(bodies, offsets, seconds, fps, gravity, 0.0))


@simulation("explode", "pieces", "A block or ball bursts in every direction", **STONE)
def explode(shape: Literal["ball", "block"] = "ball", size: float = 4.0, pieces: int = 40, force: float = 22.0,
            lift: float = 10.0, bounce: float = 0.3, friction: float = 0.6, gravity: float = 60.0,
            seconds: float = 2.0, fps: float = 20, seed: int = 0) -> Take:
    rng = np.random.default_rng([seed, 22])
    box = np.full(3, size)
    body = _box(box)
    if shape == "ball":
        n = np.arange(26) + 0.5
        polar, turn = np.arccos(1 - 2 * n / 26), np.pi * (1 + 5**0.5) * n
        for normal in np.stack([np.cos(turn) * np.sin(polar), np.cos(polar), np.sin(turn) * np.sin(polar)], 1):
            body = _clip(body, normal, size / 2)
    cells = _voronoi(body, rng.normal(0, 0.24, (pieces, 3)).clip(-0.45, 0.45) * size)
    radius = float(np.clip(size / pieces ** (1 / 3) / 6, 0.05, size / 6))
    meshes, bodies, offsets = _break(cells, box, radius, friction, bounce, np.array([0, size / 2, 0]))
    away = bodies.x - [0, size * 0.35, 0]
    far = np.maximum(np.linalg.norm(away, axis=1, keepdims=True), 0.2)
    bodies.v += (away / far * force + [0, lift, 0]) * (0.55 + 0.9 * rng.random(len(cells)))[bodies.group, None]
    return Take(fps, False, meshes, _record(bodies, offsets, seconds, fps, gravity, 0.0))


@simulation("ground_break", "pieces", "The ground cracks and its slabs are thrown up around an impact", **STONE)
def ground_break(radius: float = 7.0, thickness: float = 0.9, pieces: int = 44, force: float = 13.0, hole: float = 1.2,
                 outward: float = 0.35, bounce: float = 0.15, friction: float = 0.8, gravity: float = 60.0,
                 seconds: float = 2.0, fps: float = 20, seed: int = 0) -> Take:
    """The slabs lie with their top at y = 0, so they are level with the floor until they are thrown up."""
    rng = np.random.default_rng([seed, 23])
    size = np.array([radius * 2, thickness, radius * 2])
    body = _box(size)
    for a in np.linspace(0, 2 * np.pi, 14, endpoint=False):
        body = _clip(body, np.array([np.cos(a), 0, np.sin(a)]), radius * rng.uniform(0.86, 1.0))
    turn, far = rng.uniform(0, 2 * np.pi, pieces), radius * rng.random(pieces) ** 0.75
    cells = _voronoi(body, np.stack([np.cos(turn) * far, rng.uniform(-0.1, 0.1, pieces) * thickness, np.sin(turn) * far], 1))
    ball = float(np.clip(thickness / 2.4, 0.08, 1))
    meshes, bodies, offsets = _break(cells, size, ball, friction, bounce, np.array([0, -thickness / 2, 0]))
    middle = bodies.middle[bodies.group]
    away = np.linalg.norm(middle[:, [0, 2]], axis=1)
    strong = np.exp(-(((away - hole) / (radius * 0.55)) ** 2)) * rng.uniform(0.6, 1.25, len(cells))[bodies.group]
    out = middle * [1, 0, 1] / np.maximum(away, 0.3)[:, None]
    bodies.v += (out * outward + [0, 1, 0]) * (strong * force)[:, None]
    # The side that faces the impact is lifted more, so the slabs tip outward.
    inner = ((middle - bodies.x) * out).sum(1)
    bodies.v[:, 1] += inner * strong * force * 0.35
    return Take(fps, False, meshes, _record(bodies, offsets, seconds, fps, gravity, -thickness))


@simulation("collapse", "pieces", "A brick wall or tower is hit and falls apart", **STONE)
def collapse(shape: Literal["wall", "tower"] = "wall", rows: int = 6, columns: int = 5, brick: float = 1.6,
             force: float = 24.0, hit_height: float = 0.45, bounce: float = 0.1, friction: float = 0.8,
             gravity: float = 60.0, seconds: float = 2.5, fps: float = 20, seed: int = 0) -> Take:
    """The hit comes from +Z and goes to -Z. `hit_height` is a share of the height."""
    rng = np.random.default_rng([seed, 24])
    size = np.array([brick, brick / 2, brick / 2])
    places = []
    for row in range(rows):
        if shape == "wall":
            shift = 0.5 * (row % 2)
            places += [((c - (columns - 1) / 2 + shift - 0.25) * brick, (row + 0.5) * size[1], 0.0, 0.0) for c in range(columns)]
        else:
            many = max(4, columns * 2)
            r = brick * many / (2 * np.pi) * 1.02
            for c in range(many):
                a = (c + 0.5 * (row % 2)) / many * 2 * np.pi
                places.append((np.sin(a) * r, (row + 0.5) * size[1], np.cos(a) * r, a))
    one = _box(size * 0.985)
    mesh, _ = _piece(one, size)
    ball = size[1] / 4
    grid = _balls(one, ball * 2)
    groups = []
    for x, y, z, a in places:
        turn = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
        groups.append(grid @ turn.T + [x, y, z])
    bodies = Bodies(groups, ball, friction, bounce)
    bodies.r = np.array([[[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]] for *_, a in places])
    bodies.rest = np.concatenate([grid - grid.mean(0)] * len(places))
    top = rows * size[1]
    away = bodies.x - [0, top * hit_height, bodies.x[:, 2].max()]
    strong = np.exp(-((away**2).sum(1) / (top * 0.45) ** 2)) * rng.uniform(0.8, 1.2, len(places))[bodies.group]
    bodies.v += np.array([0, 0.25, -1]) * (strong * force)[:, None] + away * [0.25, 0, 0] * (strong * force / brick)[:, None]
    offsets = np.tile(-grid.mean(0), (len(places), 1))
    offsets = np.einsum("nij,nj->ni", np.linalg.inv(bodies.r), np.einsum("nij,nj->ni", bodies.r, offsets))
    return Take(fps, False, [mesh] * len(places), _record(bodies, offsets, seconds, fps, gravity, 0.0))


def _link(length: float, thick: float) -> Mesh:
    """One oval ring of a chain, along Y."""
    around, across = 16, 6
    a = np.linspace(0, 2 * np.pi, around, endpoint=False)
    straight = max(length / 2 - length * 0.3, 0)
    path = np.stack([np.cos(a) * length * 0.3, np.sin(a) * length * 0.3 + np.sign(np.sin(a)) * straight, 0 * a], 1)
    out = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    b = np.linspace(0, 2 * np.pi, across, endpoint=False)
    rings = path[:, None] + thick / 2 * (np.cos(b)[None, :, None] * out[:, None] + np.sin(b)[None, :, None] * np.array([0, 0, 1.0]))
    i, j = np.meshgrid(np.arange(around), np.arange(across), indexing="ij")
    at = lambda p, q: (p % around) * across + q % across
    quads = np.stack([at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)], -1).reshape(-1, 4)
    uv = np.stack([i / around, j / across], -1).reshape(-1, 2)
    return Mesh(rings.reshape(-1, 3), uv, np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]))


@simulation("chain", "pieces", "A chain that hangs from its first link, or between two points, and swings",
            texture={"generator": "noise", "resolution": 64, "mask": "none"}, brightness=0.8,
            palette={"primary": "#7C828E", "secondary": "#B9BFCA", "core": "#EDEFF4", "shadow": "#23262D"})
def chain(links: int = 14, link: float = 0.7, thickness: float = 0.16, start: tuple[float, float, float] = (0.0, 0.0, 0.0),
          end: tuple[float, float, float] = (6.0, 0.0, 0.0), held: Literal["start", "both"] = "start", push: float = 6.0,
          gravity: float = 50.0, seconds: float = 3.0, fps: float = 20, seed: int = 0) -> Take:
    """Starts as a line from `start` toward `end`."""
    rng = np.random.default_rng([seed, 25])
    a, b = np.array(start, float), np.array(end, float)
    along = (b - a) / max(np.linalg.norm(b - a), 1e-9)
    step = link * 0.86
    n = links + 1
    x = a + along * step * np.arange(n)[:, None]
    if held == "both":  # the slack hangs down from the beginning
        t = np.linspace(0, 1, n)
        slack = max((links * step) ** 2 - np.linalg.norm(b - a) ** 2, 0) ** 0.5
        x = a + (b - a) * t[:, None] - np.array([0, 1, 0]) * (np.sin(np.pi * t) * slack * 0.45)[:, None]
    v = np.zeros_like(x) + rng.normal(0, 0.4, x.shape) + np.array([0, 0, push]) * np.linspace(0, 1, n)[:, None]
    free = np.ones(n)
    free[0] = 0
    if held == "both":
        free[-1] = 0
    dt, frames, where, turned, time = 1 / 480, max(2, round(seconds * fps)), [], [], 0.0
    side = np.array([0.0, 0, 1]) if abs(along[2]) < 0.8 else np.array([1.0, 0, 0])
    while len(where) < frames:
        if time >= len(where) / fps - 1e-9:
            d = np.diff(x, axis=0)
            d /= np.linalg.norm(d, axis=1, keepdims=True)
            rows, s = [], side
            for k, y in enumerate(d):  # each link stands across the one before it
                s = s - y * (s @ y)
                s = s / max(np.linalg.norm(s), 1e-9)
                z = np.cross(s, y)
                rows.append(np.stack([s, y, z] if k % 2 else [z, y, -s], 1))
            where.append((x[1:] + x[:-1]) / 2)
            turned.append(quaternions(np.array(rows)))
        v[:, 1] -= gravity * dt
        old, x = x, x + v * dt * free[:, None]
        for _ in range(6):
            for part in (0, 1):
                i = np.arange(part, n - 1, 2)
                apart = x[i] - x[i + 1]
                gap = np.maximum(np.linalg.norm(apart, axis=1), 1e-9)
                fix = apart * ((gap - step) / gap / np.maximum(free[i] + free[i + 1], 1))[:, None]
                x[i] -= fix * free[i, None]
                x[i + 1] += fix * free[i + 1, None]
        v = (x - old) / dt * (1 - 0.35 * dt)
        time += dt
    q = steady(np.array(turned))
    tracks = np.concatenate([np.array(where), q, np.ones((*q.shape[:2], 1))], -1)
    return Take(fps, False, [_link(link, thickness)] * links, tracks)
