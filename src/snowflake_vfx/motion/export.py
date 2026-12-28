"""Turns a motion into Roblox keyframes, a module that plays it, and a preview place."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .. import project as files
from .. import roblox, spec
from ..build import Result
from ..cache import Cache
from ..roblox import Node
from . import transforms as tf
from .evaluate import Animator
from .rig import ROOT, Rig
from .spec import EffectAt, Motion

RUNTIME = Path(__file__).parent.parent / "runtime"
PRIORITY = {"Idle": 0, "Movement": 1, "Action": 2, "Action2": 3, "Action3": 4, "Action4": 5}
HIDDEN = "Snowflake"  # the marker that tells the player to start an effect or the trail


@dataclass
class Clip:
    times: np.ndarray
    turns: dict[str, np.ndarray]  # by part: quaternions of the joint that holds it, [K, 4]
    root_move: np.ndarray  # [K, 3]
    markers: list[tuple[float, str, str]]
    samples: int


def compile_clip(animator: Animator, rate: int = 60, tolerance: float = 0.6) -> Clip:
    """Every frame of the motion, without the keyframes that Roblox would fill in just the same.

    `tolerance` is how many degrees any joint may differ from the full animation.
    """
    motion = animator.motion
    markers = _markers(animator)
    times = np.linspace(0, motion.duration, max(2, round(motion.duration * rate) + 1))
    times = np.unique(np.round(np.concatenate([times, [m[0] for m in markers]]), 5))
    s = animator.at(times)
    parts = [j.part for j in animator.rig.joints]
    turns = np.stack([tf.quaternion(s.joints[j.name][0]) for j in animator.rig.joints], 1)  # [T, J, 4]
    move = s.joints["Root"][1]
    keep = {0, len(times) - 1, *(int(np.abs(times - m[0]).argmin()) for m in markers)}
    todo = [(a, b) for a, b in zip(sorted(keep), sorted(keep)[1:])]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        t = (times[a + 1:b] - times[a]) / (times[b] - times[a])
        guess = tf.slerp(turns[None, a], turns[None, b], np.repeat(t[:, None], len(parts), 1))
        wrong = 2 * np.degrees(np.arccos(np.clip(np.abs((guess * turns[a + 1:b]).sum(-1)), 0, 1))).max(1)
        slid = np.linalg.norm(move[a] + (move[b] - move[a]) * t[:, None] - move[a + 1:b], axis=-1) / 0.012
        error = np.maximum(wrong / tolerance, slid)
        if error.max() > 1:
            middle = a + 1 + int(error.argmax())
            keep.add(middle)
            todo += [(a, middle), (middle, b)]
    keep = sorted(keep)
    return Clip(times[keep], {p: turns[keep, i] for i, p in enumerate(parts)}, move[keep], markers, len(times))


def _markers(animator: Animator) -> list[tuple[float, str, str]]:
    motion = animator.motion
    out = [(m.time, m.name, "") for m in motion.markers]
    out += [(motion.start_of(e), HIDDEN, f"effect {i}") for i, e in enumerate(motion.effects, 1)]
    if window := swing(animator):
        out += [(window[0], HIDDEN, "trail on"), (window[1], HIDDEN, "trail off")]
    return sorted((round(t, 5), n, v) for t, n, v in out)


def swing(animator: Animator) -> tuple[float, float] | None:
    """When the blade is fast enough to draw a trail."""
    motion = animator.motion
    if not motion.weapon:
        return None
    times = np.linspace(0, motion.duration, max(2, round(motion.duration * 120)))
    speed = np.linalg.norm(np.diff(animator.tip(animator.at(times)), axis=0), axis=-1) / np.diff(times)
    if speed.max() < 40:
        return None
    peak = first = last = int(speed.argmax())
    while first > 0 and speed[first - 1] > 0.3 * speed[peak]:
        first -= 1
    while last < len(speed) - 1 and speed[last + 1] > 0.3 * speed[peak]:
        last += 1
    return float(times[first]), float(times[last + 1])


def sequence(motion: Motion, clip: Clip, rig: Rig) -> Node:
    """The KeyframeSequence, which Studio's Animation Editor and uploads understand."""
    frames = []
    for i, time in enumerate(clip.times):
        poses = {ROOT: Node("Pose", ROOT, [("CoordinateFrame", "CFrame", (0, 0, 0)), ("float", "Weight", 0)])}
        for j in rig.joints:
            m = tf.matrix(clip.turns[j.part][i])
            at = clip.root_move[i] if j.name == "Root" else np.zeros(3)
            poses[j.part] = Node("Pose", j.part, [("CoordinateFrame", "CFrame", [*at, *m.ravel()]), ("float", "Weight", 1),
                                                 ("token", "EasingStyle", 0), ("token", "EasingDirection", 0)])
            poses[j.parent].children.append(poses[j.part])
        marks = [Node("KeyframeMarker", n, [("string", "Value", v)]) for t, n, v in clip.markers if abs(t - time) < 1e-4]
        frames.append(Node("Keyframe", "Keyframe", [("float", "Time", float(time))], [poses[ROOT], *marks]))
    return Node("KeyframeSequence", motion.name, [("bool", "Loop", motion.loop), ("token", "Priority", PRIORITY[motion.priority]),
                                                  ("float", "AuthoredHipHeight", rig.hip_height)], frames)


