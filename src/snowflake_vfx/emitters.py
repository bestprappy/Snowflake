"""Expresses sprite layers as real ParticleEmitters, for effects whose textures are uploaded to Roblox.

Roblox picks each particle's speed, size and direction itself, so a cloud of sparks matches the effect file in
its ranges and timing, not particle by particle. Sprites and flipbooks get one emitter each and match exactly.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .compiler import Build, item_rows

MAX_SIZE = 40.0  # studs; the largest particle seen drawn correctly in Studio 0.751
SIZE = 0.5  # a ParticleEmitter draws a particle two studs wide per unit of Size, measured in Studio 0.751
MAX_FPS = 30.0
MAX_KEYS = 20  # keypoints that a NumberSequence holds
GROUPS = 6  # emitters that stand in for a wide spawn area


def simplify(points: np.ndarray, limit: int = MAX_KEYS, tolerance: float = 0.004) -> np.ndarray:
    """Drop the samples of a curve that a straight line between its neighbors already explains."""
    keep = [0, len(points) - 1]
    while len(keep) < limit:
        keep.sort()
        lines = np.interp(points[:, 0], points[keep, 0], points[keep, 1])
        gap = np.abs(points[:, 1] - lines)
        worst = int(gap.argmax())
        if gap[worst] <= tolerance * max(1.0, float(np.abs(points[:, 1]).max())):
            break
        keep.append(worst)
    return points[sorted(keep)]


def _curve(samples) -> np.ndarray:
    return simplify(np.stack([np.linspace(0, 1, len(samples)), samples], 1))


def _span(values) -> list[float]:
    return [round(float(np.min(values)), 4), round(float(np.max(values)), 4)]


def reason_against(ir: dict[str, Any], build: Build) -> str | None:
    """Why a layer cannot be a ParticleEmitter, or None when it can."""
    if ir["kind"] != "particles" or "mesh" in ir:
        return "not a sprite layer"
    if "exact" in ir:
        return ir["exact"]
    if "move" in ir:
        return "it moves along a path"
    scale = np.array(ir["scale"]).reshape(-1, 3)
    if not np.allclose(scale[:, 0], scale[:, 1], atol=1e-3):
        return "it stretches, and particles stay square"
    rows, tex = item_rows(ir), build.textures[ir["texture"]]
    size = float((rows[:, 8] * np.abs(scale[:, 0]).max()).max())
    if size > MAX_SIZE:
        return f"it grows to {size:.1f} studs, and particles stop at {MAX_SIZE:g}"
    if "floor" in ir:
        return "particles cannot stop at a floor"
    if tex.frames > 1 and tex.frames != tex.cols * tex.rows:
        return f"its {tex.frames} frames do not fill the {tex.cols}x{tex.rows} sheet"
    if tex.frames > 1 and tex.frames / float(rows[:, 1].min()) > MAX_FPS + 0.01:
        return f"it plays faster than {MAX_FPS:g} frames per second"
    return None


def emitters(ir: dict[str, Any], spread: float = 0.0, direction=(0, 1, 0), area: str = "burst") -> list[dict[str, Any]]:
    """Emitter settings for one eligible layer. Each has a position, its spawn times and its ranges."""
    rows = item_rows(ir)
    moving = bool(np.any(rows[:, 5:8]))
    if not moving:
        groups = [np.array([i]) for i in range(len(rows))]
    else:
        # One emitter has one position, so a wide spawn area is split among a few of them.
        spots = (GROUPS * 3 if area != "burst" else
                 GROUPS if float(np.linalg.norm(rows[:, 2:5], axis=1).max()) > 0.75 else 1)
        groups = np.array_split(np.arange(len(rows)), min(spots, len(rows)))
    scale = np.array(ir["scale"]).reshape(-1, 3)[:, 0]
    fade = [[round(t, 4), round(min(max(1 - o, 0), 1), 4)] for t, o in _curve(np.array(ir["opacity"])).tolist()]
    d = np.array(direction, float) / np.linalg.norm(direction)
    out = []
    for group in groups:
        r = rows[group]
        low, high = _span(r[:, 8])
        middle, half = (low + high) / 2, (high - low) / 2
        out.append({
            "position": [round(float(x), 4) for x in r[:, 2:5].mean(0)],
            # CFrame.Angles(x, 0, z) that turns +Y into the layer's direction.
            "tilt": [round(math.atan2(d[2], d[1]), 5), round(-math.asin(max(-1.0, min(1.0, d[0]))), 5)],
            "times": sorted(round(float(t), 4) for t in r[:, 0]),
            "life": _span(r[:, 1]),
            "speed": _span(np.linalg.norm(r[:, 5:8], axis=1)),
            "spread": min(spread, 180.0) if moving else 0,
            "rotation": _span(np.degrees(r[:, 12])),
            "spin": _span(np.degrees(r[:, 13])),
            "size": [[round(t, 4), round(max(s, 0) * middle * SIZE, 4), round(max(s, 0) * half * SIZE, 4)]
                     for t, s in _curve(scale).tolist()],
            "fade": fade,
        })
    return out


def with_emitters(build: Build) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The build's layers with emitter settings where they fit, and the reasons for the others."""
    sources = {layer.name: layer for layer in build.effect.layers}
    layers, skipped = [], {}
    for ir in build.layers:
        if ir["kind"] == "particles" and "mesh" not in ir:
            if why := reason_against(ir, build):
                skipped[ir["name"]] = why
            else:
                source = sources.get(ir["name"])
                # Roblox measures drag in halvings per second.
                ir = {**ir, "emit_drag": round(ir["drag"] / math.log(2), 5), "emit": emitters(
                    ir, getattr(source, "spread", 0.0), getattr(source, "direction", (0, 1, 0)),
                    getattr(source, "area", "burst"))}
                glow = source.glow if source and source.glow is not None else build.effect.glow
                if glow:
                    ir["additive"] = 1 if glow is True else min(1.0, glow.strength)
        layers.append(ir)
    return layers, skipped
