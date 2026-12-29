"""Seeded, tileable 2D noise."""

from __future__ import annotations

import numpy as np


def grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Pixel-center coordinates in 0..1, as (u, v) arrays of shape (h, w)."""
    u = (np.arange(w, dtype=np.float32) + 0.5) / w
    v = (np.arange(h, dtype=np.float32) + 0.5) / h
    return np.meshgrid(u, v)


def smoothstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def perlin(u: np.ndarray, v: np.ndarray, px: int, py: int, rng: np.random.Generator) -> np.ndarray:
    """Gradient noise in about -1..1 that repeats every 1.0 in u and v, with px by py cells."""
    angle = rng.random((py, px), dtype=np.float32) * 2 * np.pi
    gx, gy = np.cos(angle), np.sin(angle)
    if hasattr(u, "__cuda_array_interface__"):
        import cupy

        gx, gy = cupy.asarray(gx), cupy.asarray(gy)
    x, y = u * px, v * py
    xi, yi = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    fx, fy = x - xi, y - yi

    def corner(dx: int, dy: int) -> np.ndarray:
        ix, iy = (xi + dx) % px, (yi + dy) % py
        return gx[iy, ix] * (fx - dx) + gy[iy, ix] * (fy - dy)

    sx = fx**3 * (fx * (fx * 6 - 15) + 10)
    sy = fy**3 * (fy * (fy * 6 - 15) + 10)
    top = corner(0, 0) * (1 - sx) + corner(1, 0) * sx
    bottom = corner(0, 1) * (1 - sx) + corner(1, 1) * sx
    return (top * (1 - sy) + bottom * sy) * 1.5


def fbm(u, v, px: int, py: int, rng: np.random.Generator, octaves: int = 4, gain: float = 0.5):
    """Layered Perlin noise, normalized to about -1..1."""
    out, amp, total = 0.0, 1.0, 0.0
    for i in range(octaves):
        out = out + amp * perlin(u, v, px << i, py << i, rng)
        total += amp
        amp *= gain
    return out / total


def worley(u, v, px: int, py: int, rng: np.random.Generator):
    """Tileable cellular noise: (distance to the nearest point, distance to the cell border, cell id).

    The border distance is measured perpendicular to the edge between the two nearest points, which
    keeps lines an even width. The common F2 - F1 shortcut flares into wedges where points are close.
    """
    points = rng.random((py, px, 2), dtype=np.float32)
    ids = rng.random((py, px), dtype=np.float32)
    x, y = u * px, v * py
    xi, yi = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    f1 = np.full(np.shape(x), 9.0, np.float32)
    x1, y1 = np.zeros_like(f1), np.zeros_like(f1)
    cell = np.zeros_like(f1)
    near = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cx, cy = xi + dx, yi + dy
            p = points[cy % py, cx % px]
            qx, qy = cx + p[..., 0] - x, cy + p[..., 1] - y
            near.append((qx, qy))
            d = np.hypot(qx, qy)
            closer = d < f1
            f1 = np.where(closer, d, f1)
            x1, y1 = np.where(closer, qx, x1), np.where(closer, qy, y1)
            cell = np.where(closer, ids[cy % py, cx % px], cell)
    border = np.full_like(f1, 9.0)
    for qx, qy in near:
        ex, ey = qx - x1, qy - y1
        length = np.hypot(ex, ey)
        d = (ex * (qx + x1) + ey * (qy + y1)) / (2 * np.maximum(length, 1e-6))
        border = np.where(length > 1e-4, np.minimum(border, d), border)
    return f1, np.maximum(border, 0), cell