def clip_data(animator: Animator, clip: Clip) -> dict[str, Any]:
    """The same for the Luau module. Turns are x, y, z, w as CFrame.new takes them."""
    motion, rig = animator.motion, animator.rig
    joints = [{"part": j.part, "parent": j.parent} for j in rig.joints]
    frames = []
    for i, time in enumerate(clip.times):
        q = np.concatenate([np.roll(clip.turns[j.part][i], -1) for j in rig.joints])
        frames.append({"time": round(float(time), 5), "root": [round(float(x), 4) + 0.0 for x in clip.root_move[i]],
                       "turns": [round(float(x), 5) + 0.0 for x in q]})
    data = {"name": motion.name, "duration": motion.duration, "loop": motion.loop, "priority": motion.priority, "hip_height": rig.hip_height,
            "joints": joints, "frames": frames, "markers": [{"time": t, "name": n, "value": v} for t, n, v in clip.markers],
            "effects": [{"module": effect_name(motion, i), "position": list(e.position), "rotation": list(e.rotation)}
                        for i, e in enumerate(motion.effects, 1)]}
    if animator.boxes:
        data["weapon"] = [{"name": n, "at": [round(float(x), 4) for x in at], "size": [round(float(x), 4) for x in size]} for n, at, size in animator.boxes]
    if motion.asset:
        data["asset"] = f"rbxassetid://{motion.asset}"
    return data


def effect_name(motion: Motion, number: int) -> str:
    return f"{motion.name}_effect_{number}"


def _one_effect(motion: Motion, at: EffectAt, number: int, folder: Path) -> spec.Effect:
    """An effect of the motion as an effect of its own; where it stands and when it starts is up to the player."""
    child = files.load_effect(files.find_part(at.effect, folder / "effects"))
    whole = spec.parse_effect({"version": 1, "name": effect_name(motion, number), "duration": child.duration, "loop": child.loop,
                               "stops": [s.model_dump() for s in child.stops], "palette": child.palette.model_dump(),
                               "layers": [{"name": "e", "type": "effect", "effect": at.effect, "scale": at.scale}]})
    layer = whole.layers[0]
    return whole.model_copy(update={"layers": files._placed(child, layer, whole)})


def effects(motion: Motion, folder: Path, cache: Cache | None = None) -> list[Result]:
    return [Result(_one_effect(motion, e, i, folder), "high", cache or Cache(None)) for i, e in enumerate(motion.effects, 1)]


def together(motion: Motion, folder: Path) -> spec.Effect | None:
    """All effects of the motion on one timeline, for pictures."""
    if not motion.effects:
        return None
    layers, stops, end = [], [], motion.duration
    empty = spec.parse_effect({"version": 1, "name": motion.name, "duration": 60, "layers": [{"name": "nothing", "type": "light", "range": 1}]})
    for i, e in enumerate(motion.effects, 1):
        child = files.load_effect(files.find_part(e.effect, folder / "effects"))
        at = spec.EffectLayer(name=f"e{i}", type="effect", effect=e.effect, start=motion.start_of(e), scale=e.scale,
                              transform={"position": e.position, "rotation": e.rotation})
        layers += [x for x in files._placed(child, at, empty) if x.type not in ("camera",)]
        end = max(end, motion.start_of(e) + child.duration)
    return empty.model_copy(update={"layers": layers, "stops": stops, "duration": end})


def module(data: dict[str, Any]) -> Node:
    main = ('--!nonstrict\n-- Generated by Snowflake. Usage from a LocalScript:\n'
            '--   local motion = require(path.to.this.module)\n'
            '--   local playing = motion:play(character)      -- options: { speed = 0.5, fade = 0.1, effects = false }\n'
            '--   playing.track:GetMarkerReachedSignal("Impact"):Connect(function() ... end)\n'
            'local Motion = require(script:WaitForChild("Motion"))\nreturn Motion.new(script, require(script:WaitForChild("Data")))\n')
    source = "-- Generated by Snowflake. Edit the motion file instead.\nreturn " + roblox.luau(data) + "\n"
    return roblox.module(data["name"], main, roblox.module("Motion", (RUNTIME / "Motion.luau").read_text(encoding="utf-8")), roblox.module("Data", source))


def preview_script(motion: Motion, key: str) -> str:
    text = (RUNTIME / "MotionPreview.client.luau").read_text(encoding="utf-8")
    return text.replace("__TRIGGER__", key.upper()).replace("__MOTION__", motion.name)


@dataclass
class Package:
    motion: Motion
    clip: Clip
    module: Node
    effects: list[Result]
    files: dict[str, bytes]


def package(animator: Animator, folder: Path, key: str = "F", cache: Cache | None = None) -> Package:
    motion = animator.motion
    clip = compile_clip(animator)
    node = module(clip_data(animator, clip))
    made = effects(motion, folder, cache)
    everything = Node("Folder", "Snowflake", [], [node, *(r.module for r in made)])
    script = preview_script(motion, key)
    out = {f"{motion.name}.rbxmx": roblox.to_xml([sequence(motion, clip, animator.rig)]),
           f"{motion.name}.package.rbxmx": roblox.to_xml([everything]),
           f"{motion.name}.preview.rbxlx": roblox.place(everything, script, "12:00:00")}
    return Package(motion, clip, node, made, {k: v.encode() for k, v in out.items()})
