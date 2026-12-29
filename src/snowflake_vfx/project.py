"""Finds and loads effect files, and joins in the materials and other effects that they name."""

from __future__ import annotations

import json
import math
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from . import mesh
from .diagnostics import SnowflakeError
from .spec import Effect, EffectLayer, Material, Palette, parse_effect, parse_material

SUFFIXES = (".sfx.yaml", ".sfx.yml", ".sfx.json")
TEMPLATES = Path(__file__).parent / "templates"
AURAS = TEMPLATES / "auras"
AURA_PARTS = TEMPLATES / "aura_parts"
MATERIALS = TEMPLATES / "materials"


_root: ContextVar[Path | None] = ContextVar("root", default=None)


@contextmanager
def files_root(folder: Path):
    """While this is open, effects can only refer to files in this folder and to Snowflake's own."""
    token = _root.set(folder.resolve())
    try:
        yield
    finally:
        _root.reset(token)


def inside(path: Path) -> Path:
    root = _root.get()
    if root and not any(path.resolve().is_relative_to(place) for place in (root, TEMPLATES.resolve())):
        raise SnowflakeError.make("SF008", f"{path.name} is outside the project folder", hint=f"Keep files in {root}")
    return path


def read(path: Path) -> Any:
    inside(path)
    try:
        text = path.read_text(encoding="utf-8")
        return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except (yaml.YAMLError, json.JSONDecodeError, UnicodeDecodeError) as err:
        raise SnowflakeError.make("SF002", f"{path}: {err}") from None
    except OSError as err:
        raise SnowflakeError.make("SF001", f"Cannot read {path}: {err.strerror}") from None


def names(folder: Path, suffix: str = ".sfx.yaml") -> list[str]:
    return sorted(p.name.removesuffix(suffix) for p in folder.glob(f"*{suffix}"))


def find_effect(name: str, root: Path, bare: bool = False) -> Path:
    """Accept a path or a bare effect name, searched in effects/ and then the project root."""
    direct = Path(name)
    if not bare and direct.is_file():
        return inside(direct)
    for folder in (root / "effects", root):
        for suffix in SUFFIXES:
            if (folder / (name + suffix)).is_file():
                return inside(folder / (name + suffix))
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
            path = inside(folder / layer.image)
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
    for place in (folder, folder.parent / "templates", TEMPLATES, AURAS, AURA_PARTS):
        for suffix in SUFFIXES:
            if (place / (name + suffix)).is_file():
                return place / (name + suffix)
    raise SnowflakeError.make("SF001", f"No effect named '{name}'", where,
                              f"Known effects: {', '.join(sorted({*names(folder), *names(TEMPLATES), *names(AURAS), *names(AURA_PARTS)}))}")


def mix(color: str, target: int, share: float) -> str:
    """Moves a hex color toward black (0) or white (255)."""
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (target - c) * share):02X}" for c in rgb)


def _palette(child: Effect, at: EffectLayer, parent: Effect, own: Palette | None) -> Palette:
    if at.palette or not at.recolor:
        return at.palette or own or child.palette
    p = parent.palette
    if at.recolor is True:
        return p
    return Palette(primary=mix(p.primary, 0, 0.72), secondary=mix(p.primary, 0, 0.5), core=mix(p.primary, 0, 0.2),
                   shadow=mix(p.primary, 0, 0.93))


def _looped(layer: Any, child: float, parent: float) -> list[Any]:
    """A layer of a looping effect inside a loop that takes another time, without a gap."""
    ratio = parent / child
    if layer.type == "flipbook" and layer.repeats > 1:
        many = max(1, round(layer.repeats * ratio))
        return [layer.model_copy(update={"repeats": many, "timing": layer.timing.model_copy(update={"lifetime": parent / many})})]
    if layer.type in ("particles", "flipbook") or getattr(layer, "copies", 1) > 1:
        many = "copies" if layer.type == "mesh" else "count"
        change = {many: max(1, round(getattr(layer, many) * ratio))}
        if layer.type == "particles":
            life = layer.lifetime
            change["lifetime"] = min(life, parent) if isinstance(life, (int, float)) else tuple(min(x, parent) for x in life)
        elif layer.timing.lifetime > parent:
            change["timing"] = layer.timing.model_copy(update={"lifetime": parent})
        return [layer.model_copy(update=change)]
    rounds = max(1, round(ratio))
    if layer.type == "simulation" and layer.lifetime and abs(layer.lifetime * layer.repeats - child) < 1e-3:
        return [layer.model_copy(update={"repeats": layer.repeats * rounds, "lifetime": parent / rounds / layer.repeats})]
    if "timing" not in type(layer).model_fields or layer.timing.lifetime < child - 1e-6:
        return [layer.model_copy(update={"name": f"{layer.name}_{i + 1}" if i else layer.name, **_later(layer, i * parent / rounds)})
                for i in range(rounds)]
    change: dict[str, Any] = {"timing": layer.timing.model_copy(update={"lifetime": parent})}
    if getattr(layer, "orbit", None):
        change["orbit"] = layer.orbit.model_copy(update={"turns": layer.orbit.turns * rounds, "waves": layer.orbit.waves * rounds})
    if getattr(layer, "path", None):
        change["path"] = _repeated(layer.path, rounds)
    if getattr(layer, "animation", None):
        change["animation"] = layer.animation.model_copy(update={
            f: _repeated(getattr(layer.animation, f), rounds, f == "spin") for f in type(layer.animation).model_fields})
    return [layer.model_copy(update=change)]


