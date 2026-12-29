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
from .compiler import TRACK_FIELDS, Build, item_rows
from .mesh import rotation
from .sims.base import matrices

CAMERAS = {  # eye, target; the character stands at the origin and faces -Z
    "third_person": ((6.0, 6.0, 12.5), (0, 0.3, -5.5)),
    "side": ((24, 6, -4), (0, 1, -4)),
    "front": ((0, 6, -26), (0, 1, -4)),
    "top": ((0.01, 30, -4), (0, 0, -4)),
}
FOV = 50.0
FRAMING = {  # eye, target, vertical field of view, offline animation size
    "aura": ((-2, 2.45, -18), (0, -0.1, 0), 39, (768, 432)),
    "overhead_aura": ((-1, 5.2, -24), (0, 2.55, 0), 47, (432, 768)),
}
GROUND = -3.0  # floor height relative to the character's root


def _axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)


class Renderer:
    def __init__(self, build: Build, width=640, height=360, camera: str | None = None, body=None):
        self.build, self.w, self.h = build, width, height
        self.body = body  # an animated character: gives the boxes of the figure at a time
        preview = build.effect.preview
        if preview.framing and camera is None:
            eye, target, fov, _ = FRAMING[preview.framing]
        else:
            eye, target, fov = *CAMERAS[camera or preview.camera], FOV
        self.home = np.array(eye, float), np.array(target, float), fov
        self.aim(*self.home)
        # A cinematic, a drained world, light on the ground or a raised arm change the stage in every frame.
        self.shots = [ir for ir in build.layers if ir["kind"] == "camera"] if camera is None else []
        self.worlds = [ir for ir in build.layers if ir["kind"] == "world"]
        self.arm = curves.sample(preview.arm) if preview.arm else None
        self.plate = preview.stage == "baseplate"
        self.meadow = preview.stage != "grid"  # a stage in daylight
        self.live = bool(self.shots or self.worlds or self.arm or body)
        self.opaque = set()
        lit = {ir["texture"]: build.textures[ir["maps"]["normal"]].rgba for ir in build.layers
               if "normal" in ir.get("maps", ())}
        self.textures = {k: _mipmaps(_shade(_premultiply(t.rgba), lit.get(k))) for k, t in build.textures.items()}
        for ir in build.layers:
            if "solid" in ir and ir["texture"] in self.textures:
                # Its own list, because something else may use the same picture without being solid.
                self.textures[ir["texture"], "solid"] = [np.dstack([t[..., :3] / np.maximum(t[..., 3:], 1 / 255), np.ones(t.shape[:2], np.float32)])
                                                         for t in self.textures[ir["texture"]]]
                self.opaque.add(id(self.textures[ir["texture"], "solid"]))
        # Beams and trails repeat their texture along u and add light instead of covering what is behind them.
        self.ribbons = {}
        for ir in build.layers:
            if ir["kind"] in ("beam", "trail") and ir["texture"] not in self.ribbons:
                tex = _premultiply(build.textures[ir["texture"]].rgba)
                tex[..., 3] = 0
                self.ribbons[ir["texture"]] = _mipmaps(np.concatenate([tex, tex], 1))
        self.background = self._stage()

    def aim(self, eye, target, fov: float) -> None:
        self.eye = np.array(eye, float)
        fwd = np.array(target, float) - self.eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, [0, 1, 0]) if abs(fwd[1]) < 0.9999 else np.array([1.0, 0, 0])
        right /= np.linalg.norm(right)
        self.view = np.stack([right, np.cross(right, fwd), fwd])
        self.focal = self.h / 2 / math.tan(math.radians(fov / 2))

    def skin(self, ir: dict[str, Any], opacity: float) -> list[np.ndarray]:
        return self.textures[ir["texture"], "solid"] if "solid" in ir and opacity >= 0.999 else self.textures[ir["texture"]]

    def project(self, p: np.ndarray) -> np.ndarray:
        c = (np.atleast_2d(p) - self.eye) @ self.view.T
        z = np.maximum(c[:, 2], 0.05)
        return np.stack([self.w / 2 + c[:, 0] / z * self.focal, self.h / 2 - c[:, 1] / z * self.focal, c[:, 2]], 1)

    def _stage(self, story: float = 0.0) -> np.ndarray:
        """The ground, the sky, a block figure for scale and, in the meadow, some things with colors."""
        ys, xs = np.mgrid[0 : self.h, 0 : self.w].astype(np.float32) + 0.5
        rays = np.stack([(xs - self.w / 2) / self.focal, (self.h / 2 - ys) / self.focal, np.ones_like(xs)], -1) @ self.view.astype(np.float32)
        t = np.where(rays[..., 1] < -1e-3, (GROUND - self.eye[1]) / np.minimum(rays[..., 1], -1e-3), np.inf)
        hit = np.isfinite(t) & (t < (4000 if self.meadow else 400))
        t = np.where(hit, t, 0)
        gx, gz = self.eye[0] + rays[..., 0] * t, self.eye[2] + rays[..., 2] * t
        away = np.hypot(gx, gz)
        line = ((np.abs(gx / 4 - np.round(gx / 4)) < 0.012) | (np.abs(gz / 4 - np.round(gz / 4)) < 0.012))[..., None]
        if self.meadow:
            up = np.clip(rays[..., 1:2] / np.linalg.norm(rays, axis=-1, keepdims=True), 0, 1) ** 0.6
            sky = np.array([0.74, 0.86, 0.95]) * (1 - up) + np.array([0.22, 0.48, 0.86]) * up
            patches = np.sin(gx * 0.21 + 1.3 * np.sin(gz * 0.13)) * np.sin(gz * 0.17 + np.sin(gx * 0.11))
            grass = np.array([0.27, 0.50, 0.19]) + patches[..., None] * np.array([0.035, 0.05, 0.02]) - 0.02 * line
            path = np.abs(gx + 2.5 * np.sin(gz * 0.06)) < 3.2
            grass = np.where(path[..., None], np.array([0.66, 0.56, 0.38]) + patches[..., None] * 0.03, grass)
            if self.plate:
                up = np.clip(rays[..., 1:2] / np.linalg.norm(rays, axis=-1, keepdims=True), 0, 1) ** 0.7
                sky = np.array([0.62, 0.84, 0.88]) * (1 - up) + np.array([0.20, 0.55, 0.74]) * up
                big = (np.abs(gx / 16 - np.round(gx / 16)) < 0.006) | (np.abs(gz / 16 - np.round(gz / 16)) < 0.006)
                squares = (np.floor(gx / 16) + np.floor(gz / 16)) % 2
                grass = np.array([0.40, 0.45, 0.54]) + squares[..., None] * 0.025 - 0.05 * big[..., None] - 0.02 * line
            fog = np.exp(-t / 420)[..., None]
            img = np.where(hit[..., None], sky + (grass - sky) * fog, sky)
        else:
            fog = np.exp(-away / 45)[..., None]
            sky = np.array([0.030, 0.042, 0.075])
            img = np.where(hit[..., None], sky + (np.array([0.075, 0.09, 0.125]) + 0.035 * line) * fog, sky)
        self.depth = np.full((self.h, self.w), np.inf)
        ground = np.where(hit, t, np.inf)
        self.nearest = np.inf
        shown = np.full((self.h, self.w), np.inf)  # how far the picture is, for the light that falls on it
        if self.meadow:
            shown = ground
            self.depth = ground + 0.02  # nothing shines through the ground, but what lies on it is seen
            img = np.array(img)
        else:
            img = np.asarray(Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)), np.float32) / 255
        lift = curves.lookup(self.arm, story / self.build.effect.duration) if self.arm else 0.0
        trees = scenery() if self.meadow and not self.plate else []
        people = list(self.body(story) if self.body else figure(lift, self.plate))
        if goal := self.build.effect.preview.target:
            people += [(np.add(lo, goal) - [0, GROUND, 0], np.add(hi, goal) - [0, GROUND, 0], *look) for lo, hi, *look in figure(0)]
        for lo, hi, color, turn, pivot in [*trees, *people]:
            self._box(img, shown, rays, np.array(lo, float), np.array(hi, float), color, turn, pivot)
        self.nearest = float(self.depth.min())
        for ir in self.worlds:
            t = (story - ir["start"]) / ir["life"]
            if 0 <= t < 1:
                gone = curves.lookup(ir["amount"], t)
                left = np.array(ir["color"]) / 255
                gray = img @ np.array([0.30, 0.59, 0.11])
                img = img + ((0.10 + 1.0 * gray[..., None]) * left * 0.62 - img) * gone
        if self.live:
            self._lights(img, np.minimum(shown, ground), rays, story)
        return img.astype(np.float32)

    def _box(self, img, shown, rays, lo, hi, color, turn, pivot):
        """One box of the stage. `turn` turns it around `pivot`."""
        corners = np.array([[(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
        eye = self.eye
        if turn is not None:
            corners, eye = (corners - pivot) @ turn.T + pivot, (self.eye - pivot) @ turn + pivot
        p = self.project(corners)
        if p[:, 2].max() < 0.1:
            return
        x0, y0, x1, y1 = 0, 0, self.w, self.h
        if p[:, 2].min() > 0.1:
            x0, x1 = (int(np.clip(x, 0, self.w)) for x in (p[:, 0].min(), p[:, 0].max() + 1))
            y0, y1 = (int(np.clip(y, 0, self.h)) for y in (p[:, 1].min(), p[:, 1].max() + 1))
        if x0 >= x1 or y0 >= y1:
            return
        r = rays[y0:y1, x0:x1]
        r = r if turn is None else r @ turn.astype(np.float32)
        r = np.where(np.abs(r) < 1e-7, 1e-7, r)
        ends = np.stack([(lo - eye) / r, (hi - eye) / r])
        near, far = ends.min(0), ends.max(0)
        enter, leave = near.max(-1), far.min(-1)
        there = (enter < leave) & (enter > 0) & (enter < self.depth[y0:y1, x0:x1])
        if not there.any():
            return
        axis = near.argmax(-1)[there]
        normal = np.eye(3)[axis] * -np.sign(np.take_along_axis(r[there], axis[:, None], 1))
        if turn is not None:
            normal = normal @ turn.T
        light = np.clip(normal @ np.array([0.3, 0.9, 0.3]), 0, None)
        if self.meadow or self.body:
            img[y0:y1, x0:x1][there] = np.array(color) * (0.55 + 0.5 * light)[:, None]
        else:
            img[y0:y1, x0:x1][there] = np.array([1, 1.12, 1.45]) * np.floor(38 + 22 * light)[:, None] / 255
        self.depth[y0:y1, x0:x1][there] = enter[there]
        shown[y0:y1, x0:x1][there] = enter[there]

    def _lights(self, img, shown, rays, story):
        """Light layers brighten what they reach of the stage."""
        for ir in self.build.layers:
            if ir["kind"] != "light":
                continue
            t = (story - ir["start"]) / ir["life"]
            if not 0 <= t < 1:
                continue
            place = rotation(*ir["rotation"]) @ self.moved(ir, t) + ir["position"] + ir.get("attach_offset", (0, 0, 0))
            reach = ir["range"] * curves.lookup(ir["scale"], t, 3, 0)
            c = self.project(place)[0]
            if c[2] < -reach or reach <= 0:
                continue
            seen = np.isfinite(shown) & (np.abs(shown - c[2]) < reach)
            d = np.linalg.norm(rays[seen] * shown[seen][:, None] + (self.eye - place), axis=-1)
            power = np.clip(1 - d / reach, 0, 1) ** 2 * ir["brightness"] * curves.lookup(ir["opacity"], t) * 0.35
            img[seen] += (img[seen] * 1.5 + 0.05) * (np.array(ir["color"]) / 255) * power[:, None]

    def _shot(self, story: float) -> None:
        """Puts the camera where a cinematic wants it."""
        eye, target, fov = self.home
        for ir in self.shots:
            age = story - ir["start"]
            t = age / ir["life"]
            if 0 <= t < 1:
                turn, at = rotation(*ir["rotation"]), np.array(ir["position"], float) + ir.get("attach_offset", (0, 0, 0))
                a, b = (turn @ [curves.lookup(ir[k], t, 3, c) for c in range(3)] + at for k in ("path", "look_at"))
                share = min([1.0, *(x / long for x, long in zip((age, ir["life"] - age), ir["blend"]) if long)])
                share = share * share * (3 - 2 * share)
                eye, target = eye + (a - eye) * share, target + (b - target) * share
                fov = fov + (curves.lookup(ir["view"], t) - fov) * share
        self.aim(eye, target, fov)

    def _shake(self, story: float) -> None:
        """Like the game, but with other random numbers."""
        for ir in self.build.layers:
            t = (story - ir["start"]) / ir["life"] if ir["kind"] == "shake" else -1
            if 0 <= t < 1:
                amount = curves.lookup(ir["opacity"], t) * max(0, 1 - np.linalg.norm(self.eye) / ir["range"])
                x = story * ir["frequency"]
                n = [math.sin(x * k + p) * math.sin(x * k * 0.61 + p * 2) * amount for k, p in ((2.1, 0), (2.7, 1), (1.9, 2), (2.3, 3), (3.1, 4))]
                turn = rotation(n[2] * ir["turn"], n[3] * ir["turn"], n[4] * ir["turn"])
                self.eye = self.eye + (np.array([n[0], n[1], 0]) * ir["strength"]) @ self.view
                self.view = turn @ self.view

    # --- Timeline, mirroring the Luau runtime ---

    def instances(self, time: float):
        """Yield (world vertices, uvs, faces, texture, tint, opacity, gain, normals) for everything visible."""
        effect = self.build.effect
        time = effect.story(time)
        if effect.loop:
            time += effect.duration  # by the second round everything has started
        for ir in self.build.layers:
            if ir["kind"] in ("light", "sound", "shake", "camera", "world"):
                continue
            tint = np.array(ir["color"], np.float32) / 255
            gain = max(ir["brightness"], 0.4 if effect.softer_glow else 0.2)
            base_rot, base_pos = rotation(*ir["rotation"]), np.array(ir["position"], float)
            base_pos = base_pos + ir.get("attach_offset", (0, 0, 0))
            if ir["kind"] in ("beam", "trail"):
                yield from self._ribbon(ir, time, base_rot, base_pos, tint, gain)
                continue
            if ir["kind"] == "mesh":
                t = self.age(time - ir["start"]) / ir["life"]
                if not 0 <= t < 1:
                    continue
                m = self.build.meshes[ir["mesh"]]
                scale = np.array([curves.lookup(ir["scale"], t, 3, c) for c in range(3)])
                rest, base_pos = base_pos, base_pos + base_rot @ self.moved(ir, t)
                rot = base_rot @ rotation(curves.lookup(ir["pitch"], t) if "pitch" in ir else 0, curves.lookup(ir["spin"], t), 0)
                points, uvs = m.mesh.vertices + m.center, m.mesh.uvs
                if "surface" in ir:
                    from .forms import deform

                    points, uvs = deform(points, uvs, ir["surface"], t)
                verts = (points * scale) @ rot.T + base_pos
                if "sweep" in ir:
                    shift = 1 - 2 * curves.lookup(ir["sweep"], t)
                    uvs = np.stack([np.clip(uvs[:, 0] + shift, 0, 1), uvs[:, 1]], 1)
                if "window" in ir:
                    uvs = self.through(ir, t, scale, verts, uvs, base_rot, rest, rot, base_pos)
                opacity = curves.lookup(ir["opacity"], t)
                yield (verts, uvs, m.mesh.faces, self.skin(ir, opacity), tint, opacity, gain, m.mesh.normals @ rot.T)
                continue
            if ir["kind"] == "take":
                yield from self._take(ir, time, base_rot, base_pos, tint, gain)
                continue
            tex = self.build.textures[ir["texture"]]
            for row in item_rows(ir):
                age = self.age(time - row[0])
                t = age / row[1]
                if not 0 <= t < 1:
                    continue
                offset = particle_offset(ir, row, age)
                center = base_rot @ (offset + self.moved(ir, t)) + base_pos
                size = [curves.lookup(ir["scale"], t, 3, c) * row[8] for c in range(3)]
                angle = row[12] + row[13] * age
                opacity = curves.lookup(ir["opacity"], t)
                if "mesh" in ir:
                    m = self.build.meshes[ir["mesh"]].mesh
                    rot = base_rot @ _axis_angle(row[9:12], angle)
                    pivot = ir.get("pivot", (0.0, 0.0, 0.0))
                    yield (((m.vertices + pivot) * size) @ rot.T + center, m.uvs, m.faces, self.textures[ir["texture"]], tint,
                           opacity, gain, m.normals @ rot.T)
                else:
                    verts = self.facing(center, size[0], size[1], angle, ir.get("toward", 0))
                    f = min(int(t * tex.frames), tex.frames - 1)
                    u0, v0 = (f % tex.cols) / tex.cols, (f // tex.cols) / tex.rows
                    u1, v1 = u0 + 1 / tex.cols, v0 + 1 / tex.rows
                    yield (verts, np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]), np.array([[0, 1, 2], [0, 2, 3]]),
                           self.textures[ir["texture"]], tint, opacity, gain, None)

    def through(self, ir, t, scale, verts, own, rest_turn, rest, turn, place) -> np.ndarray:
        """Where the lines of sight through each vertex meet the picture behind a window. Mirrors `lookThrough` in Runtime.luau."""
        w = ir["window"]
        axes, at = (rest_turn, rest) if w["hold"] == "world" else (turn, place)
        p, eye = (verts - at) @ axes, (self.eye - at) @ axes
        hit = (p - eye) * (w["depth"] / np.maximum(np.abs(eye[1] - p[:, 1]), 0.01))[:, None]
        if w["hold"] == "shape":  # its own coordinates, which follow the edges of the mesh
            hit[:, [0, 2]] += (own - 0.5) * w["extent"] * scale[[0, 2]]
        else:
            hit += p
        age, size = t * ir["life"], np.array(w["size"], float)
        if w["hold"] == "shape":
            size = size * np.maximum(scale[[0, 2]], 0.001)
        c, s = math.cos(w["turn"] * age), math.sin(w["turn"] * age)
        uv = np.stack([(hit[:, 0] * c - hit[:, 2] * s - w["drift"][0] * age) / size[0],
                       (hit[:, 0] * s + hit[:, 2] * c - w["drift"][1] * age) / size[1]], 1) + 0.5
        return uv - np.floor(uv[0])

    def facing(self, center: np.ndarray, width: float, height: float, angle: float, toward: float) -> np.ndarray:
        """The corners of a sprite that faces the camera."""
        c, s = math.cos(angle), math.sin(angle)  # clockwise on screen, like GuiObject.Rotation
        corners = np.array([[-.5, .5], [.5, .5], [.5, -.5], [-.5, -.5]]) * [width, height]
        verts = center + corners @ np.array([[c, -s], [s, c]]) @ self.view[:2]
        if toward:
            verts = self.eye + (verts - self.eye) * max(1 - toward / np.linalg.norm(center - self.eye), 0.05)
        return verts

    def _take(self, ir, time, base_rot, base_pos, tint, gain):
        t = self.age(time - ir["start"]) / ir["life"]
        if not 0 <= t < 1:
            return
        scale = np.array([curves.lookup(ir["scale"], t, 3, c) for c in range(3)])
        opacity = curves.lookup(ir["opacity"], t)
        rot = base_rot @ rotation(0, curves.lookup(ir["spin"], t), 0)
        origin = base_pos + base_rot @ self.moved(ir, t)
        played = t / ir.get("played", 1)
        at = ((played * ir["repeats"]) % 1 if played < 1 else 1) * ir["frames"]
        now = min(int(at), ir["frames"] - 1)
        tex = self.skin(ir, opacity)
        if "things" not in ir:
            m = self.build.meshes[ir["meshes"][now]]
            yield (((m.mesh.vertices + m.center) * scale) @ rot.T + origin, m.mesh.uvs, m.mesh.faces, tex, tint, opacity,
                   gain, m.mesh.normals @ rot.T)
            return
        tracks = np.array(ir["tracks"]).reshape(ir["frames"], ir["things"], TRACK_FIELDS)
        after = (now + 1) % ir["frames"] if ir["closed"] else min(now + 1, ir["frames"] - 1)
        state = tracks[now] + (tracks[after] - tracks[now]) * (at - now)
        turned = matrices(state[:, 3:7]) if "meshes" in ir else None
        for i, thing in enumerate(state):
            if min(tracks[now, i, 7], tracks[after, i, 7]) <= 0:
                continue
            center = (thing[:3] * scale) @ rot.T + origin
            if turned is None:
                yield (self.facing(center, thing[7] * scale[0], thing[7] * scale[1], 0, ir.get("toward", 0)),
                       np.array([[0, 0], [1, 0], [1, 1], [0, 1]]), np.array([[0, 1, 2], [0, 2, 3]]), tex, tint, opacity,
                       gain, None)
                continue
            m = self.build.meshes[ir["meshes"][i % len(ir["meshes"])]]
            r = rot @ turned[i]
            yield (((m.mesh.vertices + m.center) * scale * thing[7]) @ r.T + center, m.mesh.uvs, m.mesh.faces, tex, tint,
                   opacity, gain, m.mesh.normals @ r.T)

    @staticmethod
    def moved(ir: dict[str, Any], t: float) -> np.ndarray:
        return np.array([curves.lookup(ir["move"], t, 3, c) for c in range(3)] if "move" in ir else (0.0, 0.0, 0.0))

    def age(self, elapsed: float) -> float:
        """Time since a start. In a loop it begins again every round."""
        return elapsed % self.build.effect.duration if self.build.effect.loop and elapsed >= 0 else elapsed

    def _ribbon(self, ir, time, base_rot, base_pos, tint, gain):
        """A beam or trail as short camera-facing pieces, each with its own opacity."""
        tex = self.ribbons[ir["texture"]]
        age = self.age(time - ir["start"])
        if ir["kind"] == "beam":
            t = age / ir["life"]
            if not 0 <= t < 1:
                return
            a, b = (np.array(p, float) for p in ir["points"])
            arms = [np.array([math.cos(c) * math.cos(y), math.sin(c), -math.cos(c) * math.sin(y)]) * size
                    for (y, c), size in zip(ir["turns"], ir["curves"])]
            s = np.linspace(0, 1, max(ir["segments"], 8) + 1)[:, None]
            points = (1 - s) ** 3 * a + 3 * (1 - s) ** 2 * s * (a + arms[0]) + 3 * (1 - s) * s**2 * (b - arms[1]) + s**3 * b
            width = np.linspace(*ir["width"], len(points)) * curves.lookup(ir["scale"], t, 3, 0)
            fade = np.full(len(points), curves.lookup(ir["opacity"], t))
            along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
            u = along / ir["texture_length"] - time * ir["texture_speed"]
        else:
            newest, oldest = min(age, ir["life"]), age - ir["length"]
            if not self.build.effect.loop or not ir["closed"] or ir["life"] < self.build.effect.duration - 1e-6:
                oldest = max(oldest, 0.0)
            if newest <= oldest:
                return
            moments = np.linspace(newest, oldest, 25)
            points = np.array([[curves.lookup(ir["path"], (m / ir["life"]) % 1.0 if m < 0 else m / ir["life"], 3, c)
                                for c in range(3)] for m in moments])
            left = np.clip(1 - (age - moments) / ir["length"], 0, 1)
            taper = np.interp(1 - left, [0, 0.12, 1], [0.3, 1, 0])
            width, fade, u = 2 * float(np.linalg.norm(ir["edge"])) * taper, left, 1 - left
        points = points @ base_rot.T + base_pos
        tangent = np.gradient(points, axis=0)
        if ir["kind"] == "beam" or ir["face_camera"]:
            side = np.cross(tangent, points - self.eye)
        else:
            side = np.tile(base_rot @ np.array(ir["edge"]), (len(points), 1))
        side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-6)
        top, bottom = points + side * width[:, None] / 2, points - side * width[:, None] / 2
        for i in range(len(points) - 1):
            u0 = u[i] % 1.0
            u1 = u0 + min(max(u[i + 1] - u[i], -u0), 1.0)
            yield (np.stack([top[i], top[i + 1], bottom[i + 1], bottom[i]]),
                   np.array([[u0 / 2, 0], [u1 / 2, 0], [u1 / 2, 1], [u0 / 2, 1]]), np.array([[0, 1, 2], [0, 2, 3]]),
                   tex, tint, float(fade[i] + fade[i + 1]) / 2, gain, None)

    def frame(self, time: float) -> Image.Image:
        if self.live:
            story = self.build.effect.story(time)
            if self.shots:
                self._shot(story)
                self._shake(story)
            self.background = self._stage(story)
        img = self.background.copy()
        batches = [(float((((inst[0].min(0) + inst[0].max(0)) / 2 - self.eye) @ self.view.T)[2]), inst)
                   for inst in self.instances(time)]
        solid = [b for b in batches if id(b[1][3]) in self.opaque]
        if solid:
            behind, nearest = self.depth, self.nearest
            self.depth, self.nearest = behind.copy(), 0.0
            for _, inst in sorted(solid, key=lambda b: b[0]):
                self._draw(img, *inst, solid=True)
        for _, inst in sorted((b for b in batches if id(b[1][3]) not in self.opaque), key=lambda b: -b[0]):
            self._draw(img, *inst)
        if solid:
            self.depth, self.nearest = behind, nearest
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

    def _clip(self, verts, uvs, faces, normals, near=0.12):
        """Cuts off the part of each triangle that is behind the camera."""
        z = (verts - self.eye) @ self.view[2]
        ahead = (z > near)[faces]
        many = ahead.sum(1)
        if (many == 3).all():
            return verts, uvs, faces, normals
        new_verts, new_uvs, new_faces, new_normals, count = [verts], [uvs], [faces[many == 3]], [normals], len(verts)
        for f in faces[(many > 0) & (many < 3)]:
            corners = []
            for a, b in zip(f, np.roll(f, -1)):
                if z[a] > near:
                    corners.append((a, a, 0.0))
                if (z[a] > near) != (z[b] > near):
                    corners.append((a, b, (near - z[a]) / (z[b] - z[a])))
            a, b, t = (np.array(x) for x in zip(*corners))
            for old, new in ((verts, new_verts), (uvs, new_uvs), (normals, new_normals)):
                if old is not None:
                    new.append(old[a] + (old[b] - old[a]) * t[:, None])
            new_faces.append(np.array([[count, count + i, count + i + 1] for i in range(1, len(a) - 1)]))
            count += len(a)
        return (np.concatenate(new_verts), np.concatenate(new_uvs), np.concatenate(new_faces),
                None if normals is None else np.concatenate(new_normals))

    def _draw(self, img, verts, uvs, faces, tex, tint, opacity, gain, normals, solid=False):
        if opacity <= 0.003:
            return
        verts, uvs, faces, normals = self._clip(verts, uvs, faces, normals)
        p = self.project(verts)
        th, tw = tex[0].shape[:2]
        repeats = uvs.min() < -1e-3 or uvs.max() > 1.001  # as seen through a window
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
            near = q.sum(1)
            if max(a[2], b[2], c[2]) > self.nearest:
                seen = near * self.depth[y0:y1, x0:x1][inside] > 1
                if not seen.all():
                    inside[inside], q = seen, q[seen]
                    if not len(q):
                        continue
                    near = q.sum(1)
            if solid:
                self.depth[y0:y1, x0:x1][inside] = 1 / near
            uv = q @ uvs[f] / near[:, None]
            # Pick the copy with about one texel per pixel, as a graphics card does.
            e1, e2 = uvs[f[1]] - uvs[f[0]], uvs[f[2]] - uvs[f[0]]
            texels = abs(e1[0] * e2[1] - e1[1] * e2[0]) * tw * th / abs(det)
            level = tex[min(max(round(math.log2(max(texels, 1e-9)) / 2), 0), len(tex) - 1)]
            px = _sample(level, uv[:, 0] * level.shape[1] - 0.5, uv[:, 1] * level.shape[0] - 0.5, repeats)
            shade = 1.0
            if normals is not None:
                n = normals[f].mean(0)
                shade = 0.62 + 0.38 * abs(float(n @ (0.35, 0.80, 0.48))) / max(float(np.linalg.norm(n)), 1e-6)
            alpha = px[:, 3:] * opacity
            glow = shade * (gain if self.build.effect.softer_glow else 0.55 + 0.30 * gain)
            region = img[y0:y1, x0:x1]
            region[inside] = region[inside] * (1 - alpha) + px[:, :3] * opacity * tint * glow


def scenery() -> list[tuple]:
    """Houses and trees of the meadow: corners, color, and no turn."""
    rng, out = np.random.default_rng(5), []

    def box(x, y, z, w, h, d, color):
        out.append(((x - w / 2, y, z - d / 2), (x + w / 2, y + h, z + d / 2), color, None, None))

    for i in range(34):
        a, r = i * 2.39996, 47 + 75 * ((i + 0.5) / 34) ** 0.8
        x, z = math.sin(a) * r, math.cos(a) * r
        if abs(x) < 7:
            continue
        if i % 4 == 0:
            w, h, d = rng.uniform(10, 15), rng.uniform(7, 11), rng.uniform(10, 14)
            box(x, GROUND, z, w, h, d, [(0.86, 0.80, 0.66), (0.78, 0.42, 0.34), (0.55, 0.68, 0.80)][i // 4 % 3])
            for k in range(3):
                box(x, GROUND + h + k * 1.4, z, w * (1.12 - 0.36 * k), 1.4, d * 1.08, [(0.62, 0.22, 0.17), (0.30, 0.34, 0.46)][i // 8 % 2])
            box(x, GROUND, z, 2.4, 4.2, d + 0.4, (0.34, 0.22, 0.14))
        else:
            h = rng.uniform(6, 10)
            green = np.array([0.20, 0.46, 0.17]) * rng.uniform(0.8, 1.25)
            box(x, GROUND, z, 1.5, h, 1.5, (0.42, 0.29, 0.18))
            box(x, GROUND + h * 0.55, z, 7, h * 0.55, 7, tuple(green))
            box(x, GROUND + h * 1.05, z, 4.6, h * 0.38, 4.6, tuple(green * 1.15))
    return out


def figure(lift: float, white: bool = False) -> list[tuple]:
    """The block figure that shows how large the effect is, with its right arm held up as far as `lift` says."""
    skin, shirt, legs = (0.93, 0.76, 0.60), (0.24, 0.26, 0.32), (0.16, 0.17, 0.22)
    if white:
        skin = shirt = legs = (0.90, 0.93, 0.94)
    turn = rotation(math.radians(158) * lift, 0, math.radians(-10) * lift) if lift else None
    pivot = np.array([1.5, 0.8, 0.0])
    return [((-1, -3, -.5), (0, -1, .5), legs, None, None), ((0, -3, -.5), (1, -1, .5), legs, None, None),
            ((-1, -1, -.5), (1, 1, .5), shirt, None, None), ((-2, -1, -.5), (-1, 1, .5), shirt, None, None),
            ((1, -1, -.5), (2, 1, .5), shirt, turn, pivot), ((-.6, 1, -.6), (.6, 2.2, .6), skin, None, None)]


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


def _shade(tex: np.ndarray, normals: np.ndarray | None) -> np.ndarray:
    """Draws the light and shadow of a normal map into the texture, as if the light came from the upper left."""
    if normals is None:
        return tex
    n = normals[..., :3].astype(np.float32) / 127.5 - 1
    light = np.clip(n @ np.array([-0.45, 0.6, 0.66], np.float32), 0, 1)
    tex[..., :3] *= (0.45 + 0.8 * light + 0.9 * light**24)[..., None]
    return tex


def _mipmaps(tex: np.ndarray) -> list[np.ndarray]:
    levels = [tex]
    while min(tex.shape[:2]) >= 16 and not (tex.shape[0] % 2 or tex.shape[1] % 2):
        tex = (tex[::2, ::2] + tex[1::2, ::2] + tex[::2, 1::2] + tex[1::2, 1::2]) / 4
        levels.append(tex)
    return levels


def _sample(tex: np.ndarray, x: np.ndarray, y: np.ndarray, repeats: bool = False) -> np.ndarray:
    h, w = tex.shape[:2]
    if repeats:
        xi, yi = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
        fx, fy = (x - xi)[:, None], (y - yi)[:, None]
        x0, x1, y0, y1 = xi % w, (xi + 1) % w, yi % h, (yi + 1) % h
        return ((tex[y0, x0] * (1 - fx) + tex[y0, x1] * fx) * (1 - fy)
                + (tex[y1, x0] * (1 - fx) + tex[y1, x1] * fx) * fy).astype(np.float32)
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
        time = build.effect.seconds * (i + 0.5) / frames
        im = r.frame(time)
        ImageDraw.Draw(im).text((8, 6), f"{time:.2f}s", fill=(200, 220, 240))
        sheet.paste(im, ((i % cols) * width, (i // cols) * height))
    return sheet


def animation(build: Build, fps=20, width=480, height=270, camera=None) -> list[Image.Image]:
    r = Renderer(build, width, height, camera)
    return [r.frame(i / fps) for i in range(max(1, round(build.effect.seconds * fps)))]


def _begin(*settings) -> None:
    global _renderer
    _renderer = Renderer(*settings)


def _picture(time: float) -> bytes:
    return _renderer.frame(time).tobytes()


def video(build: Build, path, fps=30, width=1280, height=720, camera=None, jobs: int | None = None, sound=None) -> None:
    """Writes an MP4 with ffmpeg, drawing on every processor core. `sound` is a WAV that goes with it."""
    import os
    import subprocess
    from concurrent.futures import ProcessPoolExecutor

    times = [i / fps for i in range(max(1, round(build.effect.seconds * fps)))]
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
               "-r", str(fps), "-i", "-", *(["-i", str(sound), "-c:a", "aac", "-b:a", "256k"] if sound else []), "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        # The pool ends first: its processes hold the pipe open, and ffmpeg would wait for them for ever.
        with ProcessPoolExecutor(jobs or os.cpu_count(), initializer=_begin, initargs=(build, width, height, camera)) as pool:
            for picture in pool.map(_picture, times, chunksize=2):
                encoder.stdin.write(picture)
        encoder.stdin.close()
        if encoder.wait():
            raise OSError("ffmpeg could not write the video")
