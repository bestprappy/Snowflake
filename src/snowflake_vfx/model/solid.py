"""Polygon meshes: the shapes a model starts from, and the operations that change them.

Y is up and -Z is forward, as in Roblox. Faces run counter-clockwise seen from outside.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import mapbox_earcut as earcut
import numpy as np


@dataclass
class Solid:
    v: np.ndarray  # [n, 3]
    faces: list[tuple[int, ...]]
    paint: list[str | None] = field(default_factory=list)  # a colour of its own for each face

    def __post_init__(self):
        self.v = np.asarray(self.v, float).reshape(-1, 3)
        self.faces = [tuple(int(i) for i in f) for f in self.faces]
        self.paint = self.paint or [None] * len(self.faces)

    def normal(self, f: tuple[int, ...]) -> np.ndarray:
        """Newell's method, which also works for faces that are not quite flat. Its length is twice the area."""
        p = self.v[list(f)]
        return np.cross(p, np.roll(p, -1, 0)).sum(0)

    def normals(self) -> np.ndarray:
        n = np.array([self.normal(f) for f in self.faces])
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    def edges(self) -> dict[tuple[int, int], list[int]]:
        """Directed edges and the faces that use them."""
        out = defaultdict(list)
        for i, f in enumerate(self.faces):
            for a, b in zip(f, f[1:] + f[:1]):
                out[a, b].append(i)
        return out

    def triangles(self) -> tuple[np.ndarray, np.ndarray]:
        """Corners [t, 3], and the face each triangle comes from."""
        out, source = [], []
        for i, f in enumerate(self.faces):
            found = _split(self.v, f, self.normal(f))
            out += found
            source += [i] * len(found)
        return np.array(out, int).reshape(-1, 3), np.array(source, int)


def _split(v: np.ndarray, f: tuple[int, ...], n: np.ndarray) -> list[tuple[int, ...]]:
    if len(f) == 3:
        return [f]
    if len(f) == 4:
        a, b, c, d = f
        first = [(a, b, c), (a, c, d)], [(a, b, d), (b, c, d)]
        ways = first if np.linalg.norm(v[a] - v[c]) <= np.linalg.norm(v[b] - v[d]) + 1e-9 else first[::-1]
        for way in ways:  # the short diagonal, unless the face is dented there
            if all(np.cross(v[y] - v[x], v[z] - v[x]) @ n > 0 for x, y, z in way):
                return way
        return ways[0]
    across = np.eye(3)[int(np.abs(n).argmin())]
    x = np.cross(across, n)
    x /= max(np.linalg.norm(x), 1e-12)
    y = np.cross(n / max(np.linalg.norm(n), 1e-12), x)
    p = v[list(f)]
    flat = np.stack([p @ x, p @ y], 1)
    found = earcut.triangulate_float64(flat, np.array([len(f)], np.uint32)).reshape(-1, 3)
    out = []
    for a, b, c in found:
        area = np.cross(np.append(flat[b] - flat[a], 0), np.append(flat[c] - flat[a], 0))[2]
        out.append((f[a], f[b], f[c]) if area >= 0 else (f[a], f[c], f[b]))
    return out


def weld(s: Solid, distance: float = 1e-5) -> Solid:
    """Joins points that lie together, and drops faces that this makes empty."""
    keys, index, points = {}, [], []
    for p in s.v:
        k = tuple(np.round(p / distance).astype(int))
        if k not in keys:
            keys[k] = len(points)
            points.append(p)
        index.append(keys[k])
    faces, paint = [], []
    for f, c in zip(s.faces, s.paint):
        g = [index[i] for i in f]
        g = [a for i, a in enumerate(g) if a != g[i - 1]]
        if len(set(g)) >= 3:
            faces.append(tuple(g))
            paint.append(c)
    used = sorted({i for f in faces for i in f})
    new = {old: i for i, old in enumerate(used)}
    return Solid(np.array(points)[used], [tuple(new[i] for i in f) for f in faces], paint)


# --- outlines, counter-clockwise in x and y

def circle(radius: float, sides: int, start: float = 0) -> np.ndarray:
    a = np.radians(start) + np.arange(sides) * 2 * np.pi / sides
    return radius * np.stack([np.cos(a), np.sin(a)], 1)


