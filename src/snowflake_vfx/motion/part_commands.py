"""The `snowflake animation parts` commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from .. import cli, studio
from .. import project as files
from ..cli import Force, JsonFlag, Root, choices, command, emit, say, write_file
from ..diagnostics import SnowflakeError
from . import parts

SUFFIXES = (".parts.yaml", ".parts.yml", ".parts.json")
View = choices("PartView", ("front", "side", "back", "top"))
app = typer.Typer(no_args_is_help=True, help="Animate models of parts: pets, bosses, machines. Plays without an upload.")
PartsName = Annotated[str, typer.Argument(help="Name of a file in animations/, or a path to a .parts.yaml file")]

STARTER = """# {name}: bones hold the parts, clips move the bones. Everything is explained by `snowflake animation parts schema`.
version: 1
name: {name}
boxes:  # a stand-in for pictures; `model: <name>` uses a model measured in Studio instead
  - {{name: Body, size: [3, 3, 3], at: [0, 1.5, 0], color: "#F2A65A"}}
  - {{name: Head, size: [2, 1.6, 2], at: [0, 3.8, 0], color: "#FFD9A0"}}
  - {{name: Nose, size: [0.5, 0.5, 0.5], at: [0, 3.8, -1.2], color: "#5A3A2A"}}
bones:
  body: {{at: [0, 0, 0]}}
  head: {{parent: body, at: [0, 3, 0], parts: [Head, Nose]}}
clips:
  idle:
    duration: 1.6
    loop: true
    tracks:
      body:
        scale: [[0, [1, 1, 1]], [0.8, [1.04, 0.95, 1.04], smooth], [1.6, [1, 1, 1], smooth]]
      head:
        turn: [[0, [0, 0, 0]], [0.4, [0, 0, 5], smooth], [1.2, [0, 0, -5], smooth], [1.6, [0, 0, 0], smooth]]
  hit:
    duration: 0.4
    tracks:
      body:
        move: [[0, [0, 0, 0]], [0.08, [0, 0, 0.8], out_cubic], [0.4, [0, 0, 0], smooth]]
        scale: [[0, [1, 1, 1]], [0.08, [1.2, 0.78, 1.2], out_cubic], [0.22, [0.94, 1.08, 0.94], smooth], [0.4, [1, 1, 1], smooth]]
    markers:
      - {{name: Impact, time: 0.08}}
sequences:
  react: [{{clip: hit}}, {{clip: idle, fade: 0.2}}]
"""


def load(name: str, root: Path) -> tuple[parts.Rig, Path]:
    direct = Path(name)
    options = [direct] if direct.is_file() else [d / (name + s) for d in (root / "animations", root) for s in SUFFIXES]
    path = next((files.inside(p) for p in options if p.is_file()), None)
    if not path:
        known = sorted({p.name.split(".parts.")[0] for p in (root / "animations").glob("*.parts.*")})
        raise SnowflakeError.make("SF001", f"No parts animation named '{name}'", hint=f"Known: {', '.join(known)}" if known else
                                  f"Create it with `snowflake animation parts create {name}`")
    return parts.load_rig(parts.parse(files.read(path), path.name), root), path


def _show(found: list[parts.Finding]) -> None:
    for f in found:
        where = f" {f.clip}" + (f" at {f.time:g} s" if f.time is not None else "") if f.clip else ""
        say(f"  {f.severity} {f.code}{where}: {f.message}" + (f"\n    hint: {f.hint}" if f.hint else ""))


@command(app)
def create(name: Annotated[str, typer.Argument(help="Name of the animation file")], project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Start a file with two bones, an idle, a hit and a sequence."""
    text = STARTER.format(name=name)
    import yaml
    parts.parse(yaml.safe_load(text))
    path = project / "animations" / f"{name}.parts.yaml"
    write_file(path, text.encode(), force)
    if json_out:
        return emit({"status": "success", "animation": name, "path": str(path)})
    say(f"Created {path}\nNext: snowflake animation parts render {name}")


@command(app)
def schema():
    """Print the JSON schema of the parts format, for editors and AI agents."""
    say(json.dumps(parts.PartMotion.model_json_schema() | {"title": "Snowflake Parts Animation"}, indent=2))


