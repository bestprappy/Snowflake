"""Pictures of an animation without Studio, together with the effects that belong to it."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

from .. import render, spec
from ..compiler import Build, compile_effect
from . import transforms as tf
from .evaluate import Animator, Skeleton

VIEWS = {  # eye and target; the character looks along -Z
    "front": ((-5.6, 2.2, -13.5), (0, -0.3, -0.8)),
    "side": ((15.0, 1.0, -1.4), (0, -0.3, -1.4)),
    "back": ((6.0, 4.0, 13.0), (0, -0.3, -0.8)),
    "top": ((0.01, 16.5, -1.0), (0, 0, -1.0)),
}
FOV = 40.0
COLORS = {"Head": (0.93, 0.76, 0.60), "Hand": (0.93, 0.76, 0.60), "UpperTorso": (0.26, 0.40, 0.62), "LowerTorso": (0.20, 0.31, 0.50),
          "Right": (0.80, 0.42, 0.24), "Left": (0.24, 0.55, 0.52), "handle": (0.34, 0.22, 0.15), "guard": (0.80, 0.64, 0.30),
          "blade": (0.80, 0.86, 0.94)}
FLAG = (1.0, 0.12, 0.16)


def color_of(part: str) -> tuple[float, float, float]:
    """The right side is orange and the left side is teal, so that a picture shows which is which."""
    for name in ("Head", "UpperTorso", "LowerTorso", "Hand"):
        if part.endswith(name):
            return COLORS[name]
    side = "Right" if part.startswith("Right") else "Left"
    return tuple(c * (0.72 if "Leg" in part or "Foot" in part else 1) for c in COLORS[side])


@dataclass
class Body:
    """Gives the renderer the character's boxes at a time. Parts in `flags` are drawn red."""

    animator: Animator
    flags: frozenset[str] = frozenset()

    def __call__(self, time: float) -> list[tuple]:
        return self.boxes(self.animator.at([min(time, self.animator.motion.duration)]))

    def boxes(self, s: Skeleton) -> list[tuple]:
        out = []
        for j in self.animator.rig.joints:
            half = self.animator.rig.sizes[j.part] * [0.47, 0.5, 0.47] / 1
            middle = s.at[j.part][0]
            out.append((middle - half, middle + half, FLAG if j.part in self.flags else color_of(j.part), s.turn[j.part][0], middle))
        front = s.at["Head"][0] - s.turn["Head"][0][:, 2] * (self.animator.rig.sizes["Head"][2] * 0.5)
        for x in (-0.24, 0.24):  # eyes, to see where the character looks
            eye = front + s.turn["Head"][0] @ [x, 0.1, 0]
            out.append((eye - [0.07, 0.13, 0.03], eye + [0.07, 0.13, 0.03], (0.05, 0.05, 0.07), s.turn["Head"][0], eye))
        turn, at = self.animator.grip_frame(s.turn, s.at)
        for name, middle, size in self.animator.boxes:
            place = at[0] + turn[0] @ middle
            out.append((place - size / 2, place + size / 2, FLAG if name in self.flags else COLORS[name], turn[0], place))
        return out


def stage(animator: Animator, effect: spec.Effect | None, quality: str = "high", cache=None) -> Build:
    """What the renderer needs: the effects of the animation, or an effect that shows nothing."""
    if effect is None:
        motion = animator.motion
        effect = spec.parse_effect({"version": 1, "name": "nothing", "duration": motion.duration,
                                    "layers": [{"name": "nothing", "type": "light", "range": 1, "brightness": 0}]})
    return compile_effect(effect, quality, cache) if cache is not None else compile_effect(effect, quality)


def renderer(animator: Animator, build: Build, view: str, width: int, height: int, flags=frozenset()) -> render.Renderer:
    r = render.Renderer(build, width, height, "side", Body(animator, frozenset(flags)))
    eye, target = (np.array(v, float) for v in VIEWS[view])
    # Further back for a long weapon or an effect that is far in front, so that everything is in the picture.
    size = animator.boxes[-1][2][1] if animator.boxes else 0
    far = max([np.linalg.norm(e.position) for e in animator.motion.effects] + [0])
    eye = target + (eye - target) * (1 + 0.12 * max(size - 3, 0) + 0.06 * max(far - 1.5, 0))
    r.home = eye + [0, 0, -0.3 * far], target + [0, 0, -0.3 * far], FOV
    r.aim(*r.home)
    return r


def path_of_tip(r: render.Renderer, animator: Animator, image: Image.Image, until: float) -> None:
    """Draws where the tip of the weapon, or the right hand, went during the last quarter second."""
    times = np.linspace(max(0, until - 0.25), until, 24)
    points = r.project(animator.tip(animator.at(times)))
    pen = ImageDraw.Draw(image, "RGBA")
    for i in range(len(points) - 1):
        if min(points[i, 2], points[i + 1, 2]) > 0.2:
            pen.line([tuple(points[i, :2]), tuple(points[i + 1, :2])], fill=(140, 220, 255, int(30 + 190 * i / len(points))), width=3)


def sheet(animator: Animator, build: Build, times, labels=None, views=("front", "side"), width=300, height=280, flags=None) -> Image.Image:
    """Moments from left to right, and one row for each view."""
    times = list(times)
    columns = min(len(times), 8)
    rows = math.ceil(len(times) / columns)
    out = Image.new("RGB", (columns * width, rows * len(views) * height))
    for v, view in enumerate(views):
        r = renderer(animator, build, view, width, height)
        for i, t in enumerate(times):
            r.body.flags = frozenset(flags[i]) if flags else frozenset()
            picture = r.frame(t)
            path_of_tip(r, animator, picture, t)
            ImageDraw.Draw(picture).text((8, 6), f"{t:.2f}s {labels[i] if labels else ''}" if v == 0 else view, fill=(210, 225, 240))
            out.paste(picture, ((i % columns) * width, (i // columns * len(views) + v) * height))
    return out


def frames(animator: Animator, build: Build, seconds: float, fps=30, views=("front", "side"), width=400, height=400, slow=1.0):
    """The pictures of a video with the views side by side."""
    shown = [renderer(animator, build, v, width, height) for v in views]
    for i in range(max(1, round(seconds * fps * slow))):
        t = i / fps / slow
        out = Image.new("RGB", (len(views) * width, height))
        for k, r in enumerate(shown):
            picture = r.frame(t)
            path_of_tip(r, animator, picture, min(t, animator.motion.duration))
            out.paste(picture, (k * width, 0))
        yield out


def interesting(animator: Animator, count: int = 8) -> tuple[list[float], list[str]]:
    """Moments to look at: the keys and markers first, then the middles of the longest gaps."""
    motion = animator.motion
    found = {round(m.time, 4): m.name for m in reversed(motion.markers)}
    for k in motion.keys:
        found.setdefault(round(k.time, 4), k.pose)
    times = sorted(found)
    while len(times) > count and len(times) > 2:  # leave out what is closest to its neighbours
        gaps = [times[i + 1] - times[i - 1] if found[times[i]] not in {m.name for m in motion.markers} else 9e9 for i in range(1, len(times) - 1)]
        times.pop(1 + int(np.argmin(gaps)))
    while len(times) < count:
        ends = [*times, motion.duration]
        gaps = np.diff(ends)
        i = int(np.argmax(gaps))
        if gaps[i] < 1e-3:
            break
        new = round(ends[i] + gaps[i] / 2, 4)
        found[new] = ""
        times = sorted({*times, new})
    return times, [found[t] for t in times]


__all__ = ["VIEWS", "Body", "frames", "interesting", "renderer", "sheet", "stage", "tf"]
