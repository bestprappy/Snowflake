"""Roblox backend: writes a build as Luau modules, a model file (.rbxmx) and a preview place (.rbxlx)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import numpy as np
import zstandard

from .cache import Cache
from .compiler import Build
from .emitters import with_emitters
from .mesh import Mesh
from .textures import hex_rgb

RUNTIME = Path(__file__).parent / "runtime"
CHUNK = 180_000  # stay below the 200,000 character limit that Studio puts on script sources


def luau(value: Any, indent: int = 0) -> str:
    """Serialize plain data as a Luau table literal."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        text = f"{float(value):.6g}"
        return "0" if text == "-0" else text
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (list, tuple, np.ndarray)):
        if all(isinstance(v, (int, float, np.number)) for v in value):
            return "{" + ",".join(luau(v) for v in value) + "}"
        pad = "\t" * (indent + 1)
        return "{\n" + "".join(f"{pad}{luau(v, indent + 1)},\n" for v in value) + "\t" * indent + "}"
    pad = "\t" * (indent + 1)
    rows = []
    for k, v in value.items():
        key = k if re.fullmatch(r"[A-Za-z_]\w*", k) else f"[{json.dumps(k)}]"
        rows.append(f"{pad}{key} = {luau(v, indent + 1)},\n")
    return "{\n" + "".join(rows) + "\t" * indent + "}"


@dataclass
class Node:
    """An instance in a Roblox XML file."""

    cls: str
    name: str
    props: list[tuple[str, str, Any]] = field(default_factory=list)  # (type, name, value)
    children: list[Node] = field(default_factory=list)


def module(name: str, source: str, *children: Node) -> Node:
    return Node("ModuleScript", name, [("ProtectedString", "Source", source)], list(children))


def _value(kind: str, v: Any) -> str:
    if kind == "Vector3":
        return "".join(f"<{a}>{c:g}</{a}>" for a, c in zip("XYZ", v))
    if kind == "CoordinateFrame":  # a position, or a position and the nine numbers of a rotation
        if len(v) == 12:
            keys = ("X", "Y", "Z", *(f"R{r}{c}" for r in range(3) for c in range(3)))
            return "".join(f"<{k}>{float(x):.6g}</{k}>" for k, x in zip(keys, v))
        rows = "".join(f"<R{r}{c}>{int(r == c)}</R{r}{c}>" for r in range(3) for c in range(3))
        return "".join(f"<{a}>{c:g}</{a}>" for a, c in zip("XYZ", v)) + rows
    if kind == "Color3":
        return "".join(f"<{a}>{c / 255:.6g}</{a}>" for a, c in zip("RGB", v))
    if kind == "Content":
        return f"<uri>{escape(v)}</uri>"
    if kind == "bool":
        return "true" if v else "false"
    return escape(str(v))


def to_xml(nodes: list[Node]) -> str:
    counter = 0
    out = ['<roblox version="4">\n']

    def write(n: Node, depth: int):
        nonlocal counter
        pad = "\t" * depth
        out.append(f'{pad}<Item class="{n.cls}" referent="RBX{counter}">\n{pad}\t<Properties>\n')
        counter += 1
        for kind, name, v in [("string", "Name", n.name), *n.props]:
            out.append(f'{pad}\t\t<{kind} name="{name}">{_value(kind, v)}</{kind}>\n')
        out.append(f"{pad}\t</Properties>\n")
        for c in n.children:
            write(c, depth + 1)
        out.append(f"{pad}</Item>\n")

    for n in nodes:
        write(n, 1)
    return "".join(out) + "</roblox>\n"


def _flat(a: np.ndarray, digits: int) -> list[float]:
    return [round(float(x), digits) for x in np.asarray(a).ravel()]


def pack_pixels(rgba: np.ndarray, cache: Cache | None = None) -> list[str]:
    return pack(rgba.tobytes(), cache)


def pack_data(data: dict[str, Any], cache: Cache | None = None) -> list[str]:
    """An effect's data as JSON, packed like pixels."""
    return pack(json.dumps(data, separators=(",", ":"), default=lambda v: v.item()).encode(), cache)


