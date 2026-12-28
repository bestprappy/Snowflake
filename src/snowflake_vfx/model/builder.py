"""Turns a model file into triangles with normals, texture coordinates and a texture. The same file always gives the same model."""

from __future__ import annotations

import hashlib
import math
import zlib
from collections import defaultdict
from dataclasses import dataclass, field, replace

import numpy as np

from ..mesh import Mesh
from ..textures import hex_rgb
from . import solid
from .solid import Solid
from .spec import Component, ModelSpec, Outline


@dataclass
class Model:
    spec: ModelSpec
    v: np.ndarray  # [n, 3]
    tris: np.ndarray  # [t, 3]
    component: np.ndarray  # [t] number of the component
    shell: np.ndarray  # [t] number of the closed piece
    paint: np.ndarray  # [t] number in colors
    colors: list[str]
    chart: np.ndarray | None = None  # [t]
    uv: dict[tuple[int, int], tuple[float, float]] = field(default_factory=dict)  # (point, chart) -> place on the texture
    texture: np.ndarray | None = None  # [size, size, 4] uint8
    move: np.ndarray = field(default_factory=lambda: np.zeros(3))  # from the file's coordinates to the model's
    scale: float = 1.0
    density: float | None = None  # texture pixels for each stud, for a baked texture

    @property
    def triangles(self) -> int:
        return len(self.tris)

    def normals(self) -> np.ndarray:
        a, b, c = (self.v[self.tris[:, i]] for i in range(3))
        return np.cross(b - a, c - a)

    def corner_normals(self) -> np.ndarray:
        """[t, 3, 3]: neighbours that meet at a flatter angle than the component's `smooth` share their light."""
        flat = self.normals()
        unit = flat / np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-12)
        limit = np.cos(np.radians([smoothing(self.spec, c) for c in self.spec.components]))[self.component]
        around = defaultdict(list)
        for t, f in enumerate(self.tris):
            for p in f:
                around[p].append(t)
        out = np.zeros((len(self.tris), 3, 3))
        for t, f in enumerate(self.tris):
            for k, p in enumerate(f):
                near = np.array(around[p])
                n = flat[near[unit[near] @ unit[t] >= limit[t] - 1e-9]].sum(0) if limit[t] < 1 else unit[t]
                out[t, k] = n / max(np.linalg.norm(n), 1e-12) if np.linalg.norm(n) > 1e-12 else unit[t]
        return out

    def meshes(self) -> dict[str, tuple[Mesh, np.ndarray]]:
        """One centered mesh for each group, and where its middle is."""
        normals, out = self.corner_normals(), {}
        for group in dict.fromkeys(c.group for c in self.spec.components):
            wanted = [i for i, c in enumerate(self.spec.components) if c.group == group]
            index, v, uv, n, faces = {}, [], [], [], []
            for t in np.flatnonzero(np.isin(self.component, wanted)):
                face = []
                for k, p in enumerate(self.tris[t]):
                    place = self.uv.get((int(p), int(self.chart[t])), (0.0, 0.0)) if self.chart is not None else (0.0, 0.0)
                    key = (int(p), place, tuple(np.round(normals[t, k], 4)))
                    if key not in index:
                        index[key] = len(v)
                        v.append(self.v[p])
                        uv.append(place)
                        n.append(normals[t, k])
                    face.append(index[key])
                faces.append(face)
            if faces:
                out[group] = Mesh(np.array(v), np.array(uv), np.array(faces), np.array(n)).centered()
        return out

    def digest(self) -> str:
        """Equal models have equal digests."""
        h = hashlib.sha256()
        for a in (np.round(self.v, 6) + 0.0, self.tris, self.component, self.paint):
            h.update(np.ascontiguousarray(a).tobytes())
        for key in sorted(self.uv):
            h.update(repr((key, [round(x, 6) for x in self.uv[key]])).encode())
        if self.texture is not None:
            h.update(self.texture.tobytes())
        return h.hexdigest()


def smoothing(spec: ModelSpec, c: Component) -> float:
    return c.smooth if c.smooth is not None else (0 if spec.style == "low_poly" else 50)


def rotation(turn) -> np.ndarray:
    x, y, z = np.radians(turn)
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def outline(o: Outline) -> np.ndarray:
    if o.shape == "rect":
        p = solid.rounded_rect(*o.size, o.round)
    elif o.shape == "circle":
        p = solid.circle(o.radius, o.steps)
    elif o.shape == "star":
        p = solid.star(o.radius, o.inner, o.count)
    elif o.shape == "slice":
        p = solid.slice_of(o.radius, o.angle, o.steps)
    else:
        p = np.asarray(o.points, float).reshape(-1, 2)
        if len(p) < 3:
            raise ValueError("an outline of points needs at least three of them")
    return p + np.asarray(o.at)