def _later(layer: Any, seconds: float) -> dict[str, Any]:
    if "timing" in type(layer).model_fields:
        return {"timing": layer.timing.model_copy(update={"start": layer.timing.start + seconds})}
    return {"start": layer.start + seconds}


def _repeated(keys: Any, rounds: int, adds_up: bool = False) -> Any:
    if not isinstance(keys, list) or rounds == 1:
        return keys
    gain = keys[-1][1] - keys[0][1] if adds_up else 0
    return [((i + key[0]) / rounds, key[1] + i * gain if gain else key[1], *key[2:])
            for i in range(rounds) for key in (keys[1:] if i else keys)]


def _placed(child: Effect, at: EffectLayer, parent: Effect) -> list[Any]:
    """The layers of an effect, moved, turned, scaled, delayed and colored as the parent asks."""
    turn = mesh.rotation(*np.radians(at.transform.rotation))
    out = []
    layers = child.layers
    if child.loop and parent.loop and abs(child.duration - parent.duration) > 1e-6:
        layers = [again for layer in layers for again in _looped(layer, child.duration, parent.duration)]
    for layer in layers:
        layer = scaled(layer, at.scale)
        change: dict[str, Any] = {
            "name": f"{at.name}__{layer.name}", "enabled": layer.enabled,
            "palette": _palette(child, at, parent, layer.palette),
            "seed": layer.seed if layer.seed is not None else child.seed if at.seed is None else at.seed}
        if len(change["name"]) > 64:
            raise SnowflakeError.make("SF003", f"The name '{change['name']}' is too long (max 64)", "layers",
                                      f"Give '{at.name}' a shorter name")
        if "glow" in type(layer).model_fields and layer.glow is None:
            change["glow"] = child.glow
        change |= _later(layer, at.start)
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
    "mesh": (), "particles": ("velocity", "gravity", "size", "spawn_radius", "area_height", "floor", "toward_camera"),
    "flipbook": ("size", "spawn_radius", "toward_camera"), "sprite": ("size", "toward_camera"), "light": ("range",),
    "simulation": ("scale", "toward_camera"),
    "beam": ("start_point", "end_point", "bend", "width", "end_width"), "trail": ("width", "path"), "sound": (),
    "camera_shake": ("strength", "range"), "camera": ("path", "look_at"), "world": (),
}


def scaled(layer: Any, k: float) -> Any:
    """The same layer with every length multiplied."""
    if k == 1:
        return layer

    def grow(v: Any) -> Any:
        if isinstance(v, list):
            return [grow(x) for x in v]
        return None if v is None else tuple(grow(x) for x in v) if isinstance(v, tuple) else v * k

    def track(keys: Any) -> Any:
        return keys and [(key[0], grow(key[1]), *key[2:]) for key in keys]

    change = {f: track(getattr(layer, f)) if f in ("path", "look_at") else grow(getattr(layer, f)) for f in LENGTHS[layer.type]}
    if layer.type == "light":
        change["range"] = min(change["range"], 60.0)
    if layer.type == "camera_shake":
        change["strength"] = min(change["strength"], 5.0)
    if layer.type == "mesh":
        g = layer.geometry
        fields = ("radius", "width", "height", "top_radius", "bulge", "corners", "outline", "path", "sections")
        change["geometry"] = g.model_copy(update={f: grow(getattr(g, f)) for f in fields})
        if g.strands:
            change["geometry"].strands = tuple(s.model_copy(update={"path": grow(s.path), "radius": grow(s.radius)}) for s in g.strands)
    if getattr(layer, "window", None):
        change["window"] = layer.window.model_copy(update={f: grow(getattr(layer.window, f)) for f in ("depth", "size", "drift")})
    if getattr(layer, "orbit", None):
        change["orbit"] = layer.orbit.model_copy(update={
            f: grow(getattr(layer.orbit, f)) for f in ("radius", "end_radius", "rise", "wave")})
    if getattr(layer, "animation", None) and layer.animation.move:
        change["animation"] = layer.animation.model_copy(update={"move": track(layer.animation.move)})
    change["transform"] = layer.transform.model_copy(update={"position": grow(layer.transform.position)})
    return layer.model_copy(update=change)
