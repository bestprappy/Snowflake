"""Movement for things made of parts: pets, bosses, chests, machines. A few bones hold the parts; clips move the bones.

The file has everything in one place: bones, clips (idle, hit, ...), sequences and markers. It is baked to a Luau module that
moves the parts itself, so nothing has to be uploaded.
"""

from __future__ import annotations

import fnmatch
import itertools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field, ValidationError, model_validator

from .. import curves, roblox
from .. import project as files
from ..build import Result
from ..cache import Cache
from ..diagnostics import Diagnostic, SnowflakeError
from ..roblox import Node
from . import transforms as tf
from .spec import Name, NonNegative, Strict, Vec3

RUNTIME = Path(__file__).parent.parent / "runtime"
CHANNELS = {"move": 0.0, "turn": 0.0, "scale": 1.0}
MAX_BONES, MAX_CLIPS = 64, 40
Key = tuple[NonNegative, Vec3] | tuple[NonNegative, Vec3, str]


class Limits(Strict):
    move: Annotated[float, Field(gt=0)] = Field(20, description="Studs that a bone may move away from its place")
    turn: Annotated[float, Field(gt=0)] = Field(180, description="Degrees that it may turn around one axis; more for spinning things")
    scale: tuple[float, float] = Field((0.4, 2.0), description="Smallest and largest scale")


class Bone(Strict):
    parent: str | None = None
    at: Vec3 = Field((0, 0, 0), description="The point it turns around, in studs from the model's pivot")
    parts: list[str] = Field([], description="Names of the parts it holds; * and ? match any text, P5..P9 is a range. Parts that no "
                             "bone names belong to the first bone")
    limits: Limits = Limits()
    reach: Annotated[float, Field(ge=0)] | None = Field(None, description="How far its parts are from the point it turns around. If a part of a model is further "
                                                        "away, the model has changed and is moved in one piece")


class Box(Strict):
    name: Name
    size: Vec3
    at: Vec3
    turn: Vec3 = (0, 0, 0)
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#C98A5A"


class Chain(Strict):
    upper: str
    lower: str
    end: Vec3 = Field(description="Where the foot or hand is at rest, from the model's pivot")
    bend: Literal[1, -1] = Field(1, description="1 bends the middle forward like a knee, -1 backward like an elbow")


class Track(Strict):
    move: Annotated[list[Key], Field(min_length=1, max_length=200)] | None = Field(None, description="[seconds, [x, y, z], easing] in studs")
    turn: Annotated[list[Key], Field(min_length=1, max_length=200)] | None = Field(None, description="[seconds, [x, y, z], easing] in degrees")
    scale: Annotated[list[Key], Field(min_length=1, max_length=200)] | None = Field(None, description="[seconds, [x, y, z], easing]; 1 is normal")


class PartMarker(Strict):
    name: Name
    time: NonNegative
    effect: str | None = Field(None, description="Snowflake effect of this project that starts here")
    sound: str | None = Field(None, description="rbxassetid://... is played; any other text is only handed to the game")
    bone: str | None = Field(None, description="Where the effect starts. Default: the first bone")
    position: Vec3 = (0, 0, 0)


class PartClip(Strict):
    duration: Annotated[float, Field(ge=0.05, le=60)]
    loop: bool = False
    fade: Annotated[float, Field(ge=0, le=5)] = Field(0.15, description="Seconds in which it takes over from the clip before it")
    tracks: dict[str, Track]
    reach: dict[str, Annotated[list[Key], Field(min_length=1, max_length=200)]] = Field({}, description="For each chain: how far its end is from its "
                                                                                       "resting place, from the pivot. Turns the two bones")
    markers: list[PartMarker] = []  # noqa: RUF012


class Step(Strict):
    clip: str
    times: Annotated[int, Field(ge=1, le=1000)] = 1
    fade: Annotated[float, Field(ge=0, le=5)] | None = None


