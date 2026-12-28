"""Starting points: key-pose files in library/, and movements that come from formulas."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from .. import project as files
from ..diagnostics import SnowflakeError
from .spec import Motion, parse

LIBRARY = Path(__file__).parent / "library"
SUFFIX = ".motion.yaml"


def _wave(phase: float, shift: float = 0.0) -> float:
    return math.sin(2 * math.pi * (phase + shift))


def _r(*values: float) -> list[float]:
    return [round(v, 3) + 0.0 for v in values]


def locomotion(speed: float, run: bool, energy: float) -> dict[str, Any]:
    """Walking or running in place. While a foot is down it moves back exactly as fast as the ground would."""
    duty = 0.34 if run else 0.6  # share of the round that a foot is down
    reach = min(2.5 if run else 2.1, 0.6 + speed * (0.13 if run else 0.24))  # studs that the ground passes under one step
    duration = reach / speed / duty
    count, poses, keys = 20, {}, []

    def foot(phase: float, x: float) -> dict[str, Any]:
        phase %= 1
        front = -reach * 0.5 - (0.1 if run else 0)
        if phase < duty:
            t = phase / duty
            pitch = (12 * (1 - t / 0.18) if t < 0.18 and not run else 0) - (30 if run else 26) * max(0, (t - 0.68) / 0.32) ** 1.5
            return {"at": _r(x, 0, front + reach * t), "pitch": round(pitch, 1)}
        t = (phase - duty) / (1 - duty)
        # Leaves and meets the ground with the ground's own speed, so that nothing slides or stamps.
        push = speed * duration * (1 - duty)
        back = front + reach
        z = (2 * t**3 - 3 * t**2 + 1) * back + (t**3 - 2 * t**2 + t) * push * (0.25 if run else 0.5) + (3 * t**2 - 2 * t**3) * front + (t**3 - t**2) * push * (0.25 if run else 0.5)
        high = (0.3 if run else 0.34) * math.sin(math.pi * t**(1.0 if run else 0.8)) * energy
        pitch = -(30 if run else 26) * (1 - t) ** 1.5 - (95 if run else 14) * math.sin(math.pi * t) * (1 - t) + (0 if run else 12 * t**2)
        return {"at": _r(x, high, z), "pitch": round(pitch, 1)}

    for i in range(count):
        p = i / count
        # Phase 0: the left foot lands. The body is lowest just after landing.
        swing = _wave(p, 0.25 - duty / 2 + (0.05 if run else 0.0))
        bob = -math.cos(4 * math.pi * (p - (0.16 if run else 0.1)))
        arms = (46 if run else 24) * energy
        elbow = 84 if run else 16
        name = f"p{i:02d}"
        poses[name] = {
            "root": {"move": _r(0.06 * _wave(p, 0.0) * (0 if run else 1), (-0.30 if run else -0.13) + (0.15 if run else 0.05) * bob * energy, 0),
                     "turn": _r(-9 if run else -2, -9 * swing * energy, 2.0 * _wave(p) * energy)},
            "joints": {"Waist": _r(-7 if run else -1, 16 * swing * energy, -2 * _wave(p) * energy),
                       "Neck": _r(12 if run else 2, -7 * swing * energy, 0),
                       "RightShoulder": _r(arms * swing + (4 if run else 0), 0, 7),
                       "LeftShoulder": _r(-arms * swing + (4 if run else 0), 0, -7),
                       "RightElbow": _r(elbow + 16 * swing * energy, 0, 0), "LeftElbow": _r(elbow - 16 * swing * energy, 0, 0)},
            "left_foot": foot(p, -0.42 if run else -0.5), "right_foot": foot(p + 0.5, 0.42 if run else 0.5)}
        keys.append({"time": round(p * duration, 4), "pose": name})
    kind = "Running" if run else "Walking"
    return {"duration": round(duration, 4), "loop": True, "priority": "Movement", "ground_speed": speed, "overlap": 0, "poses": poses, "keys": keys,
            "description": f"{kind} at {speed:g} studs per second", "markers": [
                {"name": "LeftStep", "time": 0}, {"name": "RightStep", "time": round(duration / 2, 4)}]}


def idle(speed: float, energy: float) -> dict[str, Any]:
    """Breathing, with the weight going slowly from one leg to the other."""
    duration, count, poses, keys = 4.0, 8, {}, []
    for i in range(count):
        p = i / count
        breath, sway = _wave(p * 2), _wave(p)
        name = f"p{i}"
        poses[name] = {
            "root": {"move": _r(0.07 * sway * energy, -0.07 + 0.018 * breath * energy, 0), "turn": _r(0, 2 * sway * energy, -1.2 * sway * energy)},
            "joints": {"Waist": _r(1 + 1.8 * breath * energy, -2 * sway * energy, 1.2 * sway * energy), "Neck": _r(-1.5 * breath * energy, 5 * _wave(p, 0.15) * energy, 0),
                       "RightShoulder": _r(3 + 2 * _wave(p * 2, -0.08) * energy, 0, 7 + 1.5 * breath * energy),
                       "LeftShoulder": _r(3 + 2 * _wave(p * 2, -0.12) * energy, 0, -7 - 1.5 * breath * energy),
                       "RightElbow": _r(13 + 3 * _wave(p * 2, -0.15) * energy, 0, 0), "LeftElbow": _r(13 + 3 * _wave(p * 2, -0.2) * energy, 0, 0)},
            "left_foot": {"at": [-0.55, 0, -0.08], "yaw": 8}, "right_foot": {"at": [0.55, 0, 0.08], "yaw": -8}}
        keys.append({"time": round(p * duration, 4), "pose": name})
    return {"duration": duration, "loop": True, "priority": "Idle", "overlap": 0, "poses": poses, "keys": keys,
            "description": "Standing and breathing"}


def jump(speed: float, energy: float) -> dict[str, Any]:
    """Crouch, leap and land. The hips rise only a little, because the game itself moves the character up."""
    arms = {"RightElbow": [30, 0, 0], "LeftElbow": [30, 0, 0]}
    feet = {"left_foot": {"at": [-0.55, 0, -0.1], "yaw": 6}, "right_foot": {"at": [0.55, 0, 0.1], "yaw": -8}}
    return {"duration": 1.0, "priority": "Action", "description": "Crouch, leap and land in place", "poses": {
        "stand": {"root": {"move": [0, -0.08, 0]}, "joints": {"RightShoulder": [6, 0, 8], "LeftShoulder": [6, 0, -8], **arms}, **feet},
        "crouch": {"based_on": "stand", "root": {"move": _r(0, -0.62 * energy, 0.12), "turn": [-20, 0, 0]},
                   "joints": {"Waist": [-18, 0, 0], "Neck": [28, 0, 0], "RightShoulder": [-46, 0, 14], "LeftShoulder": [-46, 0, -14]}},
        "leap": {"based_on": "stand", "root": {"move": _r(0, 0.5 * energy, 0), "turn": [4, 0, 0]},
                 "joints": {"Waist": [6, 0, 0], "Neck": [-6, 0, 0], "RightShoulder": [138, 0, 14], "LeftShoulder": [128, 0, -14], "RightElbow": [20, 0, 0], "LeftElbow": [24, 0, 0]},
                 "left_foot": {"at": _r(-0.5, 0.5 * energy, 0.05), "pitch": -34}, "right_foot": {"at": _r(0.5, 0.5 * energy, 0.2), "pitch": -38}},
        "tuck": {"based_on": "stand", "root": {"move": _r(0, 0.95 * energy, 0), "turn": [-8, 0, 0]},
                 "joints": {"Waist": [-8, 0, 0], "Neck": [10, 0, 0], "RightShoulder": [84, 0, 30], "LeftShoulder": [74, 0, -30]},
                 "left_foot": {"at": _r(-0.5, 0.3 + 0.8 * energy, -0.3), "pitch": -14}, "right_foot": {"at": _r(0.5, 1.0 * energy, 0.3), "pitch": -30}},
        "land": {"based_on": "stand", "root": {"move": _r(0, -0.6 * energy, 0.1), "turn": [-20, 0, 0]},
                 "joints": {"Waist": [-16, 0, 0], "Neck": [28, 0, 0], "RightShoulder": [34, 0, 32], "LeftShoulder": [30, 0, -32]}}},
        "keys": [{"time": 0, "pose": "stand"}, {"time": 0.2, "pose": "crouch", "hold": 0.03}, {"time": 0.36, "pose": "leap"},
                 {"time": 0.5, "pose": "tuck"}, {"time": 0.7, "pose": "land", "hold": 0.04}, {"time": 1.0, "pose": "stand"}],
        "markers": [{"name": "TakeOff", "time": 0.33}, {"name": "Land", "time": 0.68}]}


FORMULAS = {
    "walk": (lambda speed, energy: locomotion(speed, False, energy), 6.0), "run": (lambda speed, energy: locomotion(speed, True, energy), 16.0),
    "idle": (idle, 0.0), "jump": (jump, 0.0)}


def kinds() -> dict[str, str]:
    """Every starting point with one line about it."""
    out = {name: make(speed, 1.0)["description"] for name, (make, speed) in FORMULAS.items()}
    for name in files.names(LIBRARY, SUFFIX):
        out[name] = files.read(LIBRARY / f"{name}{SUFFIX}")["description"]
    return dict(sorted(out.items()))


def generate(kind: str, name: str, speed: float | None = None, energy: float = 1.0, seconds: float | None = None) -> Motion:
    """`energy` makes the movement larger or smaller; `seconds` changes how long it takes."""
    if not 0.3 <= energy <= 1.2:
        raise SnowflakeError.make("SF005", "--energy must be between 0.3 and 1.2")
    if kind in FORMULAS:
        make, usual = FORMULAS[kind]
        if speed is not None and kind not in ("walk", "run"):
            raise SnowflakeError.make("SF005", "--speed only works with walk and run")
        if speed is not None and not 1 <= speed <= 60:
            raise SnowflakeError.make("SF005", "--speed must be between 1 and 60 studs per second")
        data = make(speed or usual, energy)
    elif kind in files.names(LIBRARY, SUFFIX):
        if speed is not None or energy != 1:
            raise SnowflakeError.make("SF005", "--speed and --energy only work with walk, run, idle and jump", hint="Change the poses in the file instead")
        data = files.read(LIBRARY / f"{kind}{SUFFIX}")
    else:
        raise SnowflakeError.make("SF005", f"No movement named '{kind}'", hint=f"Use {', '.join(kinds())}")
    motion = parse({"version": 1, **data, "name": name})
    return stretch(motion, seconds / motion.duration) if seconds else motion


def stretch(motion: Motion, by: float) -> Motion:
    """The same movement in more or less time."""
    data = motion.model_dump()

    def t(v: float) -> float:
        return round(v * by, 4)

    data["duration"] = t(motion.duration)
    data["ground_speed"] = round(motion.ground_speed / by, 4)
    data["overlap"] = min(0.2, t(motion.overlap))
    for k in data["keys"]:
        k["time"], k["hold"] = t(k["time"]), t(k["hold"])
    for m in data["markers"]:
        m["time"] = min(t(m["time"]), data["duration"])
    for e in data["effects"]:
        e["offset"] = t(e["offset"])
    return parse(data)


def mirror(motion: Motion) -> Motion:
    """Left becomes right. A weapon stays in the right hand, so motions with one cannot be mirrored."""
    if motion.weapon:
        raise SnowflakeError.make("SF902", "A motion with a weapon cannot be mirrored yet", hint="Weapons are always in the right hand")
    data = motion.model_dump()

    def flip(v):
        return None if v is None else (-v[0], v[1], v[2])

    def turned(v):
        return (v[0], -v[1], -v[2])

    def other(name: str) -> str:
        return name.replace("Left", "#").replace("Right", "Left").replace("#", "Right")

    for pose in data["poses"].values():
        if pose["root"]:
            pose["root"] = {"move": flip(pose["root"]["move"]), "turn": turned(pose["root"]["turn"])}
        pose["joints"] = {other(j): turned(v) for j, v in pose["joints"].items()}
        for limb in ("hand", "foot"):
            a, b = pose[f"left_{limb}"], pose[f"right_{limb}"]
            for v in (a, b):
                if isinstance(v, dict):
                    v |= {k: flip(v[k]) for k in ("at", "points", "edge", "elbow") if k in v}
                    if "yaw" in v:
                        v["yaw"] = -v["yaw"]
            pose[f"left_{limb}"], pose[f"right_{limb}"] = b, a
    for m in data["markers"]:
        m["name"] = other(m["name"])
    for e in data["effects"]:
        e["marker"], e["position"], e["rotation"] = other(e["marker"]), flip(e["position"]), turned(e["rotation"])
    return parse(data)


# --- Files ---


class _Row(dict):
    """A mapping that is written on one line."""


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


_Dumper.add_representer(_Row, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(), flow_style=True))
_Dumper.add_representer(list, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=not any(isinstance(x, dict) for x in v)))


def to_yaml(motion: Motion, heading: str = "") -> str:
    """Written the way a person would: one line for each part of a pose, and nothing that is the default anyway."""
    def plain(v):
        if isinstance(v, dict):
            return _Row({k: plain(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return [plain(x) for x in v]
        return int(v) if isinstance(v, float) and v == int(v) else v

    data = motion.model_dump(exclude_defaults=True, exclude_none=True)
    head = {"version": 1, "name": motion.name, **{k: plain(v) for k, v in data.items() if k not in ("version", "name", "poses", "keys", "markers", "effects")}}
    parts = [head, {"poses": {name: {k: plain(v) for k, v in pose.items()} for name, pose in data["poses"].items()}}]
    parts += [{k: [plain(v) for v in data[k]]} for k in ("keys", "markers", "effects") if data.get(k)]
    text = "\n".join(yaml.dump(p, Dumper=_Dumper, sort_keys=False, width=1000, allow_unicode=True) for p in parts)
    return (f"# {heading}\n" if heading else "") + text
