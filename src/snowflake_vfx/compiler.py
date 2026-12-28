"""Turns an effect specification into a target-neutral build: textures, meshes and timed layers."""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import curves, mesh, simulation, textures
from .cache import Cache, digest, recipe
from .diagnostics import Diagnostic, SnowflakeError
from .spec import Effect, FlipbookLayer, LightLayer, MeshLayer, ParticlesLayer, SpriteLayer, Texture

MAX_TEXTURE = 1024  # EditableImage limit
MAX_TRIANGLES = 20_000  # EditableMesh and imported mesh limit
ITEM_FIELDS = 14  # numbers per particle, see _items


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


def derive_seed(*parts: Any) -> int:
    return zlib.crc32("/".join(map(str, parts)).encode())


FADE = [(0, 0), (0.1, 1), (0.6, 1), (1, 0)]
FLASH = [(0, 0), (0.15, 1), (1, 0, "in_quad")]
SWEEP = [(0, 0), (0.45, 0.47, "out_quad"), (1, 0.60)]
SWEEP_FADE = [(0, 1), (0.45, 1), (1, 0, "in_quad")]


class Compiler:
    def __init__(self, effect: Effect, quality: str = "high", cache: Cache | None = None):
        if quality not in QUALITIES:
            raise SnowflakeError.make("SF005", f"Unknown quality '{quality}'", hint=f"Use {', '.join(QUALITIES)}")
        self.effect, self.q, self.cache = effect, QUALITIES[quality], cache or Cache(None)
        self.build = Build(effect, quality)
        self.texture_keys: dict[str, str] = {}
        self.mesh_keys: dict[str, str] = {}

    def warn(self, code: str, message: str, path: str | None = None, hint: str | None = None, severity="warning"):
        self.build.diagnostics.append(Diagnostic(code, severity, message, path, hint))

    def decide(self, layer: str, choice: str, reason: str):
        self.build.decisions.append({"layer": layer, "choice": choice, "reason": reason})

    def run(self) -> Build:
        for i, layer in enumerate(self.effect.layers):
            if not layer.enabled:
                continue
            self.path = f"layers.{i}"
            handler = {MeshLayer: self.mesh_layer, ParticlesLayer: self.particles_layer,
                       FlipbookLayer: self.flipbook_layer, SpriteLayer: self.sprite_layer,
                       LightLayer: self.light_layer}[type(layer)]
            ir = handler(layer)
            end = layer_end(ir)
            if end > self.effect.duration + 1e-6:
                self.warn("SF101", f"Layer '{layer.name}' ends at {end:.2f}s, after the effect's "
                          f"{self.effect.duration:.2f}s duration, so it will be cut off", self.path,
                          "Raise duration or shorten the layer")
            self.build.layers.append(ir)
        return self.build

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

    def texture(self, name: str, spec: Texture, shape: str, square: float | None = None) -> str:
        size = spec.resolution
        if size > MAX_TEXTURE:
            self.warn("SF201", f"Texture for '{name}' was reduced from {size} to {MAX_TEXTURE} pixels",
                      f"{self.path}.texture.resolution", "Set resolution to 1024 or less")
            size = MAX_TEXTURE
        size = max(16, round(size * self.q.texture))
        mask = textures.resolve_mask(spec.mask, spec.generator, shape)
        seed = spec.seed if spec.seed is not None else derive_seed(self.effect.seed, spec.generator)
        params = {"kind": spec.generator, "size": size, "seed": seed, "palette": self.effect.palette.model_dump(),
                  "scale": spec.scale, "intensity": spec.intensity, "mask_kind": mask}
        return self.add_texture(name, params, lambda: CompiledTexture(
            name, self.cache.get(params, lambda: textures.generate(**params))))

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
        if animation:
            out["opacity"] = curves.sample(animation.opacity or opacity)
            out["scale"] = curves.sample_vec(animation.scale or [(0, 1.0)])
            out["spin"] = [round(math.radians(a), 5) for a in curves.sample(animation.spin or [(0, 0.0)])]
        return out

    def mesh_layer(self, layer: MeshLayer) -> dict[str, Any]:
        g = layer.geometry
        if g.shape in ("arc", "ring", "cone", "cylinder"):
            floor = min(g.segments, 12)
            g = g.model_copy(update={"segments": max(floor, round(g.segments * self.q.segments))})
        tex_id = self.texture(layer.name, layer.texture, g.shape)
        alpha = self.build.textures[tex_id].rgba[..., 3]
        # Crystals vary per layer; every other shape is fully described by its parameters.
        seed = derive_seed(self.effect.seed, layer.name) if g.shape in ("crystal", "shard", "spikes") else 0
        key: list[Any] = [g.model_dump(), seed]
        try:
            if g.shape == "plane" and layer.representation != "mesh":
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
                m, report = mesh.build(g, seed, alpha)
                if g.shape == "contour":
                    key.append(tex_id)
        except ValueError as err:
            raise SnowflakeError.make("SF006", f"Texture of '{layer.name}': {err}", self.path) from None
        if report and report.coverage < 0.97:
            self.warn("SF206", f"The silhouette of '{layer.name}' covers {report.coverage:.0%} of the visible texture",
                      f"{self.path}.geometry", "Raise max_triangles")
        out = self.common(layer, "mesh", layer.animation)
        sweep = layer.sweep if layer.sweep is not None else (g.shape == "arc" or layer.animation.sweep is not None)
        if sweep:
            out["sweep"] = curves.sample(layer.animation.sweep or SWEEP)
            if g.shape in ("arc", "ring"):
                # How far the texture's full width reaches around the Y axis; lets the runtime turn the blade
                # instead when it cannot edit texture coordinates.
                out["arc"] = round(math.radians(360 if g.shape == "ring" else g.angle), 5)
            if layer.animation.opacity is None:
                out["opacity"] = curves.sample(SWEEP_FADE)
        out |= {"mesh": self.add_mesh(layer.name, key, m), "texture": tex_id,
                "start": layer.timing.start, "life": layer.timing.lifetime}
        return out

    def particles_layer(self, layer: ParticlesLayer) -> dict[str, Any]:
        solid = layer.geometry != "sprite"
        fade = [(0, 1), (0.6, 1), (1, 0)] if solid else FADE
        out = self.common(layer, "particles", layer.animation, fade)
        if layer.animation.scale is None:
            out["scale"] = curves.sample_vec([(0, 1.0), (0.5, 1.0), (1, 0.0, "in_quad")])
        spec = layer.texture or Texture(generator="crystal" if solid else "spark", resolution=128)
        out["texture"] = self.texture(layer.name, spec, layer.geometry)
        if solid:
            seed = derive_seed(self.effect.seed, layer.geometry)
            rng = np.random.default_rng([seed, 3])
            m = mesh.shard(1.0, rng) if layer.geometry == "shard" else mesh.crystal(0.24, 1.0, 5, rng=rng)
            # Tumble around the middle instead of the base.
            out["mesh"] = self.add_mesh(layer.name, [layer.geometry, seed], m.centered()[0])
        count = max(1, round(layer.count * self.q.particles))
        rng = np.random.default_rng([derive_seed(self.effect.seed, layer.name), 5])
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
        out |= {"gravity": layer.gravity, "drag": layer.drag, "start": 0.0}
        if layer.floor is not None:
            out["floor"] = layer.floor - layer.transform.position[1]
        out["items"] = self._items(
            rng, count, t0=layer.start + rng.uniform(0, 1, count) * layer.emit_duration,
            life=_pick(rng, layer.lifetime, count), pos=origins,
            vel=dirs * _pick(rng, layer.velocity, count)[:, None], size=_pick(rng, layer.size, count),
            spin=math.radians(layer.spin), angle=math.pi)
        return out

    def flipbook_layer(self, layer: FlipbookLayer) -> dict[str, Any]:
        wanted = max(16, round(layer.resolution * self.q.flipbook))
        cols, rows, size = simulation.sheet_layout(layer.frames, wanted, MAX_TEXTURE)
        if size < wanted:
            self.warn("SF204", f"Flipbook '{layer.name}' uses {size}px frames instead of {wanted}px, so that "
                      f"{layer.frames} frames fit one {MAX_TEXTURE}px sheet", self.path,
                      "Use fewer frames or a lower resolution")
        fps = layer.frames / layer.timing.lifetime
        if fps > 30:
            self.warn("SF203", f"Flipbook '{layer.name}' plays at {fps:.0f} fps; Roblox particles stop at 30",
                      f"{self.path}.frames", "Use fewer frames or a longer lifetime")
        params = {"kind": layer.simulation, "frames": layer.frames, "resolution": size,
                  "seed": derive_seed(self.effect.seed, layer.simulation), "turbulence": layer.turbulence,
                  "buoyancy": layer.buoyancy}
        palette = self.effect.palette.model_dump()

        def make() -> np.ndarray:
            intensity, alpha = simulation.simulate(**params)
            tones = np.stack([textures.to_rgba(textures.ramp(i, palette), a) for i, a in zip(intensity, alpha)])
            return simulation.pack(tones, cols, rows)

        full = {**params, "palette": palette, "sheet": [cols, rows]}
        out = self.common(layer, "particles", layer.animation, [(0, 1.0)])
        out["texture"] = self.add_texture(layer.name, full, lambda: CompiledTexture(
            layer.name, self.cache.get(full, make), cols, rows, layer.frames))
        self.decide(layer.name, "sprite sheet", f"{layer.frames} simulated frames packed {cols}x{rows}")
        rng = np.random.default_rng([derive_seed(self.effect.seed, layer.name), 5])
        n = layer.count
        phi = (np.arange(n) + rng.uniform(0, 0.9, n)) / n * 2 * np.pi
        radius = layer.spawn_radius * rng.uniform(0.5, 1, n)
        pos = np.stack([np.sin(phi) * radius, np.zeros(n), np.cos(phi) * radius], 1)
        # A few copies of one simulation read as separate puffs when each is turned differently.
        out |= {"gravity": 0.0, "drag": 0.0, "start": 0.0}
        out["items"] = self._items(
            rng, n, t0=np.full(n, layer.timing.start), life=np.full(n, layer.timing.lifetime), pos=pos,
            vel=np.zeros((n, 3)), size=layer.size * (rng.uniform(0.75, 1.1, n) if n > 1 else np.ones(n)),
            spin=0.0, angle=math.pi if n > 1 and layer.simulation == "smoke" else 0.0)
        return out

    def sprite_layer(self, layer: SpriteLayer) -> dict[str, Any]:
        out = self.common(layer, "particles", layer.animation, FLASH)
        out["texture"] = self.texture(layer.name, layer.texture, "sprite")
        out |= {"gravity": 0.0, "drag": 0.0, "start": 0.0}
        out["items"] = self._items(
            np.random.default_rng(0), 1, t0=np.array([layer.timing.start]), life=np.array([layer.timing.lifetime]),
            pos=np.zeros((1, 3)), vel=np.zeros((1, 3)), size=np.array([layer.size]), spin=0.0, angle=0.0)
        return out

    def light_layer(self, layer: LightLayer) -> dict[str, Any]:
        out = self.common(layer, "light", layer.animation, FLASH)
        if layer.color is None:
            out["color"] = [int(c) for c in np.round(textures.hex_rgb(self.effect.palette.primary) * 255)]
        return out | {"range": layer.range, "start": layer.timing.start, "life": layer.timing.lifetime}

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
        if ir["kind"] == "light":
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