class PartMotion(Strict):
    version: Literal[1]
    name: Name
    description: str | None = None
    model: str | None = Field(None, description="Name of a model measured with `parts measure`; replaces `boxes`")
    ground: float | None = Field(0, description="Height of the ground from the pivot, or null for things that fly")
    boxes: list[Box] = Field([], description="A simple stand-in for pictures and checks")
    scale: Annotated[float, Field(gt=0)] | None = Field(None, description="Scale of the model when it was measured. With it, the player adapts to "
                                                       "models of any scale; without it, all lengths are studs")
    height: Annotated[float, Field(gt=0)] | None = None
    type: str | None = Field(None, description="Type of rig, as `snowflake animation rig presets` lists them")
    bones: Annotated[dict[Name, Bone], Field(min_length=1, max_length=MAX_BONES)]
    chains: dict[Name, Chain] = {}  # noqa: RUF012
    clips: Annotated[dict[Name, PartClip], Field(min_length=1, max_length=MAX_CLIPS)]
    sequences: dict[Name, Annotated[list[Step], Field(min_length=1, max_length=50)]] = {}  # noqa: RUF012

    @model_validator(mode="after")
    def _fits_together(self):
        def need(ok: bool, text: str):
            if not ok:
                raise ValueError(text)

        seen: set[str] = set()
        for name, bone in self.bones.items():
            need(bone.parent is None or bone.parent in seen, f"the bone '{name}' must come after its parent '{bone.parent}'")
            need(bone.limits.scale[0] < bone.limits.scale[1], f"the bone '{name}': the smallest scale comes first")
            seen.add(name)
        for name, chain in self.chains.items():
            need(chain.lower in self.bones and self.bones[chain.lower].parent == chain.upper, f"the chain '{name}': '{chain.lower}' must hang on '{chain.upper}'")
        for name, clip in self.clips.items():
            for bone, track in clip.tracks.items():
                need(bone in self.bones, f"clip '{name}': there is no bone '{bone}'; there are {', '.join(self.bones)}")
                for channel in CHANNELS:
                    last = -1.0
                    for key in getattr(track, channel) or []:
                        where = f"clip '{name}', {bone}.{channel}"
                        need(key[0] > last, f"{where}: keys must come one after the other")
                        need(key[0] <= clip.duration + 1e-6, f"{where}: the key at {key[0]:g} s comes after the end ({clip.duration:g} s)")
                        need(len(key) < 3 or key[2] in curves.EASINGS, f"{where}: unknown easing; there are {', '.join(curves.EASINGS)}")
                        last = key[0]
            for chain, keys in clip.reach.items():
                need(chain in self.chains, f"clip '{name}': there is no chain '{chain}'")
                need(all(a[0] < b[0] for a, b in itertools.pairwise(keys)) and keys[-1][0] <= clip.duration + 1e-6, f"clip '{name}': the keys of '{chain}' are not in order")
            for m in clip.markers:
                need(m.time <= clip.duration, f"clip '{name}': the marker '{m.name}' comes after the end")
                need(m.bone is None or m.bone in self.bones, f"clip '{name}': the marker '{m.name}' names an unknown bone")
        for name, steps in self.sequences.items():
            need(name not in self.clips, f"'{name}' is a clip and a sequence")
            for i, step in enumerate(steps):
                need(step.clip in self.clips, f"sequence '{name}': there is no clip '{step.clip}'")
                need(i == 0 or steps[i - 1].clip != step.clip, f"sequence '{name}': use `times` to repeat '{step.clip}'")
        return self


def parse(data: Any, label: str = "parts motion") -> PartMotion:
    try:
        return PartMotion.model_validate(data)
    except ValidationError as err:
        raise SnowflakeError(*(Diagnostic("SF930", "error", f"{label}: {'.'.join(map(str, e['loc']))}: {e['msg'].removeprefix('Value error, ')}",
                                          ".".join(map(str, e["loc"])) or None) for e in err.errors())) from None


@dataclass
class Piece:
    """A part at rest, from the pivot of its model."""

    name: str
    size: np.ndarray
    at: np.ndarray
    turn: np.ndarray  # [3, 3]
    color: tuple[float, float, float]
    ball: bool = False


def pieces_of(raw: dict[str, Any]) -> list[Piece]:
    return [Piece(r["name"], np.array(r["size"], float), np.array(r["cframe"][:3], float), np.array(r["cframe"][3:], float).reshape(3, 3),
                  tuple(r["color"]), r.get("ball", False)) for r in raw["parts"]]


