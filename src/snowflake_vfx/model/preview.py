"""Pictures of a model: with its texture, plain, as a wire frame, and with a checker pattern on its texture coordinates."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from .builder import Model

VIEWS = {"front": (25, 18), "side": (100, 12), "back": (205, 25), "top": (25, 72)}  # degrees around, degrees up
LOOKS = ("textured", "solid", "wireframe", "checker")


def picture(m: Model, look: str = "textured", view: str = "front", size: int = 360, over: int = 2) -> Image.Image:
    s = size * over
    around, up = np.radians(VIEWS[view])
    # The front of a model is -z, so the camera stands there.
    back = np.array([math.sin(around) * math.cos(up), math.sin(up), -math.cos(around) * math.cos(up)])
    right = np.cross([0, 1, 0], back)
    right /= np.linalg.norm(right)
    rows = np.stack([right, np.cross(back, right), back])
    low, high = m.v.min(0), m.v.max(0)
    middle, reach = (low + high) / 2, max(np.linalg.norm(high - low) / 2, 1e-6)
    p = (m.v - middle) @ rows.T
    far = reach * 4.2
    zoom = s * 0.47 / (reach / math.sqrt(1 - (reach / far) ** 2)) * far
    depth = far - p[:, 2]
    screen = np.stack([s / 2 + p[:, 0] * zoom / depth, s / 2 - p[:, 1] * zoom / depth], 1)
    img = np.zeros((s, s, 3)) + np.linspace([0.20, 0.23, 0.31], [0.11, 0.13, 0.19], s)[:, None]
    near = np.zeros((s, s))
    normals = m.corner_normals()
    key, fill = rows.T @ np.array([-0.45, 0.65, 0.62]), rows.T @ np.array([0.8, 0.1, 0.5])
    texture = None if m.texture is None else m.texture[..., :3] / 255
    for t, f in enumerate(m.tris):
        a, b, c = screen[f]
        det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if det >= -1e-9:  # the picture's y goes down, so a face that looks at us is negative
            continue
        x0, x1 = max(int(min(a[0], b[0], c[0])), 0), min(int(max(a[0], b[0], c[0])) + 2, s)
        y0, y1 = max(int(min(a[1], b[1], c[1])), 0), min(int(max(a[1], b[1], c[1])) + 2, s)
        if x0 >= x1 or y0 >= y1:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        w1 = ((xs - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (ys - a[1])) / det
        w2 = ((b[0] - a[0]) * (ys - a[1]) - (xs - a[0]) * (b[1] - a[1])) / det
        w = np.stack([1 - w1 - w2, w1, w2], -1)
        q = w / depth[f]
        z = q.sum(-1)
        hit = (w >= -1e-6).all(-1) & (z > near[y0:y1, x0:x1])
        if not hit.any():
            continue
        near[y0:y1, x0:x1][hit] = z[hit]
        share = q[hit] / z[hit][:, None]
        n = share @ normals[t]
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        light = 0.50 + 0.52 * np.clip(n @ key, 0, 1) + 0.14 * np.clip(n @ fill, 0, 1)
        color = np.array([0.74, 0.77, 0.82])
        if look in ("textured", "checker") and m.chart is not None:
            uv = share @ np.array([m.uv[int(i), int(m.chart[t])] for i in f])
            if look == "checker":
                cells = np.floor(uv * 16).astype(int)
                color = np.where((cells.sum(1) % 2 == 0)[:, None], [0.95, 0.55, 0.25], [0.18, 0.42, 0.72])
            elif texture is not None:
                k = texture.shape[0]
                at = np.clip((uv * k).astype(int), 0, k - 1)
                color = texture[at[:, 1], at[:, 0]]
        shaded = np.clip(color * light[:, None], 0, 1)
        if look == "wireframe":
            tall = abs(det) / np.array([np.linalg.norm(c - b), np.linalg.norm(a - c), np.linalg.norm(b - a)]).clip(1e-9)
            line = (w[hit] * tall).min(1) < 0.8 * over
            shaded = np.where(line[:, None], [0.10, 0.85, 0.95], shaded * 0.35)
        img[y0:y1, x0:x1][hit] = shaded
    return Image.fromarray((img * 255).astype(np.uint8)).resize((size, size), Image.Resampling.LANCZOS)


def sheet(m: Model, looks=LOOKS, views=tuple(VIEWS), size: int = 300) -> Image.Image:
    out = Image.new("RGB", (len(views) * size, len(looks) * size))
    for y, look in enumerate(looks):
        for x, view in enumerate(views):
            p = picture(m, look, view, size)
            ImageDraw.Draw(p).text((8, 6), f"{look}, {view}", fill=(235, 240, 250))
            out.paste(p, (x * size, y * size))
    return out


def row(models: list[tuple[str, Model]], look: str = "textured", view: str = "front", size: int = 360) -> Image.Image:
    out = Image.new("RGB", (len(models) * size, size))
    for x, (label, m) in enumerate(models):
        p = picture(m, look, view, size)
        ImageDraw.Draw(p).text((8, 6), label, fill=(235, 240, 250))
        out.paste(p, (x * size, 0))
    return out