def pack(raw: bytes, cache: Cache | None = None) -> list[str]:
    """Bytes as zstd in base64, in pieces that fit a script."""
    packed = (cache or Cache(None)).get({"zstd": hashlib.sha256(raw).hexdigest()}, lambda: np.frombuffer(
        zstandard.ZstdCompressor(level=19).compress(raw), np.uint8))
    text = base64.b64encode(packed.tobytes()).decode()
    return [text[i : i + CHUNK] for i in range(0, len(text), CHUNK)]


def mesh_data(m: Mesh) -> dict[str, Any]:
    return {"vertices": _flat(m.vertices, 4), "normals": _flat(m.normals, 3), "uvs": _flat(m.uvs, 5),
            "faces": [int(i) + 1 for i in m.faces.ravel()]}


def effect_data(build: Build, cache: Cache | None = None, assets: dict[tuple[str, str], int] | None = None,
                sound: int | None = None) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """What the runtime needs to play an effect: its data, and each texture's packed pixels in pieces.

    The effect carries its textures and meshes itself, unless `assets` names their uploaded copies.
    """
    textures: dict[str, Any] = {}
    pixels: dict[str, list[str]] = {}
    # Beams and trails accept only uploaded images; until then they glow in plain color.
    ribbons = {ir["texture"] for ir in build.layers if ir["kind"] in ("beam", "trail")}
    drawn = {tid for ir in build.layers if ir["kind"] in ("mesh", "particles", "take")
             for tid in (ir["texture"], *ir.get("maps", {}).values())}
    for tid, tex in build.textures.items():
        if not assets and tid in ribbons - drawn:
            continue
        h, w = tex.rgba.shape[:2]
        textures[tid] = {"width": w, "height": h, "cols": tex.cols, "rows": tex.rows, "frames": tex.frames}
        if assets:
            textures[tid]["asset"] = f"rbxassetid://{assets['image', tid]}"
        else:
            pixels[tid] = pack_pixels(tex.rgba, cache)
            textures[tid]["chunks"] = len(pixels[tid])
    meshes = {mid: {"center": _flat(m.center, 4),
                    **({"asset": f"rbxassetid://{assets['mesh', mid]}"} if assets else mesh_data(m.mesh))}
              for mid, m in build.meshes.items()}
    data = {"name": build.effect.name, "duration": build.effect.duration, "loop": build.effect.loop,
            **({"stops": [s.model_dump() for s in sorted(build.effect.stops, key=lambda s: s.at)]} if build.effect.stops else {}), "textures": textures,
            "meshes": meshes, "palette": [int(c) for c in np.round(hex_rgb(build.effect.palette.primary) * 255)]}
    if assets:
        data["layers"] = with_emitters(build)[0]
        if ("image", "") in assets:
            data["white"] = f"rbxassetid://{assets['image', '']}"
    else:
        data["layers"] = build.layers
    if sound:
        data["layers"] = [ir for ir in data["layers"] if not ir.get("stand_in")]
        data["soundtrack"] = f"rbxassetid://{sound}"
    return data, pixels


def effect_module(name: str, data: dict[str, Any], pixels: dict[str, list[str]], cache: Cache | None = None
                  ) -> tuple[Node, dict[str, str]]:
    """The effect as one ModuleScript, plus its readable sources by file name."""
    readable = "-- Generated by Snowflake. Edit the effect file instead.\nreturn " + luau(data) + "\n"
    parts: list[str] = []
    if len(readable) > CHUNK:
        parts = pack_data(data, cache)
        readable = ("-- Generated by Snowflake. Edit the effect file instead.\n"
                    f"-- This effect's data is too long for one script, so it is packed in Data_1 to Data_{len(parts)}.\n"
                    f"return {{ packed = {len(parts)} }}\n")
    sources = {
        "init.luau": (RUNTIME / "Main.luau").read_text(encoding="utf-8"),
        "Runtime.luau": (RUNTIME / "Runtime.luau").read_text(encoding="utf-8"),
        "Data.luau": readable,
    }
    chunks = [module(f"Texture_{tid}_{i}", f'return "{p}"\n') for tid, pieces in pixels.items()
              for i, p in enumerate(pieces, 1)]
    chunks += [module(f"Data_{i}", f'return "{p}"\n') for i, p in enumerate(parts, 1)]
    # Scripts may not put an uploaded image on a SurfaceAppearance, but they may copy one that already has it.
    surfaces = []
    solid = {ir["texture"]: ir.get("maps", {}) for ir in data["layers"] if "mesh" in ir} if "white" in data else {}
    for tid, maps in sorted(solid.items()):
        surfaces.append(Node("SurfaceAppearance", f"Surface_{tid}", [
            ("Content", "ColorMapContent", data["textures"][tid]["asset"]),
            ("Content", "EmissiveMaskContent", data["white"]),
            *(("Content", f"{kind.capitalize()}MapContent", data["textures"][m]["asset"]) for kind, m in maps.items())]))
    node = module(name, sources["init.luau"], module("Runtime", sources["Runtime.luau"]),
                  module("Data", sources["Data.luau"]), *chunks, *surfaces)
    return node, sources


