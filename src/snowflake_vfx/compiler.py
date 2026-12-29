"""Turns an effect specification into a target-neutral build: textures, meshes and timed layers."""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import accelerator, curves, material, mesh, sims, simulation, sounds, textures
from .cache import Cache, digest, recipe
from .diagnostics import Diagnostic, SnowflakeError
from .sims import base
from .spec import (
    SOUNDS,
    BeamLayer,
    CameraLayer,
    Effect,
    FlipbookLayer,
    Geometry,
    Glow,
    LightLayer,
    MeshLayer,
    Palette,
    ParticlesLayer,
    ShakeLayer,
    SimulationLayer,
    SoundLayer,
    SpriteLayer,
    Texture,
    TrailLayer,
    WorldLayer,
)

MAX_TEXTURE = 1024  # EditableImage limit
MAX_TRIANGLES = 20_000  # EditableMesh and imported mesh limit
ITEM_FIELDS = 14  # numbers per particle, see _items
TRACK_FIELDS = 8  # numbers per thing and frame of a simulation: position, rotation and size


# Where body parts are on a standing character, relative to its root. Used when an effect plays at a fixed place.
BODY = {"head": (0, 1.5, 0), "torso": (0, 0, 0), "left_hand": (-1.5, -0.9, 0), "right_hand": (1.5, -0.9, 0),
        "left_foot": (-0.5, -2.8, 0), "right_foot": (0.5, -2.8, 0)}


@dataclass(frozen=True)
class Quality:
    texture: float
    segments: float
    particles: float
    flipbook: float


QUALITIES = {
    "high": Quality(1, 1, 1, 1),  # exactly as written in the effect file
    "balanced": Quality(1, 0.75, 0.8, 0.75),
    "mobile": Quality(0.5, 0.5, 0.6, 0.5),
}


@dataclass
class CompiledTexture:
    id: str
    rgba: np.ndarray
    cols: int = 1
    rows: int = 1
    frames: int = 1
    recipe: str = ""


@dataclass
class CompiledMesh:
    id: str
    mesh: mesh.Mesh  # centered on its bounding box
    center: np.ndarray  # where that center sits relative to the layer


@dataclass
class Build:
    effect: Effect
    quality: str
    textures: dict[str, CompiledTexture] = field(default_factory=dict)
    meshes: dict[str, CompiledMesh] = field(default_factory=dict)
    layers: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    decisions: list[dict[str, str]] = field(default_factory=list)
    score: dict[str, Any] | None = None  # the designed sounds; `sounds.soundtrack` mixes them


def derive_seed(*parts: Any) -> int:
    return zlib.crc32("/".join(map(str, parts)).encode())


def emission(brightness: float) -> float:
    """Self-illumination for a layer's brightness. 2.0 shows a texture in its own colors.

    Studio multiplies the texture by this value, so using brightness directly burned everything to white.
    """
    return round(0.5 + 0.25 * brightness, 3) if brightness else 0.0


FADE = [(0, 0), (0.1, 1), (0.6, 1), (1, 0)]
FLASH = [(0, 0), (0.15, 1), (1, 0, "in_quad")]
SWEEP = [(0, 0), (0.45, 0.47, "out_quad"), (1, 0.60)]
SWEEP_FADE = [(0, 1), (0.45, 1), (1, 0, "in_quad")]


def window_size(layer: MeshLayer, extent=None) -> tuple[float, float]:
    """Studs that one copy of the texture behind a window covers. The walls of a hole need room around it."""
    size = layer.window.size
    if size:
        return size if isinstance(size, tuple) else (size, size)
    g = layer.geometry
    if g.outline:
        room = 2 if layer.texture.mask == "outside" else 1
        return tuple(max(float(s) * room, 0.01) for s in np.ptp(np.array(g.outline), axis=0))
    if extent is not None:
        return tuple(max(float(s), 0.01) for s in extent)
    wide = g.width or g.radius * 2
    return (wide, g.height or wide) if g.shape == "plane" else (g.radius * 2, g.radius * 2)