def rounded_rect(w: float, h: float, r: float = 0, steps: int = 2) -> np.ndarray:
    r = min(r, w / 2 - 1e-4, h / 2 - 1e-4)
    if r <= 0:
        return np.array([[w, -h], [w, h], [-w, h], [-w, -h]]) / 2
    out = []
    for k, (sx, sy) in enumerate(((1, -1), (1, 1), (-1, 1), (-1, -1))):
        a = np.radians(-90 + 90 * k + np.linspace(0, 90, steps + 1))
        out.append(np.stack([sx * (w / 2 - r) + r * np.cos(a), sy * (h / 2 - r) + r * np.sin(a)], 1))
    return np.concatenate(out)


def star(outer: float, inner: float, points: int) -> np.ndarray:
    a = np.pi / 2 + np.arange(points * 2) * np.pi / points
    r = np.where(np.arange(points * 2) % 2 == 0, outer, inner)
    return np.stack([r * np.cos(a), r * np.sin(a)], 1)


def slice_of(radius: float, angle: float, steps: int) -> np.ndarray:
    """A piece of a round thing: the tip in the middle, the curve on top."""
    a = np.radians(90 + np.linspace(-angle / 2, angle / 2, steps + 1))
    return np.concatenate([[[0, 0]], radius * np.stack([np.cos(a), np.sin(a)], 1)])


def area(p: np.ndarray) -> float:
    q = np.roll(p, -1, 0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum() / 2)


# --- shapes

def lathe(profile, sides: int, closed: bool = False, cap: bool = True) -> Solid:
    """Turns [radius, height] points, from the bottom up along the outside, around the y axis."""
    p = np.asarray(profile, float)
    a = np.arange(sides) * 2 * np.pi / sides
    v, rings = [], []
    for r, y in p:
        if r <= 1e-6:
            rings.append([len(v)] * sides)
            v.append((0, y, 0))
        else:
            rings.append(list(range(len(v), len(v) + sides)))
            v += [(r * math.sin(t), y, r * math.cos(t)) for t in a]
    faces = []
    for low, high in zip(rings, rings[1:] + (rings[:1] if closed else [])):
        for j in range(sides):
            k = (j + 1) % sides
            f = [low[j], low[k], high[k], high[j]]
            f = [x for i, x in enumerate(f) if x != f[i - 1]]
            if len(f) >= 3:
                faces.append(tuple(f))
    if cap and not closed:
        if p[0][0] > 1e-6:
            faces.append(tuple(rings[0][::-1]))
        if p[-1][0] > 1e-6:
            faces.append(tuple(rings[-1]))
    return Solid(v, faces)


def box(size, cuts=(1, 1, 1)) -> Solid:
    size, n = np.asarray(size, float), [max(1, int(c)) for c in cuts]
    v, faces = [], []
    for axis in range(3):
        b, c = (axis + 1) % 3, (axis + 2) % 3  # b x c = axis
        for side in (1, -1):
            start = len(v)
            for i in range(n[b] + 1):
                for j in range(n[c] + 1):
                    q = np.zeros(3)
                    q[axis], q[b], q[c] = side / 2, i / n[b] - 0.5, j / n[c] - 0.5
                    v.append(q * size)
            row = n[c] + 1
            for i in range(n[b]):
                for j in range(n[c]):
                    f = (start + i * row + j, start + (i + 1) * row + j, start + (i + 1) * row + j + 1, start + i * row + j + 1)
                    faces.append(f if side == 1 else f[::-1])
    return weld(Solid(v, faces), 1e-5 * float(size.max()))


def sphere(size, sides: int, rings: int) -> Solid:
    a = np.linspace(-np.pi / 2, np.pi / 2, rings + 1)
    r = np.cos(a)
    r[[0, -1]] = 0
    s = lathe(np.stack([r, np.sin(a)], 1) / 2, sides)
    s.v *= size
    return s


def capsule(radius: float, height: float, sides: int, rings: int) -> Solid:
    a = np.linspace(0, np.pi / 2, max(1, rings) + 1)
    h = max(height / 2 - radius, 0)
    top = np.stack([radius * np.cos(a), h + radius * np.sin(a)], 1)
    top[-1, 0] = 0
    return lathe(np.concatenate([top[::-1] * [1, -1], top if h > 1e-6 else top[1:]]), sides)


def torus(radius: float, tube, sides: int, tube_sides: int) -> Solid:
    w, h = tube
    return lathe(circle(1, tube_sides) * [w, h] + [radius, 0], sides, closed=True)


def tube(rings: list[np.ndarray], closed: bool = False) -> Solid:
    """Joins equally long rings of points that run counter-clockwise seen from the end."""
    n = len(rings[0])
    faces = []
    for i in range(len(rings) if closed else len(rings) - 1):
        a, b = i * n, (i + 1) % len(rings) * n
        faces += [(a + j, a + (j + 1) % n, b + (j + 1) % n, b + j) for j in range(n)]
    if not closed:
        faces += [tuple(range(n))[::-1], tuple(range((len(rings) - 1) * n, len(rings) * n))]
    return Solid(np.concatenate(rings), faces)


