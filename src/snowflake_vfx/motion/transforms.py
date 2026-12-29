"""Rotations for many frames at once: matrices [..., 3, 3] and quaternions [..., 4] as (w, x, y, z)."""

from __future__ import annotations

import numpy as np

EPS = 1e-9


def euler(degrees) -> np.ndarray:
    """The same turn as Roblox's CFrame.Angles(x, y, z), from degrees."""
    x, y, z = np.moveaxis(np.radians(np.asarray(degrees, float)), -1, 0)
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    return np.stack([
        np.stack([cy * cz, -cy * sz, sy], -1),
        np.stack([cx * sz + sx * sy * cz, cx * cz - sx * sy * sz, -sx * cy], -1),
        np.stack([sx * sz - cx * sy * cz, sx * cz + cx * sy * sz, cx * cy], -1)], -2)


def to_euler(m: np.ndarray) -> np.ndarray:
    y = np.arcsin(np.clip(m[..., 0, 2], -1, 1))
    return np.degrees(np.stack([np.arctan2(-m[..., 1, 2], m[..., 2, 2]), y, np.arctan2(-m[..., 0, 1], m[..., 0, 0])], -1))


def turn_x(angle: np.ndarray) -> np.ndarray:
    c, s, o, i = np.cos(angle), np.sin(angle), np.zeros_like(angle), np.ones_like(angle)
    return np.stack([np.stack([i, o, o], -1), np.stack([o, c, -s], -1), np.stack([o, s, c], -1)], -2)


def matrix(q: np.ndarray) -> np.ndarray:
    w, x, y, z = np.moveaxis(q / np.linalg.norm(q, axis=-1, keepdims=True), -1, 0)
    return np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
        np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
        np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], -2)


def quaternion(m: np.ndarray) -> np.ndarray:
    """From the largest component, so that it is exact for every turn."""
    a, b, c = m[..., 0, 0], m[..., 1, 1], m[..., 2, 2]
    squares = np.stack([1 + a + b + c, 1 + a - b - c, 1 - a + b - c, 1 - a - b + c], -1)
    d = [m[..., 2, 1] - m[..., 1, 2], m[..., 0, 2] - m[..., 2, 0], m[..., 1, 0] - m[..., 0, 1]]
    s = [m[..., 1, 0] + m[..., 0, 1], m[..., 0, 2] + m[..., 2, 0], m[..., 2, 1] + m[..., 1, 2]]
    rows = np.stack([np.stack([squares[..., 0], *d], -1), np.stack([d[0], squares[..., 1], s[0], s[1]], -1),
                     np.stack([d[1], s[0], squares[..., 2], s[2]], -1), np.stack([d[2], s[1], s[2], squares[..., 3]], -1)], -2)
    best = squares.argmax(-1)
    q = np.take_along_axis(rows, best[..., None, None], -2)[..., 0, :]
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    return np.where(q[..., :1] < 0, -q, q)


def slerp(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Between quaternions, the short way round."""
    t = np.asarray(t, float)[..., None]
    d = (a * b).sum(-1, keepdims=True)
    b, d = np.where(d < 0, -b, b), np.minimum(np.abs(d), 1)
    angle = np.arccos(d)
    s = np.sin(angle)
    near = s < 1e-5
    s = np.where(near, 1, s)
    out = np.where(near, a + (b - a) * t, (np.sin((1 - t) * angle) * a + np.sin(t * angle) * b) / s)
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def angle_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Degrees between two rotation matrices."""
    trace = np.einsum("...ij,...ij->...", a, b)
    return np.degrees(np.arccos(np.clip((trace - 1) / 2, -1, 1)))


def unit(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), EPS)


def across(v: np.ndarray, axis: np.ndarray) -> np.ndarray:
    """The part of v that is perpendicular to the unit vector `axis`."""
    return v - (v * axis).sum(-1, keepdims=True) * axis


def frame(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Columns: `first`, `second` made perpendicular to it, and their cross product."""
    a = unit(first)
    b = across(np.broadcast_to(second, a.shape), a)
    # Where both point the same way, any perpendicular direction will do.
    spare = across(np.where(np.abs(a[..., :1]) < 0.9, [1.0, 0, 0], [0, 1.0, 0]), a)
    b = unit(np.where(np.linalg.norm(b, axis=-1, keepdims=True) < 1e-6, spare, b))
    return np.stack([a, b, np.cross(a, b)], -1)


def apply(m: np.ndarray, v: np.ndarray) -> np.ndarray:
    return np.einsum("...ij,...j->...i", m, v)


def swing_twist(m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Degrees that a limb leaves its rest direction, and that it turns around its own length (Y)."""
    q = quaternion(m)
    twist = np.degrees(2 * np.arctan2(q[..., 2], q[..., 0]))
    twist = (twist + 180) % 360 - 180
    swing = np.degrees(np.arccos(np.clip(m[..., 1, 1], -1, 1)))
    return swing, twist
