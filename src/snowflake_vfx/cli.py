"""The `snowflake` command."""

from __future__ import annotations

import copy
import inspect as inspect_module
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from contextvars import ContextVar
from dataclasses import asdict
from enum import Enum
from functools import wraps
from pathlib import Path
from typing import Annotated, Any, get_args

import numpy as np
import typer
from PIL import Image
from pydantic import TypeAdapter, ValidationError

from . import (
    __version__,
    assets,
    aura,
    compiler,
    curves,
    library,
    material,
    mesh,
    opencloud,
    optimize,
    render,
    roblox,
    sims,
    simulation,
    sounds,
    spec,
    studio,
    textures,
)
from . import project as files
from .build import Result, png_bytes
from .cache import Cache
from .diagnostics import CODES, Diagnostic, SnowflakeError
from .project import AURA_PARTS, AURAS, MATERIALS, TEMPLATES, mix
from .sims import SIMULATIONS, Simulation


def choices(name: str, values) -> type[Enum]:
    return Enum(name, {v: v for v in values}, type=str)


Quality = choices("Quality", compiler.QUALITIES)
AuraQuality = choices("AuraQuality", aura.QUALITY_TARGETS)
TextureKind = choices("TextureKind", get_args(spec.TextureKind))
MaskKind = choices("MaskKind", get_args(spec.MaskKind))
ShapeKind = choices("ShapeKind", [s for s in get_args(spec.ShapeKind) if s != "contour"])
SimKind = choices("SimKind", SIMULATIONS)
Target = choices("Target", ["roblox"])
Method = choices("Method", ["alpha-contour", "quad"])
Output = choices("Output", ["effect", "flipbook", "frames"])
Format = choices("Format", ["text", "json"])
Camera = choices("Camera", render.CAMERAS)

app = typer.Typer(no_args_is_help=True, add_completion=False, rich_markup_mode=None, pretty_exceptions_enable=False,
                  help="Snowflake: the command-line VFX compiler for Roblox. Describe. Simulate. Bake. Play.")
texture_app = typer.Typer(no_args_is_help=True, help="Generate textures.")
aura_app = typer.Typer(no_args_is_help=True, help="Make auras: looping effects that a character wears.")
material_app = typer.Typer(no_args_is_help=True, help="Combine textures into materials that effects share.")
mesh_app = typer.Typer(no_args_is_help=True, help="Generate meshes, or turn a texture into one.")
app.add_typer(texture_app, name="texture")
app.add_typer(material_app, name="material")
app.add_typer(mesh_app, name="mesh")
app.add_typer(aura_app, name="aura")
sound_app = typer.Typer(no_args_is_help=True, help="Make sounds from numbers, hear an effect without Studio, and measure it.")
app.add_typer(sound_app, name="sound")
templates_app = typer.Typer(invoke_without_command=True, help="Browse the templates, and install more from a folder or from Git.")
app.add_typer(templates_app, name="templates")

JsonFlag = Annotated[bool, typer.Option("--json", help="Print one JSON object to stdout")]
Root = Annotated[Path, typer.Option("--project", "-C", help="Project folder", file_okay=False)]
EffectName = Annotated[str, typer.Argument(help="Effect name, or a path to an .sfx.yaml or .sfx.json file")]
QualityOpt = Annotated[Quality, typer.Option(help="high builds the effect exactly as written")]
Published = Annotated[bool, typer.Option("--published", help="Use the assets that `snowflake publish` uploaded")]
Owner = Annotated[str | None, typer.Option(help="With --published: whose uploads, such as user:123 or group:456. "
                                           "Only needed when the project has several")]
NoCache = Annotated[bool, typer.Option("--no-cache", help="Regenerate everything")]


def say(text: str = "") -> None:
    print(text, file=sys.stdout, flush=True)


_answers: ContextVar[list[dict[str, Any]] | None] = ContextVar("answers", default=None)


def answer(fn, *args, **options) -> dict[str, Any]:
    """Runs a command with --json and returns the object that it would print."""
    token = _answers.set([])
    try:
        fn(*args, json_out=True, **options)
    except typer.Exit:
        pass
    finally:
        got = _answers.get()
        _answers.reset(token)
    return json.loads(json.dumps(got[-1], default=str)) if got else {"status": "error"}


def emit(payload: dict[str, Any]) -> None:
    if _answers.get() is not None:
        return _answers.get().append(payload)
    say(json.dumps(payload, indent=2, default=str))


def describe(d: Diagnostic) -> str:
    text = f"{d.severity} {d.code}: {d.message}"
    return text + (f"\n  hint: {d.hint}" if d.hint else "")