def extrude_outline(outline: np.ndarray, depth: float, holes=(), layers: int = 1) -> Solid:
    """A flat outline with thickness along z. Holes go all the way through."""
    outline = np.asarray(outline, float)
    outline = outline if area(outline) > 0 else outline[::-1]
    zs = np.linspace(-depth / 2, depth / 2, layers + 1)
    if not holes:
        return tube([np.column_stack([outline, np.full(len(outline), z)]) for z in zs])
    loops = [outline, *(np.asarray(h, float) if area(np.asarray(h, float)) < 0 else np.asarray(h, float)[::-1] for h in holes)]
    flat = np.concatenate(loops)
    n = len(flat)
    v = np.concatenate([np.column_stack([flat, np.full(n, z)]) for z in zs])
    faces, start = [], 0
    for loop in loops:
        for layer in range(layers):
            a, b = start + layer * n, start + (layer + 1) * n
            faces += [(a + j, a + (j + 1) % len(loop), b + (j + 1) % len(loop), b + j) for j in range(len(loop))]
        start += len(loop)
    found = earcut.triangulate_float64(flat, np.cumsum([len(x) for x in loops]).astype(np.uint32)).reshape(-1, 3)
    for t in found:
        t = t if area(flat[t]) > 0 else t[::-1]
        faces += [tuple(t[::-1]), tuple(t + layers * n)]
    return Solid(v, faces)


def sweep(section: np.ndarray, path, scale=None, closed: bool = False) -> Solid:
    """Moves an outline along a path without twisting it."""
    section, path = np.asarray(section, float), np.asarray(path, float)
    section = section if area(section) > 0 else section[::-1]
    size = np.ones(len(path)) if scale is None else np.interp(np.linspace(0, 1, len(path)), np.linspace(0, 1, len(scale)), scale)
    if closed:
        ahead, behind = np.roll(path, -1, 0) - path, path - np.roll(path, 1, 0)
    else:
        d = np.diff(path, axis=0)
        ahead, behind = np.concatenate([d, d[-1:]]), np.concatenate([d[:1], d])
    unit = [x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12) for x in (ahead, behind)]
    along = unit[0] + unit[1]
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-12)
    up = np.array([0.0, 1, 0]) if abs(along[0][1]) < 0.9 else np.array([0.0, 0, -1])
    u = np.cross(up, along[0])
    u /= np.linalg.norm(u)
    rings = []
    for i, t in enumerate(along):
        u = u - t * (u @ t)
        u /= max(np.linalg.norm(u), 1e-12)
        w = np.cross(t, u)
        # A mitred corner is wider than the tube, by the angle between it and the straight parts.
        wide = 1 / max(math.sqrt(max((1 + unit[0][i] @ unit[1][i]) / 2, 0)), 0.5)
        turn = unit[0][i] - unit[1][i]
        ring = (section[:, :1] * u + section[:, 1:] * w) * size[i]
        if np.linalg.norm(turn) > 1e-6:
            turn /= np.linalg.norm(turn)
            ring += (ring @ turn)[:, None] * turn * (wide - 1)
        rings.append(path[i] + ring)
    return tube(rings, closed)


def loft(sections: list[dict], sides: int) -> Solid:
    """Joins cross-sections along z: each has a place, a width and height, and how square it is (0 round, 1 square)."""
    a = np.pi / sides + np.arange(sides) * 2 * np.pi / sides
    rings = []
    for s in sorted(sections, key=lambda s: s["z"]):
        power = 1 / (1 + 6 * s.get("square", 0.0))
        c, d = np.cos(a), np.sin(a)
        ring = np.stack([np.sign(c) * np.abs(c) ** power * s["size"][0] / 2, np.sign(d) * np.abs(d) ** power * s["size"][1] / 2], 1)
        rings.append(np.column_stack([ring + s.get("at", (0, 0)), np.full(sides, float(s["z"]))]))
    return tube(rings)


# --- operations

DIRECTIONS = {"top": (0, 1, 0), "bottom": (0, -1, 0), "right": (1, 0, 0), "left": (-1, 0, 0), "back": (0, 0, 1), "front": (0, 0, -1)}


