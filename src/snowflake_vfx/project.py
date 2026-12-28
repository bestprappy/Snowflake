"""Finds and loads effect files, and joins in the materials and other effects that they name."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from . import mesh
from .diagnostics import SnowflakeError
from .spec import Effect, EffectLayer, Material, parse_effect, parse_material

SUFFIXES = (".sfx.yaml", ".sfx.yml", ".sfx.json")
TEMPLATES = Path(__file__).parent / "templates"
AURAS = TEMPLATES / "auras"
MATERIALS = TEMPLATES / "materials"


def read(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
        return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except (yaml.YAMLError, json.JSONDecodeError, UnicodeDecodeError) as err:
        raise SnowflakeError.make("SF002", f"{path}: {err}") from None
    except OSError as err:
        raise SnowflakeError.make("SF001", f"Cannot read {path}: {err.strerror}") from None


def names(folder: Path, suffix: str = ".sfx.yaml") -> list[str]:
    return sorted(p.name.removesuffix(suffix) for p in folder.glob(f"*{suffix}"))


def find_effect(name: str, root: Path) -> Path:
    """Accept a path or a bare effect name, searched in effects/ and then the project root."""
    direct = Path(name)
    if direct.is_file():
        return direct
    for folder in (root / "effects", root):
        for suffix in SUFFIXES:
            if (folder / (name + suffix)).is_file():
                return folder / (name + suffix)
    known = sorted({p.name.split(".sfx.")[0] for d in (root / "effects", root) for p in d.glob("*.sfx.*")})
    hint = f"Known effects: {', '.join(known)}" if known else f"Create it with `snowflake new {name}`"
    raise SnowflakeError.make("SF001", f"No effect named '{name}'", hint=hint)


def find_material(name: str, folder: Path) -> Path:
    """`folder` is where the effect file is; materials/ sits next to it or next to effects/."""
    places = [folder / "materials", folder.parent / "materials", MATERIALS]
    for place in places:
        if (place / f"{name}.mat.yaml").is_file():
            return place / f"{name}.mat.yaml"
    known = sorted({n for place in places for n in names(place, ".mat.yaml")})
    raise SnowflakeError.make("SF001", f"No material named '{name}'", hint=f"Known materials: {', '.join(known)}")


def load_material(path: Path) -> Material:
    return with_images(parse_material(read(path), path.name), path.parent)


def with_images(material: Material, folder: Path) -> Material:
    """Makes the paths of images independent of the current folder."""
    layers = []
    for layer in material.layers:
        if layer.image:
            path = folder / layer.image
            if not path.is_file():
                raise SnowflakeError.make("SF001", f"No image at {path}")
            layer = layer.model_copy(update={"image": str(path.resolve())})
        layers.append(layer)
    return material.model_copy(update={"layers": layers})


def load_effect(path: Path) -> Effect:
    return load_with_sources(path)[0]


def load_with_sources(path: Path, inside: tuple[Path, ...] = ()) -> tuple[Effect, list[Path]]:
    """The effect with everything it refers to joined in, and every file that was read."""
    path = path.resolve()
    if path in inside:
        raise SnowflakeError.make("SF007", " > ".join(p.name for p in (*inside, path)) + ": an effect cannot contain itself")
    effect, sources, layers = parse_effect(read(path), path.name), [path], []
    for i, layer in enumerate(effect.layers):
        if isinstance(layer, EffectLayer):
            if not layer.enabled:
                continue
            child, more = load_with_sources(find_part(layer.effect, path.parent, f"layers.{i}.effect"), (*inside, path))
            sources += more
            layers += _placed(child, layer, effect)
            continue
        texture = getattr(layer, "texture", None)
        if texture and texture.material:
            material = texture.material
            if isinstance(material, str):
                found = find_material(material, path.parent)
                material = load_material(found)
                sources.append(found)
            else:
                material = with_images(material, path.parent)
            sources += [Path(m.image) for m in material.layers if m.image]
            layer = layer.model_copy(update={"texture": texture.model_copy(update={"material": material})})
        layers.append(layer)
    if not layers:
        raise SnowflakeError.make("SF003", f"{path.name}: every layer is turned off", "layers")
    taken: set[str] = set()
    for layer in layers:
        if layer.name in taken:
            raise SnowflakeError.make("SF102", f"{path.name}: layer name '{layer.name}' is used more than once", "layers")
        taken.add(layer.name)
    return effect.model_copy(update={"layers": layers}), sources


def find_part(name: str, folder: Path, where: str | None = None) -> Path:
    """An effect that another one uses: from the same folder, or a template."""
    for place in (folder, TEMPLATES, AURAS):
        for suffix in SUFFIXES:
            if (place / (name + suffix)).is_file():
                return place / (name + suffix)
    raise SnowflakeError.make("SF001", f"No effect named '{name}'", where,
                              f"Known effects: {', '.join(sorted({*names(folder), *names(TEMPLATES), *names(AURAS)}))}")


def _placed(child: Effect, at: EffectLayer, parent: Effect) -> list[Any]:
    """The layers of an effect, moved, turned, scaled, delayed and colored as the parent asks."""
    turn = mesh.rotation(*np.radians(at.transform.rotation))
    out = []
    for layer in child.layers:
        layer = scaled(layer, at.scale)
        change: dict[str, Any] = {
            "name": f"{at.name}__{layer.name}", "enabled": layer.enabled,
            "palette": at.palette or layer.palette or child.palette,
            "seed": layer.seed if layer.seed is not None else child.seed if at.seed is None else at.seed}
        if len(change["name"]) > 64:
            raise SnowflakeError.make("SF003", f"The name '{change['name']}' is too long (max 64)", "layers",
                                      f"Give '{at.name}' a shorter name")
        if "glow" in type(layer).model_fields and layer.glow is None:
            change["glow"] = child.glow
        if "timing" in type(layer).model_fields:
            change["timing"] = layer.timing.model_copy(update={"start": layer.timing.start + at.start})
        else:
            change["start"] = layer.start + at.start
        if layer.type == "particles" and child.loop and not parent.loop and not layer.emit_duration:
            change["emit_duration"] = child.duration  # a loop spawns all the way through
        if layer.attach == "root":
            position = turn @ np.array(layer.transform.position) + at.transform.position
            rotation = euler(turn @ mesh.rotation(*np.radians(layer.transform.rotation)))
            change |= {"attach": at.attach, "transform": layer.transform.model_copy(update={
                "position": tuple(round(float(x), 5) for x in position), "rotation": rotation})}
            if getattr(layer, "floor", None) is not None:
                change["floor"] = layer.floor + at.transform.position[1]
        if not at.follow:
            change["follow"] = False
        out.append(layer.model_copy(update=change))
    return out


def euler(m: np.ndarray) -> tuple[float, float, float]:
    """The angles in degrees that `mesh.rotation` turns back into this matrix."""
    y = math.asin(float(np.clip(m[0, 2], -1, 1)))
    if abs(m[0, 2]) > 0.99999:  # looking straight along the axis, so x and z do the same thing
        x, z = math.atan2(m[2, 1], m[1, 1]), 0.0
    else:
        x, z = math.atan2(-m[1, 2], m[2, 2]), math.atan2(-m[0, 1], m[0, 0])
    return tuple(round(math.degrees(a), 4) + 0.0 for a in (x, y, z))


LENGTHS = {
    "mesh": (), "particles": ("velocity", "gravity", "size", "spawn_radius", "area_height", "floor"),
    "flipbook": ("size", "spawn_radius"), "sprite": ("size",), "light": ("range",),
    "beam": ("start_point", "end_point", "bend", "width", "end_width"), "trail": ("width", "path"), "sound": (),
    "camera_shake": ("strength", "range"),
}


def scaled(layer: Any, k: float) -> Any:
    """The same layer with every length multiplied."""
    if k == 1:
        return layer

    def grow(v: Any) -> Any:
        return None if v is None else tuple(grow(x) for x in v) if isinstance(v, tuple) else v * k

    def track(keys: Any) -> Any:
        return keys and [(key[0], grow(key[1]), *key[2:]) for key in keys]

    change = {f: track(layer.path) if f == "path" else grow(getattr(layer, f)) for f in LENGTHS[layer.type]}
    if layer.type == "light":
        change["range"] = min(change["range"], 60.0)
    if layer.type == "camera_shake":
        change["strength"] = min(change["strength"], 5.0)
    if layer.type == "mesh":
        g = layer.geometry
        change["geometry"] = g.model_copy(update={f: grow(getattr(g, f)) for f in ("radius", "width", "height")})
    if getattr(layer, "orbit", None):
        change["orbit"] = layer.orbit.model_copy(update={
            f: grow(getattr(layer.orbit, f)) for f in ("radius", "end_radius", "rise", "wave")})
    if getattr(layer, "animation", None) and layer.animation.move:
        change["animation"] = layer.animation.model_copy(update={"move": track(layer.animation.move)})
    change["transform"] = layer.transform.model_copy(update={"position": grow(layer.transform.position)})
    return layer.model_copy(update=change)
