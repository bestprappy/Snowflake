"""Fewer triangles, with the texture kept in place. Points move onto a neighbour, where that changes the surface least."""

from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import replace

import numpy as np

from .builder import Model


def simplify(m: Model, target: int) -> Model:
    """Stops early when nothing can go without a hole, a fold or a stretched texture."""
    if m.chart is None:
        raise ValueError("unwrap the model before simplifying it")
    v, tris = m.v, [tuple(int(i) for i in t) for t in m.tris]
    alive = [True] * len(tris)
    left = len(tris)
    around = defaultdict(set)
    for t, f in enumerate(tris):
        for p in f:
            around[p].add(t)
    quadric = np.zeros((len(v), 4, 4))
    cross = m.normals()
    size = np.linalg.norm(cross, axis=1)
    unit = cross / np.maximum(size[:, None], 1e-12)
    for t, f in enumerate(tris):
        plane = np.append(unit[t], -unit[t] @ v[f[0]])
        for p in f:
            quadric[p] += np.outer(plane, plane) * size[t]
    # Where two colours or components meet, the line between them has to stay.
    edges = defaultdict(list)
    for t, f in enumerate(tris):
        for a, b in zip(f, f[1:] + f[:1]):
            edges[min(a, b), max(a, b)].append(t)
    for (a, b), ts in edges.items():
        if len(ts) != 2 or m.paint[ts[0]] != m.paint[ts[1]]:
            for t in ts:
                side = np.cross(v[b] - v[a], unit[t])
                side /= max(np.linalg.norm(side), 1e-12)
                plane = np.append(side, -side @ v[a])
                for p in (a, b):
                    quadric[p] += np.outer(plane, plane) * np.sum((v[b] - v[a]) ** 2) * 4
    charts = {p: {int(m.chart[t]) for t in ts} for p, ts in around.items()}
    kept = {p: {int(m.paint[t]) for t in ts} for p, ts in around.items()}
    stamp = defaultdict(int)
    faces_of = {int(s): int((m.shell == s).sum()) for s in np.unique(m.shell)}

    def neighbours(p):
        return {q for t in around[p] for q in tris[t]} - {p}

    def cost(a, b):
        q = np.append(v[b], 1)
        return float(q @ (quadric[a] + quadric[b]) @ q) + 1e-9 * float(np.sum((v[a] - v[b]) ** 2))

    heap = []

    def push(a):
        for b in neighbours(a):
            for x, y in ((a, b), (b, a)):
                heapq.heappush(heap, (cost(x, y), x, y, stamp[x], stamp[y]))

    for a, b in edges:
        for x, y in ((int(a), int(b)), (int(b), int(a))):
            heapq.heappush(heap, (cost(x, y), x, y, 0, 0))

    def allowed(a, b):
        if not charts[a] <= charts[b] or not kept[a] <= kept[b]:
            return False
        shared = around[a] & around[b]
        if len(shared) != 2 or len(neighbours(a) & neighbours(b)) != 2:
            return False  # it would make a hole or a fold
        if faces_of[int(m.shell[next(iter(shared))])] <= 8:
            return False  # a piece needs some volume
        for t in around[a] - shared:
            f = tris[t]
            g = tuple(b if p == a else p for p in f)
            old = np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])
            new = np.cross(v[g[1]] - v[g[0]], v[g[2]] - v[g[0]])
            long = np.linalg.norm(new)
            if long < 1e-9 or new @ old <= 0.3 * long * np.linalg.norm(old) or new @ unit[t] <= 0.25 * long:
                return False  # it would fold over, or has turned too far from where it started
            if m.spec.texture == "baked":
                c = int(m.chart[t])
                p, q = (np.array([m.uv[i, c] for i in h]) for h in (f, g))
                before, after = (np.cross(np.append(k[1] - k[0], 0), np.append(k[2] - k[0], 0))[2] for k in (p, q))
                if before * after <= 0:
                    return False
        return True

    while left > target and heap:
        _, a, b, sa, sb = heapq.heappop(heap)
        if stamp[a] != sa or stamp[b] != sb or not around[a] or not around[b] or not allowed(a, b):
            continue
        for t in list(around[a]):
            if b in tris[t]:
                alive[t] = False
                faces_of[int(m.shell[t])] -= 1
                left -= 1
                for p in tris[t]:
                    around[p].discard(t)
            else:
                tris[t] = tuple(b if p == a else p for p in tris[t])
                around[b].add(t)
        around[a] = set()
        quadric[b] += quadric[a]
        stamp[a] += 1
        stamp[b] += 1
        push(b)
    return _only(m, np.array(alive), tris)


def _only(m: Model, alive: np.ndarray, tris) -> Model:
    keep = np.flatnonzero(alive)
    faces = np.array([tris[t] for t in keep], int).reshape(-1, 3)
    used, back = np.unique(faces, return_inverse=True)
    new = {int(old): i for i, old in enumerate(used)}
    return replace(m, v=m.v[used], tris=back.reshape(-1, 3), component=m.component[keep], shell=m.shell[keep], paint=m.paint[keep], chart=m.chart[keep],
                   uv={(new[p], c): place for (p, c), place in m.uv.items() if p in new})


def without_small(m: Model, share: float) -> Model:
    """Leaves out separate pieces, such as sprinkles, that are smaller than this share of the model."""
    whole = np.linalg.norm(np.ptp(m.v, axis=0))
    small = [s for s in np.unique(m.shell) if np.linalg.norm(np.ptp(m.v[np.unique(m.tris[m.shell == s])], axis=0)) < share * whole]
    return _only(m, ~np.isin(m.shell, small), m.tris) if small and len(small) <= m.shell.max() else m


def lods(m: Model) -> list[Model]:
    """The simpler versions of the file, for far away. The simplest ones also lose their smallest pieces."""
    return [simplify(m if share > 0.35 else without_small(m, 0.12), max(int(m.triangles * share), 4)) for share in m.spec.lods]
