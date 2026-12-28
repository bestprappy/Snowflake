"""The `snowflake model` commands."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Any, get_args

import typer
import yaml
from pydantic import ValidationError

from .. import project as files
from ..cli import Force, JsonFlag, Root, choices, command, describe, emit, say, write_file
from ..diagnostics import Diagnostic, SnowflakeError
from . import builder, checks, export, preview, simplify, skin
from .spec import NOT_YET, STYLES, ModelSpec

app = typer.Typer(no_args_is_help=True, help="3D models from a text file: shapes, texture, checks, simpler versions, exports.")
LIBRARY = Path(__file__).parent / "library"
STAGES = ("design", "blockout", "topology")
ModelName = Annotated[str, typer.Argument(help="Name of a model in models/, or a path to a .model.yaml file")]
Type = choices("ModelType", get_args(ModelSpec.model_fields["type"].annotation))
Mode = choices("ModelMode", get_args(ModelSpec.model_fields["mode"].annotation))
Stage = choices("Stage", STAGES)
Look = choices("Look", (*preview.LOOKS, "all"))
START = {"name": "body", "shape": {"kind": "box", "size": [2, 2, 2]}, "ops": [{"op": "bevel", "width": 0.2, "segments": 2}], "color": "main"}


# --- files

def path_of(name: str, root: Path) -> Path:
    path = Path(name) if name.endswith((".yaml", ".json")) else root / "models" / f"{name}.model.yaml"
    if not path.is_file():
        found = ", ".join(files.names(root / "models", ".model.yaml")) or "none yet"
        raise SnowflakeError.make("SF001", f"There is no model '{name}'", hint=f"Models here: {found}. Make one with `snowflake model create {Path(name).stem}`")
    return files.inside(path)


def parse(raw: Any, where: str) -> ModelSpec:
    if not isinstance(raw, dict):
        raise SnowflakeError.make("SF970", f"{where} is not a model file")
    try:
        spec = ModelSpec.model_validate(raw)
    except ValidationError as err:
        raise SnowflakeError(*(Diagnostic("SF970", "error", e["msg"].removeprefix("Value error, "), ".".join(map(str, e["loc"]))) for e in err.errors())) from None
    check_style(spec.style)
    return spec


def check_style(style: str) -> None:
    if style in STYLES:
        return
    ready = "; ".join(f"{k}: {v}" for k, v in STYLES.items())
    raise SnowflakeError.make("SF971", f"The style '{style}' is {'planned, but not made yet' if style in NOT_YET else 'not known'}", "style", f"Ready now: {ready}")


def load(name: str, root: Path) -> tuple[ModelSpec, Path]:
    path = path_of(name, root)
    return parse(files.read(path), path.name), path


def folder(spec: ModelSpec, root: Path) -> Path:
    return root / "build" / "models" / spec.name


def compiled(spec: ModelSpec, blockout: bool = False) -> builder.Model:
    try:
        return builder.paint(builder.unwrap(builder.assemble(spec, True))) if blockout else builder.build(spec)
    except ValueError as err:
        raise SnowflakeError.make("SF983", str(err)) from None


# --- approvals

def _part(spec: ModelSpec, stage: str) -> str:
    """What a stage decides. An approval counts until this changes."""
    d = spec.model_dump(mode="json")
    if stage == "design":
        d = {k: d[k] for k in ("name", "type", "style", "target", "size")} | {"parts": [[c["name"], c["group"]] for c in d["components"]]}
    elif stage == "blockout":
        d = {k: d[k] for k in ("type", "size", "pivot", "seed")} | {"parts": [{k: c[k] for k in ("name", "at", "turn", "array", "mirror", "scatter")} | {"size": _extent(c)} for c in d["components"]]}
    else:
        d = {k: d[k] for k in ("type", "style", "size", "pivot", "seed", "components", "reduce_to", "bones", "texture")}
        d["components"] = [{k: v for k, v in c.items() if k != "color"} for c in d["components"]]
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]


def _extent(c: dict) -> list[float]:
    from pydantic import TypeAdapter

    from .spec import Component

    v = builder.shape(TypeAdapter(Component).validate_python(c)).v
    return [round(float(x), 2) for x in v.max(0) - v.min(0)]


def approvals_path(path: Path) -> Path:
    return path.with_name(path.name.replace(".model.yaml", "").replace(".model.json", "") + ".approvals.json")


def approved(spec: ModelSpec, path: Path) -> dict[str, bool]:
    file = approvals_path(path)
    saved = files.read(file) if file.is_file() else {}
    return {s: saved.get(s) == _part(spec, s) for s in STAGES}


def gate(spec: ModelSpec, path: Path, *stages: str) -> None:
    """Guided mode stops here until a person has looked."""
    if spec.mode != "guided":
        return
    have = approved(spec, path)
    look = {"design": f"Read {path.name}", "blockout": f"Look at `snowflake model blockout {spec.name}`", "topology": f"Look at `snowflake model build {spec.name}`"}
    for stage in stages:
        if not have[stage]:
            raise SnowflakeError.make("SF981", f"The {stage} of '{spec.name}' is not approved, or has changed since",
                                      hint=f"{look[stage]}, then `snowflake model approve {spec.name} {stage}`. Or set `mode: automatic` in the file")


def report(spec: ModelSpec, m: builder.Model, json_out: bool, strict: bool = False, **extra) -> None:
    facts = checks.measure(m)
    found = checks.check(m, facts) + skin.check(m)
    bad = [d for d in found if d.severity == "error"]
    if json_out:
        emit({"status": "error" if bad else "success", "model": spec.name, "stats": facts, "digest": m.digest(), **extra,
              "warnings": [d.to_dict() for d in found if d.severity != "error"], "errors": [d.to_dict() for d in bad]})
    else:
        say(f"{spec.name}: {facts['triangles']:,} of {spec.budget.max_triangles:,} triangles, {facts['mesh_parts']} mesh part(s), {facts['colors']} colours, "
            f"texture {facts['texture']}, {' x '.join(f'{x:g}' for x in facts['size'])} studs")
        for key, value in extra.items():
            say(f"  {key}: {value}")
        for d in found:
            say(describe(d))
    if bad and strict:
        raise typer.Exit(1)


# --- commands

@command(app)
def create(name: Annotated[str, typer.Argument(help="Name of the new model")], kind: Annotated[Type, typer.Option("--type")] = Type.prop, style: Annotated[str, typer.Option(help="low_poly or stylized")] = "stylized",
           start: Annotated[str | None, typer.Option("--from", help="Begin with a ready model: " + ", ".join(sorted(p.name.split(".")[0] for p in LIBRARY.glob("*.model.yaml"))))] = None,
           mode: Annotated[Mode, typer.Option(help="guided stops for approvals; automatic runs through; manual checks nothing on the way")] = Mode.guided,
           project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Write a model file to begin with. It does not design from words: you, or an AI, fill in the components."""
    check_style(style)
    out = project / "models" / f"{name}.model.yaml"
    if start:
        source = LIBRARY / f"{start}.model.yaml"
        if not source.is_file():
            raise SnowflakeError.make("SF001", f"There is no ready model '{start}'", hint=", ".join(sorted(p.name.split(".")[0] for p in LIBRARY.glob("*.model.yaml"))))
        text = "\n".join(f"name: {name}" if x.startswith("name:") else f"mode: {mode.value}" if x.startswith("mode:") else f"style: {style}" if x.startswith("style:") else x
                         for x in source.read_text(encoding="utf-8").splitlines()) + "\n"
    else:
        text = yaml.safe_dump({"version": 1, "name": name, "type": kind.value, "style": style, "seed": 1, "mode": mode.value, "palette": {"main": "#4DB8FF", "accent": "#FFC93C"},
                               "size": 4, "components": [START], "budget": {"max_triangles": 1500, "texture": 64}}, sort_keys=False, default_flow_style=None, width=140)
    spec = parse(yaml.safe_load(text), out.name)
    write_file(out, text.encode(), force)
    if json_out:
        return emit({"status": "success", "model": name, "path": str(out), "components": [c.name for c in spec.components]})
    say(f"Wrote {out}")
    say(f"Next: edit it, then `snowflake model approve {name} design`" if mode == Mode.guided else f"Next: `snowflake model build {name}`")