class Compiler:
    def __init__(self, effect: Effect, quality: str = "high", cache: Cache | None = None):
        if quality not in QUALITIES:
            raise SnowflakeError.make("SF005", f"Unknown quality '{quality}'", hint=f"Use {', '.join(QUALITIES)}")
        self.effect, self.q, self.cache = effect, QUALITIES[quality], cache or Cache(None)
        self.build = Build(effect, quality)
        self.texture_keys: dict[str, str] = {}
        self.mesh_keys: dict[str, str] = {}
        self.maps: dict[str, dict[str, str]] = {}  # surface maps by the texture they belong to
        self.halos: dict[str, dict[str, Any]] = {}

    def warn(self, code: str, message: str, path: str | None = None, hint: str | None = None, severity="warning"):
        self.build.diagnostics.append(Diagnostic(code, severity, message, path, hint))

    def decide(self, layer: str, choice: str, reason: str):
        self.build.decisions.append({"layer": layer, "choice": choice, "reason": reason})

    def run(self) -> Build:
        for i, layer in enumerate(self.effect.layers):
            if not layer.enabled:
                continue
            self.path, self.layer = f"layers.{i}", layer
            handler = {MeshLayer: self.mesh_layer, ParticlesLayer: self.particles_layer,
                       FlipbookLayer: self.flipbook_layer, SpriteLayer: self.sprite_layer,
                       LightLayer: self.light_layer, SimulationLayer: self.simulation_layer,
                       BeamLayer: self.beam_layer, TrailLayer: self.trail_layer,
                       SoundLayer: self.sound_layer, ShakeLayer: self.shake_layer,
                       CameraLayer: self.camera_layer, WorldLayer: self.world_layer}[type(layer)]
            if isinstance(layer, SoundLayer) and layer.designed:
                self.designed_sound(layer)
                continue
            ir = handler(layer)
            end = layer_end(ir)
            if self.effect.loop:
                longest = float(item_rows(ir)[:, 1].max()) if ir["kind"] == "particles" else ir["life"]
                if longest > self.effect.duration + 1e-6:
                    self.warn("SF103", f"Layer '{layer.name}' lasts {longest:.2f}s, but the loop only "
                              f"{self.effect.duration:.2f}s", self.path, "Raise duration or shorten the layer", "error")
            elif end > self.effect.duration + 1e-6:
                self.warn("SF101", f"Layer '{layer.name}' ends at {end:.2f}s, after the effect's "
                          f"{self.effect.duration:.2f}s duration, so it will be cut off", self.path,
                          "Raise duration or shorten the layer")
            # A halo belongs behind the thing that glows.
            if halo := self.halos.pop(ir["name"], None):
                self.build.layers.append(halo)
            self.build.layers.append(ir)
        return self.build

    @property
    def palette(self) -> Palette:
        return self.layer.palette or self.effect.palette

    def seed(self, purpose: str) -> int:
        """A layer that came from another effect is named <where>__<layer>, and looks as it does there."""
        seed = self.effect.seed if self.layer.seed is None else self.layer.seed
        return derive_seed(seed, purpose.rsplit("__", 1)[-1])

    def glow(self, layer) -> Glow | None:
        chosen = layer.glow if layer.glow is not None else self.effect.glow
        return Glow() if chosen is True else chosen or None

    # --- Assets ---

    def add_texture(self, name: str, params: dict, make) -> str:
        """Generate a texture, or reuse the one another layer already made from the same inputs."""
        key = digest(params)
        if key not in self.texture_keys:
            tex = make()
            tex.id, tex.recipe = name, recipe(params)
            self.build.textures[name] = tex
            self.texture_keys[key] = name
        elif self.texture_keys[key] != name:
            self.decide(name, "shared texture", f"Same inputs as '{self.texture_keys[key]}'")
        return self.texture_keys[key]

    def texture(self, name: str, spec: Texture, shape: str, halo: dict[str, Any] | None = None) -> str:
        size = spec.resolution
        if size > MAX_TEXTURE:
            self.warn("SF201", f"Texture for '{name}' was reduced from {size} to {MAX_TEXTURE} pixels",
                      f"{self.path}.texture.resolution", "Set resolution to 1024 or less")
            size = MAX_TEXTURE
        size = max(16, round(size * self.q.texture))
        if spec.material:
            return self.combined(name, spec, size, shape, halo)
        mask = textures.resolve_mask(spec.mask, spec.generator, shape)
        seed = spec.seed if spec.seed is not None else self.seed(spec.generator)
        params = {"kind": spec.generator, "size": size, "seed": seed, "palette": self.palette.model_dump(),
                  "scale": spec.scale, "intensity": spec.intensity, "mask_kind": mask, **self.hole(mask)}
        if self.effect.softer_glow and spec.generator == "slash":
            params["soft_tip"] = True
        if accelerator.device() is not None and spec.generator in accelerator.TEXTURES:
            params["cuda"] = True
            self.decide(name, "CUDA texture", spec.generator)
        if halo:
            full = {**params, "halo": halo}
            return self.add_texture(name, full, lambda: CompiledTexture(name, self.cache.get(
                full, lambda: textures.add_halo(textures.generate(**params), **halo))))
        return self.add_texture(name, params, lambda: CompiledTexture(
            name, self.cache.get(params, lambda: textures.generate(**params))))

    def hole(self, mask_kind: str) -> dict[str, Any]:
        """The outline of the layer in the coordinates of its window, for a texture that leaves it open."""
        if mask_kind != "outside":
            return {}
        size, corners = window_size(self.layer), np.array(self.layer.geometry.outline)
        if self.layer.window.hold == "shape":  # there, the middle of the texture is the middle of the mesh
            corners = corners - (corners.min(0) + corners.max(0)) / 2
        return {"outline": np.round(corners / size + 0.5, 5).tolist()}

    def combined(self, name: str, spec: Texture, size: int, shape: str, halo: dict[str, Any] | None) -> str:
        if isinstance(spec.material, str):
            raise SnowflakeError.make("SF001", f"The material '{spec.material}' was not looked up", self.path,
                                      "Load the effect from a file, or write the material into the effect")
        first = spec.material.layers[0]
        mask = spec.mask if spec.mask != "auto" else "none" if first.image else textures.resolve_mask(
            "auto", first.generator, shape)
        layers = []
        for layer in spec.material.layers:
            one = layer.model_dump(exclude={"image"} if layer.image else {"image", "generator"})
            if layer.image:
                try:
                    one["pixels"] = material.load_image(layer.image, size)
                except OSError as err:
                    raise SnowflakeError.make("SF006", f"{layer.image}: {err}", self.path) from None
            else:
                one["generator"] = layer.generator
            one["seed"] = layer.seed if layer.seed is not None else (
                spec.seed if spec.seed is not None else self.seed(layer.generator))
            one["scale"] = layer.scale * spec.scale
            layers.append(one)
        looks = {k: getattr(spec.material, k) for k in ("solid", "contrast", "steps", "dissolve", "edge")}
        params = {"size": size, "layers": layers, "mask_kind": mask, "intensity": spec.intensity, **looks, **self.hole(mask)}
        named = {**params, "layers": [{k: material.digest_of(v) if k == "pixels" else v for k, v in one.items()}
                                      for one in layers]}
        palette = self.palette.model_dump()
        full = {"kind": "material", "code": material.CODE, **named, "palette": palette, **({"halo": halo} if halo else {})}

        def draw() -> np.ndarray:
            i, a = material.combine(**params)
            rgba = textures.to_rgba(textures.ramp(i, palette), a)
            return textures.add_halo(rgba, **halo) if halo else rgba

        tid = self.add_texture(name, full, lambda: CompiledTexture(name, self.cache.get(full, draw)))
        if shape in ("sprite", "beam"):
            return tid
        # Surface maps never depend on the palette, so layers in other colors share them.
        m, pad = spec.material, halo["pad"] if halo else None
        maps = {}
        if m.relief:
            maps["normal"] = ({"relief": m.relief}, lambda i: material.normal_map(i, m.relief))
        for kind in ("roughness", "metalness"):
            value = getattr(m, kind)
            if value is not None:
                span = value if isinstance(value, tuple) else (value, value)
                maps[kind] = ({"span": span}, lambda i, span=span: material.gray(span[0] + (span[1] - span[0]) * i))
        for kind, (settings, make) in maps.items():
            flat = kind != "normal" and settings["span"][0] == settings["span"][1]
            key = {"kind": kind, "code": material.CODE, **settings, **({} if flat else {**named, "pad": pad})}

            def build(make=make, flat=flat) -> np.ndarray:
                if flat:
                    return make(np.zeros((8, 8), np.float32))
                height = material.combine(**params)[0]
                if pad:
                    height = textures.widen(height, pad)
                return make(height)

            self.maps.setdefault(tid, {})[kind] = self.add_texture(f"{name}_{kind}", key, lambda build=build, key=key: (
                CompiledTexture(name, self.cache.get(key, build))))
        return tid

    def halo(self, glow: Glow, pad: tuple[float, float, float, float], reach: tuple[float, float], wrap=False) -> dict:
        return {"color": glow.color or self.palette.primary, "strength": glow.strength,
                "pad": [round(p, 5) for p in pad], "reach": [round(r, 5) for r in reach], "wrap": wrap}

    def round_halo(self, name: str, glow: Glow, ir: dict[str, Any], items: list[float]) -> None:
        """A soft ball of light behind solid shapes, whose own texture has no room for a glow."""
        palette = {**self.palette.model_dump(), "primary": glow.color or self.palette.primary}
        palette |= {"secondary": palette["primary"], "core": palette["primary"], "shadow": palette["primary"]}
        params = {"kind": "glow", "size": 128, "seed": 0, "palette": palette, "scale": 1.0, "intensity": 1.0,
                  "mask_kind": "none"}
        tid = self.add_texture(f"{name}_halo", params, lambda: CompiledTexture(
            name, self.cache.get(params, lambda: textures.generate(**params))))
        keep = ("position", "rotation", "attach", "attach_offset", "follow", "locked", "floor", "move")
        wide = np.abs(np.array(ir["scale"]).reshape(-1, 3)).max(1)
        self.halos[name] = {
            "kind": "particles", "name": f"{name}_halo", **{k: ir[k] for k in keep if k in ir},
            "color": [255, 255, 255], "brightness": ir["brightness"], "texture": tid, "exact": "it has to follow the solid piece it glows around",
            "opacity": [round(min(1.0, o * 0.55 * glow.strength), 4) for o in ir["opacity"]],
            "scale": [round(float(s), 4) for s in np.repeat(wide, 3)], "spin": [0.0] * len(ir["spin"]),
            "gravity": ir.get("gravity", 0.0), "drag": ir.get("drag", 0.0), "start": 0.0, "items": items}

    def add_mesh(self, name: str, key: Any, m: mesh.Mesh) -> str:
        key = digest(key)
        if key not in self.mesh_keys:
            if m.triangles > MAX_TRIANGLES:
                self.warn("SF202", f"Mesh '{name}' has {m.triangles:,} triangles; Roblox allows {MAX_TRIANGLES:,}",
                          f"{self.path}.geometry", "Lower segments or count", severity="error")
            centered, center = m.centered()
            self.build.meshes[name] = CompiledMesh(name, centered, center)
            self.mesh_keys[key] = name
        elif self.mesh_keys[key] != name:
            self.decide(name, "shared mesh", f"Same geometry as '{self.mesh_keys[key]}'")
        return self.mesh_keys[key]

    # --- Layers ---

    def common(self, layer, kind: str, animation=None, opacity=FADE) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": kind, "name": layer.name, "position": list(layer.transform.position),
            "rotation": [round(math.radians(a), 6) for a in layer.transform.rotation],
            "color": [int(c) for c in np.round(textures.hex_rgb(layer.color or "#FFFFFF") * 255)],
            "brightness": layer.brightness,
        }
        if self.effect.softer_glow and kind != "light":
            out.update(brightness=emission(layer.brightness), softer_glow=True)
        if layer.attach != "root":
            out |= {"attach": layer.attach, "attach_offset": list(BODY[layer.attach])}
        if not layer.follow:
            out["follow"] = False
        if getattr(layer, "toward_camera", 0):
            out["toward"] = layer.toward_camera
        if layer.palette:
            out["palette"] = [int(c) for c in np.round(textures.hex_rgb(layer.palette.primary) * 255)]
        if animation:
            timing = getattr(layer, "timing", None)
            life = timing.lifetime if timing else 0
            if animation.move and kind != "beam" and not isinstance(layer, ParticlesLayer):
                out["move"] = curves.sample_vec(animation.move, life)
            out["opacity"] = curves.sample(animation.opacity or opacity, life)
            out["scale"] = curves.sample_vec(animation.scale or [(0, 1.0)], life)
            out["spin"] = [round(math.radians(a), 5) for a in curves.sample(animation.spin or [(0, 0.0)], life)]
        return out

    def mesh_layer(self, layer: MeshLayer) -> dict[str, Any]:
        g = layer.geometry
        if g.shape in ("arc", "ring", "cone", "cylinder", "shell"):
            floor = min(g.segments, 12)
            g = g.model_copy(update={"segments": max(floor, round(g.segments * self.q.segments))})
        glow, halo, margin = self.glow(layer), None, (0.0, 0.0)
        if glow and g.shape in ("arc", "ring"):
            width = mesh.band_width(g)
            around = 2 * math.pi * g.radius * (1 if g.shape == "ring" else g.angle / 360)
            margin = (glow.size * width, min(glow.size * width, (g.radius - width) * 0.9))
            halo = self.halo(glow, (0, 0, margin[0] / width, margin[1] / width), (margin[0] / around, glow.size),
                             g.shape == "ring")
        elif glow and g.shape in ("plane", "contour"):
            halo = self.halo(glow, (glow.size,) * 4, (glow.size, glow.size))
            grow = 1 + 2 * glow.size
            # The outline goes around the faint end of the glow as well, or it would show as an edge.
            g = g.model_copy(update={"width": (g.width or g.radius * 2) * grow, "height": g.height and g.height * grow,
                                     "threshold": min(g.threshold, 0.012)})
        tex_id = self.texture(layer.name, layer.texture, g.shape, halo)
        alpha = self.build.textures[tex_id].rgba[..., 3]
        # Crystals vary per layer; every other shape is fully described by its parameters.
        seed = self.seed(layer.name) if g.shape in ("crystal", "shard", "spikes", "bolt", "lash", "conduit", "tube") else 0
        key: list[Any] = [g.model_dump(exclude_defaults=True), seed, *([margin] if any(margin) else [])]
        try:
            if g.shape == "plane" and layer.representation != "mesh" and not layer.window:
                flat, report = mesh.contour(alpha, g.width or g.radius * 2, g.height, g.threshold, g.max_triangles)
                saved = 1 - report.area_ratio
                if layer.representation == "silhouette" or (saved >= 0.2 and report.coverage >= 0.995):
                    m, key = flat, [*key, "silhouette", tex_id]
                    self.decide(layer.name, "silhouette mesh",
                                f"{flat.triangles} triangles cut the drawn area by {saved:.0%}")
                else:
                    m, _ = mesh.build(g, seed)
                    self.decide(layer.name, "textured plane", f"A silhouette would only save {saved:.0%} of the area")
                    report = None
            else:
                m, report = mesh.build(g, seed, alpha, margin)
                if g.shape == "contour":
                    key.append(tex_id)
        except ValueError as err:
            raise SnowflakeError.make("SF006", f"Texture of '{layer.name}': {err}", self.path) from None
        if report and report.coverage < 0.97:
            self.warn("SF206", f"The silhouette of '{layer.name}' covers {report.coverage:.0%} of the visible texture",
                      f"{self.path}.geometry", "Raise max_triangles")
        out = self.common(layer, "mesh", layer.animation)
        sweep = False if layer.copies > 1 else layer.sweep if layer.sweep is not None else (g.shape == "arc" or layer.animation.sweep is not None)
        if sweep:
            out["sweep"] = curves.sample(layer.animation.sweep or SWEEP, layer.timing.lifetime)
            if g.shape in ("arc", "ring"):
                # How far the texture's full width reaches around the Y axis; lets the runtime turn the blade
                # instead when it cannot edit texture coordinates.
                out["arc"] = round(math.radians(360 if g.shape == "ring" else g.angle), 5)
            if layer.animation.opacity is None:
                out["opacity"] = curves.sample(SWEEP_FADE)
        out |= {"mesh": self.add_mesh(layer.name, key, m), "texture": tex_id,
                "start": layer.timing.start, "life": layer.timing.lifetime}
        if g.shape == "fabric":
            if sweep:
                raise SnowflakeError.make("SF003", "Use flow instead of sweep on fabric")
            out["surface"] = {"width": g.width or 9, "height": g.height or 6, "flow": g.flow,
                              "tear": 2 if g.tear_at is None else g.tear_at, "bend": g.bulge or 1.2}
        if layer.pitch:
            out["pitch"] = [round(math.radians(a), 6) for a in curves.sample(layer.pitch, layer.timing.lifetime)]
        if layer.demo_only:
            out["demo_only"] = True
        if layer.hop:
            out["hop"] = layer.hop
            if g.shape == "conduit":
                out["span"] = g.radius
        if layer.solid:
            out["solid"] = True
        if tex_id in self.maps:
            out["maps"] = self.maps[tex_id]
        if layer.window:
            w = layer.window
            wide, _, deep = np.ptp(m.vertices, axis=0)
            out["window"] = {"depth": w.depth, "size": [round(float(s), 4) for s in window_size(layer, (wide, deep))], "hold": w.hold,
                             "extent": [round(float(wide), 4), round(float(deep), 4)],
                             "drift": list(w.drift), "turn": round(math.radians(w.turn), 6)}
        if layer.copies > 1:
            return self.copied(layer, out)
        if glow and not halo:
            low, high = m.vertices.min(0), m.vertices.max(0)
            size = float(np.linalg.norm(high - low)) * (1 + 2 * glow.size)
            self.round_halo(layer.name, glow, out | {"locked": True}, self._items(
                np.random.default_rng(0), 1, np.array([layer.timing.start]), np.array([layer.timing.lifetime]),
                ((low + high) / 2)[None], np.zeros((1, 3)), np.array([size]), 0.0, 0.0))
        return out

    def copied(self, layer: MeshLayer, ir: dict[str, Any]) -> dict[str, Any]:
        """A mesh layer that overlaps with itself, as particles that only turn around their own Y axis."""
        n, life = layer.copies, layer.timing.lifetime
        rng = np.random.default_rng([self.seed(layer.name), 7])
        span = self.effect.duration if self.effect.loop else life
        turn = (ir["spin"][-1] - ir["spin"][0]) / life
        ir = {k: v for k, v in ir.items() if k not in ("start", "life", "spin")}
        center = self.build.meshes[ir["mesh"]].center
        if np.abs(center[[0, 2]]).max() < 0.02 * max(float(np.ptp(self.build.meshes[ir["mesh"]].mesh.vertices)), 0.1):
            center = center * [0, 1, 0]
        rows = np.zeros((n, ITEM_FIELDS))
        rows[:, 0] = layer.timing.start + (np.arange(n) + rng.uniform(0, 0.35, n)) / n * span
        rows[:, 1] = life
        rows[:, 8] = 1 + rng.uniform(-1, 1, n) * layer.vary
        rows[:, 10] = 1  # the axis
        rows[:, 12] = (np.arange(n) * 0.381966 + rng.uniform(0, 0.1, n)) % 1 * 2 * np.pi
        rows[:, 13] = turn
        return ir | {"kind": "particles", "gravity": 0.0, "drag": 0.0, "start": 0.0, "locked": True,
                     "pivot": [round(float(c), 4) for c in center], "spin": [0.0] * curves.SAMPLES,
                     "items": [round(float(x), 4) for x in rows.ravel()]}

    def flipbook(self, name: str, spec: Any, glow: Glow | None, fps: float, path: str,
                 trim: bool = False) -> str:
        """A simulated sprite sheet as a texture."""
        wanted = max(16, round(spec.resolution * self.q.flipbook))
        cols, rows, size = simulation.sheet_layout(spec.frames, wanted, MAX_TEXTURE)
        if size < wanted:
            self.warn("SF204", f"Flipbook '{name}' uses {size}px frames instead of {wanted}px, so that "
                      f"{spec.frames} frames fit one {MAX_TEXTURE}px sheet", self.path,
                      "Use fewer frames or a lower resolution")
        if fps > 30:
            self.warn("SF203", f"Flipbook '{name}' plays at {fps:.0f} fps; Roblox particles stop at 30",
                      path, "Use fewer frames or a longer lifetime")
        sim = sims.find(spec.simulation, f"{self.path}.simulation")
        if sim.kind != "flipbook":
            raise SnowflakeError.make("SF003", f"'{sim.name}' is not flat", f"{self.path}.simulation",
                                      f"Use a layer of type simulation with simulation: {sim.name}")
        for wrong in ("frames", "resolution"):
            if wrong in spec.settings:
                raise SnowflakeError.make("SF003", f"'{wrong}' is a field of the layer, not a setting", f"{self.path}.settings",
                                          f"Write {wrong}: {spec.settings[wrong]} next to simulation")
        given = {"seed": self.seed(sim.name) % 100_000 if sim.name not in ("smoke", "fire") else self.seed(sim.name)}
        for shared in ("turbulence", "buoyancy"):
            if shared in sim.settings:
                given[shared] = getattr(spec, shared)
        settings = sim.check(given | spec.settings, f"{self.path}.settings") | {"frames": spec.frames, "resolution": size}
        # Smoke and fire keep the recipe that they had before there were others.
        params = {"kind": sim.name, **settings} | ({} if sim.name in ("smoke", "fire") else {"code": sims.code()})
        cuda = accelerator.device() is not None and sim.name in ("smoke", "fire")
        if cuda:
            params["cuda"] = True
            self.decide(name, "CUDA fluid", sim.name)
        palette = self.palette.model_dump()
        halo = self.halo(glow, (glow.size,) * 4, (glow.size, glow.size)) if glow else None

        def make() -> np.ndarray:
            inputs = settings | {"resolution": 192} if trim else settings
            if cuda:
                intensity, alpha = accelerator.compute(simulation.simulate, sim.name, **inputs, xp=accelerator.device())
            else:
                intensity, alpha = sim.run(**inputs)
            if trim:
                intensity, alpha = simulation.trimmed(intensity, alpha, size)
            tones = np.stack([textures.to_rgba(textures.ramp(i, palette), a) for i, a in zip(intensity, alpha)])
            if halo:
                tones = np.stack([textures.add_halo(t, **halo, limit=size) for t in tones])
            return simulation.pack(tones, cols, rows)

        full = {**params, "palette": palette, "sheet": [cols, rows], **({"trim": True} if trim else {}), **({"halo": halo} if halo else {})}
        self.decide(name, "sprite sheet", f"{spec.frames} simulated frames packed {cols}x{rows}")
        return self.add_texture(name, full, lambda: CompiledTexture(
            name, self.cache.get(full, make), cols, rows, spec.frames))

    def particles_layer(self, layer: ParticlesLayer) -> dict[str, Any]:
        solid = layer.geometry != "sprite"
        fade = [(0, 1), (0.6, 1), (1, 0)] if solid else FADE
        out = self.common(layer, "particles", layer.animation, fade)
        if layer.animation.scale is None:
            out["scale"] = curves.sample_vec([(0, 1.0), (0.5, 1.0), (1, 0.0, "in_quad")])
        spec = layer.texture or Texture(generator="crystal" if solid else "spark", resolution=128)
        glow = self.glow(layer)
        halo = self.halo(glow, (glow.size,) * 4, (glow.size, glow.size)) if glow and not solid else None
        if layer.flipbook:
            shortest = layer.lifetime[0] if isinstance(layer.lifetime, tuple) else layer.lifetime
            out["texture"] = self.flipbook(layer.name, layer.flipbook, glow, layer.flipbook.frames / shortest,
                                           f"{self.path}.flipbook.frames", trim=True)
        else:
            out["texture"] = self.texture(layer.name, spec, layer.geometry, halo)
        if solid:
            seed = self.seed(layer.geometry)
            rng = np.random.default_rng([seed, 3])
            m = mesh.shard(1.0, rng) if layer.geometry == "shard" else mesh.crystal(0.24, 1.0, 5, rng=rng)
            # Tumble around the middle instead of the base.
            out["mesh"] = self.add_mesh(layer.name, [layer.geometry, seed], m.centered()[0])
            if out["texture"] in self.maps:
                out["maps"] = self.maps[out["texture"]]
        count = max(1, round(layer.count * self.q.particles))
        rng = np.random.default_rng([self.seed(layer.name), 5])
        axis = np.array(layer.direction, float) / np.linalg.norm(layer.direction)
        helper = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
        side = np.cross(axis, helper) / np.linalg.norm(np.cross(axis, helper))
        cos = rng.uniform(math.cos(math.radians(layer.spread)), 1, count)
        # Evenly spaced headings with jitter look fuller than pure random ones at low counts.
        phi = (np.arange(count) + rng.uniform(0, 0.9, count)) / count * 2 * np.pi
        sin = np.sqrt(np.maximum(0, 1 - cos**2))
        dirs = (cos[:, None] * axis + (sin * np.cos(phi))[:, None] * side
                + (sin * np.sin(phi))[:, None] * np.cross(axis, side))
        origins = dirs * layer.spawn_radius * rng.uniform(0.2, 1, count)[:, None]
        if layer.area != "burst":
            away = np.sqrt(rng.uniform(0, 1, count)) if layer.area == "disc" else np.ones(count)
            height = rng.uniform(0, layer.area_height, count) if layer.area == "column" else np.zeros(count)
            origins = np.stack([np.sin(phi) * away * layer.spawn_radius, height,
                                np.cos(phi) * away * layer.spawn_radius], 1)
        spawn, wait = rng.uniform(0, 1, count), layer.emit_duration
        if self.effect.loop:
            # A loop spawns evenly all the way round, so that no moment is emptier than another.
            spawn, wait = (rng.permutation(count) + spawn) / count, wait or self.effect.duration
        if layer.animation.move:
            window = wait or max(float(np.max(layer.lifetime)), 1e-6)
            origins = origins + np.array([curves._vec(curves.evaluate(layer.animation.move, float(s))) for s in spawn])
            wait = window
            out["exact"] = "it spawns along a path"
        life, speeds, sizes = (_pick(rng, v, count) for v in (layer.lifetime, layer.velocity, layer.size))
        out |= {"gravity": layer.gravity, "drag": layer.drag, "start": 0.0}
        if layer.floor is not None:
            out["floor"] = layer.floor - layer.transform.position[1]
        out["items"] = self._items(
            rng, count, t0=layer.start + spawn * wait, life=life, pos=origins, vel=dirs * speeds[:, None],
            size=sizes * (1 + 2 * glow.size) if halo else sizes, spin=math.radians(layer.spin), angle=math.radians(layer.tilt))
        if layer.locked:
            out["locked"] = True
        if glow and solid:
            rows = item_rows(out)
            rows[:, 8] *= 2.2 * (1 + glow.size)
            self.round_halo(layer.name, glow, out, [round(float(x), 4) for x in rows.ravel()])
        return out

    def flipbook_layer(self, layer: FlipbookLayer) -> dict[str, Any]:
        glow = self.glow(layer)
        out = self.common(layer, "particles", layer.animation, [(0, 1.0)])
        out["texture"] = self.flipbook(layer.name, layer, glow, layer.frames / layer.timing.lifetime, f"{self.path}.frames")
        rng = np.random.default_rng([self.seed(layer.name), 5])
        n = layer.count
        if layer.repeats > 1:
            if n > 1:
                raise SnowflakeError.make("SF003", "Use either count or repeats, not both", f"{self.path}.repeats")
            out |= {"gravity": 0.0, "drag": 0.0, "start": 0.0}
            n, life = layer.repeats, layer.timing.lifetime
            out["items"] = self._items(
                rng, n, t0=layer.timing.start + np.arange(n) * life, life=np.full(n, life), pos=np.zeros((n, 3)),
                vel=np.zeros((n, 3)), size=np.full(n, layer.size * (1 + 2 * glow.size if glow else 1)), spin=0.0, angle=0.0)
            return out
        phi = (np.arange(n) + rng.uniform(0, 0.9, n)) / n * 2 * np.pi
        radius = layer.spawn_radius * rng.uniform(0.5, 1, n)
        pos = np.stack([np.sin(phi) * radius, np.zeros(n), np.cos(phi) * radius], 1)
        # A few copies of one simulation read as separate puffs when each is turned differently.
        out |= {"gravity": 0.0, "drag": 0.0, "start": 0.0}
        starts = np.full(n, layer.timing.start)
        if self.effect.loop:  # one puff after the other instead of all at once
            starts = starts + np.arange(n) / n * self.effect.duration
        out["items"] = self._items(
            rng, n, t0=starts, life=np.full(n, layer.timing.lifetime), pos=pos, vel=np.zeros((n, 3)),
            size=layer.size * (1 + 2 * glow.size if glow else 1) * (rng.uniform(0.75, 1.1, n) if n > 1 else np.ones(n)),
            spin=0.0, angle=math.pi if n > 1 and layer.simulation == "smoke" else 0.0)
        return out

    def sprite_layer(self, layer: SpriteLayer) -> dict[str, Any]:
        out = self.common(layer, "particles", layer.animation, FLASH)
        glow = self.glow(layer)
        halo = self.halo(glow, (glow.size,) * 4, (glow.size, glow.size)) if glow else None
        out["texture"] = self.texture(layer.name, layer.texture, "sprite", halo)
        out |= {"gravity": 0.0, "drag": 0.0, "start": 0.0, "locked": True}
        out["items"] = self._items(
            np.random.default_rng(0), 1, t0=np.array([layer.timing.start]), life=np.array([layer.timing.lifetime]),
            pos=np.zeros((1, 3)), vel=np.zeros((1, 3)),
            size=np.array([layer.size * (1 + 2 * glow.size if glow else 1)]), spin=0.0, angle=0.0)
        return out

    def playback(self, layer: SimulationLayer, tex_id: str, frames: int, seconds: float, loop: bool) -> dict[str, Any]:
        """What every recording has in common."""
        if layer.repeats > 1 and not loop:
            self.warn("SF207", f"'{layer.simulation}' does not end the way it begins, so '{layer.name}' jumps when it repeats",
                      f"{self.path}.repeats", "Use repeats: 1")
        play = (layer.lifetime or seconds) * layer.repeats
        out = self.common(layer, "take", layer.animation, [(0, 1.0)]) | {
            "texture": tex_id, "start": layer.start, "life": play + layer.hold, "repeats": layer.repeats, "frames": frames,
            "closed": loop}
        if layer.hold:
            out["played"] = round(play / (play + layer.hold), 6)  # the share of its life after which it stands still
        out["scale"] = [round(x * layer.scale, 5) for x in out["scale"]]
        return out

    def flat_simulation(self, layer: SimulationLayer, sim: sims.Simulation) -> dict[str, Any]:
        """Lies on the ground: one square for every frame, each showing its own part of the sheet."""
        settings = sim.check(layer.settings, f"{self.path}.settings")
        seconds = layer.lifetime or sim.usage.seconds
        rest = {k: v for k, v in layer.settings.items() if k not in ("frames", "resolution")}
        spec = FlipbookLayer(name=layer.name, type="flipbook", simulation=sim.name, settings=rest, frames=settings["frames"],
                             resolution=settings["resolution"])
        glow = self.glow(layer)
        tex_id = self.flipbook(layer.name, spec, glow, spec.frames / seconds, f"{self.path}.settings.frames")
        tex = self.build.textures[tex_id]
        out = self.playback(layer, tex_id, spec.frames, seconds, sim.usage.loop)
        half = layer.size / 2 * (1 + 2 * glow.size if glow else 1)
        square = mesh.plane(half * 2)
        ids = []
        for i in range(spec.frames):
            u, v = i % tex.cols, i // tex.cols
            uvs = (square.uvs + [u, v]) / [tex.cols, tex.rows]
            ids.append(self.add_mesh(f"{layer.name}_{i + 1:03d}", ["cell", half, i, tex.cols, tex.rows],
                                     mesh.Mesh(square.vertices, uvs, square.faces)))
        return out | {"mesh": ids[0], "meshes": ids}

    def simulation_layer(self, layer: SimulationLayer) -> dict[str, Any]:
        """Plays a recording: one mesh after the other, or pieces and points that follow their tracks."""
        sim = sims.find(layer.simulation, f"{self.path}.simulation")
        if sim.kind == "flipbook":
            return self.flat_simulation(layer, sim)
        given = {"seed": self.seed(layer.name) % 100_000, **layer.settings}
        settings = sim.check(given, f"{self.path}.settings")
        for name, share in (("segments", self.q.segments), ("detail", self.q.segments), ("count", self.q.particles)):
            if name in settings and share != 1:
                low = base.LIMITS[name][0]
                settings[name] = type(settings[name])(max(low, settings[name] * share))
        key = {"kind": "take", "code": sims.code(), "simulation": sim.name, "settings": settings}
        take = sims.Take.unpack(self.cache.get(key, lambda: sim.run(**settings).pack()))
        points = take.tracks is not None and not take.meshes
        halo = None
        if points and layer.geometry == "sprite" and (glow := self.glow(layer)):
            halo = self.halo(glow, (glow.size,) * 4, (glow.size, glow.size))
        tex_id = self.texture(layer.name, layer.texture, layer.geometry if points else "simulation", halo)
        out = self.playback(layer, tex_id, take.frames, take.duration, take.loop)
        if self.build.textures[tex_id].rgba[..., 3].min() > 250:
            out["solid"] = True  # drawn like any other part while it is not fading
        if tex_id in self.maps:
            out["maps"] = self.maps[tex_id]
        meshes = take.meshes
        if points and layer.geometry != "sprite":
            shape = Geometry(shape=layer.geometry, radius=0.5, **({"height": 2.0} if layer.geometry == "crystal" else {}))
            meshes = [mesh.build(shape, self.seed(layer.name))[0]]
        ids = []
        for i, m in enumerate(meshes):
            ids.append(self.add_mesh(f"{layer.name}_{i + 1:03d}" if len(meshes) > 1 else layer.name,
                                     ["take", digest(key), i] if take.meshes else ["take", layer.geometry, self.seed(layer.name)], m))
        if ids:
            out |= {"mesh": ids[0], "meshes": ids}
        if take.tracks is not None:
            out["things"] = take.tracks.shape[1]
            out["tracks"] = [round(float(x), 3) for x in take.tracks.ravel()]
        self.decide(layer.name, {"mesh": "mesh for every frame", "pieces": "moving pieces", "points": "moving points"}[sim.kind],
                    f"{take.frames} frames at {take.fps:g} per second" + (f", {out['things']} things" if "things" in out else ""))
        return out

    def light_layer(self, layer: LightLayer) -> dict[str, Any]:
        out = self.common(layer, "light", layer.animation, FLASH)
        if layer.color is None:
            out["color"] = [int(c) for c in np.round(textures.hex_rgb(self.palette.primary) * 255)]
        return out | {"range": layer.range, "start": layer.timing.start, "life": layer.timing.lifetime}

    def beam_layer(self, layer: BeamLayer) -> dict[str, Any]:
        out = self.common(layer, "beam", layer.animation, FLASH)
        a, b, bend = (np.array(p, float) for p in (layer.start_point, layer.end_point, layer.bend))
        # Roblox draws a cubic curve whose inner points lie along the attachments' X axes.
        arms = [(b - a) / 3 + bend, (b - a) / 3 - bend]
        sizes = [max(float(np.linalg.norm(d)), 1e-3) for d in arms]
        turns = [[round(math.atan2(-d[2], d[0]), 5), round(math.asin(np.clip(d[1] / s, -1, 1)), 5)]
                 for d, s in zip(arms, sizes)]
        length = max(float(np.linalg.norm(b - a)), 0.01)
        out |= {
            "texture": self.texture(layer.name, layer.texture, "beam"), "start": layer.timing.start,
            "life": layer.timing.lifetime, "points": [a.tolist(), b.tolist()], "turns": turns,
            "curves": [round(s, 4) for s in sizes], "segments": 24 if any(layer.bend) else 1,
            "width": [layer.width, layer.width if layer.end_width is None else layer.end_width],
            "texture_length": round(min(length, layer.width * 4), 4), "texture_speed": layer.texture_speed}
        return out

    def trail_layer(self, layer: TrailLayer) -> dict[str, Any]:
        out = self.common(layer, "trail")
        if layer.orbit:
            o = layer.orbit
            t = np.linspace(0, 1, int(np.clip(round(32 * abs(o.turns)), 32, 256)) + 1)
            angle = np.radians(o.phase) + t * o.turns * 2 * np.pi
            radius = o.radius + ((o.radius if o.end_radius is None else o.end_radius) - o.radius) * t
            path = np.stack([np.sin(angle) * radius, o.rise * t + o.wave * np.sin(t * o.waves * 2 * np.pi),
                             -np.cos(angle) * radius], 1)
        else:
            path = np.array(curves.sample_vec(layer.path or [(0, (0.0, 0.0, 0.0))], layer.timing.lifetime)).reshape(-1, 3)
        gap = float(np.linalg.norm(path[-1] - path[0]))
        if self.effect.loop and layer.timing.lifetime >= self.effect.duration - 1e-6 and gap > 0.05:
            self.warn("SF104", f"Trail '{layer.name}' ends {gap:.1f} studs from where it began, so it jumps on every "
                      "round", self.path, "Use whole turns without rise, or shorten the layer's lifetime")
        edge = np.array(layer.edge, float) / np.linalg.norm(layer.edge) * layer.width / 2
        return out | {
            "texture": self.texture(layer.name, layer.texture, "beam"), "start": layer.timing.start,
            "life": layer.timing.lifetime, "path": [round(float(x), 4) for x in path.ravel()],
            "edge": [round(float(x), 4) for x in edge], "face_camera": layer.face_camera, "length": layer.length,
            "closed": gap <= 0.05}

    def sound_layer(self, layer: SoundLayer) -> dict[str, Any]:
        return self.common(layer, "sound") | {
            "sound": SOUNDS.get(layer.sound, layer.sound), "volume": layer.volume, "pitch": layer.pitch,
            "start": layer.start, "life": 0.0}

    def designed_sound(self, layer: SoundLayer) -> None:
        """Goes into the soundtrack. In the game, stock sounds stand in for it until that file is imported."""
        e = self.effect
        if self.build.score is None:
            self.build.score = {"code": sounds.CODE, "seconds": round(e.seconds, 6), "loop": e.loop,
                                "stops": [s.model_dump() for s in sorted(e.stops, key=lambda s: s.at)],
                                "loudness": e.mix.loudness, "silent_stops": e.mix.stops == "silent", "layers": []}
            if e.mix.phone:
                self.build.score["phone"] = True
                self.build.score["code"] = sounds.PHONE_CODE
        last = max(layer.hits)
        if last > e.duration + 1e-6:
            self.warn("SF101", f"Sound '{layer.name}' hits at {last:.2f}s, after the effect's {e.duration:.2f}s duration",
                      self.path, "Raise duration, or let it start earlier")
        self.build.score["layers"].append({
            "name": layer.name, "seed": self.seed("sound/" + layer.name), "parts": [p.model_dump() for p in layer.parts],
            **{k: getattr(layer, k) for k in ("hits", "volume", "pitch", "variation", "room",
                                              "room_seconds", "width", "duck", "duck_seconds", "hush")}})
        if layer.fallback:
            for i, at in enumerate(layer.hits, 1):
                ir = self.sound_layer(layer.model_copy(update={"start": at, **dict(layer.fallback)}))
                self.build.layers.append(ir | {"name": f"{layer.name}_{i}" if len(layer.hits) > 1 else layer.name,
                                               "stand_in": True})

    def shake_layer(self, layer: ShakeLayer) -> dict[str, Any]:
        out = self.common(layer, "shake", layer.animation, [(0, 1), (1, 0, "out_quad")])
        return out | {
            "start": layer.timing.start, "life": layer.timing.lifetime, "strength": layer.strength,
            "turn": round(math.radians(layer.rotation), 6), "frequency": layer.frequency, "range": layer.range}

    def camera_layer(self, layer: CameraLayer) -> dict[str, Any]:
        return self.common(layer, "camera") | {
            "start": layer.timing.start, "life": layer.timing.lifetime, "path": curves.sample_vec(layer.path, layer.timing.lifetime),
            "look_at": curves.sample_vec(layer.look_at, layer.timing.lifetime),
            "view": curves.sample(layer.view, layer.timing.lifetime),
            "blend": [layer.blend_in, layer.blend_out]}

    def world_layer(self, layer: WorldLayer) -> dict[str, Any]:
        return self.common(layer, "world") | {
            "start": layer.timing.start, "life": layer.timing.lifetime,
            "amount": curves.sample(layer.amount, layer.timing.lifetime)}

    @staticmethod
    def _items(rng, count, t0, life, pos, vel, size, spin: float, angle: float) -> list[float]:
        """One row per particle: t0, life, position, velocity, size, spin axis, start angle, spin speed."""
        axis = rng.normal(size=(count, 3))
        axis /= np.linalg.norm(axis, axis=1, keepdims=True)
        rows = np.concatenate([
            t0[:, None], life[:, None], pos, vel, size[:, None], axis,
            rng.uniform(-1, 1, (count, 1)) * angle, rng.uniform(-1, 1, (count, 1)) * spin], 1)
        return [round(float(x), 4) for x in rows.ravel()]


