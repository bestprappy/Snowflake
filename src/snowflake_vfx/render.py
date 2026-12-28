"""Offline preview renderer.

This is a small software rasterizer, so people and AI agents can look at an effect without Studio.
It follows the same timeline math as runtime/Runtime.luau, but its lighting and bloom only approximate Roblox.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import curves
from .compiler import Build, item_rows
from .mesh import rotation

CAMERAS = {  # eye, target; the character stands at the origin and faces -Z
    "third_person": ((6.0, 6.0, 12.5), (0, 0.3, -5.5)),
    "side": ((24, 6, -4), (0, 1, -4)),
    "front": ((0, 6, -26), (0, 1, -4)),
    "top": ((0.01, 30, -4), (0, 0, -4)),
}
FOV = 50.0
GROUND = -3.0  # floor height relative to the character's root


def _axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)


class Renderer:
    def __init__(self, build: Build, width=640, height=360, camera: str | None = None):
        self.build, self.w, self.h = build, width, height
        eye, target = CAMERAS[camera or build.effect.preview.camera]
        self.eye = np.array(eye, float)
        fwd = np.array(target, float) - self.eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, [0, 1, 0])
        right /= np.linalg.norm(right)
        self.view = np.stack([right, np.cross(right, fwd), fwd])
        self.focal = height / 2 / math.tan(math.radians(FOV / 2))
        self.textures = {k: _mipmaps(_premultiply(t.rgba)) for k, t in build.textures.items()}
        self.background = self._stage()

    def project(self, p: np.ndarray) -> np.ndarray:
        c = (np.atleast_2d(p) - self.eye) @ self.view.T
        z = np.maximum(c[:, 2], 0.05)
        return np.stack([self.w / 2 + c[:, 0] / z * self.focal, self.h / 2 - c[:, 1] / z * self.focal, c[:, 2]], 1)

    def _stage(self) -> np.ndarray:
        ys, xs = np.mgrid[0 : self.h, 0 : self.w] + 0.5
        rays = np.stack([(xs - self.w / 2) / self.focal, (self.h / 2 - ys) / self.focal, np.ones_like(xs)], -1) @ self.view
        t = np.where(rays[..., 1] < -1e-3, (GROUND - self.eye[1]) / np.minimum(rays[..., 1], -1e-3), np.inf)
        hit = np.isfinite(t) & (t < 400)
        t = np.where(hit, t, 0)
        gx, gz = self.eye[0] + rays[..., 0] * t, self.eye[2] + rays[..., 2] * t
        fog = np.exp(-np.hypot(gx, gz) / 45)[..., None]
        line = ((np.abs(gx / 4 - np.round(gx / 4)) < 0.012) | (np.abs(gz / 4 - np.round(gz / 4)) < 0.012))[..., None]
        sky = np.array([0.030, 0.042, 0.075])
        img = np.where(hit[..., None], sky + (np.array([0.075, 0.09, 0.125]) + 0.035 * line) * fog, sky)
        img = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
        draw = ImageDraw.Draw(img)
        # A block figure gives the effect a sense of scale.
        boxes = [((-1, -3, -.5), (0, -1, .5)), ((0, -3, -.5), (1, -1, .5)), ((-1, -1, -.5), (1, 1, .5)),
                 ((-2, -1, -.5), (-1, 1, .5)), ((1, -1, -.5), (2, 1, .5)), ((-.6, 1, -.6), (.6, 2.2, .6))]
        quads = []
        for lo, hi in boxes:
            c = np.array([[(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
            for idx, n in (((0, 1, 3, 2), (-1, 0, 0)), ((4, 5, 7, 6), (1, 0, 0)), ((0, 1, 5, 4), (0, -1, 0)),
                           ((2, 3, 7, 6), (0, 1, 0)), ((0, 2, 6, 4), (0, 0, -1)), ((1, 3, 7, 5), (0, 0, 1))):
                f = c[list(idx)]
                if np.dot(self.eye - f.mean(0), n) > 0:
                    quads.append((np.linalg.norm(f.mean(0) - self.eye), f, 38 + 22 * max(0, np.dot(n, (0.3, 0.9, 0.3)))))
        for _, f, s in sorted(quads, key=lambda q: -q[0]):
            draw.polygon([tuple(p[:2]) for p in self.project(f)], fill=(int(s), int(s * 1.12), int(s * 1.45)))
        return np.asarray(img, np.float32) / 255

    # --- Timeline, mirroring the Luau runtime ---

    def instances(self, time: float):
        """Yield (world vertices, uvs, faces, texture, tint, opacity, gain, normals) for everything visible."""
        for ir in self.build.layers:
            if ir["kind"] == "light":
                continue
            tint = np.array(ir["color"], np.float32) / 255
            gain = max(ir["brightness"], 0.2)
            base_rot, base_pos = rotation(*ir["rotation"]), np.array(ir["position"], float)
            if ir["kind"] == "mesh":
                t = (time - ir["start"]) / ir["life"]
                if not 0 <= t < 1:
                    continue
                m = self.build.meshes[ir["mesh"]]
                scale = np.array([curves.lookup(ir["scale"], t, 3, c) for c in range(3)])
                rot = base_rot @ rotation(0, curves.lookup(ir["spin"], t), 0)
                verts = ((m.mesh.vertices + m.center) * scale) @ rot.T + base_pos
                uvs = m.mesh.uvs
                if "sweep" in ir:
                    shift = 1 - 2 * curves.lookup(ir["sweep"], t)
                    uvs = np.stack([np.clip(uvs[:, 0] + shift, 0, 1), uvs[:, 1]], 1)
                yield (verts, uvs, m.mesh.faces, self.textures[ir["texture"]], tint, curves.lookup(ir["opacity"], t),
                       gain, m.mesh.normals @ rot.T)
                continue
            tex = self.build.textures[ir["texture"]]
            for row in item_rows(ir):
                age = time - row[0]
                t = age / row[1]
                if not 0 <= t < 1:
                    continue
                offset = particle_offset(ir, row, age)
                center = base_rot @ offset + base_pos
                size = [curves.lookup(ir["scale"], t, 3, c) * row[8] for c in range(3)]
                angle = row[12] + row[13] * age
                opacity = curves.lookup(ir["opacity"], t)
                if "mesh" in ir:
                    m = self.build.meshes[ir["mesh"]].mesh
                    rot = base_rot @ _axis_angle(row[9:12], angle)
                    yield ((m.vertices * size) @ rot.T + center, m.uvs, m.faces, self.textures[ir["texture"]], tint,
                           opacity, gain, m.normals @ rot.T)
                else:
                    c, s = math.cos(angle), math.sin(angle)  # clockwise on screen, like GuiObject.Rotation
                    corners = np.array([[-.5, .5], [.5, .5], [.5, -.5], [-.5, -.5]]) * size[:2]
                    corners = corners @ np.array([[c, -s], [s, c]])
                    verts = center + corners @ self.view[:2]
                    f = min(int(t * tex.frames), tex.frames - 1)
                    u0, v0 = (f % tex.cols) / tex.cols, (f // tex.cols) / tex.rows
                    u1, v1 = u0 + 1 / tex.cols, v0 + 1 / tex.rows
                    yield (verts, np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]), np.array([[0, 1, 2], [0, 2, 3]]),
                           self.textures[ir["texture"]], tint, opacity, gain, None)

    def frame(self, time: float) -> Image.Image:
        img = self.background.copy()
        batches: list[Any] = []
        for inst in self.instances(time):
            depth = float((((inst[0].min(0) + inst[0].max(0)) / 2 - self.eye) @ self.view.T)[2])
            batches.append((depth, inst))
        for _, inst in sorted(batches, key=lambda b: -b[0]):
            self._draw(img, *inst)
        self._bloom(img)
        # Soft shoulder, so overlapping highlights roll off instead of clipping.
        img = np.where(img > 0.8, 0.8 + 0.2 * (1 - np.exp(-(img - 0.8) / 0.2)), img)
        return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))

    def _bloom(self, img: np.ndarray):
        bright = np.clip(img - 0.72, 0, 1)
        if not bright.any():
            return
        size = (self.w // 4, self.h // 4)
        small = Image.fromarray((bright * 255).astype(np.uint8)).resize(size, Image.BILINEAR)
        total = np.zeros_like(img)
        for radius, weight in ((2, 0.5), (7, 0.6)):
            blur = small.filter(ImageFilter.GaussianBlur(radius)).resize((self.w, self.h), Image.BILINEAR)
            total += np.asarray(blur, np.float32) / 255 * weight
        img += total

    def _draw(self, img, verts, uvs, faces, tex, tint, opacity, gain, normals):
        if opacity <= 0.003:
            return
        p = self.project(verts)
        th, tw = tex[0].shape[:2]
        order = np.argsort(-p[faces, 2].mean(1))
        for f in faces[order]:
            a, b, c = p[f]
            if min(a[2], b[2], c[2]) < 0.1:
                continue
            x0, x1 = max(int(min(a[0], b[0], c[0])), 0), min(int(max(a[0], b[0], c[0])) + 1, self.w)
            y0, y1 = max(int(min(a[1], b[1], c[1])), 0), min(int(max(a[1], b[1], c[1])) + 1, self.h)
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if x0 >= x1 or y0 >= y1 or abs(det) < 1e-6:
                continue
            xs, ys = np.arange(x0, x1) + 0.5, (np.arange(y0, y1) + 0.5)[:, None]
            w1 = ((xs - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (ys - a[1])) / det
            w2 = ((b[0] - a[0]) * (ys - a[1]) - (xs - a[0]) * (b[1] - a[1])) / det
            w0 = 1 - w1 - w2
            # A half-open rule on the last edge keeps shared edges from being drawn twice.
            inside = (w0 >= 0) & (w1 >= 0) & (w2 > 0) if det > 0 else (w0 > 0) & (w1 > 0) & (w2 >= 0)
            if not inside.any():
                continue
            q = np.stack([w0[inside] / a[2], w1[inside] / b[2], w2[inside] / c[2]], 1)  # perspective-correct
            uv = q @ uvs[f] / q.sum(1, keepdims=True)
            # Pick the copy with about one texel per pixel, as a graphics card does.
            e1, e2 = uvs[f[1]] - uvs[f[0]], uvs[f[2]] - uvs[f[0]]
            texels = abs(e1[0] * e2[1] - e1[1] * e2[0]) * tw * th / abs(det)
            level = tex[min(max(round(math.log2(max(texels, 1e-9)) / 2), 0), len(tex) - 1)]
            px = _sample(level, uv[:, 0] * level.shape[1] - 0.5, uv[:, 1] * level.shape[0] - 0.5)
            shade = 1.0
            if normals is not None:
                n = normals[f].mean(0)
                shade = 0.62 + 0.38 * abs(float(n @ (0.35, 0.80, 0.48))) / max(float(np.linalg.norm(n)), 1e-6)
            alpha = px[:, 3:] * opacity
            glow = shade * (0.55 + 0.30 * gain)
            region = img[y0:y1, x0:x1]
            region[inside] = region[inside] * (1 - alpha) + px[:, :3] * opacity * tint * glow


def particle_offset(ir: dict[str, Any], row: np.ndarray, age: float) -> np.ndarray:
    """Mirror of `particleOffset` in runtime/Runtime.luau."""
    travel = (1 - math.exp(-ir["drag"] * age)) / ir["drag"] if ir["drag"] > 0 else age
    out = row[2:5] + row[5:8] * travel
    out[1] -= 0.5 * ir["gravity"] * age * age
    if "floor" in ir:
        out[1] = max(out[1], ir["floor"])
    return out


def _premultiply(rgba: np.ndarray) -> np.ndarray:
    out = rgba.astype(np.float32) / 255
    out[..., :3] *= out[..., 3:]
    return out


def _mipmaps(tex: np.ndarray) -> list[np.ndarray]:
    levels = [tex]
    while min(tex.shape[:2]) >= 16 and not (tex.shape[0] % 2 or tex.shape[1] % 2):
        tex = (tex[::2, ::2] + tex[1::2, ::2] + tex[::2, 1::2] + tex[1::2, 1::2]) / 4
        levels.append(tex)
    return levels


def _sample(tex: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    h, w = tex.shape[:2]
    x, y = np.clip(x, 0, w - 1.001), np.clip(y, 0, h - 1.001)
    xi, yi = x.astype(np.int32), y.astype(np.int32)
    fx, fy = (x - xi)[:, None], (y - yi)[:, None]
    return ((tex[yi, xi] * (1 - fx) + tex[yi, xi + 1] * fx) * (1 - fy)
            + (tex[yi + 1, xi] * (1 - fx) + tex[yi + 1, xi + 1] * fx) * fy).astype(np.float32)


def contact_sheet(build: Build, frames=9, cols=3, width=480, height=270, camera=None) -> Image.Image:
    r = Renderer(build, width, height, camera)
    rows = -(-frames // cols)
    sheet = Image.new("RGB", (cols * width, rows * height))
    for i in range(frames):
        time = build.effect.duration * (i + 0.5) / frames
        im = r.frame(time)
        ImageDraw.Draw(im).text((8, 6), f"{time:.2f}s", fill=(200, 220, 240))
        sheet.paste(im, ((i % cols) * width, (i // cols) * height))
    return sheet


def animation(build: Build, fps=20, width=480, height=270, camera=None) -> list[Image.Image]:
    r = Renderer(build, width, height, camera)
    return [r.frame(i / fps) for i in range(max(1, round(build.effect.duration * fps)))]