def shape(c: Component) -> Solid:
    s = c.shape
    if s.kind == "box":
        return solid.box(s.size, s.cuts)
    if s.kind == "sphere":
        return solid.sphere(np.array(s.size), s.sides, s.rings)
    if s.kind == "capsule":
        return solid.capsule(s.radius, s.height, s.sides, s.rings)
    if s.kind == "cylinder":
        top = s.radius if s.top is None else s.top
        return solid.lathe([(s.radius, -s.height / 2), (top, s.height / 2)], s.sides)
    if s.kind == "torus":
        return solid.torus(s.radius, s.tube, s.sides, s.tube_sides)
    if s.kind == "lathe":
        return solid.lathe(s.profile, s.sides, s.closed)
    if s.kind == "extrude":
        return solid.extrude_outline(outline(s.outline), s.depth, [outline(h) for h in s.holes])
    if s.kind == "sweep":
        return solid.sweep(outline(s.outline), s.path, s.scale, s.closed)
    return solid.loft([x.model_dump() for x in s.sections], s.sides)


def operate(s: Solid, c: Component, rng: np.random.Generator) -> Solid:
    for o in c.ops:
        if o.op == "extrude":
            s = solid.extrude(s, solid.pick(s, o.faces), o.amount, o.inset)
        elif o.op == "inset":
            s = solid.extrude(s, solid.pick(s, o.faces), 0, o.amount)
        elif o.op == "bevel":
            s = solid.bevel(s, o.width, o.angle, o.segments)
        elif o.op == "mirror":
            s = solid.mirror(s, o.axis)
        elif o.op == "paint":
            for f in solid.pick(s, o.faces):
                s.paint[f] = o.color
        else:
            s = solid.deform(s, o.op, o.amount, o.axis, rng)
    return s


def _places(c: Component, made: dict[str, list[Solid]], rng: np.random.Generator) -> list[tuple[np.ndarray, np.ndarray, str | None]]:
    """Turn, place and colour of every copy."""
    turn, at = rotation(c.turn), np.asarray(c.at, float)
    if c.array and c.array.step:
        return [(turn, at + i * np.asarray(c.array.step), None) for i in range(c.array.count)]
    if c.array:
        spins = [rotation([360 / c.array.count * i if a == c.array.around else 0 for a in "xyz"]) for i in range(c.array.count)]
        return [(r @ turn, r @ at, None) for r in spins]
    if not c.scatter:
        return [(turn, at, None)]
    s = c.scatter
    corners = np.concatenate([p.v[p.triangles()[0]] for p in made[s.target]])
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(cross, axis=1)
    unit = cross / np.maximum(size[:, None], 1e-12)
    chance = np.where(unit[:, 1] >= s.up, size, 0)
    if chance.sum() <= 0:
        raise ValueError(f"'{c.name}' found no place on '{s.target}' that looks up enough")
    out, points = [], []
    for _ in range(s.count * 60):
        if len(out) == s.count:
            break
        t = rng.choice(len(size), p=chance / chance.sum())
        a, b = rng.random(2)
        a, b = (1 - a, 1 - b) if a + b > 1 else (a, b)
        p = corners[t, 0] + a * (corners[t, 1] - corners[t, 0]) + b * (corners[t, 2] - corners[t, 0])
        if points and np.linalg.norm(np.array(points) - p, axis=1).min() < s.spacing:
            continue
        points.append(p)
        up = unit[t] if s.lean else np.array([0.0, 1, 0])
        side = np.cross(up, [0, 0, 1.0]) if abs(up[2]) < 0.9 else np.cross(up, [1.0, 0, 0])
        side /= np.linalg.norm(side)
        frame = np.stack([side, up, np.cross(side, up)], 1)
        spin = rotation((0, rng.uniform(0, 360), 0))
        color = s.colors[len(out) % len(s.colors)] if s.colors else None
        out.append((frame @ spin @ turn, p - up * s.sink + frame @ spin @ at, color))
    return out