def command(target: typer.Typer, name: str | None = None):
    """Register a command that reports SnowflakeError the same way everywhere, as text or as JSON."""

    def wrap(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            fmt = kwargs.get("format")
            as_json = kwargs.get("json_out") or (fmt is not None and fmt.value == "json")
            try:
                return fn(*args, **kwargs)
            except SnowflakeError as err:
                if as_json:
                    emit({"status": "error", "command": fn.__name__.strip("_"), "warnings": [],
                          "errors": [d.to_dict() for d in err.diagnostics]})
                else:
                    for d in err.diagnostics:
                        print(describe(d), file=sys.stderr)
                raise typer.Exit(1) from None

        return target.command(name)(inner)

    return wrap


def size_text(n: float) -> str:
    return f"{n / 2**20:.2f} MiB" if n >= 2**20 else f"{n / 1024:.1f} KiB"


def cache_for(root: Path, disabled: bool) -> Cache:
    return Cache(None if disabled else root / ".snowflake" / "cache")


def compile_named(name: str, root: Path, quality: Quality, no_cache: bool = False, key: str | None = None,
                  published: bool = False, owner: str | None = None) -> Result:
    effect = files.load_effect(files.find_effect(name, root))
    if key:
        try:
            preview = spec.Preview.model_validate({**vars(effect.preview), "trigger": key.upper()})
        except ValueError as exc:
            raise SnowflakeError.make("SF003", f"Invalid trigger key: {key}") from exc
        effect = effect.model_copy(update={"preview": preview})
    find = (lambda build: assets.resolve(build, assets.AssetStore(root), owner)) if published or owner else None
    return Result(effect, quality.value, cache_for(root, no_cache), find, assets.AssetStore(root).find_sound)


def payload(result: Result, **extra) -> dict[str, Any]:
    return {
        "status": "error" if result.errors else "success", "effect": result.effect.name,
        "target": result.effect.target, "quality": result.build.quality, "stats": result.stats, **extra,
        "decisions": result.build.decisions, "warnings": [d.to_dict() for d in result.warnings],
        "errors": [d.to_dict() for d in result.errors], "notes": [d.to_dict() for d in result.notes],
    }


def print_stats(result: Result) -> None:
    s = result.stats
    rows = [("Textures", s["images"]), ("Meshes", s["meshes"]), ("Triangles", f"{s['triangles']:,}"),
            ("Peak particles", s["peak_active_particles"]), ("Asset files", size_text(s["bytes"])),
            ("Roblox package", size_text(s["package_bytes"])),
            ("Texture memory", f"{size_text(s['decoded_texture_bytes'])} (uncompressed)"),
            ("Overdraw risk", f"{s['overdraw_risk']} (estimate)")]
    for label, value in rows:
        say(f"  {label:<16}{value}")
    say(f"  {'Warnings':<16}{len(result.warnings)}")
    for d in [*result.errors, *result.warnings]:
        say(describe(d))


def write_file(path: Path, content: bytes, force: bool) -> None:
    files.inside(path)
    if path.exists() and not force:
        raise SnowflakeError.make("SF004", f"{path} already exists", hint="Pass --force to replace it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _version(value: bool):
    if value:
        say(f"snowflake {__version__}")
        raise typer.Exit()


@app.callback()
def _main(version: Annotated[bool, typer.Option("--version", callback=_version, is_eager=True,
                                                help="Print the version")] = False):
    pass


# --- Projects and effects ---


@command(app)
def init(folder: Annotated[Path, typer.Argument(help="Folder to set up")] = Path("."), json_out: JsonFlag = False):
    """Set up a VFX project with an example effect and a guide for AI agents."""
    made, kept = [], []
    for rel, text in {
        "effects/ice_combo.sfx.yaml": (TEMPLATES / "ice_combo.sfx.yaml").read_text(encoding="utf-8"),
        "AGENTS.md": (TEMPLATES / "AGENTS.md").read_text(encoding="utf-8"),
        ".gitignore": "build/\n.snowflake/\n",
    }.items():
        path = folder / rel
        if path.exists():
            kept.append(rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        made.append(rel)
    if json_out:
        return emit({"status": "success", "project": str(folder.resolve()), "created": made, "kept": kept})
    for rel in made:
        say(f"Created {rel}")
    for rel in kept:
        say(f"Kept existing {rel}")
    say("\nNext: snowflake bake ice_combo")


@command(app)
def install(name: EffectName, project: Root = Path("."), place: Path | None = None, out: Path | None = None,
            key: str = "F", cooldown: float = 3.0, json_out: JsonFlag = False):
    """Install a cast in a fresh XML place or a copy of --place. Never modifies the input."""
    import math

    from . import ability

    result = compile_named(name, project, Quality.high, key=key)
    if result.errors:
        raise SnowflakeError(*result.errors)
    if not key or not math.isfinite(cooldown) or cooldown < 0 or result.effect.loop:
        raise SnowflakeError.make("SF005", "Choose a finite effect, key and nonnegative cooldown")
    name = result.effect.name
    target = out or project / "build" / name / f"{name}.ability.rbxlx"
    bundle = ability.package(result, key.upper(), cooldown, demo=place is None)
    data = ability.transform(place, name, bundle, result.files[f"{name}.preview.rbxlx"])
    write_file(target, data, False)
    if json_out:
        return emit(payload(result, path=str(target), key=key.upper(), cooldown=cooldown))
    say(f"Installed {name} in {target}. Play and press {key.upper()}. Cooldown after cast: {cooldown}s")


@command(app)
def uninstall(name: str, place: Path, out: Path, json_out: JsonFlag = False):
    """Remove an installed cast into a new XML place, keeping the input."""
    from . import ability

    write_file(out, ability.transform(place, name), False)
    if json_out:
        return emit({"status": "success", "effect": name, "path": str(out)})
    say(f"Removed {name} in {out}")


@command(app)
def critic(name: EffectName, project: Root = Path("."),
           review: Annotated[Path | None, typer.Option(help="JSON observations and edits")] = None,
           model: Annotated[str | None, typer.Option(help="Installed Ollama vision model on localhost")] = None,
           fps: Annotated[int, typer.Option(min=1, max=50)] = 12,
           jobs: Annotated[int, typer.Option(min=1, max=32)] = 4, json_out: JsonFlag = False):
    """Render, inspect video frames and optionally test a bounded revision in a new review folder."""
    from . import critic as review_tool

    folder = review_tool.run(name, project, lambda n: compile_named(n, project, Quality.high),
                             review, model, fps, jobs)
    if json_out:
        return emit({"status": "success", "report": str(folder / "report.json")})
    say(f"Review: {folder}")


@command(app)
def scene(name: str, prompt: str, project: Root = Path("."),
          draft: Annotated[bool, typer.Option("--draft", help="Skip reviewed black hole adjustments")] = False,
          force: Force = False, json_out: JsonFlag = False):
    """Turn a brief about a black hole, ice, fire or sword slash into a cinematic."""
    import yaml

    from .scene import plan

    data = plan(name, prompt, draft=draft)
    path = _write_effect(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), name, project, force)
    if json_out:
        return emit({"status": "success", "effect": name, "path": str(path), "layers": len(data["layers"])})
    say(f"Created {path} with {len(data['layers'])} layers")


@command(app)
def new(name: Annotated[str, typer.Argument(help="Name of the effect")],
        template: Annotated[str, typer.Option("--template", "-t", help="Starting point; see `snowflake templates`")] = "slash",
        project: Root = Path("."), force: Annotated[bool, typer.Option("--force")] = False,
        json_out: JsonFlag = False):
    """Create an effect specification from a template."""
    path = _write_effect(library.find(template, project).read_text(encoding="utf-8"), name, project, force)
    if json_out:
        return emit({"status": "success", "effect": name, "path": str(path)})
    say(f"Created {path}\nNext: snowflake bake {name}")


def _template_text(folder: Path, name: str, kind: str) -> str:
    if name not in files.names(folder):
        raise SnowflakeError.make("SF005", f"No {kind} named '{name}'", hint=f"Use {', '.join(files.names(folder))}")
    return (folder / f"{name}.sfx.yaml").read_text(encoding="utf-8")


def _write_effect(text: str, name: str, project: Path, force: bool) -> Path:
    import yaml

    text = re.sub(r"^name: .*$", f"name: {name}", text, count=1, flags=re.MULTILINE)
    spec.parse_effect(yaml.safe_load(text), name)  # rejects unusable names before writing
    path = project / "effects" / f"{name}.sfx.yaml"
    write_file(path, text.encode(), force)
    return path


@templates_app.callback()
def _templates(ctx: typer.Context, tag: Annotated[str | None, typer.Option(help="Only templates with this tag")] = None,
               project: Root = Path("."), json_out: JsonFlag = False):
    if ctx.invoked_subcommand is None:
        templates_list(tag=tag, project=project, json_out=json_out)


def _cost(item: dict[str, Any]) -> str:
    c = item["cost"]
    return f"{c['triangles']:,} triangles, {c['texture_mib']} MiB of textures, up to {c['peak_particles']} particles"


@command(templates_app, "list")
def templates_list(tag: Annotated[str | None, typer.Option(help="Only templates with this tag")] = None,
                    project: Root = Path("."), json_out: JsonFlag = False):
    """List the templates with what they show and cost."""
    items = {k: v for k, v in library.everything(project).items() if tag is None or tag in v.get("tags", [])}
    if json_out:
        return emit({"status": "success", "templates": items})
    for name, item in items.items():
        say(f"{name:<14}{item.get('description', '')}")
        if "cost" in item:
            say(f"{'':<14}{item['seconds']:g}s, {item['layers']} layers, {_cost(item)}")
            say(f"{'':<14}tags: {', '.join(item['tags']) or '-'}")
    say("\nSee them with: snowflake templates gallery")


@command(templates_app, "gallery")
def templates_gallery(project: Root = Path("."), open_page: Annotated[bool, typer.Option("--open/--no-open")] = True,
                      json_out: JsonFlag = False):
    """Write a web page with a picture of every template, and open it."""
    path = project / "build" / "templates.html"
    write_file(path, library.gallery(library.everything(project)).encode(), True)
    opened = open_page and not json_out and typer.launch(str(path.resolve())) == 0
    if json_out:
        return emit({"status": "success", "path": str(path)})
    say(f"Wrote {path}" + (" and opened it" if opened else ""))


@command(templates_app, "install")
def templates_install(
    source: Annotated[str, typer.Argument(help="A folder, or a Git address such as https://github.com/someone/effects")],
    names: Annotated[list[str] | None, typer.Argument(help="Which templates. Not needed when there is only one")] = None,
    ref: Annotated[str | None, typer.Option(help="Branch or tag of the Git address")] = None,
    project: Root = Path("."), force: Force = False, json_out: JsonFlag = False,
):
    """Copy templates into the project, with the materials and effects they use. Each is built once to check it."""
    done = library.install(source, names or [], project, ref, force)
    if json_out:
        return emit({"status": "success", "installed": done})
    for item in done:
        say(f"Installed {item['name']}: {item['description'] or 'no description'}\n  {_cost(item)}\n  {', '.join(item['files'])}")
    say(f"\nNext: snowflake new my_effect --template {done[0]['name']}")


@command(app)
def schema():
    """Print the JSON schema of the effect format, for editors and AI agents."""
    data = spec.Effect.model_json_schema()
    data["title"] = "Snowflake Effect Specification"
    data["x-easings"] = sorted(curves.EASINGS)
    emit(data)


@command(app)
def codes(json_out: JsonFlag = False):
    """List every error and warning code."""
    if json_out:
        return emit({"status": "success", "codes": CODES})
    for code, text in CODES.items():
        say(f"{code}  {text}")


# --- Single assets ---


def parse_palette(value: str | None) -> dict[str, Any]:
    if not value:
        return spec.Palette().model_dump()
    parts = [p.strip() for p in value.split(",")]
    try:
        return spec.Palette(**dict(zip(("primary", "secondary", "core", "shadow"), parts, strict=False))).model_dump()
    except ValueError:
        raise SnowflakeError.make("SF005", f"Invalid palette '{value}'",
                                  hint="Use up to four colors: '#65CFFF,#D5F5FF,#FFFFFF,#2C6FC0'") from None


Seed = Annotated[int, typer.Option(min=0, max=2**32 - 1, help="Same seed, same result")]
Force = Annotated[bool, typer.Option("--force", help="Replace an existing file")]
PaletteOpt = Annotated[str | None, typer.Option(help="Up to four hex colors: primary,secondary,core,shadow")]


@command(texture_app, "generate")
def texture_generate(
    name: Annotated[str, typer.Argument(help="Output name")],
    type: Annotated[TextureKind, typer.Option("--type", "-t")] = TextureKind.ice_crack,
    size: Annotated[int, typer.Option(min=16, max=4096)] = 512, seed: Seed = 0,
    scale: Annotated[float, typer.Option(min=0.05, max=64, help="Detail density")] = 1.0,
    mask: Annotated[MaskKind, typer.Option(help="Alpha falloff")] = MaskKind.none,
    palette: PaletteOpt = None, out: Annotated[Path, typer.Option("--out", "-o")] = Path("build/textures"),
    force: Force = False, json_out: JsonFlag = False,
):
    """Generate one procedural texture as a PNG."""
    kind = textures.resolve_mask(mask.value, type.value, "plane")
    rgba = textures.generate(type.value, size, seed, parse_palette(palette), scale, 1.0, kind)
    path = out / f"{name}.png"
    write_file(path, png_bytes(rgba), force)
    if json_out:
        return emit({"status": "success", "path": str(path), "width": size, "height": size, "seed": seed,
                     "decoded_bytes": rgba.nbytes, "bytes": path.stat().st_size})
    say(f"Wrote {path} ({size}x{size}, {size_text(path.stat().st_size)})")


def _write_mesh(m: mesh.Mesh, name: str, out: Path, force: bool, json_out: bool, **extra):
    if m.triangles > compiler.MAX_TRIANGLES:
        raise SnowflakeError.make("SF202", f"{m.triangles:,} triangles; Roblox allows {compiler.MAX_TRIANGLES:,}")
    path = out / f"{name}.obj"
    write_file(path, m.to_obj(name).encode(), force)
    if json_out:
        return emit({"status": "success", "path": str(path), "triangles": m.triangles, "vertices": len(m.vertices),
                     "size": np.ptp(m.vertices, axis=0).round(4).tolist(), **extra})
    say(f"Wrote {path} ({m.triangles} triangles, {len(m.vertices)} vertices)")
    if "coverage" in extra:
        say(f"  Covers {extra['coverage']:.1%} of the visible texture with {extra['area_ratio']:.0%} of the quad's area")


MeshOut = Annotated[Path, typer.Option("--out", "-o")]


@command(mesh_app, "generate")
def mesh_generate(
    name: Annotated[str, typer.Argument(help="Output name")],
    shape: Annotated[ShapeKind, typer.Option()] = ShapeKind.arc,
    segments: Annotated[int, typer.Option(min=3, max=512)] = 32,
    angle: Annotated[float, typer.Option(min=1, max=360, help="Degrees, for arcs")] = 120,
    radius: Annotated[float, typer.Option(min=0.01)] = 6.0,
    width: Annotated[float | None, typer.Option(min=0.01)] = None,
    height: Annotated[float | None, typer.Option()] = None,
    count: Annotated[int, typer.Option(min=1, max=64, help="Crystals in spikes")] = 9,
    seed: Seed = 0, out: MeshOut = Path("build/meshes"), force: Force = False, json_out: JsonFlag = False,
):
    """Generate a mesh with UVs as an OBJ file."""
    g = spec.Geometry(shape=shape.value, segments=segments, angle=angle, radius=radius, width=width, height=height,
                      count=count)
    _write_mesh(mesh.build(g, seed)[0], name, out, force, json_out)


@command(mesh_app, "from-texture")
def mesh_from_texture(
    image: Annotated[Path, typer.Argument(help="Image with transparency")],
    method: Annotated[Method, typer.Option()] = Method["alpha-contour"],
    threshold: Annotated[float, typer.Option(min=0.001, max=0.999, help="Alpha that counts as visible")] = 0.06,
    max_triangles: Annotated[int, typer.Option(min=2, max=20000)] = 100,
    width: Annotated[float, typer.Option(min=0.01, help="Mesh width in studs")] = 4.0,
    name: Annotated[str | None, typer.Option(help="Output name; the image's name by default")] = None,
    out: MeshOut = Path("build/meshes"), force: Force = False, json_out: JsonFlag = False,
):
    """Cut a mesh to a texture's visible silhouette, so transparent pixels cost no fill rate."""
    try:
        with Image.open(image) as im:
            alpha = np.asarray(im.convert("RGBA"))[..., 3]
    except FileNotFoundError:
        raise SnowflakeError.make("SF001", f"No image at {image}") from None
    except (OSError, Image.DecompressionBombError) as err:
        raise SnowflakeError.make("SF006", f"Cannot read {image}: {err}") from None
    height = width * alpha.shape[0] / alpha.shape[1]
    if method.value == "quad":
        m, report = mesh.plane(width, height), mesh.ContourReport(1.0, 1.0)
    else:
        try:
            m, report = mesh.contour(alpha, width, height, threshold, max_triangles)
        except ValueError as err:
            raise SnowflakeError.make("SF006", f"{image}: {err}", hint="Lower --threshold") from None
    _write_mesh(m, name or image.stem, out, force, json_out, coverage=round(report.coverage, 5),
                area_ratio=round(report.area_ratio, 4))


def _settings(pairs: list[str] | None) -> dict[str, Any]:
    """NAME=VALUE pairs, with the values read like YAML."""
    import yaml

    out = {}
    for pair in pairs or []:
        name, sign, value = pair.partition("=")
        if not (sign and name.strip()):
            raise SnowflakeError.make("SF005", f"Cannot read '{pair}'", hint="Write --set NAME=VALUE, such as --set pieces=50")
        out[name.strip()] = yaml.safe_load(value)
    return out


def simulation_effect(sim: Simulation, name: str, settings: dict[str, Any], palette: dict[str, Any] | None,
                      seed: int, lifetime: float | None = None) -> dict[str, Any]:
    """An effect file that shows one simulation in the way that suits it."""
    use, look = sim.usage, copy.deepcopy(sim.look)
    colors = {**look.pop("palette", spec.Palette().model_dump(exclude_none=True)), **(palette or {})}
    checked = sim.check(settings)
    layer: dict[str, Any] = {"name": sim.name}
    place: dict[str, Any] = {"position": list(use.at)}
    if sim.kind == "flipbook":
        seconds, loop, times = lifetime or use.seconds, use.loop, 3
        rest = {k: v for k, v in settings.items() if k not in ("frames", "resolution")}
        if use.way == "billboard":
            layer |= {"type": "flipbook", "simulation": sim.name, "frames": checked["frames"],
                      "resolution": checked["resolution"], "settings": rest, "timing": {"lifetime": seconds}, "size": use.size}
        else:
            layer |= {"type": "simulation", "simulation": sim.name, "settings": settings, "lifetime": seconds, "size": use.size}
            if use.way == "wall":
                place["rotation"] = [90, 0, 0]
    else:
        take = sim.run(**checked)
        seconds, loop = lifetime or take.duration, take.loop
        times = max(1, round(4 / seconds))
        layer |= {"type": "simulation", "simulation": sim.name, "settings": settings, "lifetime": round(seconds, 4)}
    if not layer["settings"]:
        layer.pop("settings")
    if loop:
        layer["repeats"] = times
    elif use.hold and layer["type"] == "simulation":
        layer["hold"] = use.hold
        look.setdefault("animation", {"opacity": [[0, 1], [0.85, 1], [1, 0]]})
    if use.attach != "root":
        layer["attach"] = use.attach
    layer |= {"transform": place, **look}
    whole = seconds * times if loop else seconds + layer.get("hold", 0)
    return {"version": 1, "name": name, "target": "roblox", "seed": seed, "duration": round(whole, 4),
            **({"loop": True} if loop else {}), "palette": colors, "layers": [layer]}


@command(app)
def simulate(
    kind: Annotated[SimKind, typer.Argument(help="What to simulate, see `snowflake simulations`", metavar="KIND")],
    name: Annotated[str, typer.Argument(help="Name of the effect or picture")],
    settings: Annotated[list[str] | None, typer.Option("--set", "-s", help="A setting as NAME=VALUE, see `snowflake "
                                                       "simulations KIND`. Repeat it for more")] = None,
    duration: Annotated[float | None, typer.Option(min=0.05, max=10, help="Seconds for one playback")] = None,
    fps: Annotated[float, typer.Option(min=1, max=60, help="Pictures per second of a flat simulation")] = 16,
    resolution: Annotated[int, typer.Option(min=16, max=1024, help="Pixels per frame of a flat simulation")] = 256,
    turbulence: Annotated[float | None, typer.Option(min=0, max=4)] = None,
    buoyancy: Annotated[float | None, typer.Option(min=-4, max=4)] = None,
    seed: Seed = 0, palette: PaletteOpt = None,
    output: Annotated[Output | None, typer.Option(help="An effect file, one sheet of pictures, or a PNG per frame. smoke and "
                                                  "fire make a sheet unless told otherwise, all others an effect")] = None,
    out: Annotated[Path, typer.Option("--out", "-o", help="Folder for pictures")] = Path("build/simulations"),
    project: Root = Path("."), force: Force = False, json_out: JsonFlag = False,
):
    """Simulate water, cloth, breaking things, explosions and much more, and make an effect or pictures of it."""
    import yaml

    sim = sims.find(kind.value)
    given = _settings(settings)
    for key, value in (("turbulence", turbulence), ("buoyancy", buoyancy)):
        if value is not None:
            given[key] = value
    wanted = output.value if output else "flipbook" if sim.name in ("smoke", "fire") else "effect"
    if wanted == "effect":
        data = simulation_effect(sim, name, given, parse_palette(palette) if palette else None, seed, duration)
        path = _write_effect(yaml.safe_dump(data, sort_keys=False, default_flow_style=None, allow_unicode=True, width=110),
                             name, project, force)
        if json_out:
            return emit({"status": "success", "effect": name, "simulation": sim.name, "path": str(path),
                         "duration": data["duration"], "loop": data.get("loop", False)})
        return say(f"Created {path}\nNext: snowflake render {name}")
    if sim.kind != "flipbook":
        raise SnowflakeError.make("SF005", f"'{sim.name}' is not flat, so it cannot be saved as pictures",
                                  hint="Leave out --output to make an effect file")
    frames = given.pop("frames", None) or round((duration or (1.0 if sim.name in ("smoke", "fire") else sim.usage.seconds)) * fps)
    if not 2 <= frames <= 64:
        raise SnowflakeError.make("SF005", f"{frames} frames; use 2 to 64", hint="Change --duration or --fps")
    resolution = given.pop("resolution", resolution)
    cols, rows, size = simulation.sheet_layout(frames, resolution)
    if wanted == "frames":
        size = resolution
    i, a = sim.run(**sim.check({"seed": seed, **given, "frames": frames, "resolution": size}))
    colors = parse_palette(palette)
    if not palette:
        colors |= sim.look.get("palette", {}) if sim.name not in ("smoke", "fire") else {}
    tones = np.stack([textures.to_rgba(textures.ramp(x, colors), y) for x, y in zip(i, a)])
    warnings = []
    if wanted == "flipbook":
        paths = [out / f"{name}.png"]
        write_file(paths[0], png_bytes(simulation.pack(tones, cols, rows)), force)
        if size < resolution:
            warnings.append(Diagnostic("SF204", "warning", f"Frames are {size}px instead of {resolution}px, so that the "
                                       "sheet stays within 1024px"))
    else:
        paths = [out / name / f"{k:03d}.png" for k in range(frames)]
        for p, frame in zip(paths, tones):
            write_file(p, png_bytes(frame), force)
    if json_out:
        return emit({"status": "success", "paths": [str(p) for p in paths], "frames": frames, "frame_size": size,
                     "grid": [cols, rows], "warnings": [d.to_dict() for d in warnings]})
    say(f"Wrote {paths[0] if len(paths) == 1 else out / name} ({frames} frames of {size}px"
        + (f" in a {cols}x{rows} grid)" if len(paths) == 1 else ")"))
    for d in warnings:
        say(describe(d))


KINDS = {"mesh": "Changing shapes", "pieces": "Moving pieces", "points": "Moving sprites", "flipbook": "Flat pictures"}


@command(app)
def simulations(name: Annotated[str | None, typer.Argument(help="Show the settings of this one")] = None,
                json_out: JsonFlag = False):
    """List everything that can be simulated, or the settings of one simulation."""
    if name:
        sim = sims.find(name)
        settings = sim.describe()
        if json_out:
            return emit({"status": "success", "simulation": name, "kind": sim.kind, "about": sim.about, "settings": settings})
        say(f"{name}: {sim.about}")
        if sim.run.__doc__:
            say(inspect_module.cleandoc(sim.run.__doc__))
        say()
        for key, what in settings.items():
            low, high = what.get("range", (None, None))
            note = ", ".join(map(str, what["choices"])) if "choices" in what else f"{low:g} to {high:g}" if low is not None else ""
            say(f"  {key:<12} {json.dumps(what['default']):<18} {note}".rstrip())
        return say(f"\nExample: snowflake simulate {name} my_{name}")
    if json_out:
        return emit({"status": "success", "simulations": {n: {"kind": s.kind, "about": s.about} for n, s in SIMULATIONS.items()}})
    for kind, title in KINDS.items():
        say(f"{title}")
        for n, sim in SIMULATIONS.items():
            if sim.kind == kind:
                say(f"  {n:<16}{sim.about}")
    say("\nNext: snowflake simulations NAME, then snowflake simulate NAME my_effect")


# --- Building ---


@command(app)
def bake(
    name: EffectName, target: Annotated[Target, typer.Option()] = Target.roblox, quality: QualityOpt = Quality.high,
    project: Root = Path("."), out: Annotated[Path | None, typer.Option("--out", "-o",
                                                                           help="Default: build/<effect>")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Compile and report, but write nothing")] = False,
    strict: Annotated[bool, typer.Option("--strict", help="Treat warnings as errors")] = False,
    device: Annotated[str, typer.Option(help="cpu, gpu (CUDA), or auto with CPU fallback")] = "cpu",
    published: Published = False, owner: Owner = None, no_cache: NoCache = False, json_out: JsonFlag = False,
):
    """Compile an entire effect into textures, meshes, Luau and a Roblox package."""
    from . import accelerator

    if not json_out:
        say("Compiling effect...")
    result, backend, fallback = accelerator.bake(
        device, lambda: compile_named(name, project, quality, no_cache, published=published, owner=owner)
    )
    if device != "cpu" and not json_out:
        say(f"Compute: {backend}" + (f" (CUDA unavailable: {fallback})" if fallback else ""))
    failed = bool(result.errors or (strict and result.warnings))
    folder = files.inside(out or project / "build" / result.effect.name)
    if not failed and not dry_run:
        result.write(folder)
    if json_out:
        info = payload(result, output=None if failed or dry_run else str(folder),
                       build_seconds=round(result.seconds, 3), cache_hits=result.cache.hits)
        if device != "cpu":
            info.update(device=backend, fallback=fallback)
        if failed:
            info["status"] = "error"
        emit(info)
    else:
        say("Build failed" if failed else "Dry run successful, nothing written" if dry_run else "✓ Build successful")
        print_stats(result)
        if not failed and not dry_run:
            say(f"\nBuilt in {result.seconds:.1f}s: {folder}")
            say(f"  {result.effect.name}.preview.rbxlx  open in Roblox Studio, press Play, then "
                f"{result.effect.preview.trigger}")
            say(f"  {result.effect.name}.rbxmx  insert into your own game")
    if failed:
        raise typer.Exit(1)


@command(app)
def validate(name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
             strict: Annotated[bool, typer.Option("--strict", help="Treat warnings as errors")] = False,
             json_out: JsonFlag = False):
    """Check an effect against the schema, Roblox's limits and its own budget."""
    result = compile_named(name, project, quality)
    failed = bool(result.errors or (strict and result.warnings))
    if json_out:
        emit(payload(result) | {"status": "error" if failed else "success"})
    else:
        for d in result.diagnostics:
            say(describe(d))
        say(f"{result.effect.name}: {'invalid' if failed else 'valid'}, {len(result.warnings)} warnings")
    if failed:
        raise typer.Exit(1)


@command(app)
def inspect(name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
            format: Annotated[Format, typer.Option(help="Output format")] = Format.text, json_out: JsonFlag = False):
    """Show what an effect compiles to: assets, costs and the choices the compiler made."""
    result = compile_named(name, project, quality)
    if json_out or format.value == "json":
        details = result.manifest()
        return emit(payload(result, textures=details["textures"], meshes=details["meshes"]))
    say(f"{result.effect.name} ({result.build.quality} quality, {result.effect.duration:g}s)")
    print_stats(result)
    say("\nTextures")
    for k, t in result.build.textures.items():
        h, w = t.rgba.shape[:2]
        say(f"  {k:<22}{w}x{h}" + (f", {t.frames} frames" if t.frames > 1 else ""))
    say("\nMeshes")
    for k, m in result.build.meshes.items():
        say(f"  {k:<22}{m.mesh.triangles} triangles")
    if result.build.decisions:
        say("\nCompiler choices")
        for d in result.build.decisions:
            say(f"  {d['layer']:<22}{d['choice']}: {d['reason']}")


@command(app, "render")
def render_command(
    name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
    camera: Annotated[Camera | None, typer.Option(help="Default: the effect's preview camera")] = None,
    at: Annotated[float | None, typer.Option(min=0, help="Render one frame at this time in seconds")] = None,
    fps: Annotated[int, typer.Option(min=1, max=50)] = 20,
    gif: Annotated[bool, typer.Option("--gif/--no-gif", help="Also write an animation")] = True,
    video: Annotated[bool, typer.Option("--video", help="Write an MP4 with 720 lines and its designed sounds; needs ffmpeg, takes minutes")] = False,
    jobs: Annotated[int | None, typer.Option(min=1, help="With --video: how many processes draw. Fewer need less memory")] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", help="Default: build/<effect>/render")] = None,
    json_out: JsonFlag = False,
):
    """Draw an effect without Studio. The look approximates Roblox; timing and motion are the same."""
    result = compile_named(name, project, quality)
    folder = files.inside(out or project / "build" / result.effect.name / "render")
    folder.mkdir(parents=True, exist_ok=True)
    view = camera.value if camera else None
    framing = result.effect.preview.framing
    sizes = {}
    if framing and view is None:
        width, height = render.FRAMING[framing][3]
        sizes = {"width": width, "height": height}
    paths = []
    if at is not None:
        paths.append(folder / f"frame_{at:.2f}.png")
        render.Renderer(result.build, camera=view, **(sizes or {"width": 960, "height": 540})).frame(at).save(paths[-1])
    elif video:
        if not shutil.which("ffmpeg"):
            raise SnowflakeError.make("SF005", "--video needs ffmpeg", hint="Install it from ffmpeg.org, or leave out --video")
        paths.append(folder / f"{result.effect.name}.mp4")
        # A framed effect keeps its shape, with 720 pixels on the short side.
        scale = 720 / min(sizes.values()) if sizes else 1
        track = None
        if result.build.score:
            track = folder / f"{result.effect.name}.wav"
            track.write_bytes(sounds.wav(sounds.soundtrack(result.build.score, result.cache)))
        render.video(result.build, paths[-1], fps, camera=view, jobs=jobs, sound=track,
                     **{k: round(v * scale) for k, v in sizes.items()})
    else:
        paths.append(folder / "contact_sheet.png")
        render.contact_sheet(result.build, camera=view, **sizes).save(paths[-1])
        if gif:
            paths.append(folder / "animation.gif")
            frames = render.animation(result.build, fps, camera=view, **sizes)
            frames[0].save(paths[-1], save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0)
    if json_out:
        return emit({"status": "success", "effect": result.effect.name, "paths": [str(p) for p in paths]})
    for p in paths:
        say(f"Wrote {p}")


@command(app)
def export(name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
           out: Annotated[Path | None, typer.Option("--out", "-o", help="Default: <effect>.rbxmx")] = None,
           published: Published = False, owner: Owner = None, force: Force = False, json_out: JsonFlag = False):
    """Export an effect as a single .rbxmx model for your own game."""
    result = compile_named(name, project, quality, published=published, owner=owner)
    if result.errors:
        raise SnowflakeError(*result.errors)
    path = out or Path(f"{result.effect.name}.rbxmx")
    write_file(path, result.files[f"{result.effect.name}.rbxmx"], force)
    if json_out:
        return emit(payload(result, path=str(path)))
    say(f"Wrote {path} ({size_text(path.stat().st_size)})")
    for d in [*result.warnings, *result.notes]:
        say(describe(d))


# --- Sounds ---


def _only_sounds(name: str, project: Path) -> tuple[spec.Effect, compiler.Build]:
    """The effect, and a build of nothing but its designed sounds, which takes no pictures and little time."""
    effect = files.load_effect(files.find_effect(name, project))
    layers = [layer for layer in effect.layers if layer.type == "sound" and layer.designed and layer.enabled]
    if not layers:
        raise SnowflakeError.make("SF702", f"'{effect.name}' has no sound layer with a design or recipe",
                                  hint="See `snowflake sound list`")
    return effect, compiler.compile_effect(effect.model_copy(update={"layers": layers}))


def _write_soundtrack(build: compiler.Build, project: Path, out: Path | None = None) -> Path:
    name = build.effect.name
    path = out or project / "build" / name / "sound" / f"{name}_soundtrack.wav"
    write_file(path, sounds.wav(sounds.soundtrack(build.score, cache_for(project, False))), True)
    return path


@command(sound_app, "list")
def sound_list(json_out: JsonFlag = False):
    """List the generators and the ready-made designs."""
    made = {g.name: {"summary": g.summary, "seconds": g.seconds, "pitch": g.pitch} for g in sounds.GENERATORS.values()}
    ready = {k: {"summary": text, "parts": [p["generator"] for p in parts]} for k, (text, parts) in sounds.DESIGNS.items()}
    if json_out:
        return emit({"status": "success", "generators": made, "designs": ready, "stock": spec.SOUNDS})
    say("Generators (recipe: [{ generator: <name> }])")
    for k, g in made.items():
        say(f"  {k:<14}{g['summary']}. {g['seconds']:g}s, {g['pitch']:g} Hz")
    say("\nDesigns (design: <name>)")
    for k, d in ready.items():
        say(f"  {k:<14}{d['summary']} ({', '.join(d['parts'])})")


@command(sound_app, "render")
def sound_render(name: Annotated[str, typer.Argument(help="An effect, a design or a generator")], project: Root = Path("."),
                 seed: Seed = 0, out: Annotated[Path | None, typer.Option("--out", "-o")] = None, json_out: JsonFlag = False):
    """Write a WAV: the soundtrack of an effect, or one design or generator to listen to."""
    if name in sounds.GENERATORS or name in sounds.DESIGNS:
        path = out or project / "build" / "sounds" / f"{name}.wav"
        write_file(path, sounds.wav(sounds.sample(name, seed)), True)
    else:
        path = _write_soundtrack(_only_sounds(name, project)[1], project, out)
    if json_out:
        return emit({"status": "success", "sound": name, "path": str(path)})
    say(f"Wrote {path}")


@command(sound_app, "check")
def sound_check(name: EffectName, project: Root = Path("."), json_out: JsonFlag = False):
    """Measure a soundtrack: level, loudness, broken samples, and whether each hit falls together with the picture."""
    effect, build = _only_sounds(name, project)
    score = build.score
    track = sounds.soundtrack(score, cache_for(project, False))
    starts = [layer.timing.start if hasattr(layer, "timing") else layer.start for layer in effect.layers
              if layer.enabled and layer.type not in ("sound", "camera", "world", "effect")]
    seen = sorted({round(sounds.real_time(score["stops"], t), 3) for t in starts})
    hits = []
    for layer in score["layers"]:
        for moment in layer["hits"]:
            at = sounds.real_time(score["stops"], moment)
            heard = sounds.onset(track, at)
            near = min(seen, key=lambda t: abs(t - at), default=None)
            hits.append({"name": layer["name"], "hit": round(at, 3), "heard": None if heard is None else round(heard, 3),
                         "nearest_visual": near, "visual_offset": None if near is None else round(at - near, 3)})
    numbers = sounds.measure(track)
    problems = []
    if numbers["true_peak_db"] > -0.1:
        problems.append("The true peak is close to full scale and may distort")
    if numbers["clipped_samples"]:
        problems.append(f"{numbers['clipped_samples']} samples are clipped")
    if numbers["dc_offset"] > 0.002:
        problems.append("The waveform is not centered")
    if json_out:
        return emit({"status": "success", "effect": effect.name, **numbers, "hits": hits, "problems": problems})
    for k, v in numbers.items():
        say(f"  {k:<24}{v}")
    say(f"\n  {'sound':<20}{'hit':>8}{'heard':>8}{'nearest picture':>17}")
    for h in hits:
        say(f"  {h['name']:<20}{h['hit']:>8}{h['heard'] if h['heard'] is not None else '-':>8}{h['nearest_visual'] or '-':>17}")
    for p in problems or ["No problems found"]:
        say(p)


@command(sound_app, "link")
def sound_link(name: EffectName, asset: Annotated[str, typer.Argument(help="Asset id of the imported WAV")],
               project: Root = Path("."), json_out: JsonFlag = False):
    """Remember the asset id of an imported soundtrack, so that the game plays it."""
    match = re.fullmatch(r"(?:rbxassetid://)?(\d+)", asset.strip())
    if not match:
        raise SnowflakeError.make("SF005", f"'{asset}' is not an asset id", hint="Copy it in Studio's Asset Manager")
    effect, build = _only_sounds(name, project)
    assets.AssetStore(project).add_sound(build, int(match[1]))
    if json_out:
        return emit({"status": "success", "effect": effect.name, "asset": f"rbxassetid://{match[1]}"})
    say(f"{effect.name} now plays rbxassetid://{match[1]}. Change its sounds, and it needs a new import.")


# --- Materials ---


@command(material_app, "list")
def material_list(project: Root = Path("."), json_out: JsonFlag = False):
    """List the materials of the project and the built-in ones."""
    items = {}
    for folder in (MATERIALS, project / "materials"):
        for name in files.names(folder, ".mat.yaml"):
            items[name] = files.load_material(folder / f"{name}.mat.yaml").description or ""
    if json_out:
        return emit({"status": "success", "materials": items})
    for name, text in items.items():
        say(f"{name:<14}{text}")


@command(material_app, "new")
def material_new(name: Annotated[str, typer.Argument(help="Name of the material")],
                 source: Annotated[str, typer.Option("--from", help="See `snowflake material list`")] = "plasma",
                 project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Copy a material into the project, to change it."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
        raise SnowflakeError.make("SF005", f"'{name}' is not a usable name", hint="Use letters, digits and underscores")
    path = project / "materials" / f"{name}.mat.yaml"
    write_file(path, files.find_material(source, project / "effects").read_bytes(), force)
    if json_out:
        return emit({"status": "success", "material": name, "path": str(path)})
    say(f"Created {path}\nUse it in an effect: texture: {{ material: {name} }}\nNext: snowflake material render {name}")


@command(material_app, "render")
def material_render(name: Annotated[str, typer.Argument(help="Name of the material")], palette: PaletteOpt = None,
                    size: Annotated[int, typer.Option(min=16, max=1024)] = 512, seed: Seed = 0,
                    project: Root = Path("."),
                    out: Annotated[Path | None, typer.Option("--out", "-o", help="Default: build/materials/<name>")] = None,
                    json_out: JsonFlag = False):
    """Draw a material: its color, normal, roughness and metalness maps, and how it looks on a sphere."""
    look = files.load_material(files.find_material(name, project / "effects"))
    colors = parse_palette(palette)
    effect = spec.parse_effect({
        "version": 1, "name": "material", "seed": seed, "duration": 1, "palette": colors, "layers": [
            {"name": name, "type": "mesh", "geometry": {"shape": "plane"}, "texture": {
                "material": look.model_dump(), "resolution": size, "mask": "none"}, "representation": "mesh"}]})
    build = compiler.compile_effect(effect, "high", cache_for(project, False))
    ir, folder = build.layers[0], out or project / "build" / "materials" / name
    maps = {"color": ir["texture"], **ir.get("maps", {})}
    pictures = {kind: build.textures[tid].rgba for kind, tid in maps.items()}
    paths = {}
    for kind, rgba in {**pictures, "preview": material.sphere(pictures)}.items():
        path = folder / f"{name}_{kind}.png"
        write_file(path, png_bytes(rgba), True)
        paths[kind] = str(path)
    if json_out:
        return emit({"status": "success", "material": name, "paths": paths})
    for path in paths.values():
        say(f"Wrote {path}")


# --- Curves ---


@command(app)
def animate(preset: Annotated[str | None, typer.Argument(help="Name of a curve; leave it out to see all")] = None,
            low: Annotated[float, typer.Option(help="Value at the bottom of the curve")] = 0.0,
            high: Annotated[float, typer.Option(help="Value at the top of the curve")] = 1.0,
            count: Annotated[int, typer.Option(min=1, max=16, help="How often it repeats, swings or bounces")] = 3,
            seed: Seed = 0, keys: Annotated[bool, typer.Option("--keys", help="Print the keyframes themselves")] = False,
            json_out: JsonFlag = False):
    """Generate a ready-made curve for the opacity, scale, spin or sweep of a layer."""
    if preset is None:
        shapes = {name: curves.preset(name, count=count, seed=seed) for name in curves.PRESETS}
        if json_out:
            return emit({"status": "success", "presets": {k: v[0] for k, v in curves.PRESETS.items()}})
        for name, track in shapes.items():
            say(f"{name:<10}{curves.sparkline(track)}  {curves.PRESETS[name][0]}")
        return say("\nUse one in an effect: opacity: { preset: pulse, low: 0.5, high: 1, count: 2 }")
    if preset not in curves.PRESETS:
        raise SnowflakeError.make("SF005", f"No curve named '{preset}'", hint=f"Use {', '.join(curves.PRESETS)}")
    track = curves.preset(preset, low, high, count, seed)
    short = f"{{ preset: {preset}, low: {low:g}, high: {high:g}, count: {count}" + (f", seed: {seed} }}" if seed else " }")
    if json_out:
        return emit({"status": "success", "preset": preset, "yaml": short, "keyframes": track})
    say(curves.sparkline(track))
    say(json.dumps(track) if keys else short)


# --- Several effects in one ---


def parse_part(text: str) -> dict[str, Any]:
    """NAME[@SECONDS][:X,Y,Z][*SCALE], such as fire_burst@0.4:0,0,-6*1.5"""
    found = re.fullmatch(r"([A-Za-z]\w*)(?:@([\d.]+))?(?::([-\d.]+),([-\d.]+),([-\d.]+))?(?:\*([\d.]+))?", text)
    try:
        name, start, x, y, z, scale = found.groups()
        part: dict[str, Any] = {"name": name, "type": "effect", "effect": name, "start": float(start or 0)}
        if x is not None:
            part["transform"] = {"position": [float(x), float(y), float(z)]}
        if scale:
            part["scale"] = float(scale)
    except (AttributeError, ValueError):
        raise SnowflakeError.make("SF005", f"Cannot read '{text}'",
                                  hint="Write NAME@SECONDS:X,Y,Z*SCALE, such as fire_burst@0.4:0,0,-6*1.5") from None
    return part


@command(app)
def compose(name: Annotated[str, typer.Argument(help="Name of the new effect")],
            parts: Annotated[list[str], typer.Argument(help="Effects to join, each NAME[@SECONDS][:X,Y,Z][*SCALE]")],
            project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Join several effects into one, each at its own time, place and size."""
    import yaml

    layers, end, taken = [], 0.0, {}
    for text in parts:
        part = parse_part(text)
        path = files.find_part(part["effect"], project / "effects")
        end = max(end, part["start"] + files.load_effect(path).duration)
        taken[part["name"]] = taken.get(part["name"], 0) + 1
        if taken[part["name"]] > 1:
            part["name"] += f"_{taken[part['name']]}"
        layers.append(part)
    data = {"version": 1, "name": name, "target": "roblox", "duration": round(end, 4), "layers": layers}
    path = _write_effect(yaml.safe_dump(data, sort_keys=False, default_flow_style=None, allow_unicode=True), name,
                         project, force)
    try:
        files.load_effect(path)
    except SnowflakeError:
        path.unlink()
        raise
    if json_out:
        return emit({"status": "success", "effect": name, "path": str(path), "duration": data["duration"]})
    say(f"Created {path}\nNext: snowflake render {name}")


# --- Auras ---


@command(aura_app, "styles")
def aura_styles(json_out: JsonFlag = False):
    """List the aura styles."""
    items = {name: files.load_effect(AURAS / f"{name}.sfx.yaml").description for name in files.names(AURAS)}
    if json_out:
        return emit({"status": "success", "styles": items})
    for name, text in items.items():
        say(f"{name:<14}{text}")


def shades(color: str) -> dict[str, str]:
    """A whole palette from one color."""
    return {"primary": color.upper(), "secondary": mix(color, 255, 0.55), "core": mix(color, 255, 0.92),
            "shadow": mix(color, 0, 0.7)}


@command(aura_app, "parts")
def aura_parts(json_out: JsonFlag = False):
    """List the parts that `aura new --with` puts together."""
    items = {name: files.load_effect(AURA_PARTS / f"{name}.sfx.yaml").description for name in files.names(AURA_PARTS)}
    if json_out:
        return emit({"status": "success", "parts": items})
    for name, text in items.items():
        say(f"{name:<14}{text}")


DARK_PARTS = {"smoke", "ground_smoke"}  # in the aura's own bright color, smoke would look like fog
OWN_COLOR = {"ink"}


def _part_line(name: str) -> str:
    recolor = "" if name in OWN_COLOR else ", recolor: dark" if name in DARK_PARTS else ", recolor: true"
    return f"  - {{ name: {name}, type: effect, effect: {name}{recolor} }}\n"


def _assembled(text: str, add: list[str], drop: list[str], known: list[str]) -> str:
    """An aura file with parts added at the end of its layers and layers taken out."""
    head, body = text.split("layers:\n", 1)
    end = re.search(r"^\S", body, re.MULTILINE)
    body, tail = (body[:end.start()], body[end.start():]) if end else (body, "")
    blocks = [b.rstrip() + "\n" for b in re.split(r"^(?=  - )", body, flags=re.MULTILINE) if b.strip()]
    found = {re.search(r"name: (\w+)", b)[1]: b for b in blocks}
    for name in add:
        if name not in known:
            raise SnowflakeError.make("SF005", f"No aura part named '{name}'", hint=f"Use {', '.join(known)}")
        found.setdefault(name, _part_line(name))
    for name in drop:
        if name not in found:
            raise SnowflakeError.make("SF005", f"No layer named '{name}' to leave out", hint=f"Layers: {', '.join(found)}")
        del found[name]
    if not found:
        raise SnowflakeError.make("SF005", "An aura needs at least one layer")
    return f"{head}layers:\n{''.join(found.values())}\n{tail}"


def _aura_source(name: str, style: str | None, with_parts: str | None, without: str | None) -> tuple[str, list[str]]:
    add, drop = ([x.strip() for x in (text or "").split(",") if x.strip()] for text in (with_parts, without))
    known = files.names(AURA_PARTS)
    if add and not style:
        colors = files.load_effect(files.find_part(add[0], AURA_PARTS)).palette if add[0] in known else spec.Palette()
        text = (f"version: 1\nname: {name}\ntarget: roblox\nseed: 1\nduration: 2.0\nloop: true\n\npalette:\n"
                + "".join(f'  {k}: "{v}"\n' for k, v in colors.model_dump().items() if v)
                + "\nlayers:\n\npreview:\n  trigger: F\n  camera: third_person\n")
    else:
        text = _template_text(AURAS, style or "flame", "aura style")
    if add or drop:
        text = _assembled(text, add, drop, known)
    return text, add


@command(aura_app, "breakdown")
def aura_breakdown(
    name: Annotated[str, typer.Argument(help="Name for the proposed aura; void_resonance uses Abyssal Cosmic")],
    style: Annotated[str | None, typer.Option("--style", "-s", help="A built-in aura style or abyssal_cosmic")] = None,
    with_parts: Annotated[str | None, typer.Option("--with", help="Comma-separated reusable aura parts")] = None,
    without: Annotated[str | None, typer.Option(help="Comma-separated layers to leave out of a reusable style")] = None,
    quality: Annotated[AuraQuality, typer.Option(help="Choose planning targets for the asset budget")] = AuraQuality.standard,
    project: Root = Path("."), json_out: JsonFlag = False,
):
    """Print a design breakdown before generating assets or starting Studio."""
    import yaml

    try:
        TypeAdapter(spec.Name).validate_python(name)
    except ValidationError as err:
        raise SnowflakeError.make("SF005", err.errors()[0]["msg"].removeprefix("Value error, "), "name") from None

    if style == "abyssal_cosmic" or (name == "void_resonance" and not any((style, with_parts, without))):
        if with_parts or without:
            raise SnowflakeError.make("SF005", "Use --with or --without with a reusable style or part selection")
        plan = aura.abyssal_cosmic()
    else:
        if not style and not (with_parts or "").replace(",", "").strip():
            raise SnowflakeError.make("SF005", "Choose an aura style or parts for the breakdown",
                                      hint="Use --style from `snowflake aura styles`, or --with from `snowflake aura parts`")
        text, _ = _aura_source(name, style, with_parts, without)
        effect = spec.parse_effect({**yaml.safe_load(text), "name": name}, name)
        plan = aura.from_effect(effect, project)
        plan["style"] = style
    result = aura.breakdown(name, quality.value, plan)
    if json_out:
        return emit({"status": "success", **result})
    say(yaml.safe_dump(result, sort_keys=False).rstrip())


@command(aura_app, "new")
def aura_new(name: Annotated[str, typer.Argument(help="Name of the aura")],
             style: Annotated[str | None, typer.Option("--style", "-s", help="See `snowflake aura styles`; flame when "
                                                       "neither a style nor parts are given")] = None,
             with_parts: Annotated[str | None, typer.Option("--with", help="Parts separated by commas, see `snowflake "
                                   "aura parts`. Without a style, the aura has these parts and nothing else")] = None,
             without: Annotated[str | None, typer.Option(help="Layers of the style to leave out, separated by commas")] = None,
             color: Annotated[str | None, typer.Option(help="One hex color; the other shades follow from it")] = None,
             palette: PaletteOpt = None, project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Create an aura from a style, from parts or from both, in any color."""
    text, add = _aura_source(name, style, with_parts, without)
    if color and palette:
        raise SnowflakeError.make("SF005", "Use either --color or --palette, not both")
    if color or palette:
        colors = parse_palette(color or palette)
        if color:
            colors = shades(colors["primary"])
        block = "".join(f'  {k}: "{v}"\n' for k, v in colors.items() if v)
        text = re.sub(r"^palette:\n(?:  .*\n)+", f"palette:\n{block}", text, count=1, flags=re.MULTILINE)
        text = re.sub(r"^    palette: .*\n", "", text, flags=re.MULTILINE)
        # A tint in a style darkens one layer, so make it from the new color.
        text = re.sub(r"^    color: .*$", f'    color: "{mix(colors["primary"], 0, 0.5)}"', text, flags=re.MULTILINE)
    path = _write_effect(text, name, project, force)
    if json_out:
        return emit({"status": "success", "effect": name, "style": style, "parts": add, "path": str(path)})
    say(f"Created {path}\nNext: snowflake preview {name}")


@command(aura_app, "export")
def aura_export(names: Annotated[list[str], typer.Argument(help="Auras to put in the package")],
                quality: QualityOpt = Quality.high, project: Root = Path("."),
                out: Annotated[Path, typer.Option("--out", "-o")] = Path("auras.rbxmx"),
                published: Published = False, owner: Owner = None, force: Force = False, json_out: JsonFlag = False):
    """Export auras as one .rbxmx, with the script that puts them on characters."""
    results = [compile_named(name, project, quality, published=published, owner=owner) for name in names]
    for result in results:
        if result.errors:
            raise SnowflakeError(*result.errors)
        if not result.effect.loop:
            raise SnowflakeError.make("SF005", f"'{result.effect.name}' does not loop, so it cannot be worn",
                                      path="loop", hint="Set loop: true in the effect")
    made = [result.effect.name for result in results]
    if len({*made, "Wear"}) != len(made) + 1:
        raise SnowflakeError.make("SF005", "Every aura in a package needs its own name")
    write_file(out, roblox.aura_file([result.module for result in results]).encode(), force)
    if json_out:
        return emit({"status": "success", "auras": made, "path": str(out), "bytes": out.stat().st_size})
    say(f"Wrote {out} ({size_text(out.stat().st_size)})\n"
        "Put it in ReplicatedStorage. Then, in a server script:\n"
        f'  player:SetAttribute("Aura", "{made[0]}")')


# --- Studio ---


def _studio_from_registry() -> Path | None:
    """The program that Windows starts for roblox-studio: links, wherever Studio is installed."""
    try:
        import winreg

        command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"roblox-studio\shell\open\command")
    except (ImportError, OSError):
        return None
    exe = command.split('"')[1] if command.count('"') >= 2 else command.split(" %")[0]
    # The link may point at a launcher, so only trust it when it names Studio itself.
    path = Path(exe.strip())
    return path if path.name.lower().startswith("robloxstudio") and path.is_file() else None


def studio_path() -> Path | None:
    if platform.system() == "Windows":
        # Per-user installs live in LOCALAPPDATA, installs for all users in one of the Program Files folders.
        found = []
        for variable in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMW6432", "PROGRAMFILES(X86)"):
            if base := os.environ.get(variable):
                for pattern in ("RobloxStudioBeta.exe", "*/RobloxStudioBeta.exe", "Versions/*/RobloxStudioBeta.exe"):
                    found += Path(base, "Roblox").glob(pattern)
        return max(found, key=lambda p: p.stat().st_mtime) if found else _studio_from_registry()
    mac = Path("/Applications/RobloxStudio.app")
    return mac if mac.exists() else None


def blender_path() -> Path | None:
    """Blender from $BLENDER, PATH, or the folders its installers use."""
    if custom := os.environ.get("BLENDER"):
        return Path(custom) if Path(custom).is_file() else None
    if found := shutil.which("blender"):
        return Path(found)
    if platform.system() == "Windows":
        installed = [p for variable in ("PROGRAMFILES", "PROGRAMW6432") if (base := os.environ.get(variable))
                     for p in Path(base, "Blender Foundation").glob("Blender */blender.exe")]
        return max(installed, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)], default=None)
    mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    return mac if mac.is_file() else None


def open_place(path: Path) -> bool:
    try:
        if platform.system() == "Windows":
            os.startfile(path.resolve())  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.run(["open", str(path.resolve())], check=True)
        else:
            return False
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def watch_loop(name: str, root: Path, rebuild) -> None:
    path = files.find_effect(name, root)

    def changed() -> list[int]:
        return [p.stat().st_mtime_ns for p in sources]

    def read() -> list[Path]:
        try:
            return files.load_with_sources(path)[1]  # also the materials and effects that it uses
        except SnowflakeError:
            return [path]

    sources = read()
    seen = changed()
    say(f"Watching {path}. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.3)
            try:
                now = changed()
            except OSError:
                continue  # editors may replace the file while saving
            if now == seen:
                continue
            sources = [*{*sources, *read()}]
            seen = changed()
            try:
                rebuild()
            except SnowflakeError as err:
                for d in err.diagnostics:
                    say(describe(d))
    except KeyboardInterrupt:
        say("Stopped.")


@command(app)
def preview(
    name: EffectName, key: Annotated[str | None, typer.Option(help="Key that plays the effect")] = None,
    quality: QualityOpt = Quality.high, project: Root = Path("."),
    open_studio: Annotated[bool, typer.Option("--open/--no-open", help="Open the place in Roblox Studio")] = True,
    watch: Annotated[bool, typer.Option("--watch", help="Rebuild when the effect file changes; with --live, also "
                                          "replace it in the running playtest")] = False,
    live: Annotated[bool, typer.Option("--live", help="Play it in the place that is already open in Studio")] = False,
    place: Annotated[str | None, typer.Option("--studio", help="With --live: part of the open place's name, or its "
                                              "place id")] = None,
    restart: Annotated[bool, typer.Option("--restart", help="With --live: stop a running playtest first")] = False,
    remove: Annotated[bool, typer.Option("--remove", help="With --live: take the effect and its preview script out "
                                         "of the place again")] = False,
    shots: Annotated[int, typer.Option(min=0, max=12, help="With --live: how many screenshots to take")] = 4,
    published: Published = False, json_out: JsonFlag = False,
):
    """Preview an effect in Roblox Studio: in a separate place, or with --live in the one that is open."""
    if live:
        if watch and (json_out or remove):
            raise SnowflakeError.make("SF005", "--watch cannot be combined with --json or --remove")
        if watch and published:
            raise SnowflakeError.make("SF005", "--watch cannot be combined with --published",
                                      hint="Changes are not uploaded yet, so watch the normal version")
        return _preview_live(name, project, quality, key, place, restart, remove, shots, published, watch, json_out)
    if place or restart or remove:
        raise SnowflakeError.make("SF005", "--studio, --restart and --remove need --live")
    if watch and json_out:
        raise SnowflakeError.make("SF005", "--watch and --json cannot be combined")

    def build() -> tuple[Result, Path]:
        result = compile_named(name, project, quality, key=key, published=published)
        folder = project / "build" / result.effect.name
        result.write(folder)
        return result, folder / f"{result.effect.name}.preview.rbxlx"

    result, path = build()
    opened = open_studio and open_place(path)
    trigger = result.effect.preview.trigger
    if json_out:
        return emit(payload(result, place=str(path), opened=opened, trigger=trigger))
    say(f"Preview place: {path}")
    say("Opening Roblox Studio..." if opened else "Open this file in Roblox Studio.")
    say(f"Press Play, then: {trigger} play, R reset, G slow motion")
    if watch:
        def rebuild():
            build()
            say("Rebuilt. Studio does not reload an open place, so reopen the file to see the change.")

        watch_loop(name, project, rebuild)


def _preview_live(name, project, quality, key, place, restart, remove, shots, published, watch, json_out) -> None:
    owner = None
    result = None if remove or published else compile_named(name, project, quality, key=key)
    if result and result.errors:
        raise SnowflakeError(*result.errors)
    effect = result.effect if result else files.load_effect(files.find_effect(name, project))
    with studio.StudioClient() as client:
        target = client.choose(place)
        title = str(target.get("name"))
        if target.get("mode") != "Edit":
            if not restart:
                raise SnowflakeError.make("SF505", f"A playtest is running in {title}",
                                          hint="Stop it, or pass --restart")
            client.call("start_stop_play", is_start=False)
        if published and not remove:
            # Uploads only work in games of the same owner, so use the open place's.
            owner = studio.owner(client)
            result = compile_named(name, project, quality, key=key, owner=owner)
        if not result:
            studio.remove(client, effect.name)
            if json_out:
                return emit({"status": "success", "effect": effect.name, "place": title, "removed": True})
            return say(f"Removed {effect.name} from {title}")
        if not json_out:
            say(f"Sending {effect.name} to {title}...")
        studio.install(client, result.module, roblox.preview_script(result.build))
        studio.start(client)
        times = [effect.duration * (i + 0.5) / shots for i in range(shots)]
        paths = studio.capture(client, times, effect.preview.camera,
                               files.inside(project / "build" / effect.name / "studio"),
                               effect.duration if effect.loop else 0) if shots else []
        if watch:
            for p in paths:
                say(f"  Screenshot {p}")
            say(f"✓ Playing in {title}. Save the effect file to see the change; {effect.preview.trigger} plays it again.")
            live = studio.LiveUpdate(client, effect.name, result.pixels)

            def rebuild():
                fresh = compile_named(name, project, quality, key=key, owner=owner)
                if fresh.errors:
                    raise SnowflakeError(*fresh.errors)
                started = time.perf_counter()
                playing = client.mode() != "Edit"
                if playing:
                    sent = live.push(fresh.data, fresh.pixels)
                    say(f"✓ Updated in {fresh.seconds + time.perf_counter() - started:.1f}s "
                        f"({sent} of {len(fresh.build.textures)} textures sent)")
                # Also keep the place itself up to date, for the next playtest.
                studio.install(client, fresh.module, roblox.preview_script(fresh.build))
                if not playing:
                    say("✓ Updated the place. Press Play to see it.")
                for d in fresh.warnings:
                    say(describe(d))

            return watch_loop(name, project, rebuild)
    if json_out:
        return emit(payload(result, place=title, trigger=effect.preview.trigger, screenshots=[str(p) for p in paths]))
    say(f"✓ Playing in {title}")
    for p in paths:
        say(f"  Screenshot {p}")
    say(f"In Studio, press {effect.preview.trigger} to play, R to reset and G for slow motion.")
    say(f"Take it out again with: snowflake preview {name} --live --remove")


@command(app)
def publish(
    name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
    place: Annotated[str | None, typer.Option("--studio", help="Part of the open place's name, or its place id")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show what would be uploaded, and stop")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Upload without asking")] = False,
    json_out: JsonFlag = False,
):
    """Upload an effect's textures and meshes to Roblox through Studio. Uploads are permanent."""
    result = compile_named(name, project, quality)
    if result.errors:
        raise SnowflakeError(*result.errors)
    effect, store = result.effect.name, assets.AssetStore(project)
    with studio.StudioClient(timeout=180) as client:
        target = client.choose(place)
        title = str(target.get("name"))
        if target.get("mode") != "Edit" and not dry_run:
            raise SnowflakeError.make("SF505", f"A playtest is running in {title}", hint="Stop it, then publish")
        owner = studio.owner(client)
        wanted = assets.needed(result.build)
        # Two layers of one effect can hold the same content under different names.
        fresh = list({(a.kind, a.key): a for a in wanted if store.find(owner, a) is None}.values())
        plan = {"effect": effect, "place": title, "owner": owner,
                "already_uploaded": sum(store.find(owner, a) is not None for a in wanted),
                "to_upload": [{"kind": a.kind, "name": a.name} for a in fresh]}
        if not json_out:
            say(f"{effect}: {len(fresh)} to upload, {plan['already_uploaded']} already uploaded")
            for a in fresh:
                say(f"  {a.kind:<6}{a.name}")
        sound = None
        if result.build.score and not result.sound:
            # Studio lets scripts upload pictures and meshes, but no sounds.
            path = _write_soundtrack(result.build, project)
            if opencloud.available():
                sound = path
                plan["to_upload"].append({"kind": "sound", "name": path.stem})
                if not json_out:
                    say(f"  sound {path.stem}, through Open Cloud")
            else:
                plan["to_import"] = [{"kind": "sound", "path": str(path)}]
            if not sound and not json_out:
                say(f"  sound {path}: import it yourself in Studio's Asset Manager, then run\n"
                    f"        snowflake sound link {name} <asset id>")
        if dry_run:
            return emit({"status": "success", "dry_run": True, **plan}) if json_out else None
        if plan["to_upload"] and not yes:
            question = (f"Create {len(plan['to_upload'])} permanent assets owned by {owner}, the owner of {title}?")
            if json_out or not sys.stdin.isatty():
                raise SnowflakeError.make("SF605", question, hint="Look at them with --dry-run, then pass --yes")
            if not typer.confirm(question):
                raise typer.Exit(1)
        store.add_recipes(owner, wanted)
        for i, a in enumerate(fresh, 1):
            if a.kind == "mesh":
                sources, w, h = [f"return {roblox.luau(roblox.mesh_data(result.build.meshes[a.local].mesh))}\n"], 0, 0
            else:
                rgba = result.build.textures[a.local].rgba if a.local else assets.WHITE
                h, w = rgba.shape[:2]
                sources = [f'return "{p}"\n' for p in roblox.pack_pixels(rgba, result.cache)]
            asset_id = studio.upload(client, a.kind, a.name, sources, w, h)
            store.add(owner, a, asset_id)
            if not json_out:
                say(f"  [{i}/{len(fresh)}] {a.name}: rbxassetid://{asset_id}")
        if sound:
            store.add_sound(result.build, opencloud.upload_sound(sound.stem, sound.read_bytes(), owner))
    result = compile_named(name, project, quality, owner=owner)
    path = project / "build" / effect / f"{effect}.published.rbxmx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(result.files[f"{effect}.rbxmx"])
    if json_out:
        return emit(payload(result, place=title, owner=owner, uploaded=plan["to_upload"], path=str(path),
                            assets={f"{a.kind}:{a.name}": store.find(owner, a) for a in wanted}))
    say(f"✓ Published. {path} ({size_text(path.stat().st_size)}) uses the uploaded assets")
    for d in result.build.decisions:
        if d["choice"] == "billboard":
            say(f"  {d['layer']}: {d['reason']}")
    say(f"Keep {assets.FILE} in version control: it stops the same files from being uploaded twice.")
    say(f"See it in Studio with: snowflake preview {name} --live --published")


@command(app, "profile")
def profile_command(
    name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path("."),
    copies: Annotated[int, typer.Option(min=1, max=30, help="How many copies play at once")] = 5,
    place: Annotated[str | None, typer.Option("--studio", help="Part of the open place's name, or its place id")] = None,
    restart: Annotated[bool, typer.Option("--restart", help="Stop a running playtest first")] = False,
    published: Published = False, json_out: JsonFlag = False,
):
    """Measure what an effect costs in a Studio playtest, on this computer."""
    with studio.StudioClient() as client:
        target = client.choose(place)
        title = str(target.get("name"))
        if target.get("mode") != "Edit":
            if not restart:
                raise SnowflakeError.make("SF505", f"A playtest is running in {title}", hint="Stop it, or pass --restart")
            client.call("start_stop_play", is_start=False)
        result = compile_named(name, project, quality, owner=studio.owner(client) if published else None)
        if result.errors:
            raise SnowflakeError(*result.errors)
        studio.install(client, result.module, roblox.preview_script(result.build))
        studio.start(client)
        try:
            raw = studio.profile(client, copies)
        finally:
            client.call("start_stop_play", is_start=False)
    empty, playing = raw["empty"], raw["playing"]
    each = {
        "script_ms": raw["script"]["mean"] / copies, "script_worst_ms": raw["script"]["worst"] / copies,
        "cpu_ms": max(0, playing["cpu"]["median"] - empty["cpu"]["median"]) / copies,
        "gpu_ms": max(0, playing["gpu"]["median"] - empty["gpu"]["median"]) / copies,
        "draw_calls": max(0, playing["draws"] - empty["draws"]) / copies,
    }
    each = {k: round(v, 3) for k, v in each.items()}
    fps = {k: round(1000 / v["frame"]["median"]) for k, v in (("without", empty), ("with", playing))}
    if json_out:
        return emit(payload(result, place=title, copies=copies, per_copy=each, fps=fps, measured=raw))
    say(f"{result.effect.name} in {title}, {copies} copies at once, on this computer")
    say(f"  {'Loading':<16}{raw['load_seconds']:.2f} s")
    say(f"  {'Frames/second':<16}{fps['without']} without, {fps['with']} with")
    say("\nPer copy")
    say(f"  {'Script':<16}{each['script_ms']:.2f} ms per frame, {each['script_worst_ms']:.2f} at worst")
    say(f"  {'Render CPU':<16}{each['cpu_ms']:.2f} ms")
    say(f"  {'Render GPU':<16}{each['gpu_ms']:.2f} ms")
    say(f"  {'Draw calls':<16}{each['draw_calls']:.0f}")
    say(f"  {'Texture memory':<16}{size_text(result.stats['decoded_texture_bytes'])}, shared by all copies")
    say("\nPhones are slower than this computer, so test on one too. `snowflake optimize` makes effects cheaper.")


@command(app, "optimize")
def optimize_command(
    name: EffectName, project: Root = Path("."),
    save_as: Annotated[str | None, typer.Option("--as", help="Name of the new effect. Default: <name>_light")] = None,
    tolerance: Annotated[float, typer.Option(min=0, max=0.5, help="How different a layer may look, from 0 to 1. "
                                             "Differences below 0.02 are hard to see")] = 0.02,
    force: Force = False, dry_run: Annotated[bool, typer.Option("--dry-run", help="Report, but write nothing")] = False,
    json_out: JsonFlag = False,
):
    """Write a cheaper copy of an effect that looks the same. The original stays as it is."""
    import yaml

    before = compile_named(name, project, Quality.high)
    if before.errors:
        raise SnowflakeError(*before.errors)
    title = save_as or f"{before.effect.name}_light"
    path = project / "effects" / f"{title}.sfx.yaml"
    if path.exists() and not force and not dry_run:
        raise SnowflakeError.make("SF004", f"{path} already exists", hint="Pass --force to replace it, or --as <name>")

    def progress(step: optimize.Step) -> None:
        if not json_out:
            say(f"  {step.what:<10}{step.before:>5} -> {step.after:<5}{', '.join(step.layers)}")

    if not json_out:
        say("Comparing smaller versions of each layer...")
    lighter, steps = optimize.optimize(before.effect, tolerance, before.cache, progress)
    document = optimize.to_document(lighter, title)
    after = Result(spec.parse_effect(document, title), cache=before.cache)
    if not dry_run:
        text = (f"# {before.effect.name}, made lighter by `snowflake optimize` with tolerance {tolerance:g}.\n"
                + yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=110, default_flow_style=None))
        write_file(path, text.encode(), force)
    keys = {"package_bytes": "Package", "decoded_texture_bytes": "Texture memory", "triangles": "Triangles"}
    if json_out:
        return emit({"status": "success", "effect": title, "path": None if dry_run else str(path),
                     "steps": [asdict(s) for s in steps], "before": {k: before.stats[k] for k in keys},
                     "after": {k: after.stats[k] for k in keys}})
    for key, label in keys.items():
        a, b = before.stats[key], after.stats[key]
        show = str if key == "triangles" else size_text
        say(f"{label:<16}{show(a)} -> {show(b)}" + (f" ({b / a - 1:+.0%})" if a else ""))
    say("Dry run, nothing written" if dry_run else f"Wrote {path}\nNext: snowflake preview {title}")


@command(app)
def watch(name: EffectName, quality: QualityOpt = Quality.high, project: Root = Path(".")):
    """Rebuild an effect whenever its file changes."""

    def rebuild():
        result = compile_named(name, project, quality)
        result.write(project / "build" / result.effect.name)
        say(f"✓ Rebuilt in {result.seconds:.1f}s, {len(result.warnings)} warnings")
        for d in result.warnings:
            say(describe(d))

    rebuild()
    watch_loop(name, project, rebuild)


@command(app, "mcp")
def mcp_command(project: Root = Path(".")):
    """Serve Snowflake to AI agents over the Model Context Protocol (stdio). Agents start this themselves."""
    try:
        from . import server
    except ModuleNotFoundError as err:
        if (err.name or "").split(".")[0] != "mcp":
            raise
        raise SnowflakeError.make("SF009", "The MCP server needs one more package",
                                  hint='Run `pip install "snowflake-vfx[mcp]"` with Python 3.11 or newer') from None
    server.serve(project)


@command(app)
def doctor(json_out: JsonFlag = False):
    """Check the tools that Snowflake uses."""
    studio = studio_path()
    local = os.environ.get("LOCALAPPDATA")
    bridges = [Path("/Applications/RobloxStudio.app/Contents/MacOS/StudioMCP")]
    if local:
        bridges.append(Path(local, "Roblox", "mcp.bat"))
    bridge = next((b for b in bridges if b.exists()), None)
    checks = [
        ("Python", platform.python_version(), True, "Runs Snowflake"),
        ("Roblox Studio", str(studio) if studio else None, False, "Needed for `snowflake preview`"),
        ("Studio MCP server", str(bridge) if bridge else None, False, "Needed for `snowflake preview --live` and `snowflake publish`"),
        ("Blender", str(blender) if (blender := blender_path()) else None, False, "Not used yet; planned for cloth and destruction"),
        ("FFmpeg", shutil.which("ffmpeg"), False, "Not used yet; planned for video export"),
    ]
    if json_out:
        return emit({"status": "success", "version": __version__, "checks": [
            {"name": n, "found": v, "required": r, "purpose": p} for n, v, r, p in checks]})
    for name, value, _, purpose in checks:
        say(f"{'found  ' if value else 'missing'}  {name:<18}{value or purpose}")


def _add_animation() -> None:
    """Its commands use this module, so they can only be added when everything above exists."""
    from .model.commands import app as model_app
    from .motion.commands import app as animation_app

    app.add_typer(animation_app, name="animation")
    app.add_typer(model_app, name="model")


_add_animation()


def main() -> None:
    # Windows consoles may use a legacy code page that cannot print the check mark.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    app()


if __name__ == "__main__":
    main()