def _pick(rng, value, count: int) -> np.ndarray:
    return rng.uniform(*value, count) if isinstance(value, tuple) else np.full(count, float(value))


def item_rows(ir: dict[str, Any]) -> np.ndarray:
    return np.array(ir["items"]).reshape(-1, ITEM_FIELDS)


def layer_end(ir: dict[str, Any]) -> float:
    if ir["kind"] == "particles":
        rows = item_rows(ir)
        return float((rows[:, 0] + rows[:, 1]).max())
    return ir["start"] + ir["life"]


def compile_effect(effect: Effect, quality: str = "high", cache: Cache | None = None) -> Build:
    return Compiler(effect, quality, cache).run()


# --- Statistics and budgets -----------------------------------------------------------------------


def statistics(build: Build) -> dict[str, Any]:
    tris = {k: m.mesh.triangles for k, m in build.meshes.items()}
    times = np.linspace(0, build.effect.duration, 121)
    particles = np.zeros(len(times), int)
    drawn = np.zeros(len(times), int)
    layered = np.zeros(len(times))  # translucent area on screen, in square studs
    for ir in build.layers:
        if ir["kind"] not in ("mesh", "particles", "take"):
            continue
        scale = np.array([[abs(curves.lookup(ir["scale"], t, 3, c)) for c in range(3)] for t in np.linspace(0, 1, 33)])
        peak = scale.max(0)
        if ir["kind"] == "particles":
            rows = item_rows(ir)
            alive = (times[:, None] >= rows[:, 0]) & (times[:, None] < rows[:, 0] + rows[:, 1])
            particles += alive.sum(1)
            drawn += alive.sum(1) * (tris[ir["mesh"]] if "mesh" in ir else 2)
            if "mesh" not in ir:
                layered += (alive * (rows[:, 8] * peak[0]) ** 2).sum(1)
        elif ir["kind"] == "take":
            alive = (times >= ir["start"]) & (times < ir["start"] + ir["life"])
            if "things" not in ir:
                drawn += alive * max(tris[m] for m in ir["meshes"])
                continue
            meshes = ir.get("meshes", [])
            drawn += alive * (sum(tris[meshes[i % len(meshes)]] for i in range(ir["things"])) if meshes else 2 * ir["things"])
            particles += alive * (0 if meshes else ir["things"])
            if not meshes:
                sizes = np.array(ir["tracks"]).reshape(ir["frames"], -1, TRACK_FIELDS)[..., 7]
                layered += alive * float((sizes**2).sum(1).max()) * peak[0] ** 2
        else:
            alive = (times >= ir["start"]) & (times < ir["start"] + ir["life"])
            drawn += alive * tris[ir["mesh"]]
            if build.textures[ir["texture"]].rgba[..., 3].min() < 250:
                layered += alive * build.meshes[ir["mesh"]].mesh.area * peak[0] * peak[2]
    area = float(layered.max())
    return {
        "images": len(build.textures),
        "meshes": len(tris),
        "triangles": sum(tris.values()),
        "max_triangles_per_mesh": max(tris.values(), default=0),
        "peak_drawn_triangles": int(drawn.max()),
        "peak_active_particles": int(particles.max()),
        "decoded_texture_bytes": int(sum(t.rgba.nbytes for t in build.textures.values())),
        "peak_translucent_area_studs2": round(area),
        "overdraw_risk": "low" if area < 600 else "medium" if area < 1800 else "high",
    }