def assemble(spec: ModelSpec, blockout: bool = False) -> Model:
    """The model's triangles. A blockout shows every component as a box of its size."""
    made: dict[str, list[Solid]] = {}
    v, tris, component, shell, paint, colors = [], [], [], [], [], []
    count = pieces = 0
    for number, c in enumerate(spec.components):
        rng = np.random.default_rng([spec.seed, zlib.crc32(c.name.encode())])
        try:
            base = operate(shape(c), c, rng)
            if blockout:
                low, high = base.v.min(0), base.v.max(0)
                base = solid.box(np.maximum(high - low, 1e-3))
                base.v += (low + high) / 2
            copies = []
            for turn, at, color in _places(c, made, rng):
                s = Solid(base.v @ turn.T + at, base.faces, [p or color or c.color for p in base.paint])
                copies.append(s)
                if c.mirror:
                    other = solid.flipped(s)
                    copies.append(replace(other, v=s.v * [-1 if a == c.mirror else 1 for a in "xyz"], paint=s.paint))
        except ValueError as e:
            raise ValueError(f"component '{c.name}': {e}") from None
        made[c.name] = copies
        for s in copies:
            t, source = s.triangles()
            v.append(s.v)
            tris.append(t + count)
            count += len(s.v)
            component.append(np.full(len(t), number))
            shell.append(np.full(len(t), pieces))
            pieces += 1
            for f in source:
                color = s.paint[f]
                if color not in colors:
                    colors.append(color)
                paint.append(colors.index(color))
    points = np.concatenate(v)
    low, high = points.min(0), points.max(0)
    move = {"origin": np.zeros(3), "center": -(low + high) / 2, "bottom": -np.array([(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2])}[spec.pivot]
    scale = spec.size / float((high - low).max()) if spec.size else 1.0
    return Model(spec, (points + move) * scale, np.concatenate(tris), np.concatenate(component), np.concatenate(shell), np.array(paint, int), colors,
                 move=move, scale=scale)


# --- texture coordinates

def unwrap(m: Model) -> Model:
    if m.spec.texture == "palette":
        return _palette_uv(m)
    m.chart = _charts(m)
    _pack(m)
    return m


def _palette_uv(m: Model) -> Model:
    """Every colour has a column that goes from dark to light, and the height in the component picks the row."""
    columns = palette_columns(m)
    m.chart = m.paint * (int(m.component.max()) + 1) + m.component
    m.uv = {}
    for number in np.unique(m.component):
        mine = np.flatnonzero(m.component == number)
        y = m.v[m.tris[mine], 1]
        low, high = y.min(), y.max()
        for t in mine:
            for p in m.tris[t]:
                h = (m.v[p, 1] - low) / max(high - low, 1e-9)
                m.uv[int(p), int(m.chart[t])] = (float((m.paint[t] + 0.5) / columns), float(1 - (0.06 + 0.88 * h)))
    return m


def palette_columns(m: Model) -> int:
    return max(4, 2 ** math.ceil(math.log2(max(len(m.colors), 1))))


def _charts(m: Model, spread: float = 0.6) -> np.ndarray:
    """Neighbouring triangles that face about the same way lie together on the texture."""
    n = m.normals()
    size = np.linalg.norm(n, axis=1)
    unit = n / np.maximum(size[:, None], 1e-12)
    edge = defaultdict(list)
    for t, f in enumerate(m.tris):
        for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            edge[min(a, b), max(a, b)].append(t)
    near = defaultdict(set)
    for ts in edge.values():
        for a in ts:
            near[a].update(x for x in ts if x != a)
    chart, number = np.full(len(m.tris), -1), 0
    for seed in np.argsort(-size, kind="stable"):
        if chart[seed] >= 0:
            continue
        chart[seed] = number
        axis, todo, members = n[seed].copy(), [int(seed)], [int(seed)]
        while todo:
            t = todo.pop(0)
            for o in sorted(near[t]):
                way = axis / max(np.linalg.norm(axis), 1e-12)
                if chart[o] < 0 and unit[o] @ way > spread and unit[o] @ unit[seed] > spread:
                    chart[o] = number
                    axis += n[o]
                    todo.append(o)
                    members.append(o)
        number += 1
    return chart


def _pack(m: Model) -> None:
    size, gap = m.spec.budget.texture, 2
    n, flat = m.normals(), {}
    for c in np.unique(m.chart):
        mine = np.flatnonzero(m.chart == c)
        axis = n[mine].sum(0)
        axis /= max(np.linalg.norm(axis), 1e-12)
        x = np.cross([0, 1.0, 0] if abs(axis[1]) < 0.9 else [0, 0, -1.0], axis)
        x /= np.linalg.norm(x)
        y = np.cross(axis, x)
        points = np.unique(m.tris[mine])
        q = np.stack([m.v[points] @ x, -(m.v[points] @ y)], 1)
        turned = min((np.radians(a) for a in range(0, 90, 15)), key=lambda a: np.prod(np.ptp(q @ _turn(a), axis=0)))
        q = q @ _turn(turned)
        q -= q.min(0)
        if q[:, 1].max() > q[:, 0].max():  # lay it down; turning keeps it unmirrored
            q = np.stack([q[:, 1], q[:, 0].max() - q[:, 0]], 1)
        flat[int(c)] = points, q
    order = sorted(flat, key=lambda c: (-flat[c][1][:, 1].max(), c))

    def place(scale: float):
        x = y = row = 0
        spots = {}
        for c in order:
            w, h = np.ceil(flat[c][1].max(0) * scale).astype(int) + 1 + gap
            if x + w > size:
                x, y, row = 0, y + row, 0
            if w > size or y + h > size:
                return None
            spots[c] = (x + gap / 2 + 0.5, y + gap / 2 + 0.5)
            x, row = x + w, max(row, h)
        return spots

    low, high = 0.0, size / max(max(q.max() for _, q in flat.values()), 1e-9)
    best = place(0)
    if best is None:
        raise ValueError(f"{len(flat)} separate pieces do not fit on a texture of {size} pixels; use texture: palette or a larger one")
    for _ in range(24):
        middle = (low + high) / 2
        if spots := place(middle):
            low, best = middle, spots
        else:
            high = middle
    m.uv = {(int(p), c): tuple(float(k) for k in (q * low + best[c]) / size) for c, (points, q) in flat.items() for p, q in zip(points, q)}
    m.density = float(low)


def _turn(a: float) -> np.ndarray:
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


# --- texture

def _shaded(rgb: np.ndarray, height: np.ndarray, amount: float) -> np.ndarray:
    """Darker and a little richer at the bottom, lighter at the top."""
    h = np.asarray(height)[..., None]
    dark = rgb * np.array([0.72, 0.62, 0.78])
    light = rgb + (1 - rgb) * 0.45
    low = np.clip(1 - 2 * h, 0, 1) * amount
    high = np.clip(2 * h - 1, 0, 1) * amount
    return rgb * (1 - low - high) + dark * low + light * high


def rgb_of(m: Model, color: str) -> np.ndarray:
    return hex_rgb(m.spec.palette.get(color, color)).astype(float)


def paint(m: Model) -> Model:
    size = m.spec.budget.texture
    colors = np.array([rgb_of(m, c) for c in m.colors])
    if m.spec.texture == "palette":
        columns = palette_columns(m)
        size = max(size, columns)
        rows = 1 - (np.arange(size) + 0.5) / size
        img = np.zeros((size, size, 3))
        for i in range(columns):
            a, b = i * size // columns, (i + 1) * size // columns
            img[:, a:b] = _shaded(colors[min(i, len(colors) - 1)], rows, m.spec.shade)[:, None]
    else:
        img = np.zeros((size, size, 3))
        done = np.zeros((size, size), bool)
        height = np.zeros(len(m.v))
        for number in np.unique(m.component):
            points = np.unique(m.tris[m.component == number])
            y = m.v[points, 1]
            height[points] = (y - y.min()) / max(np.ptp(y), 1e-9)
        for t, f in enumerate(m.tris):
            uv = np.array([m.uv[int(p), int(m.chart[t])] for p in f]) * size
            hit, w = _cover(uv, size, 0.02)
            if hit is not None:
                img[hit] = _shaded(colors[m.paint[t]], w @ height[f], m.spec.shade)
                done[hit] = True
        for _ in range(8):  # grow every piece outward, so that smaller copies of the texture do not mix in the gaps
            total, seen = np.zeros_like(img), np.zeros((size, size))
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                near = np.roll(done, (dy, dx), (0, 1))
                total += np.roll(img, (dy, dx), (0, 1)) * near[..., None]
                seen += near
            fresh = ~done & (seen > 0)
            img[fresh] = total[fresh] / seen[fresh][:, None]
            done |= fresh
    m.texture = np.dstack([np.round(img * 255).clip(0, 255), np.full((size, size), 255)]).astype(np.uint8)
    return m


def _cover(p: np.ndarray, size: int, slack: float = 0.0):
    """Pixels whose middle is in a triangle, and their weights for its corners."""
    (ax, ay), (bx, by), (cx, cy) = p
    det = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if abs(det) < 1e-9:
        return None, None
    x0, x1 = max(int(p[:, 0].min()) - 1, 0), min(int(p[:, 0].max()) + 2, size)
    y0, y1 = max(int(p[:, 1].min()) - 1, 0), min(int(p[:, 1].max()) + 2, size)
    if x0 >= x1 or y0 >= y1:
        return None, None
    xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    w1 = ((xs - ax) * (cy - ay) - (cx - ax) * (ys - ay)) / det
    w2 = ((bx - ax) * (ys - ay) - (xs - ax) * (by - ay)) / det
    w = np.stack([1 - w1 - w2, w1, w2], -1)
    inside = (w > -slack).all(-1)
    iy, ix = np.nonzero(inside)
    return ((iy + y0, ix + x0), np.clip(w[inside], 0, 1)) if len(iy) else (None, None)


def build(spec: ModelSpec) -> Model:
    from .simplify import simplify

    m = unwrap(assemble(spec))
    return paint(simplify(m, spec.reduce_to) if spec.reduce_to else m)