@command(app)
def blockout(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Show every component as a plain box, to judge sizes and places before any detail."""
    spec, path = load(name, project)
    gate(spec, path, "design")
    out = folder(spec, project) / "blockout.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    preview.sheet(compiled(spec, True), ("textured",)).save(out)
    if json_out:
        return emit({"status": "success", "model": spec.name, "picture": str(out)})
    say(f"Wrote {out}")


@command(app)
def build(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Make the mesh, its texture coordinates and its texture, check it, and draw it from every side."""
    spec, path = load(name, project)
    gate(spec, path, "design", "blockout")
    m = compiled(spec)
    out = folder(spec, project) / "preview.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    preview.sheet(m).save(out)
    report(spec, m, json_out, True, picture=str(out))


@command(app)
def unwrap(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Lay the surface flat on the texture and draw how it lies."""
    from PIL import Image, ImageDraw

    spec, path = load(name, project)
    gate(spec, path, "design", "blockout")
    m, size = compiled(spec), 1024
    img = Image.fromarray(m.texture).convert("RGB").resize((size, size), 0)
    draw = ImageDraw.Draw(img)
    for t, f in enumerate(m.tris):
        p = [tuple(x * size for x in m.uv[int(i), int(m.chart[t])]) for i in f]
        draw.line([*p, p[0]], fill=(20, 24, 40))
    out = folder(spec, project) / "unwrap.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    report(spec, m, json_out, picture=str(out))


@command(app)
def texture(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Write the texture as a PNG."""
    spec, path = load(name, project)
    gate(spec, path, *STAGES)
    m = compiled(spec)
    out = folder(spec, project) / f"{spec.name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(export.texture_png(m))
    report(spec, m, json_out, texture_file=str(out))


@command(app)
def optimize(name: ModelName, triangles: Annotated[int | None, typer.Option(min=4, help="Default: the budget in the file")] = None, project: Root = Path("."), json_out: JsonFlag = False):
    """Simplify the model to its budget, and draw it before and after. The file remembers the number."""
    spec, path = load(name, project)
    before = compiled(spec.model_copy(update={"reduce_to": None}))
    target = triangles or spec.budget.max_triangles
    if before.triangles <= target:
        return report(spec, before, json_out, reduced=False)
    after = compiled(spec.model_copy(update={"reduce_to": target}))
    out = folder(spec, project) / "optimize.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    preview.row([(f"before {before.triangles}", before), (f"after {after.triangles}", after)]).save(out)
    _change(path, {"reduce_to": target})
    report(spec, after, json_out, before=before.triangles, picture=str(out))


def _validate(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Measure the model and list what is wrong: budget, holes, normals, texture coordinates, thin parts, size, pivot."""
    spec, _ = load(name, project)
    m = compiled(spec)
    report(spec, m, json_out, True, simpler_versions=[x.triangles for x in simplify.lods(m)])


command(app, "validate")(_validate)
command(app, "inspect")(_validate)


@command(app, "preview")
def _preview(name: ModelName, look: Annotated[Look, typer.Option(help="textured, solid, wireframe, checker or all")] = Look.all, lods: Annotated[bool, typer.Option("--lods", help="Show the simpler versions too")] = False,
             size: Annotated[int, typer.Option(min=64, max=1024)] = 300, project: Root = Path("."), json_out: JsonFlag = False):
    """Draw the model from four sides, without Studio."""
    spec, _ = load(name, project)
    m = compiled(spec)
    out = folder(spec, project) / ("lods.png" if lods else "preview.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    if lods:
        picture = preview.row([(f"{x.triangles} triangles", x) for x in (m, *simplify.lods(m))], "textured" if look == Look.all else look.value, size=size)
    else:
        picture = preview.sheet(m, preview.LOOKS if look == Look.all else (look.value,), size=size)
    picture.save(out)
    if json_out:
        return emit({"status": "success", "model": spec.name, "picture": str(out)})
    say(f"Wrote {out}")


@command(app, "export")
def _export(name: ModelName, project: Root = Path("."), json_out: JsonFlag = False):
    """Write .rbxmx (builds itself in Roblox without an upload), .glb, .obj and .png. Nothing is uploaded."""
    spec, path = load(name, project)
    gate(spec, path, *STAGES)
    m = compiled(spec)
    if bad := [d for d in checks.check(m) if d.severity == "error"]:
        raise SnowflakeError(*bad)
    written = export.write(m, simplify.lods(m), folder(spec, project))
    report(spec, m, json_out, files=[str(p) for p in written])


@command(app)
def approve(name: ModelName, stage: Annotated[Stage, typer.Argument(help="design, blockout or topology")], project: Root = Path("."), json_out: JsonFlag = False):
    """Say that a person has looked at a stage and likes it. A later change to that stage takes the approval back."""
    spec, path = load(name, project)
    have = approved(spec, path)
    for earlier in STAGES[: STAGES.index(stage.value)]:
        if not have[earlier]:
            raise SnowflakeError.make("SF981", f"The {earlier} comes first", hint=f"`snowflake model approve {spec.name} {earlier}`")
    file = approvals_path(path)
    saved = files.read(file) if file.is_file() else {}
    saved[stage.value] = _part(spec, stage.value)
    file.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    if json_out:
        return emit({"status": "success", "model": spec.name, "approved": approved(spec, path)})
    say(f"Approved the {stage.value} of {spec.name}")


@command(app)
def revise(name: ModelName, change: Annotated[list[str], typer.Option("--set", help="A place in the file and its new value, such as components.icing.color=yellow or budget.max_triangles=900")],
           project: Root = Path("."), json_out: JsonFlag = False):
    """Change values in the file. The old file is kept in models/history. Comments in the file are lost."""
    spec, path = load(name, project)
    changes = {}
    for text in change:
        key, sep, value = text.partition("=")
        if not sep:
            raise SnowflakeError.make("SF005", f"'{text}' has no =", hint="Write it as place=value")
        changes[key.strip()] = yaml.safe_load(value)
    old = _change(path, changes)
    spec, _ = load(name, project)
    if json_out:
        return emit({"status": "success", "model": spec.name, "changed": changes, "previous": str(old), "approved": approved(spec, path)})
    say(f"Changed {', '.join(changes)}. The old file is {old}")
    if spec.mode == "guided" and (lost := [s for s, ok in approved(spec, path).items() if not ok]):
        say(f"Not approved now: {', '.join(lost)}")


def _change(path: Path, changes: dict[str, Any]) -> Path:
    raw = files.read(path)
    for key, value in changes.items():
        at, steps = raw, key.split(".")
        for i, step in enumerate(steps):
            last = i == len(steps) - 1
            if isinstance(at, list):
                found = next((k for k, x in enumerate(at) if isinstance(x, dict) and x.get("name") == step), None)
                step = found if found is not None else int(step) if step.isdigit() and int(step) < len(at) else None
                if step is None:
                    raise SnowflakeError.make("SF005", f"'{key}' leads nowhere: there is no '{steps[i]}'")
            elif not isinstance(at, dict):
                raise SnowflakeError.make("SF005", f"'{key}' leads nowhere: '{steps[i - 1]}' is a plain value")
            if last:
                at[step] = value
            else:
                at = at.setdefault(step, {}) if isinstance(at, dict) else at[step]
    parse(raw, path.name)
    kept = path.parent / "history"
    kept.mkdir(exist_ok=True)
    stem = path.name.split(".")[0]
    old = kept / f"{stem}.{len(list(kept.glob(f'{stem}.*'))) + 1:03d}.model.yaml"
    old.write_bytes(path.read_bytes())
    text = json.dumps(raw, indent=2) if path.suffix == ".json" else yaml.safe_dump(raw, sort_keys=False, default_flow_style=None, width=140, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return old