def check_budget(build: Build, stats: dict[str, Any]) -> list[Diagnostic]:
    budget, out = build.effect.budget, []

    def over(code, path, used, limit, unit, hint):
        out.append(Diagnostic(code, "warning", f"{used} {unit} is over the budget of {limit}", path, hint))

    if budget.triangles and stats["triangles"] > budget.triangles:
        over("SF301", "budget.triangles", stats["triangles"], budget.triangles, "triangles",
             "Lower segments, count or max_triangles, or bake with --quality mobile")
    mb = stats.get("package_bytes", 0) / 2**20
    if budget.package_size_mb and mb > budget.package_size_mb:
        over("SF302", "budget.package_size_mb", f"{mb:.2f}", budget.package_size_mb, "MiB",
             "Lower texture or flipbook resolution")
    if budget.active_particles and stats["peak_active_particles"] > budget.active_particles:
        over("SF303", "budget.active_particles", stats["peak_active_particles"], budget.active_particles,
             "active particles", "Lower count or lifetime")
    if stats["overdraw_risk"] == "high":
        out.append(Diagnostic("SF304", "warning", f"Up to {stats['peak_translucent_area_studs2']:,} square studs of "
                              "translucent surface are drawn at once, which is costly on phones",
                              hint="Use smaller or shorter smoke, sprite and slash layers"))
    return out