def model_file(effect: Node) -> str:
    return to_xml([effect])


def aura_file(effects: list[Node]) -> str:
    """A folder for ReplicatedStorage with looping effects and the script that puts them on characters."""
    source = (RUNTIME / "Auras.client.luau").read_text(encoding="utf-8")
    # A Script with the Client run context also runs in ReplicatedStorage, so there is one thing to insert.
    wear = Node("Script", "Wear", [("token", "RunContext", 2), ("ProtectedString", "Source", source)])
    return to_xml([Node("Folder", "Auras", [], [wear, *effects])])


def preview_script(build: Build) -> str:
    """The LocalScript that binds the effect to a key and reports whether it loaded."""
    script = (RUNTIME / "Preview.client.luau").read_text(encoding="utf-8")
    for key, value in (("TRIGGER", build.effect.preview.trigger), ("CAMERA", build.effect.preview.camera),
                       ("STAGE", build.effect.preview.stage), ("EFFECT", build.effect.name)):
        script = script.replace(f"__{key}__", value)
    return script


def preview_place(build: Build, effect: Node) -> str:
    """A complete place: dark stage, bloom, a spawn point and a script that plays the effect on a key."""
    return place(Node("Folder", "Snowflake", [], [effect]), preview_script(build))


def place(contents: Node, script: str, clock: str = "00:00:00") -> str:
    solid = [("bool", "Anchored", True), ("bool", "Locked", True), ("token", "TopSurface", 0),
             ("token", "BottomSurface", 0)]
    floor = Node("Part", "Stage", [*solid, ("CoordinateFrame", "CFrame", (0, -8, 0)),
                                   ("Vector3", "size", (512, 16, 512)), ("Color3uint8", "Color3uint8", 0xFF2A303C),
                                   ("token", "Material", 816)])  # Concrete
    spawn = Node("SpawnLocation", "SpawnLocation", [
        *solid, ("CoordinateFrame", "CFrame", (0, 0.05, 0)), ("Vector3", "size", (8, 0.1, 8)),
        ("float", "Transparency", 1), ("bool", "CanCollide", False), ("bool", "Neutral", True),
        ("int", "Duration", 0)])
    lighting = Node("Lighting", "Lighting", [
        ("Color3", "Ambient", (70, 80, 105)), ("Color3", "OutdoorAmbient", (70, 80, 105)),
        ("float", "Brightness", 1.5), ("string", "TimeOfDay", clock), ("bool", "GlobalShadows", True),
    ], [Node("BloomEffect", "Bloom", [("float", "Intensity", 0.6), ("float", "Size", 24), ("float", "Threshold", 1.1)])])
    return to_xml([
        Node("Workspace", "Workspace", [], [floor, spawn]),
        lighting,
        Node("ReplicatedStorage", "ReplicatedStorage", [], [contents]),
        Node("StarterPlayer", "StarterPlayer", [], [Node("StarterPlayerScripts", "StarterPlayerScripts", [], [
            Node("LocalScript", "SnowflakePreview", [("ProtectedString", "Source", script)])])]),
    ])
