"""The `snowflake animation rig` commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import numpy as np
import typer

from .. import project as files
from ..cli import Force, JsonFlag, Root, choices, command, emit, say, write_file
from ..diagnostics import SnowflakeError
from . import bones, moves, parts
from .part_commands import _show

app = typer.Typer(no_args_is_help=True, help="Skeletons: characters, creatures, bosses, guns, boxes, wheels, food.")
Kind = choices("RigKind", tuple(bones.PRESETS))
RigName = Annotated[str, typer.Argument(help="Name of a rig in rigs/")]


def rig_of(name: str, root: Path) -> tuple[parts.Rig, dict]:
    raw = bones.load(name, root)
    kept = {k: v for k, v in raw.items() if k in parts.PartMotion.model_fields}
    motion = parts.parse(kept | {"name": raw.get("name", name), "clips": {"none": {"duration": 1, "tracks": {}}}}, f"{name}.bones.yaml")
    rig = parts.load_rig(motion, root)
    for key, bone in raw["bones"].items():
        if held := [p.at for p, h in zip(rig.pieces, rig.holder) if h == key and bone.get("parts")]:
            bone["reach"] = round(max(float(np.linalg.norm(at - bone.get("at", (0, 0, 0)))) for at in held), 3)
    return rig, raw


@command(app)
def presets(json_out: JsonFlag = False):
    """List the rig types, their bones and their ready-made movements."""
    if json_out:
        return emit({"status": "success", "types": {k: {"about": a, "bones": b, "movements": list(moves.MOVES[k])} for k, (a, b) in bones.PRESETS.items()}})
    for kind, (about, tree) in bones.PRESETS.items():
        say(f"{kind}: {about}\n  bones: {', '.join(tree)}\n  movements: {', '.join(moves.MOVES[kind])}")


@command(app)
def propose(name: Annotated[str, typer.Argument(help="Name of a model in rigs/, from `snowflake animation parts measure`")],
            kind: Annotated[Kind, typer.Option("--type", help="Type of rig")], project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Guess which part belongs to which bone, from names, places and symmetry. Read the file and correct it."""
    path = files.inside(project / "rigs" / f"{name}.parts.json")
    if not path.is_file():
        raise SnowflakeError.make("SF903", f"There is no measured model '{name}'", hint=f"Select it in Studio, then `snowflake animation parts measure {name}`")
    raw = json.loads(path.read_text(encoding="utf-8"))
    pieces = parts.pieces_of(raw)
    rig = bones.propose(name, pieces, kind.value, raw.get("scale", 1))
    out = bones.path_of(name, project)
    write_file(out, bones.to_yaml(rig).encode(), force)
    found = bones.check(rig_of(name, project)[0], kind.value, rig["scale"])
    held = {b: [p.name for p, h in zip(pieces, rig_of(name, project)[0].holder) if h == b] for b in rig["bones"]}
    if json_out:
        return emit({"status": "success", "rig": name, "path": str(out), "bones": held, "findings": [f.to_dict() for f in found]})
    say(f"Wrote {out}")
    for bone, names in held.items():
        say(f"  {bone}: {', '.join(names) or '-'}")
    _show(found)
    say("This is a guess: look at it before you use it.")


@command(app)
def check(name: RigName, project: Root = Path("."), json_out: JsonFlag = False):
    """Look for wrong pivots, loops, missing parts and sizes that cannot be right."""
    rig, raw = rig_of(name, project)
    found = bones.check(rig, raw.get("type"), raw.get("scale", 1))
    bad = any(f.severity == "error" for f in found)
    if json_out:
        emit({"status": "error" if bad else "success", "rig": name, "findings": [f.to_dict() for f in found]})
    else:
        say(f"{name}: {len(rig.motion.bones)} bones, {len(rig.pieces)} parts, {len(found)} findings")
        _show(found)
    if bad:
        raise typer.Exit(1)


COLORS = ("#C9CED8", "#F2545B", "#3FA7F5", "#F7B32B", "#4CC38A", "#A06CD5", "#FF8FB1", "#1FC8C8", "#B5E550", "#FF7A2F", "#7A8BFF", "#8C5A3C")


def picture(rig: parts.Rig, view: str = "front", size: int = 320):
    """The model with one colour for each bone, and its joints as small dark balls."""
    from dataclasses import replace

    from PIL import ImageDraw

    names = list(rig.motion.bones)
    shade = {b: tuple(int(COLORS[i % len(COLORS)][k:k + 2], 16) / 255 for k in (1, 3, 5)) for i, b in enumerate(names)}
    painted = [replace(p, color=shade[h]) for p, h in zip(rig.pieces, rig.holder)]
    clip = parts.PartClip.model_validate({"duration": 1, "tracks": {}})
    shown = parts.Rig(rig.motion, painted)
    out = parts.renderer(shown, clip, view, size).frame(0)
    pen = ImageDraw.Draw(out)
    used = [b for b in names if b in rig.holder]
    for i, bone in enumerate(used):
        pen.rectangle((4, 18 + i * 12, 12, 26 + i * 12), fill=tuple(int(255 * c) for c in np.array(shade[bone])))
        pen.text((16, 16 + i * 12), bone, fill=(235, 240, 250))
    return out


@command(app)
def render(names: Annotated[list[str], typer.Argument(help="Rigs in rigs/")], project: Root = Path("."), json_out: JsonFlag = False):
    """Draw rigs with one colour for each bone, from the front and the side, to see what a proposal got wrong."""
    from PIL import Image, ImageDraw

    size, columns = 260, 6
    pictures = [(n, v, picture(rig_of(n, project)[0], v, size)) for n in names for v in ("front", "side")]
    out = Image.new("RGB", (min(columns, len(pictures)) * size, -(-len(pictures) // columns) * size))
    for i, (n, v, im) in enumerate(pictures):
        ImageDraw.Draw(im).text((4, 3), n if v == "front" else "", fill=(255, 255, 255))
        out.paste(im, (i % columns * size, i // columns * size))
    path = files.inside(project / "build" / "rigs") / f"{names[0]}{'_and_more' if len(names) > 1 else ''}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    if json_out:
        return emit({"status": "success", "paths": [str(path)]})
    say(f"Wrote {path}")