def pick(s: Solid, which: str) -> list[int]:
    if which == "all":
        return list(range(len(s.faces)))
    n = s.normals()
    if which == "sides":
        return [i for i in range(len(n)) if abs(n[i, 1]) < 0.5]
    return [i for i in range(len(n)) if n[i] @ DIRECTIONS[which] > 0.7]


def extrude(s: Solid, faces: list[int], amount: float = 0, inset: float = 0) -> Solid:
    """Pulls connected faces out along their normal, and makes the new faces smaller by `inset`. With no amount this is an inset."""
    chosen, left, regions = set(faces), set(faces), []
    edges = s.edges()
    while left:
        todo, region = [min(left)], []
        left.discard(todo[0])
        while todo:
            f = todo.pop()
            region.append(f)
            g = s.faces[f]
            for a, b in zip(g, g[1:] + g[:1]):
                for other in edges.get((b, a), []):
                    if other in left:
                        left.discard(other)
                        todo.append(other)
        regions.append(region)
    v, out, paint = list(s.v), list(s.faces), list(s.paint)
    for region in regions:
        points = sorted({i for f in region for i in s.faces[f]})
        n = np.sum([s.normal(s.faces[f]) for f in region], 0)
        n /= max(np.linalg.norm(n), 1e-12)
        middle = s.v[points].mean(0)
        border = [(a, b) for f in region for a, b in zip(s.faces[f], s.faces[f][1:] + s.faces[f][:1])
                  if not any(o in chosen and o in region for o in edges.get((b, a), []))]
        rim = sorted({i for e in border for i in e})
        # The distance from the middle to the nearest border edge decides how much smaller it gets.
        near = min((np.linalg.norm(np.cross(s.v[b] - s.v[a], middle - s.v[a])) / max(np.linalg.norm(s.v[b] - s.v[a]), 1e-12) for a, b in border), default=1)
        factor = max(1 - inset / max(near, 1e-9), 0.05)
        new = {}
        for i in points:
            q = s.v[i] + n * amount
            if i in rim or inset:
                q = middle + n * amount + (s.v[i] - middle) * factor
            new[i] = len(v)
            v.append(q)
        for f in region:
            out[f] = tuple(new[i] for i in s.faces[f])
        for a, b in border:
            out.append((a, b, new[b], new[a]))
            paint.append(s.paint[region[0]])
    used = sorted({i for f in out for i in f})
    index = {old: i for i, old in enumerate(used)}
    return Solid(np.array(v)[used], [tuple(index[i] for i in f) for f in out], paint)


def bevel(s: Solid, width: float, angle: float = 30, segments: int = 1) -> Solid:
    """Cuts every edge that is sharper than `angle`. More segments make it rounder. Needs a closed mesh."""
    for step in range(segments):
        s = _bevel(s, width * (1 if step == 0 else 0.3), angle / 2**step)
    return s


