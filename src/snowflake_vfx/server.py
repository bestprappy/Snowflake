"""`snowflake mcp`: the commands as tools for AI agents, over the Model Context Protocol.

Every tool runs the same code as the command of that name and returns what `--json` prints. The server only works inside
the project folder it was started with, and it cannot upload anything.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, cli, compiler, spec
from . import project as files
from .diagnostics import SnowflakeError
from .project import files_root

INSTRUCTIONS = """Snowflake makes Roblox visual effects from YAML files. Work in this order:
1. `guide` explains the rules of the format, and `list_items` shows what exists. `schema` describes the fields of one layer type.
2. Start with `create_effect`, `create_aura` or `create_simulation`, then change the file with `edit_effect`.
3. After every change call `render` and look at the picture. Improve the effect until it matches what the person described.
   Leave out what they did not ask for.
4. `check` reports problems and costs. For sound use `check_sound`, because you cannot hear it; tell the person that.
5. `bake` writes the Roblox package. Use `preview_in_studio` only in a game that the person named.
Problems have stable codes such as SF003, usually with the path of the field and a hint. Nothing here uploads to Roblox."""

Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$", description="Name of an effect in the project")]
Replace = Annotated[bool, Field(description="Overwrite an effect that already has this name")]
Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
LayerType = Literal["effect", "mesh", "particles", "flipbook", "sprite", "simulation", "light", "beam", "trail", "sound",
                    "camera_shake", "camera", "world"]

READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
BUILDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)
STUDIO = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True)


def fail(errors: list[dict[str, Any]]) -> ToolError:
    return ToolError(json.dumps({"errors": errors}, ensure_ascii=False))


def compact(schema: Any) -> Any:
    """Without the titles that only repeat the names, because an agent pays for every word."""
    if isinstance(schema, dict):
        return {k: compact(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    return [compact(v) for v in schema] if isinstance(schema, list) else schema


def layer_schema(kind: str) -> dict[str, Any]:
    whole = compact(spec.Effect.model_json_schema())
    defs = whole.pop("$defs")
    if kind == "effect":
        whole["properties"]["layers"] = {"type": "array", "description": "Ask for the schema of each layer type"}
        top = whole
    else:
        top = defs[whole["properties"]["layers"]["items"]["discriminator"]["mapping"][kind].rsplit("/", 1)[-1]]
    used: dict[str, Any] = {}
    todo = [top]
    while todo:
        for name in re.findall(r'"#/\$defs/(\w+)"', json.dumps(todo.pop())):
            if name not in used:
                used[name] = defs[name]
                todo.append(defs[name])
    return top | {"$defs": used}


def make_server(folder: Path) -> MCPServer:
    root = folder.resolve()
    if not root.is_dir():
        raise SnowflakeError.make("SF001", f"No folder at {root}")
    server = MCPServer("snowflake", title="Snowflake VFX", version=__version__, instructions=INSTRUCTIONS, log_level="WARNING")
    busy = threading.Lock()  # one build at a time, because each can need a gigabyte

    def run(command, *args, **options) -> dict[str, Any]:
        """Runs a command the way `--json` does, but keeps its answer instead of printing it."""
        with files_root(root), busy:
            answer = cli.answer(command, *args, **options)
        if answer.get("status") == "error":
            raise fail(answer.get("errors") or [{"message": "The command failed"}])
        return answer

    def path_of(name: str) -> Path:
        try:
            with files_root(root):
                return files.find_effect(name, root, bare=True)
        except SnowflakeError as err:
            raise fail([d.to_dict() for d in err.diagnostics]) from None

    def save(name: str, text: str, replace: bool) -> dict[str, Any]:
        path = root / "effects" / f"{name}.sfx.yaml"
        if path.exists() and not replace:
            raise fail([{"code": "SF004", "message": f"{name} already exists", "hint": "Pass replace: true, or use edit_effect"}])
        return _save(path, text)

    def _save(path: Path, text: str) -> dict[str, Any]:
        """Checks the text first, so that a mistake leaves the old file as it was."""
        import yaml

        try:
            with files_root(root):
                files.inside(path)
                try:
                    data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
                except (yaml.YAMLError, ValueError) as err:
                    raise SnowflakeError.make("SF002", str(err)) from None
                effect = spec.parse_effect(data, path.name)
        except SnowflakeError as err:
            raise fail([d.to_dict() for d in err.diagnostics]) from None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return {"status": "success", "effect": effect.name, "path": str(path), "layers": [x.name for x in effect.layers]}

    @server.tool(annotations=READS)
    def guide() -> str:
        """How to write a good effect: the workflow, coordinates, keyframes and what each layer type is for. Read it first."""
        return (files.TEMPLATES / "AGENTS.md").read_text(encoding="utf-8")

    @server.tool(annotations=READS)
    def schema(layer: LayerType = "effect") -> dict[str, Any]:
        """The fields of one layer type with their limits, or with `effect` those of the file around the layers."""
        return layer_schema(layer)

    @server.tool(annotations=READS)
    def list_items(
        kind: Literal["effects", "templates", "simulations", "materials", "sounds", "curves", "aura_styles", "aura_parts",
                      "textures", "shapes"],
        name: Annotated[str | None, Field(description="With simulations: show the settings of this one")] = None,
    ) -> dict[str, Any]:
        """What can be used in an effect. `effects` are the ones in this project; `textures` are generators."""
        if kind == "effects":
            found = {p.name.split(".sfx.")[0] for d in (root / "effects", root) for p in d.glob("*.sfx.*")}
            return {"status": "success", "effects": sorted(found)}
        if kind in ("textures", "shapes"):
            return {"status": "success", kind: [c.value for c in (cli.TextureKind if kind == "textures" else cli.ShapeKind)]}
        if kind == "simulations":
            return run(cli.simulations, name)
        if kind == "materials":
            return run(cli.material_list, project=root)
        if kind == "templates":
            return run(cli.templates_list, project=root)
        return run({"sounds": cli.sound_list, "curves": cli.animate,
                    "aura_styles": cli.aura_styles, "aura_parts": cli.aura_parts}[kind])

    @server.tool(annotations=READS, structured_output=False)
    def look_at_template(name: Annotated[str, Field(description="See list_items templates")]) -> list:
        """See what a template looks like over time, before you start from it."""
        item = cli.library.everything(root).get(name)
        if not item or not item["picture"]:
            raise fail([{"code": "SF005", "message": f"No picture of a template named '{name}'"}])
        return [item.get("description", ""), Image(path=item["picture"])]

    @server.tool(annotations=READS)
    def read_effect(name: Name) -> str:
        """The text of an effect file."""
        return path_of(name).read_text(encoding="utf-8")

    @server.tool(annotations=WRITES)
    def create_effect(
        name: Name,
        template: Annotated[str | None, Field(description="Start from this template, see list_items")] = None,
        content: Annotated[str | None, Field(description="Or write this YAML")] = None, replace: Replace = False,
    ) -> dict[str, Any]:
        """Write a new effect file, from a template or from your own YAML. Without either it starts almost empty."""
        if template and content:
            raise fail([{"code": "SF005", "message": "Use either template or content, not both"}])
        if content is not None:
            return save(name, content, replace)
        return run(cli.new, name, template=template or "blank", project=root, force=replace)

    @server.tool(annotations=WRITES)
    def edit_effect(
        name: Name, old_text: Annotated[str, Field(min_length=1, description="Must occur exactly once in the file")],
        new_text: str,
    ) -> dict[str, Any]:
        """Replace a piece of an effect file. The file stays as it was when the result would not be valid."""
        path = path_of(name)
        text = path.read_text(encoding="utf-8")
        if text.count(old_text) != 1:
            raise fail([{"code": "SF005", "message": f"old_text occurs {text.count(old_text)} times in {name}",
                         "hint": "Read the effect and copy a longer piece of it exactly"}])
        return _save(path, text.replace(old_text, new_text))

    @server.tool(annotations=WRITES)
    def create_aura(
        name: Name, style: Annotated[str | None, Field(description="See list_items aura_styles")] = None,
        parts: Annotated[list[str] | None, Field(description="See list_items aura_parts. Without a style, only these")] = None,
        without: Annotated[list[str] | None, Field(description="Layers of the style to leave out")] = None,
        color: Color | None = None, replace: Replace = False,
    ) -> dict[str, Any]:
        """Write a looping effect that a character wears. Take only the parts that the person described."""
        return run(cli.aura_new, name, style=style, with_parts=",".join(parts or []) or None,
                   without=",".join(without or []) or None, color=color, project=root, force=replace)

    @server.tool(annotations=WRITES)
    def create_simulation(
        name: Name, simulation: Annotated[str, Field(description="See list_items simulations")],
        settings: Annotated[dict[str, Any] | None, Field(description="See list_items simulations with its name")] = None,
        seed: Annotated[int, Field(ge=0, lt=2**32)] = 0, replace: Replace = False,
    ) -> dict[str, Any]:
        """Write an effect of simulated water, cloth, breaking things, explosions, growth or swarms."""
        if simulation not in cli.SIMULATIONS:
            raise fail([{"code": "SF005", "message": f"No simulation named '{simulation}'",
                         "hint": f"Use {', '.join(cli.SIMULATIONS)}"}])
        return run(cli.simulate, cli.SimKind(simulation), name, seed=seed, output=cli.Output("effect"), project=root,
                   settings=[f"{k}={json.dumps(v)}" for k, v in (settings or {}).items()], force=replace)

    @server.tool(annotations=BUILDS)
    def check(name: Name) -> dict[str, Any]:
        """Compile an effect and report errors, warnings, costs and the compiler's choices, without writing the package."""
        return run(cli.inspect, str(path_of(name)), project=root)

    @server.tool(annotations=BUILDS, structured_output=False)
    def render(
        name: Name, at: Annotated[float | None, Field(ge=0, description="One large picture of this second instead")] = None,
        camera: Literal[tuple(c.value for c in cli.Camera)] | None = None,
    ) -> list:
        """Draw an effect and look at it: a sheet of moments over time, or one moment. Close to Roblox, with less glow."""
        answer = run(cli.render_command, str(path_of(name)), project=root, at=at, gif=False,
                     camera=cli.Camera(camera) if camera else None)
        return [json.dumps(answer), *(Image(path=p) for p in answer["paths"])]

    @server.tool(annotations=BUILDS)
    def bake(name: Name, quality: Literal[tuple(compiler.QUALITIES)] = "high") -> dict[str, Any]:
        """Write the Roblox package of an effect to build/<name>, with a place file to try it in."""
        return run(cli.bake, str(path_of(name)), quality=cli.Quality(quality), project=root)

    @server.tool(annotations=BUILDS)
    def check_sound(name: Name) -> dict[str, Any]:
        """Measure the designed sounds of an effect: loudness, clipping, the loudest moment, and each hit against the picture."""
        return run(cli.sound_check, str(path_of(name)), project=root)

    @server.tool(annotations=BUILDS)
    def render_sound(name: Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$",
                                                description="An effect, or a sound design or generator")]) -> dict[str, Any]:
        """Write a WAV that the person can listen to, and return its path."""
        known = name in cli.sounds.GENERATORS or name in cli.sounds.DESIGNS
        return run(cli.sound_render, name if known else str(path_of(name)), project=root)

    @server.tool(annotations=STUDIO, structured_output=False)
    def preview_in_studio(
        name: Name, game: Annotated[str, Field(min_length=1, description="Part of the open game's name, or its place id. "
                                               "Only a game that the person named")],
        remove: Annotated[bool, Field(description="Take the effect out of the game again")] = False,
        restart: Annotated[bool, Field(description="Stop a running playtest first. Ask the person before")] = False,
        shots: Annotated[int, Field(ge=0, le=12)] = 4,
    ) -> list:
        """Put an effect into the game that is open in Roblox Studio, play it there and return screenshots.
        It starts a playtest and does not save the game."""
        answer = run(cli.preview, str(path_of(name)), live=True, place=game, project=root, remove=remove, restart=restart,
                     shots=shots)
        return [json.dumps(answer), *(Image(path=p) for p in answer.get("screenshots", []))]

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                             open_world_hint=True))
    def upload_plan(name: Name, game: Annotated[str, Field(min_length=1)]) -> dict[str, Any]:
        """List what `snowflake publish` would upload to Roblox for the open game. It uploads nothing: uploads are permanent,
        so the person runs that command."""
        return run(cli.publish, str(path_of(name)), place=game, project=root, dry_run=True)

    return server


def serve(folder: Path) -> None:
    make_server(folder).run()
