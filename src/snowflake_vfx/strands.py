"""Meshes that follow given points: thick tubes, flat strips and polygons."""

from __future__ import annotations

import numpy as np

from .mesh import Mesh, _signed_area, _triangulate, merge, strip
from .spec import Strand


def _directions(path: np.ndarray) -> np.ndarray:
    along = np.gradient(path, axis=0)
    return along / np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)


def _thickness(s: Strand, n: int) -> np.ndarray:
    given = np.atleast_1d(np.asarray(s.radius, float))
    return np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(given)), given) if len(given) > 1 else np.full(n, given[0])


def _sheet(points: np.ndarray, u: np.ndarray, v: np.ndarray) -> Mesh:
    """Rows of points joined into a surface."""
    rows, cols = points.shape[:2]
    i = np.arange(rows * cols).reshape(rows, cols)
    a, b, c, d = (k.ravel() for k in (i[:-1, :-1], i[1:, :-1], i[:-1, 1:], i[1:, 1:]))
    faces = np.concatenate([np.stack([a, c, b], 1), np.stack([c, d, b], 1)])
    m = Mesh(points.reshape(-1, 3), np.stack([u, v], -1).reshape(-1, 2), faces)
    # Where it narrows to a point, half of the triangles have no size.
    p, q, r = (m.vertices[m.faces[:, k]] for k in range(3))
    return Mesh(m.vertices, m.uvs, m.faces[np.linalg.norm(np.cross(q - p, r - p), axis=1) > 1e-10])


def tube(s: Strand, rng: np.random.Generator) -> Mesh:
    """u runs around, from a random side, and v along the path. The ends are open."""
    path = np.array(s.path, float)
    along, n = _directions(path), len(path)
    # One fixed side direction, the one that the path follows least, keeps the ridges from winding around.
    axis = np.eye(3)[np.argmin(np.abs(along).max(0))]
    a = np.cross(along, axis)
    a /= np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-9)
    b = np.cross(along, a)
    ridges = 1 + 1.5 * s.rough * rng.uniform(-1, 1, s.sides)
    ridges = np.append(ridges, ridges[0])
    th = np.linspace(0, 2 * np.pi, s.sides + 1)
    ring = a[:, None] * np.cos(th)[None, :, None] + b[:, None] * np.sin(th)[None, :, None]
    points = path[:, None] + ring * (_thickness(s, n)[:, None] * ridges)[..., None]
    u, v = np.meshgrid(np.linspace(0, 1, s.sides + 1) + rng.integers(0, 16) / 16, np.linspace(0, 1, n))
    return _sheet(points, u, v)


def flat(s: Strand) -> Mesh:
    """A strip that faces up. u runs across and v along the path."""
    path = np.array(s.path, float)
    along = _directions(path * [1, 0, 1])
    side = np.stack([along[:, 2], np.zeros(len(path)), -along[:, 0]], 1) * _thickness(s, len(path))[:, None]
    u, v = np.meshgrid([0.0, 1.0], np.linspace(0, 1, len(path)))
    m = _sheet(np.stack([path - side, path + side], 1), u, v)
    p, q, r = (m.vertices[m.faces[:, k]] for k in range(3))
    down = np.cross(q - p, r - p)[:, 1] < 0
    return Mesh(m.vertices, m.uvs, np.where(down[:, None], m.faces[:, ::-1], m.faces))


def _buried(points: np.ndarray, s: Strand) -> np.ndarray:
    """Which points lie inside a tube, even where its sides are flattest."""
    path = np.array(s.path, float)
    thick = _thickness(s, len(path)) * (1 - 1.5 * s.rough) * np.cos(np.pi / s.sides)
    inside = np.zeros(len(points), bool)
    for a, b, ra, rb in zip(path[:-1], path[1:], thick[:-1], thick[1:]):
        t = (points - a) @ (b - a) / max((b - a) @ (b - a), 1e-12)
        near = np.linalg.norm(points - a - t[:, None] * (b - a), axis=1)
        inside |= (t > 0) & (t < 1) & (near < ra + (rb - ra) * t)
    return inside


def tubes(strands: tuple[Strand, ...], rng: np.random.Generator) -> Mesh:
    """All tubes as one mesh, without the triangles that lie inside another tube, where nobody can see them."""
    parts = [tube(s, rng) for s in strands]
    for i, m in enumerate(parts):
        hidden = np.zeros(len(m.faces), bool)
        for j, other in enumerate(strands):
            if i != j:
                hidden |= _buried(m.vertices, other)[m.faces].all(1)
        if hidden.any() and not hidden.all():
            used, faces = np.unique(m.faces[~hidden], return_inverse=True)
            parts[i] = Mesh(m.vertices[used], m.uvs[used], faces.reshape(-1, 3), m.normals[used])
    return merge(parts)


def strips(strands: tuple[Strand, ...]) -> Mesh:
    return merge([flat(s) for s in strands])


def polygon(outline, band: float | None) -> Mesh:
    """A flat surface that faces up. Its texture lies on it like a picture around its bounding box; on a band, u runs around
    and v from the outline (0) inward (1)."""
    corners = np.array(outline, float)
    if _signed_area(corners) < 0:
        corners = corners[::-1]
    if band is None:
        points, faces = _triangulate([corners], [])
        low, size = corners.min(0), np.maximum(np.ptp(corners, axis=0), 1e-6)
        m = Mesh(np.insert(points, 1, 0.0, 1), (points - low) / size, faces)
        p, q, r = (m.vertices[m.faces[:, k]] for k in range(3))
        return Mesh(m.vertices, m.uvs, m.faces[:, ::-1] if np.cross(q - p, r - p)[0, 1] < 0 else m.faces)
    ring = np.concatenate([corners, corners[:1]])
    edge = np.diff(ring, axis=0)
    edge /= np.maximum(np.linalg.norm(edge, axis=1, keepdims=True), 1e-9)
    normal = np.stack([-edge[:, 1], edge[:, 0]], 1)  # inward, for this order of the corners
    miter = normal + np.roll(normal, 1, 0)
    miter *= (1 / np.maximum((miter * normal).sum(1), 0.6))[:, None]  # sharp corners would shoot out
    inner = corners + miter * band
    m = strip(np.insert(ring, 1, 0.0, 1), np.insert(np.concatenate([inner, inner[:1]]), 1, 0.0, 1))
    p, q, r = (m.vertices[m.faces[:, k]] for k in range(3))
    down = np.cross(q - p, r - p)[:, 1] < 0
    return Mesh(m.vertices, m.uvs, np.where(down[:, None], m.faces[:, ::-1], m.faces))
