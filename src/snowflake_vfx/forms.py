"""Parallel-transport frames shared by winding paths and lofts."""
import itertools

import numpy as np

from .mesh import Mesh, merge, strip


def unit(v):
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(length < 1e-8):
        raise ValueError("Path has a zero tangent. Remove repeated or reversing points.")
    return v / length


def frames(points, prefer_x=False):
    tangent = unit(np.gradient(points, axis=0))
    side = np.empty_like(tangent)
    side[0] = unit(np.cross(tangent[0], np.eye(3)[np.argmin(abs(tangent[0]))]))
    if prefer_x and abs(tangent[0, 0]) < 0.95:
        side[0] = unit(np.array([1., 0., 0.]) - tangent[0] * tangent[0, 0])
    for i, (a, b) in enumerate(itertools.pairwise(tangent), 1):
        if a @ b < -0.9999:
            raise ValueError("Smooth the reversal in this path")
        side[i] = side[i - 1] - (side[i - 1] @ b) * (a + b) / (1 + a @ b)
    return side, np.cross(tangent, side)


def winding(g):
    controls = np.array(g.path or [[0, 0, 0], [0, g.height or 10, 0]], dtype=float)
    lengths = np.r_[0, np.cumsum(np.linalg.norm(np.diff(controls, axis=0), axis=1))]
    if np.any(np.diff(lengths) < 1e-6):
        raise ValueError("Remove duplicate path points")
    lengths /= lengths[-1]
    t = np.linspace(0, 1, g.segments + 1)
    # Cubic Hermite interpolation avoids sharp steps in the transported frame.
    derivative = np.gradient(controls, lengths, axis=0)
    k = np.clip(np.searchsorted(lengths, t) - 1, 0, len(controls) - 2)
    interval = (lengths[k + 1] - lengths[k])[:, None]
    u = (t[:, None] - lengths[k, None]) / interval
    mix = u**2 * (3 - 2 * u)
    centers = (1 - mix) * controls[k] + mix * controls[k + 1]
    centers += interval * u * (1 - u) * ((1 - u) * derivative[k] - u * derivative[k + 1])
    x, y = frames(centers)
    turns = g.twist / 360 or (6 if g.shape == "spring" else 2)
    if abs(turns) * 5 > g.segments:
        raise ValueError("Provide at least five segments per turn")
    count = {"spring": 1, "helix": 2, "braid": 3}[g.shape]
    radius = np.linspace(g.radius, g.top_radius if g.top_radius is not None else g.radius, len(t))
    radius += g.bulge * np.sin(t * np.pi)
    parts = []
    for j in range(count):
        theta = 2 * np.pi * (t * turns + j / count)
        a = radius * np.cos(theta)
        b = radius * (0.42 * np.sin(2 * theta) if g.shape == "braid" else np.sin(theta))
        points = centers + a[:, None] * x + b[:, None] * y
        for v in frames(points):
            offset = v * (g.width or 0.32) / 2
            parts.append(strip(points + offset, points - offset))
    return merge(parts)


def loft(g):
    """Cap and join elliptical cross sections along a spine, keeping a UV seam down the back."""
    if not g.sections or (len(g.sections) + 1) * g.segments > 4900:
        raise ValueError("Lofts require sections within the 10,000 triangle mesh budget")
    data = np.array(g.sections, dtype=float)
    center = data[:, :3]
    first, second = frames(center, prefer_x=True)
    n = g.segments
    t = np.linspace(0, 1, len(center))
    u = np.linspace(0, 1, n + 1)
    angle = 2 * np.pi * u + np.radians(g.twist) * t[:, None]
    points = center[:, None, :] + (np.cos(angle) * data[:, 3:4])[:, :, None] * first[:, None, :]
    points += (np.sin(angle) * data[:, 4:5])[:, :, None] * second[:, None, :]
    vertices = np.vstack([points.reshape(-1, 3), center[[0, -1]]])
    uvs = np.vstack([np.stack(np.meshgrid(u, t), -1).reshape(-1, 2), [[0.5, 0], [0.5, 1]]])
    faces = []
    end = (len(center) - 1) * (n + 1)
    for i in range(n):
        faces.extend([(len(vertices) - 2, i + 1, i), (len(vertices) - 1, end + i, end + i + 1)])
        for j in range(len(center) - 1):
            a = i + j * (n + 1)
            b = a + n + 1
            faces.extend([(a, a + 1, b), (b, a + 1, b + 1)])
    result = Mesh(vertices, uvs, faces)
    for j in range(0, end + 1, n + 1):
        normal = unit(result.normals[j] + result.normals[j + n])
        result.normals[j] = result.normals[j + n] = normal
    return result


def fabric(g):
    """Two independent panels with a seam at x=0. Keep vertices distinct through import."""
    n = min(g.segments, 28)
    width, height = g.width or 9, g.height or 6
    if height <= 0 or width < 0.1:
        raise ValueError("Fabric needs positive height and width >= 0.1")
    out = []
    for side in [-1, 1]:
        u, v = np.meshgrid(np.linspace(0, 1, n // 2 + 1), np.linspace(0, 1, n + 1))
        x = side * (0.001 + u * (width / 2 - 0.001))
        y = (0.5 - v) * height
        z = np.cos(u * 2 * np.pi) * 0.06
        faces = []
        for row in range(n):
            for col in range(n // 2):
                a = row * u.shape[1] + col
                b = a + u.shape[1]
                faces.extend([(a, b, a + 1), (b, b + 1, a + 1)])
        if side < 0:
            faces = [f[::-1] for f in faces]
        out.append(Mesh(np.stack([x, y, z], -1), np.stack([0.5 + side * u / 2, v], -1), faces))
    return merge(out)


def deform(points, uv, surface, t):
    """Match the runtime's pinned top, traveling twist, progressive tear and flowing UV window."""
    x, y, z = points.T
    u, v = x / surface["width"], np.clip(0.5 - y / surface["height"], 0, 1)
    phase = t * 2 * np.pi * surface["flow"]
    angle = phase + u * 6 + v * 4
    rip = np.clip((t - surface["tear"] - 0.23 * (1 - v)) * 5, 0, 1)
    edge = np.maximum(0, 1 - abs(u) * 2)
    dx = np.sign(x) * surface["width"] * 0.22 * rip * v * edge
    dx += v * edge * (0.23 * np.sin(v * 26) + 0.1 * np.sin(v * 43))
    dz = surface["bend"] * v * (np.sin(angle) + u * np.cos(phase))
    moved = np.stack([x + dx, y + v * 0.24 * np.cos(angle), z + dz], 1)
    return moved, np.stack([uv[:, 0], uv[:, 1] * 0.6 + 0.2 + 0.2 * np.sin(phase)], 1)