def load_model(name: str, root: Path) -> list[Piece]:
    path = root / "rigs" / f"{name}.parts.json"
    if not path.is_file():
        raise SnowflakeError.make("SF903", f"No measured model named '{name}'", hint=f"Select it in Studio and run: snowflake animation parts measure {name}")
    try:
        return pieces_of(json.loads(files.inside(path).read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError) as err:
        raise SnowflakeError.make("SF903", f"{path.name} cannot be read: {err}") from None


def matches(pattern: str, name: str) -> bool:
    """`Name` is every part with that name; `Name#2` only the second one."""
    if "#" not in pattern:
        name = name.split("#")[0]
    if ".." in pattern:
        first, last = pattern.split("..", 1)
        stem = first.rstrip("0123456789")
        numbers = first[len(stem):], last.removeprefix(stem), name[len(stem):]
        return name.startswith(stem) and all(n.isdigit() for n in numbers) and int(numbers[0]) <= int(numbers[2]) <= int(numbers[1])
    return fnmatch.fnmatchcase(name, pattern)


@dataclass
class Rig:
    motion: PartMotion
    pieces: list[Piece]
    holder: list[str] = field(default_factory=list)  # the bone of each piece

    def __post_init__(self):
        first = next(iter(self.motion.bones))
        self.holder = [next((b for b in reversed(self.motion.bones) if any(matches(p, piece.name) for p in self.motion.bones[b].parts)), first)
                       for piece in self.pieces]

    def value(self, clip: PartClip, bone: str, channel: str, time) -> np.ndarray:
        keys = getattr(clip.tracks[bone], channel) if bone in clip.tracks else None
        if not keys:
            return np.full(3, CHANNELS[channel])
        return np.array(curves.evaluate(keys, time), float)

    def bones_at(self, clip: PartClip, time: float) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Place, turn and scale of every bone. Mirror of `solve` in runtime/PartMotion.luau."""
        out: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for name, bone in self.motion.bones.items():
            move, turn, scale = (self.value(clip, name, c, time) for c in CHANNELS)
            own = tf.euler(turn)
            if bone.parent:
                at, above, size = out[bone.parent]
                step = size * (np.array(bone.at) - self.motion.bones[bone.parent].at) + move
                out[name] = at + above @ step, above @ own, size * scale
            else:
                out[name] = np.array(bone.at, float) + move, own, scale
        return out

    def pieces_at(self, clip: PartClip, time: float) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Middle, turn and size of every piece."""
        bones, out = self.bones_at(clip, time), []
        for piece, name in zip(self.pieces, self.holder):
            at, turn, scale = bones[name]
            out.append((at + turn @ (scale * (piece.at - self.motion.bones[name].at)), turn @ piece.turn,
                        piece.size * np.linalg.norm(scale[:, None] * piece.turn, axis=0)))
        return out


def expand(data: Any, root: Path) -> Any:
    """Fills in `rig: <name>` (bones and model from rigs/) and `movements:` (ready-made clips; the file's own clips win)."""
    from . import bones, moves

    if not isinstance(data, dict):
        return data
    data = dict(data)
    if rig := data.pop("rig", None):
        data = {k: v for k, v in bones.load(rig, root).items() if k != "name" and k in PartMotion.model_fields} | data
    if wanted := data.pop("movements", None):
        wanted = {"type": data.get("type", "blob")} | (wanted if isinstance(wanted, dict) else {})
        try:
            made = moves.make(wanted.pop("type"), size=data.get("height") or 1, bones=list(data.get("bones", {})), **wanted)
        except TypeError as err:
            raise SnowflakeError.make("SF930", f"movements: {err}", hint="It takes type, weight, speed, energy and only") from None
        data["clips"] = made | data.get("clips", {})
        data["sequences"] = {k: v for k, v in moves.SEQUENCES.get(data.get("type"), {}).items() if all(s["clip"] in made for s in v)} | data.get("sequences", {})
    return data


def solve_reach(rig: Rig) -> None:
    """Turns `reach` into turns of the two bones, 30 for each second."""
    from . import bones

    for clip in rig.motion.clips.values():
        for name, keys in clip.reach.items():
            chain = rig.motion.chains[name]
            times = np.linspace(0, clip.duration, min(200, max(2, round(clip.duration * 30) + 1)))
            found = [bones.reach(rig, lambda t, c=clip: rig.bones_at(c, t), chain, np.array(chain.end) + curves.evaluate(keys, t), t) for t in times]
            for i, bone in enumerate((chain.upper, chain.lower)):
                track = clip.tracks.setdefault(bone, Track())
                track.turn = [(round(float(t), 4), (round(f[i], 3), 0.0, 0.0)) for t, f in zip(times, found)]


def load_rig(motion: PartMotion, root: Path) -> Rig:
    rig = _load_rig(motion, root)
    solve_reach(rig)
    return rig


def _load_rig(motion: PartMotion, root: Path) -> Rig:
    if motion.model:
        return Rig(motion, load_model(motion.model, root))
    return Rig(motion, [Piece(b.name, np.array(b.size, float), np.array(b.at, float), tf.euler(np.array(b.turn, float)),
                              tuple(int(b.color[i:i + 2], 16) / 255 for i in (1, 3, 5))) for b in motion.boxes])


# --- checks

@dataclass
class Finding:
    code: str
    severity: str
    message: str
    clip: str | None = None
    time: float | None = None
    hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


def check(rig: Rig, root: Path, rate: int = 60) -> list[Finding]:
    """Every frame of every clip."""
    motion, out = rig.motion, []
    if not rig.pieces:
        out.append(Finding("SF932", "warning", "There are no parts to look at, so the ground and the part names are not checked",
                           hint="Add `boxes`, or measure a model with `snowflake animation parts measure`"))
    for name, bone in motion.bones.items():
        for pattern in bone.parts if rig.pieces else []:
            if not any(matches(pattern, p.name) for p in rig.pieces):
                out.append(Finding("SF931", "error", f"The bone '{name}' holds '{pattern}', but the model has no such part"))
    for bone in motion.bones if rig.pieces else []:
        used = any(bone in c.tracks for c in motion.clips.values())
        if used and bone not in rig.holder and not any(b.parent == bone for b in motion.bones.values()):
            out.append(Finding("SF932", "warning", f"The bone '{bone}' moves, but holds no part"))
    for name, clip in motion.clips.items():
        out += _check_clip(rig, name, clip, root, rate)
    return out


def _check_clip(rig: Rig, name: str, clip: PartClip, root: Path, rate: int) -> list[Finding]:
    out: list[Finding] = []
    times = np.linspace(0, clip.duration, max(2, round(clip.duration * rate) + 1))
    still = True
    for bone in clip.tracks:
        limits = rig.motion.bones[bone].limits
        for channel, rest in CHANNELS.items():
            keys = getattr(clip.tracks[bone], channel)
            if not keys:
                continue
            where = f"{bone}.{channel}"
            values = np.array([rig.value(clip, bone, channel, t) for t in times])
            still = still and np.abs(values - values[0]).max() < 1e-6 and np.abs(values - rest).max() < 1e-6
            low, high = limits.scale if channel == "scale" else (-getattr(limits, channel), getattr(limits, channel))
            size = np.linalg.norm(values, axis=1) if channel == "move" else values
            worst = np.maximum(low - size, size - high)
            worst = worst if worst.ndim == 1 else worst.max(1)
            if worst.max() > 1e-6:
                i = int(worst.argmax())
                shown = f"{np.atleast_1d(size[i])[np.abs(np.atleast_1d(size[i]) - rest).argmax()]:.2f}"
                out.append(Finding("SF933", "error", f"{where} reaches {shown}, the limit is {low:g} to {high:g}" if channel != "move" else
                                   f"{where} reaches {shown} studs, the limit is {high:g}", name, round(float(times[i]), 3),
                                   f"Change the key, or `limits` of the bone '{bone}'"))
            for a, b in itertools.pairwise(keys):
                if b[0] - a[0] < 1 / 60 - 1e-9 and a[1] != b[1] and (len(b) < 3 or b[2] != "step"):
                    out.append(Finding("SF934", "warning", f"{where}: two keys are only {1000 * (b[0] - a[0]):.0f} ms apart, less than one frame", name, a[0]))
            if clip.loop:
                apart = np.abs(values[-1] - values[0])
                if channel == "turn":  # a full round looks the same
                    apart = np.abs((apart + 180) % 360 - 180)
                if apart.max() > {"move": 0.02, "turn": 0.5, "scale": 0.01}[channel]:
                    out.append(Finding("SF935", "error", f"{where} ends {apart.max():.2f} away from where the loop begins", name, clip.duration,
                                       "Give the last key the value of the first"))
    if still:
        out.append(Finding("SF937", "warning", "Nothing moves", name))
    if rig.pieces and rig.motion.ground is not None:
        def lowest(places) -> float:
            return min(float(at[1] - _reach(turn, size, piece.ball)) for (at, turn, size), piece in zip(places, rig.pieces))

        rest = lowest([(p.at, p.turn, p.size) for p in rig.pieces])
        depths = np.array([lowest(rig.pieces_at(clip, t)) for t in times])
        if depths.min() < min(rest, rig.motion.ground) - 0.1:
            i = int(depths.argmin())
            out.append(Finding("SF936", "warning", f"Parts go {rig.motion.ground - depths[i]:.2f} studs into the ground", name, round(float(times[i]), 3)))
    for m in clip.markers:
        if m.effect:
            files.find_part(m.effect, root / "effects")
    return out


def _reach(turn: np.ndarray, size: np.ndarray, ball: bool) -> float:
    """How far a part reaches down from its middle."""
    down = turn[1] * size / 2
    return float(np.linalg.norm(down) if ball else np.abs(down).sum())


# --- Roblox

def data(motion: PartMotion) -> dict[str, Any]:
    names = list(motion.bones)
    clips = {}
    for name, clip in motion.clips.items():
        tracks = {}
        for bone, track in clip.tracks.items():
            rows = {}
            for channel in CHANNELS:
                if keys := getattr(track, channel):
                    even = [(k[0] / clip.duration, *k[1:]) for k in keys]
                    rows[channel] = curves.sample_vec(even, clip.duration)
            if rows:
                tracks[bone] = rows
        clips[name] = {"duration": clip.duration, "loop": clip.loop, "fade": clip.fade, "tracks": tracks,
                       "markers": [{k: v for k, v in m.model_dump().items() if v is not None} | ({"effect": f"{motion.name}_{m.effect}"} if m.effect else {})
                                   for m in sorted(clip.markers, key=lambda m: m.time)]}
    more = {k: v for k, v in (("scale", motion.scale), ("height", motion.height), ("type", motion.type)) if v}
    return {"name": motion.name, **more,
            "bones": [{"name": n, "at": list(motion.bones[n].at), "parts": motion.bones[n].parts, **({"reach": r} if (r := motion.bones[n].reach) is not None else {}),
                       **({"parent": names.index(p) + 1} if (p := motion.bones[n].parent) else {})} for n in names],
            "clips": clips, "sequences": {n: [s.model_dump(exclude_none=True) for s in steps] for n, steps in motion.sequences.items()}}


def module(motion: PartMotion) -> Node:
    main = ('--!nonstrict\n-- Generated by Snowflake. Needs no upload. From a LocalScript:\n'
            '--   local Motion = require(path.to.this.module)\n'
            '--   local moving = Motion:bind(model)       -- its parts are anchored\n'
            f'--   moving:play("{next(iter(motion.clips))}")\n'
            '--   moving:play("...", { add = true })      -- on top of what is playing\n'
            '--   moving.onMarker = function(marker, clip) end\n'
            '--   moving:start()                          -- or call moving:step(dt, pivot) yourself\n'
            'local PartMotion = require(script:WaitForChild("PartMotion"))\nreturn PartMotion.new(script, require(script:WaitForChild("Data")))\n')
    return roblox.module(motion.name, main, roblox.module("PartMotion", (RUNTIME / "PartMotion.luau").read_text(encoding="utf-8")),
                         roblox.module("Data", "-- Generated by Snowflake. Edit the .parts.yaml file instead.\nreturn " + roblox.luau(data(motion)) + "\n"))


def library(name: str, rigs: dict[str, dict[str, Any]], styles: dict[str, dict[str, Any]] | None = None) -> Node:
    """Many rigs in one module. Rigs of one type share their movements, which are in heights, so nothing is stored twice.

    `styles`: {set: {"type", "weight", "speed", "energy", "only"}}; a rig picks one with `style`, or gets the plain set of its type.
    """
    from . import bones, moves

    made, out = {}, {}
    for key, rig in rigs.items():
        style = rig.get("style", rig["type"])
        if style not in made:
            wanted = {"type": rig["type"]} | (styles or {}).get(style, {})
            kind = wanted.pop("type")
            every = {b: {**bones.ANY, **({"parent": p} if p else {})} for b, p in bones.PRESETS[kind][1].items()}
            clips = moves.make(kind, bones=list(every), **wanted)
            motion = parse({"version": 1, "name": style if style[0].isalpha() else f"s{style}", "bones": every, "clips": clips,
                            "sequences": {k: v for k, v in moves.SEQUENCES.get(kind, {}).items() if all(x["clip"] in clips for x in v)}})
            whole = data(motion)
            made[style] = {"clips": whole["clips"], "sequences": whole["sequences"]}
        own = parse({"version": 1, "name": "rig", "bones": rig["bones"], "clips": {"none": {"duration": 1, "tracks": {}}}})
        out[key] = {"set": style, "type": rig["type"], "scale": rig.get("scale", 1), "height": rig.get("height", 1), "bones": data(own)["bones"]}
    main = (f'--!nonstrict\n-- Generated by Snowflake: {len(out)} rigs. Needs no upload. From a LocalScript:\n'
            '--   local Library = require(path.to.this.module)\n'
            f'--   local moving = Library:rig("{next(iter(out))}"):bind(model)\n'
            'local PartMotion = require(script:WaitForChild("PartMotion"))\nreturn PartMotion.new(script, {\n\tname = script.Name, sets = require(script:WaitForChild("Sets")), rigs = require(script:WaitForChild("Rigs")),\n})\n')
    return roblox.module(name, main, roblox.module("PartMotion", (RUNTIME / "PartMotion.luau").read_text(encoding="utf-8")),
                         roblox.module("Sets", "-- Generated by Snowflake: movements.\nreturn " + roblox.luau(made) + "\n"),
                         roblox.module("Rigs", "-- Generated by Snowflake: bones and their parts.\nreturn " + roblox.luau(out) + "\n"))


def blend(motion: PartMotion, first: str, second: str, amount: float, name: str) -> PartMotion:
    """A new clip between two others. Both are stretched to a duration in between."""
    for n in (first, second):
        if n not in motion.clips:
            raise SnowflakeError.make("SF005", f"There is no clip '{n}'", hint=f"There are {', '.join(motion.clips)}")
    a, b = motion.clips[first], motion.clips[second]
    seconds = a.duration + (b.duration - a.duration) * amount
    rig, tracks = Rig(motion, []), {}
    steps = max(8, min(120, math.ceil(seconds * 30)))
    for bone in {**a.tracks, **b.tracks}:
        rows = {}
        for channel, rest in CHANNELS.items():
            x, y = (np.array([rig.value(c, bone, channel, c.duration * i / steps) for i in range(steps + 1)]) for c in (a, b))
            mixed = x + (y - x) * amount
            if np.abs(mixed - rest).max() > 1e-6:
                rows[channel] = [(round(seconds * i / steps, 4), tuple(round(float(v), 4) for v in mixed[i])) for i in range(steps + 1)]
                rows[channel][-1] = (round(seconds, 4), rows[channel][-1][1])
        if rows:
            tracks[bone] = rows
    nearer = a if amount < 0.5 else b
    markers = [m.model_copy(update={"time": round(m.time / nearer.duration * seconds, 4)}) for m in nearer.markers]
    clip = PartClip.model_validate({"duration": round(seconds, 4), "loop": a.loop and b.loop, "fade": nearer.fade, "tracks": tracks, "markers": [m.model_dump() for m in markers]})
    return motion.model_copy(update={"clips": motion.clips | {name: clip}})


def model_node(rig: Rig) -> Node:
    parts = []
    for p in rig.pieces:
        r, g, b = (round(c * 255) for c in p.color)
        parts.append(Node("Part", p.name, [("bool", "Anchored", True), ("bool", "CanCollide", False), ("token", "TopSurface", 0), ("token", "BottomSurface", 0),
                                           ("CoordinateFrame", "CFrame", [*p.at, *p.turn.ravel()]), ("Vector3", "size", tuple(p.size)),
                                           ("Color3uint8", "Color3uint8", 0xFF000000 | r << 16 | g << 8 | b), ("token", "Material", 272)],
                          [Node("SpecialMesh", "Mesh", [("token", "MeshType", 3)])] if p.ball else []))
    return Node("Model", f"{rig.motion.name}_model", [], parts)


def package(rig: Rig, root: Path, cache: Cache | None = None) -> dict[str, bytes]:
    motion = rig.motion
    made = module(motion)
    effects = []
    for name in dict.fromkeys(m.effect for c in motion.clips.values() for m in c.markers if m.effect):
        child = files.load_effect(files.find_part(name, root / "effects"))
        effects.append(Result(child.model_copy(update={"name": f"{motion.name}_{name}"}), "high", cache or Cache(None)).module)
    folder = Node("Folder", "Snowflake", [], [made, *effects])
    out = {f"{motion.name}.package.rbxmx": roblox.to_xml([folder])}
    if rig.pieces:
        script = (RUNTIME / "PartPreview.client.luau").read_text(encoding="utf-8").replace("__MOTION__", motion.name)
        out[f"{motion.name}.preview.rbxlx"] = roblox.place(Node("Folder", "Snowflake", [], [made, *effects, model_node(rig)]), script, "12:00:00")
    return {k: v.encode() for k, v in out.items()}


# --- pictures

def body(rig: Rig, clip: PartClip):
    from .draw import FLAG  # noqa: F401  (same renderer, same box format)

    def boxes(time: float) -> list[tuple]:
        t = time % clip.duration if clip.loop else min(time, clip.duration)
        return [(at - size / 2, at + size / 2, piece.color, turn, at) for (at, turn, size), piece in zip(rig.pieces_at(clip, t), rig.pieces)]

    return boxes


def renderer(rig: Rig, clip: PartClip, view: str, size: int):
    from .. import render, spec
    from ..compiler import compile_effect

    empty = spec.parse_effect({"version": 1, "name": "nothing", "duration": max(clip.duration, 0.1),
                               "layers": [{"name": "nothing", "type": "light", "range": 1, "brightness": 0}]})
    r = render.Renderer(compile_effect(empty, "high"), size, size, "side", body(rig, clip))
    low = np.min([p.at - np.max(p.size) / 2 for p in rig.pieces], axis=0)
    high = np.max([p.at + np.max(p.size) / 2 for p in rig.pieces], axis=0)
    middle, far = (low + high) / 2, 1.9 * float(np.linalg.norm(high - low))
    way = {"front": (-0.35, 0.25, -1), "side": (1, 0.2, -0.1), "back": (0.4, 0.35, 1), "top": (0.001, 1, -0.05)}[view]
    r.home = middle + far * np.array(way) / math.hypot(*way), middle, 40.0
    r.aim(*r.home)
    return r


def sheet(rig: Rig, count: int = 8, view: str = "front", size: int = 240):
    """One row for each clip, from left to right."""
    from PIL import Image, ImageDraw

    clips = rig.motion.clips
    out = Image.new("RGB", (count * size, len(clips) * size))
    for y, (name, clip) in enumerate(clips.items()):
        r = renderer(rig, clip, view, size)
        for x in range(count):
            t = clip.duration * x / (count if clip.loop else max(count - 1, 1))
            picture = r.frame(t)
            ImageDraw.Draw(picture).text((6, 5), f"{name if x == 0 else ''} {t:.2f}s", fill=(235, 240, 250))
            out.paste(picture, (x * size, y * size))
    return out
