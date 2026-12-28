"""Wraps a skin around particles: a density field on a grid, turned into triangles (surface nets)."""

from __future__ import annotations

import numpy as np

from ..mesh import Mesh


def field(x: np.ndarray, low: np.ndarray, shape: tuple[int, int, int], cell: float, reach: float) -> np.ndarray:
    """How much stuff is near each grid point; about 1 inside."""
    base = (x - low) / cell
    span = int(np.ceil(reach / cell))
    corner = np.floor(base).astype(int)
    size = int(np.prod(shape))
    out = np.zeros(size)
    for i in range(1 - span, span + 1):
        for j in range(1 - span, span + 1):
            for k in range(1 - span, span + 1):
                node = corner + [i, j, k]
                far = ((base - node) ** 2).sum(1) * cell * cell / (reach * reach)
                ok = (far < 1) & (node >= 0).all(1) & (node < shape).all(1)
                n = node[ok]
                out += np.bincount((n[:, 0] * shape[1] + n[:, 1]) * shape[2] + n[:, 2], (1 - far[ok]) ** 3, size)
    return out.reshape(shape)


def blur(f: np.ndarray, times: int = 1) -> np.ndarray:
    for _ in range(times):
        for axis in range(3):
            pad = [(1, 1) if a == axis else (0, 0) for a in range(3)]
            p = np.pad(f, pad)
            take = [slice(None)] * 3
            a, b, c = list(take), list(take), list(take)
            a[axis], b[axis], c[axis] = slice(0, -2), slice(1, -1), slice(2, None)
            f = 0.25 * p[tuple(a)] + 0.5 * p[tuple(b)] + 0.25 * p[tuple(c)]
    return f


def skin(f: np.ndarray, level: float, low: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertices, normals and triangles where the field crosses `level`. The border of the field must be below it."""
    inside = f > level
    corners = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    cut = tuple(slice(0, n - 1) for n in f.shape)

    def at(a: np.ndarray, o) -> np.ndarray:
        return a[tuple(slice(d, n - 1 + d) for d, n in zip(o, f.shape))]

    many = sum(at(inside, o).astype(np.int8) for o in corners)
    active = (many > 0) & (many < 8)
    cells = np.argwhere(active)
    if not len(cells):
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3), int)
    number = np.full(inside[cut].shape, -1)
    number[active] = np.arange(len(cells))
    # A vertex sits at the average of the points where the edges of its cell are crossed.
    total, count = np.zeros((len(cells), 3)), np.zeros(len(cells))
    for a in corners:
        for axis in range(3):
            if a[axis]:
                continue
            b = tuple(v + (i == axis) for i, v in enumerate(a))
            fa, fb = at(f, a)[active], at(f, b)[active]
            crossed = (fa > level) != (fb > level)
            t = np.where(crossed, (level - fa) / np.where(crossed, fb - fa, 1), 0)
            p = np.tile(np.array(a, float), (len(cells), 1))
            p[:, axis] += t
            total += p * crossed[:, None]
            count += crossed
    vertices = (cells + total / count[:, None])
    faces = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        first = [slice(None)] * 3
        second = [slice(None)] * 3
        first[axis], second[axis] = slice(0, -1), slice(1, None)
        s0, s1 = inside[tuple(first)], inside[tuple(second)]
        edges = np.argwhere(s0 != s1)
        edges = edges[(edges[:, u] > 0) & (edges[:, v] > 0) & (edges[:, u] < f.shape[u] - 1) & (edges[:, v] < f.shape[v] - 1)]
        out = s0[tuple(edges.T)]
        quad = []
        for du, dv in ((-1, -1), (0, -1), (0, 0), (-1, 0)):
            c = edges.copy()
            c[:, u] += du
            c[:, v] += dv
            quad.append(number[tuple(c.T)])
        quad = np.stack(quad, 1)
        quad = np.where(out[:, None], quad, quad[:, ::-1])
        faces += [quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]]
    gradient = np.stack(np.gradient(f), -1)
    near = np.minimum(np.round(vertices).astype(int), np.array(f.shape) - 1)
    normals = -gradient[tuple(near.T)]
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)
    return low + vertices * cell, normals, np.concatenate(faces)


def wrap(x: np.ndarray, spacing: float, cell: float, floor: float | None = None, smooth: int = 1,
         picture: float = 0.0) -> Mesh:
    """A closed mesh around particles that are about `spacing` apart. Its texture lies on it by direction, like a
    shaded ball: the middle of the picture faces -Z, the top faces up. With `picture`, it lies on it from above and is
    that many studs wide."""
    reach = max(spacing * 1.7, cell * 1.4)
    low = x.min(0) - reach - cell * 2
    shape = tuple(int(n) for n in np.ceil((x.max(0) + reach + cell * 2 - low) / cell).astype(int) + 1)
    f = field(x, low, shape, cell, reach)
    if floor is not None:  # a puddle continues below the floor, or its skin would be too thin to show
        wet = x[x[:, 1] < floor + reach]
        f += field(wet * [1, -1, 1] + [0, 2 * floor, 0], low, shape, cell, reach) if len(wet) else 0
    full = 0.32 * (4 / 3 * np.pi * reach**3) / spacing**3  # what the field would be deep inside
    f = blur(f / full, smooth)
    f[[0, -1]] = f[:, [0, -1]] = f[:, :, [0, -1]] = 0
    vertices, normals, faces = skin(f, 0.11, low, cell)
    if not len(faces):
        dot = x.mean(0)
        return Mesh(np.array([dot, dot + [0, 0.01, 0], dot + [0.01, 0, 0]]), np.full((3, 2), 0.5), np.array([[0, 1, 2]]))
    if floor is not None:
        vertices[:, 1] = np.maximum(vertices[:, 1], floor)
    if picture:
        uv = np.clip(0.5 + (vertices[:, [0, 2]] + vertices[:, 1:2] * normals[:, [0, 2]] * 0.6) / picture, 0, 1)
    else:
        uv = np.stack([0.5 + normals[:, 0] * 0.47, 0.5 - normals[:, 1] * 0.47], 1)
    return Mesh(vertices, uv, faces, normals)