def _bevel(s: Solid, width: float, angle: float) -> Solid:
    edges, normals = s.edges(), s.normals()
    if any(len(f) != 1 or len(edges.get((b, a), [])) != 1 for (a, b), f in edges.items()):
        raise ValueError("bevel needs a closed mesh, where every edge joins two faces")
    limit = math.cos(math.radians(angle))
    sharp = {e for e, (f,) in edges.items() if normals[f] @ normals[edges[e[1], e[0]][0]] < limit}
    if not sharp:
        return s
    v: list[np.ndarray] = []
    corner: dict[tuple[int, int], int] = {}  # (face, old point) -> new point
    fans: dict[int, list[int]] = {}
    where = defaultdict(list)
    for n, face in enumerate(s.faces):
        for i, p in enumerate(face):
            where[p].append((n, face[i - 1], face[(i + 1) % len(face)]))
    for p, around in where.items():
        # Faces around the point, one after the other, starting behind a sharp edge.
        by_in = {before: (n, before, nxt) for n, before, nxt in around}  # edge before -> p comes in, p -> nxt goes out
        first = next((a for a in around if (p, a[2]) in sharp or (a[2], p) in sharp), around[0])
        order, now = [], first
        while True:  # the next face shares the edge p -> nxt, where it comes in
            order.append(now)
            now = by_in[now[2]]
            if now == first or len(order) > len(around):
                break
        if len(order) != len(around):
            raise ValueError("bevel found a point where the mesh only touches itself")
        order = order[1:] + order[:1] if (p, first[2]) in sharp else order
        cuts = sum((p, a[2]) in sharp for a in order)
        groups, group = [], []
        for a in order:
            group.append(a)
            if (p, a[2]) in sharp:
                groups.append(group)
                group = []
        if group:
            groups = [group + groups[0], *groups[1:]] if groups else [group]
        fans[p] = []
        for group in groups:
            at = s.v[p].copy()
            if cuts >= 2:
                (f1, e1, _), (f2, _, e2) = group[0], group[-1]  # it is bounded by the edges to e1 and e2
                d1, d2 = s.v[e1] - s.v[p], s.v[e2] - s.v[p]
                l1, l2 = np.linalg.norm(d1), np.linalg.norm(d2)
                d1, d2 = d1 / l1, d2 / l2
                in1, in2 = np.cross(d1, normals[f1]), np.cross(normals[f2], d2)  # into the faces
                w = min(width, 0.42 * l1, 0.42 * l2)
                mean = normals[[g[0] for g in group]].sum(0)
                m = np.stack([in1, in2, mean / max(np.linalg.norm(mean), 1e-12)])
                move = np.linalg.lstsq(m, np.array([w, w, 0]), rcond=0.05)[0]
                far = np.linalg.norm(move)
                at += move * min(1, 0.6 * min(l1, l2) / max(far, 1e-12))
            new = len(v)
            v.append(at)
            fans[p].append(new)
            for g in group:
                corner[g[0], p] = new
    faces = [tuple(corner[n, p] for p in face) for n, face in enumerate(s.faces)]
    paint = list(s.paint)
    for a, b in sorted(e for e in sharp if e[0] < e[1]):
        f, g = edges[a, b][0], edges[b, a][0]
        faces.append((corner[f, b], corner[f, a], corner[g, a], corner[g, b]))
        paint.append(s.paint[f])
    for p, fan in sorted(fans.items()):
        if len(fan) >= 3:
            faces.append(tuple(fan[::-1]))
            paint.append(s.paint[where[p][0][0]])
    clean, colors = [], []
    for f, c in zip(faces, paint):
        f = [a for i, a in enumerate(f) if a != f[i - 1]]
        if len(set(f)) >= 3:
            clean.append(tuple(f))
            colors.append(c)
    return Solid(np.array(v), clean, colors)


def deform(s: Solid, kind: str, amount: float, axis: str = "y", rng: np.random.Generator | None = None) -> Solid:
    """taper: scale at the far end. twist and bend: degrees over the whole length. bulge: extra width in the middle. jitter: studs."""
    k = "xyz".index(axis)
    b, c = (k + 1) % 3, (k + 2) % 3
    v = s.v.copy()
    low, high = v[:, k].min(), v[:, k].max()
    t = (v[:, k] - low) / max(high - low, 1e-9)
    if kind == "taper":
        f = 1 + (amount - 1) * t
        v[:, b] *= f
        v[:, c] *= f
    elif kind == "bulge":
        f = 1 + amount * np.sin(np.pi * t)
        v[:, b] *= f
        v[:, c] *= f
    elif kind == "twist":
        a = np.radians(amount) * t
        v[:, b], v[:, c] = s.v[:, b] * np.cos(a) - s.v[:, c] * np.sin(a), s.v[:, b] * np.sin(a) + s.v[:, c] * np.cos(a)
    elif kind == "bend":  # around the axis after it, toward the second one after it
        if abs(amount) > 1e-6:
            r = (high - low) / math.radians(amount)
            a = math.radians(amount) * t
            v[:, k] = low + (r - s.v[:, b]) * np.sin(a)
            v[:, b] = r - (r - s.v[:, b]) * np.cos(a)
    elif kind == "jitter":
        v += rng.uniform(-amount, amount, v.shape)
    return Solid(v, s.faces, s.paint)


def flipped(s: Solid) -> Solid:
    return Solid(s.v, [f[::-1] for f in s.faces], s.paint)


def join(a: Solid, b: Solid) -> Solid:
    return Solid(np.concatenate([a.v, b.v]), a.faces + [tuple(i + len(a.v) for i in f) for f in b.faces], a.paint + b.paint)


def mirror(s: Solid, axis: str = "x", distance: float = 1e-4) -> Solid:
    """Adds the mirrored half. Points on the middle plane are joined and the faces in it are removed."""
    k = "xyz".index(axis)
    on = np.abs(s.v[:, k]) < distance
    keep = [i for i, f in enumerate(s.faces) if not all(on[j] for j in f)]
    half = Solid(np.where(on[:, None] & (np.arange(3) == k), 0, s.v), [s.faces[i] for i in keep], [s.paint[i] for i in keep])
    other = flipped(half)
    other.v = half.v * np.where(np.arange(3) == k, -1, 1)
    return weld(join(half, other), distance)
