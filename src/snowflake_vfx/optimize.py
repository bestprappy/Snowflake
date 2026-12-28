"""Finds the smallest textures and meshes that still look like the original.

Every candidate is drawn with the offline renderer and compared with the layer as written, so a texture that only
ever covers a few pixels shrinks a lot and a large slash keeps its detail.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from .cache import Cache, digest
from .compiler import compile_effect, item_rows
from .render import Renderer
from .spec import Effect, Texture, parse_effect

SIZE = (960, 540)
MOMENTS = 4
SMALLEST = {"texture": 32, "flipbook": 64, "segments": 12}


@dataclass
class Step:
    layers: list[str]
    what: str  # "texture", "flipbook" or "segments"
    before: int
    after: int
    difference: float  # 0 = the same picture


def _moments(build) -> list[float]:
    """Times at which a single-layer build has something to show."""
    ir = build.layers[0]
    if ir["kind"] == "particles":
        rows = item_rows(ir)
        start, end = float(rows[:, 0].min()), float((rows[:, 0] + rows[:, 1]).max())
    else:
        start, end = ir["start"], ir["start"] + ir["life"]
    end = min(end, build.effect.duration)
    return [start + (end - start) * (i + 0.5) / MOMENTS for i in range(MOMENTS)]


class Judge:
    """Draws one layer by itself and measures how far a candidate is from the original."""

    def __init__(self, effect: Effect, index: int, cache: Cache):
        self.effect, self.index, self.cache = effect, index, cache
        build = self._build(effect.layers[index])
        self.times = _moments(build)
        renderer = Renderer(build, *SIZE)
        self.stage = renderer.background
        self.original = self._draw(renderer)

    def _build(self, layer):
        return compile_effect(self.effect.model_copy(update={"layers": [layer]}), "high", self.cache)

    def _draw(self, renderer: Renderer) -> np.ndarray:
        return np.stack([np.asarray(renderer.frame(t), np.float32) / 255 for t in self.times])

    def difference(self, layer) -> float:
        drawn = self._draw(Renderer(self._build(layer), *SIZE))
        touched = (np.abs(self.original - self.stage) > 0.012).any(-1) | (np.abs(drawn - self.stage) > 0.012).any(-1)
        if not touched.any():
            return 0.0
        return float(np.sqrt(((drawn - self.original) ** 2)[touched].mean()))


def _texture_of(layer) -> Texture | None:
    if layer.type == "particles" and layer.texture is None:
        return Texture(generator="spark" if layer.geometry == "sprite" else "crystal", resolution=128)
    return getattr(layer, "texture", None)


def _knobs(effect: Effect) -> dict[str, tuple[str, list[int]]]:
    """What can shrink, grouped so that layers sharing an asset keep sharing it."""
    groups: dict[str, tuple[str, list[int]]] = {}
    for i, layer in enumerate(effect.layers):
        if not layer.enabled:
            continue
        if texture := _texture_of(layer):
            groups.setdefault(digest(["texture", texture.model_dump()]), ("texture", []))[1].append(i)
        if layer.type == "flipbook":
            key = [layer.simulation, layer.settings, layer.frames, layer.resolution, layer.turbulence, layer.buoyancy]
            groups.setdefault(digest(["flipbook", key]), ("flipbook", []))[1].append(i)
        if layer.type == "mesh" and layer.geometry.shape in ("arc", "ring", "cone", "cylinder"):
            groups.setdefault(digest(["segments", layer.geometry.model_dump()]), ("segments", []))[1].append(i)
    return groups


def _get(layer, what: str) -> int:
    return {"texture": lambda: _texture_of(layer).resolution, "flipbook": lambda: layer.resolution,
            "segments": lambda: layer.geometry.segments}[what]()


def _set(layer, what: str, value: int):
    if what == "texture":
        return layer.model_copy(update={"texture": _texture_of(layer).model_copy(update={"resolution": value})})
    if what == "flipbook":
        return layer.model_copy(update={"resolution": value})
    return layer.model_copy(update={"geometry": layer.geometry.model_copy(update={"segments": value})})


def optimize(effect: Effect, tolerance: float, cache: Cache | None = None,
             progress: Callable[[Step], None] = lambda _: None) -> tuple[Effect, list[Step]]:
    """Shrink assets one at a time while every layer that uses them stays within the tolerance."""
    cache = cache or Cache(None)
    layers = list(effect.layers)
    judges: dict[int, Judge] = {}
    steps = []
    for what, users in _knobs(effect).values():
        for i in users:
            judges.setdefault(i, Judge(effect, i, cache))
        before = value = min(_get(layers[users[0]], what), 1024 if what != "segments" else 512)
        difference = 0.0
        while value // 2 >= SMALLEST[what]:
            tried = [_set(layers[i], what, value // 2) for i in users]
            worst = max(judges[i].difference(layer) for i, layer in zip(users, tried, strict=True))
            if worst > tolerance:
                break
            value, difference = value // 2, worst
            for i, layer in zip(users, tried, strict=True):
                layers[i] = layer
        if value != before:
            steps.append(Step([layers[i].name for i in users], what, before, value, round(difference, 4)))
            progress(steps[-1])
    return effect.model_copy(update={"layers": layers}), steps


def to_document(effect: Effect, name: str) -> dict[str, Any]:
    """The effect as plain data with only the fields that differ from the defaults, checked against the schema."""
    data = effect.model_dump(mode="json", exclude_defaults=True)
    data = {"version": 1, "name": name, "target": "roblox", **{k: v for k, v in data.items() if k not in ("version", "name")}}
    for out, layer in zip(data["layers"], effect.layers, strict=True):
        rest = {k: v for k, v in out.items() if k not in ("name", "type")}
        out.clear()
        out.update({"name": layer.name, "type": layer.type, **rest})
    parse_effect(data, name)
    return data