@command(app, "validate")
def validate_command(name: PartsName, project: Root = Path("."), json_out: JsonFlag = False):
    """Look at every frame of every clip: part names, limits, loops, ground and timing."""
    rig, _ = load(name, project)
    found = parts.check(rig, project)
    bad = any(f.severity == "error" for f in found)
    if json_out:
        emit({"status": "error" if bad else "success", "animation": rig.motion.name, "clips": list(rig.motion.clips), "findings": [f.to_dict() for f in found]})
    else:
        say(f"{rig.motion.name}: {len(rig.motion.clips)} clips, {len(rig.motion.bones)} bones, {len(rig.pieces)} parts, {len(found)} findings")
        _show(found)
    if bad:
        raise typer.Exit(1)


@command(app)
def render(name: PartsName, project: Root = Path("."), view: Annotated[View | None, typer.Option(help="Where to look from. Default: front")] = None,
           count: Annotated[int, typer.Option(min=1, max=16, help="Moments for each clip")] = 8, json_out: JsonFlag = False):
    """Draw every clip as a row of moments, without Studio."""
    rig, _ = load(name, project)
    if not rig.pieces:
        raise SnowflakeError.make("SF903", "There are no parts to draw", hint="Add `boxes`, or measure a model")
    path = files.inside(project / "build" / "animations" / rig.motion.name) / "sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    parts.sheet(rig, count, view.value if view else "front").save(path)
    if json_out:
        return emit({"status": "success", "animation": rig.motion.name, "paths": [str(path)]})
    say(f"Wrote {path}")


@command(app)
def bake(name: PartsName, project: Root = Path("."), json_out: JsonFlag = False):
    """Check it and write a module that plays without an upload, and a preview place where the number keys play the clips."""
    rig, _ = load(name, project)
    found = parts.check(rig, project)
    if any(f.severity == "error" for f in found):
        _show(found) if not json_out else emit({"status": "error", "findings": [f.to_dict() for f in found]})
        raise typer.Exit(1)
    folder = project / "build" / "animations" / rig.motion.name
    made = parts.package(rig, project, cli.cache_for(project, False))
    for file, content in made.items():
        write_file(folder / file, content, True)
    if json_out:
        return emit({"status": "success", "animation": rig.motion.name, "folder": str(folder), "files": sorted(made), "findings": [f.to_dict() for f in found]})
    say(f"Baked {rig.motion.name} to {folder}: {', '.join(sorted(made))}")
    _show(found)


MEASURE = """-- snowflake: measure model
local model
for _, item in game:GetService("Selection"):Get() do
	model = if item:IsA("Model") then item else item:FindFirstAncestorOfClass("Model")
end
if not model then return "none" end
local pivot, parts = model:GetPivot(), {}
for _, p in model:GetDescendants() do
	if p:IsA("BasePart") and p.Transparency < 1 then
		local mesh = p:FindFirstChildOfClass("SpecialMesh")
		local ball = (mesh and mesh.MeshType == Enum.MeshType.Sphere) or (p:IsA("Part") and p.Shape == Enum.PartType.Ball)
		table.insert(parts, { name = p.Name, size = { p.Size.X, p.Size.Y, p.Size.Z }, cframe = { pivot:ToObjectSpace(p.CFrame):GetComponents() },
			color = { p.Color.R, p.Color.G, p.Color.B }, ball = ball })
	end
end
return game:GetService("HttpService"):JSONEncode({ parts = parts })"""


@command(app)
def measure(name: Annotated[str, typer.Argument(help="Name for the measured model; use it as `model:`")],
            place: Annotated[str | None, typer.Option("--place", help="Part of the open place's name, or its place id")] = None,
            project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Read the parts of the model that is selected in Studio, for pictures and checks. Changes nothing there."""
    with studio.StudioClient() as client:
        client.choose(place)
        raw = client.luau(MEASURE)
    if raw.strip() == "none":
        raise SnowflakeError.make("SF903", "No model is selected in Studio")
    found = json.loads(raw)["parts"]
    path = project / "rigs" / f"{name}.parts.json"
    rows = [{k: [round(x, 4) for x in v] if isinstance(v, list) else v for k, v in p.items()} for p in found]
    write_file(path, (json.dumps({"parts": rows}) + "\n").encode(), force)
    if json_out:
        return emit({"status": "success", "model": name, "parts": len(rows), "path": str(path)})
    say(f"Measured {len(rows)} parts. Wrote {path}")
