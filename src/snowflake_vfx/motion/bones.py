"""Rigs for anything: presets, a proposal from the parts of a model, checks, and reaching with two-bone limbs.

A rig is a file, rigs/<name>.bones.yaml. A person corrects what `rig propose` guessed; the movements only know bone names.
Names: _l is the left side of the thing (negative x, it looks along -Z), _r the right side.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .. import project as files
from ..diagnostics import SnowflakeError
from . import parts
from .parts import Finding, Piece

ANY = {"limits": {"move": 60, "turn": 1100, "scale": [0.02, 2.5]}}
# type: (what it is, {bone: parent})
PRESETS: dict[str, tuple[str, dict[str, str | None]]] = {
    "blob": ("One thing that squashes and hops: food, slimes, rocks", {"body": None}),
    "biped": ("Two legs and two arms", {"body": None, "head": "body", "arm_l": "body", "arm_r": "body", "leg_l": "body", "leg_r": "body"}),
    "quadruped": ("Four legs, ears and a tail: most pets", {"body": None, "head": "body", "ear_l": "head", "ear_r": "head", "leg_fl": "body",
                  "leg_fr": "body", "leg_bl": "body", "leg_br": "body", "tail": "body"}),
    "flying": ("Wings, with or without legs", {"body": None, "head": "body", "ear_l": "head", "ear_r": "head", "wing_l": "body", "wing_r": "body",
               "leg_l": "body", "leg_r": "body", "tail": "body"}),
    "boss": ("A big body with arms and a crown", {"body": None, "head": "body", "arm_l": "body", "arm_r": "body", "crown": "body"}),
    "gun": ("Barrel, slide, trigger and magazine; the muzzle points along -Z", {"body": None, "barrel": "body", "slide": "body", "trigger": "body",
            "magazine": "body"}),
    "box": ("A box with a lid that turns at its back edge", {"body": None, "lid": "body"}),
    "wheel": ("Something that spins on a base", {"body": None, "wheel": "body"}),
    "r6": ("The six-part Roblox character, by its joints", {"body": None, "head": "body", "arm_l": "body", "arm_r": "body", "leg_l": "body", "leg_r": "body"}),
}
R6 = {"body": (["Torso"], (0, 0, 0)), "head": (["Head"], (0, 1, 0)), "arm_l": (["Left Arm"], (-1, 0.5, 0)), "arm_r": (["Right Arm"], (1, 0.5, 0)),
      "leg_l": (["Left Leg"], (-0.5, -1, 0)), "leg_r": (["Right Leg"], (0.5, -1, 0))}
WORDS = {"head": ("head",), "ear": ("ear", "horn"), "leg": ("leg", "foot", "paw"), "arm": ("arm", "hand", "fist", "gauntlet"), "wing": ("wing",),
         "tail": ("tail",), "crown": ("crown",), "lid": ("lid",), "wheel": ("wheel", "rotor"), "barrel": ("barrel", "muzzle"),
         "slide": ("slide", "bolt"), "trigger": ("trigger",), "magazine": ("magazine", "mag", "drum", "tank")}


def path_of(name: str, root: Path) -> Path:
    return root / "rigs" / f"{name}.bones.yaml"


def load(name: str, root: Path) -> dict[str, Any]:
    path = path_of(name, root)
    if not path.is_file():
        known = sorted(p.name.removesuffix(".bones.yaml") for p in (root / "rigs").glob("*.bones.yaml"))
        raise SnowflakeError.make("SF903", f"No rig named '{name}'", hint=f"Known: {', '.join(known)}" if known else
                                  "Make one with `snowflake animation rig propose`")
    return files.read(files.inside(path))


def to_yaml(rig: dict[str, Any]) -> str:
    head = {k: v for k, v in rig.items() if k != "bones"}
    text = "# Which bone holds which part, and the point it turns around. Correct what the proposal got wrong.\n" + yaml.safe_dump(head, sort_keys=False)
    return text + "bones:\n" + "".join(f"  {n}: {json.dumps(b)}\n" for n, b in rig["bones"].items())


# --- a proposal from parts

def _box(p: Piece) -> tuple[np.ndarray, np.ndarray]:
    half = np.abs(p.turn) @ p.size / 2
    return p.at - half, p.at + half


def _bounds(pieces: list[Piece]) -> tuple[np.ndarray, np.ndarray]:
    boxes = [_box(p) for p in pieces]
    return np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)


def _gap(a: Piece, b: Piece) -> float:
    (la, ha), (lb, hb) = _box(a), _box(b)
    return float(np.linalg.norm(np.maximum(0, np.maximum(la - hb, lb - ha))))


def _named(p: Piece, word: str) -> bool:
    name = p.name.split("#")[0].lower()
    return any(name.startswith(w) or name.endswith(w) or f"{w}_" in name or f"_{w}" in name for w in WORDS[word])


def propose(name: str, pieces: list[Piece], kind: str, scale: float = 1) -> dict[str, Any]:
    """Guesses from names first, then from size, place and symmetry. The first bone takes what is left."""
    if kind not in PRESETS:
        raise SnowflakeError.make("SF005", f"There is no rig type '{kind}'", hint=f"Types: {', '.join(PRESETS)}")
    if not pieces:
        raise SnowflakeError.make("SF903", "The model has no parts that can be seen")
    low, high = _bounds(pieces)
    size, middle = np.maximum(high - low, 1e-6), (low + high) / 2
    volume = np.array([np.prod(p.size) for p in pieces])
    trunk = int(volume.argmax())
    if abs(middle[0]) < 0.2 * size[0]:
        middle[0] = 0  # a scarf on one side does not move the mirror
    place = [np.array([(p.at[0] - middle[0]) / size[0] * 2, (p.at[1] - low[1]) / size[1], (p.at[2] - middle[2]) / size[2] * 2]) for p in pieces]
    held: dict[int, str] = {}

    def twin(i: int) -> int | None:
        """The part on the other side that mirrors this one."""
        want = pieces[i].at * [-1, 1, 1] + [2 * middle[0], 0, 0]
        found = [j for j, p in enumerate(pieces) if j != i and np.linalg.norm(p.at - want) < 0.06 * size.max()
                 and np.abs(np.sort(p.size) - np.sort(pieces[i].size)).max() < 0.15 * pieces[i].size.max() + 1e-6]
        return found[0] if found else None

    def side(i: int) -> str:
        return "r" if pieces[i].at[0] > middle[0] else "l"

    def take(i: int, bone: str) -> None:
        if i != trunk and bone in PRESETS[kind][1]:
            held.setdefault(i, bone)

    SOLE = ("head", "tail", "crown", "lid", "wheel", "barrel", "slide", "trigger", "magazine")
    for i, p in enumerate(pieces):
        for word in WORDS:
            if _named(p, word):
                if word == "crown" and place[i][1] < 0.7:
                    continue  # spikes on the shoulders
                if word in SOLE:
                    take(i, word)
                elif word == "leg" and "leg_fl" in PRESETS[kind][1]:
                    take(i, f"leg_{'f' if place[i][2] < 0 else 'b'}{side(i)}")
                else:
                    take(i, f"{word}_{side(i)}")
    if kind == "gun":
        _gun(pieces, place, size, take)
    elif kind == "box":
        _box_lid(pieces, size, low, high, take)
    elif kind == "wheel" and "wheel" not in held.values():
        round_ones = [i for i, p in enumerate(pieces) if np.sort(p.size)[1] > 0.9 * np.sort(p.size)[2] > 1.5 * np.sort(p.size)[0]]
        for i in round_ones:
            take(i, "wheel")
    elif kind == "r6":
        bones = {b: {"parent": PRESETS["r6"][1][b], "at": list(at), "parts": names, **ANY} for b, (names, at) in R6.items()}
        bones["body"].pop("parent")
        return {"version": 1, "name": name, "type": kind, "model": name, "scale": scale, "height": 5, "ground": -3, "bones": bones}
    elif kind != "blob":
        _creature(kind, pieces, place, volume, trunk, twin, side, take, held)
    if kind not in ("blob", "gun"):  # what is small and touches a limb goes along: cuffs, gems, claws
        for i in np.argsort(-volume):
            near = [held[j] for j in held if _gap(pieces[i], pieces[j]) < 1e-3 and volume[j] > volume[i]]
            a, b = _box(pieces[trunk])
            if i not in held and i != trunk and near and volume[i] < 0.05 * volume[trunk] and ((pieces[i].at < a) | (pieces[i].at > b)).any():
                take(int(i), near[0])
    return _rig(name, kind, pieces, held, scale, low, high, trunk)


def _creature(kind, pieces, place, volume, trunk, twin, side, take, held) -> None:
    head = None
    ring = (volume > 0.9 * volume[trunk]).sum() >= 4  # a donut made of equal pieces has no head
    for i in [] if ring else np.argsort(-volume):  # a big part, higher and in front or on top
        if i != trunk and i not in held and volume[i] > 0.18 * volume[trunk] and abs(place[i][0]) < 0.15 and pieces[i].at[1] > pieces[trunk].at[1] + 0.25 * pieces[trunk].size[1]:
            head = int(i)
            take(head, "head")
            break
    for i, p in enumerate(pieces):
        x, y, z = place[i]
        pair = twin(i) is not None and abs(x) > 0.12
        if i == trunk or i in held or (volume[i] > 0.35 * volume[trunk] and not (pair and abs(x) > 0.7)):
            continue
        if kind == "boss":
            if pair and abs(x) > 0.6 and y < 0.62 and volume[i] > 0.0004 * np.prod(np.max([p.at for p in pieces], 0) - np.min([p.at for p in pieces], 0)):
                take(i, f"arm_{side(i)}")
            elif y > 0.8 and abs(x) < 0.3:
                take(i, "crown")
        elif pair and y < 0.24:
            take(i, f"leg_{'f' if z < 0 else 'b'}{side(i)}")
            take(i, f"leg_{side(i)}")
        elif pair and abs(x) > 0.55 and 0.24 <= y < 0.85 and volume[i] > 0.004 * volume[trunk]:
            take(i, f"wing_{side(i)}")
            take(i, f"arm_{side(i)}")
        elif pair and y > 0.72 and z > -0.6:
            take(i, f"ear_{side(i)}")
        elif abs(x) < 0.2 and z > 0.6 and y < 0.8:
            take(i, "tail")
    # What touches the head more closely than the body goes with it: eyes, snout, a hat.
    for i, p in enumerate(pieces):
        if head is not None and i != trunk and i not in held:
            a, b = (np.linalg.norm((p.at - pieces[j].at) / pieces[j].size) for j in (head, trunk))
            if a < b:
                take(i, "head")


def _gun(pieces, place, size, take) -> None:
    for i, p in enumerate(pieces):
        x, y, z = place[i]
        long = p.size.max() > 0.62 * size[2]
        back = (_box(p)[1][2] - (p.at[2] - z * size[2] / 2)) / size[2] * 2  # its rear edge, -1 to 1
        if z < -0.55 and not long or (z < -0.25 and back < 0.12 and y > 0.36):
            take(i, "barrel")
        elif 0.02 < y < 0.36 and -0.5 < z < 0.15 and not long and _box(p)[1][1] - _box(p)[0][1] > 0.13 * size[1]:
            take(i, "magazine")
        elif y > 0.72 and not long and -0.5 < z < 0.8 and abs(x) < 0.35:
            take(i, "slide")


def _box_lid(pieces, size, low, high, take) -> None:
    """The lid is the widest flat part in the upper half, and everything above its lower edge."""
    flat = [i for i, p in enumerate(pieces) if (b := _box(p))[1][1] - b[0][1] < 0.3 * size[1] and p.at[1] > low[1] + 0.35 * size[1]
            and (b[1][0] - b[0][0]) * (b[1][2] - b[0][2]) > 0.6 * size[0] * size[2]]
    if flat:
        edge = min(_box(pieces[i])[0][1] for i in flat)
        for i, p in enumerate(pieces):
            if p.at[1] > edge and _box(p)[0][1] > low[1] + 0.3 * size[1]:
                take(i, "lid")


def _rig(name, kind, pieces, held, scale, low, high, trunk) -> dict[str, Any]:
    parents = PRESETS[kind][1]
    groups = {b: [pieces[i] for i, h in held.items() if h == b] for b in parents}
    first = next(iter(parents))
    out: dict[str, Any] = {}
    middle = (low + high) / 2
    pivots = {first: np.array([0.0, low[1], 0.0])}
    out[first] = {"at": _short(pivots[first]), **ANY}
    solid = {first: [p for i, p in enumerate(pieces) if i not in held]}
    for bone, parent in parents.items():
        group = groups[bone]
        if bone == first or not group:
            continue
        while parent not in out:
            parent = parents[parent]
        a, b = _bounds(group)
        center = (a + b) / 2
        toward = _bounds(solid[parent]) if solid[parent] else (low, high)
        # The joint is where the group is nearest to what carries it.
        at = np.clip(np.clip(center, *toward), a, b)
        if bone.startswith("leg"):
            at = np.array([center[0], b[1], center[2]])
        elif bone in ("head", "crown"):
            at = np.array([middle[0], a[1], center[2]])
        elif bone.startswith("ear"):
            at = np.array([center[0], a[1], center[2]])
        elif bone == "lid":
            at = np.array([middle[0], a[1], b[2]])
        elif bone in ("barrel", "slide", "wheel", "magazine"):
            at = center
        out[bone] = {"parent": parent, "at": _short(at), "parts": _ranges([p.name for p in group]), **ANY}
        solid[bone] = group
    return {"version": 1, "name": name, "type": kind, "model": name, "scale": round(scale, 4), "height": round(float(high[1] - low[1]), 3),
            "ground": round(float(low[1]), 3), "bones": out}


def _short(v) -> list[float]:
    return [round(float(x), 3) + 0.0 for x in v]


def _ranges(names: list[str]) -> list[str]:
    """P5, P6, P7 becomes P5..P7."""
    numbered = sorted({int(n[1:]) for n in names if n[:1] == "P" and n[1:].isdigit()})
    out = sorted({n for n in names if not (n[:1] == "P" and n[1:].isdigit())})
    runs: list[list[int]] = []
    for n in numbered:
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return [f"P{a}" if a == b else f"P{a}..P{b}" for a, b in runs] + out


# --- checks

def check(rig: parts.Rig, kind: str | None = None, scale: float = 1) -> list[Finding]:
    """Wrong pivots, bones and parts that are left over, and sizes that cannot be right."""
    out: list[Finding] = []
    if not rig.pieces:
        return [Finding("SF932", "warning", "There are no parts to compare the rig with")]
    low, high = _bounds(rig.pieces)
    size = float(np.linalg.norm(high - low))
    if not 0.2 <= size <= 400:
        out.append(Finding("SF962", "error", f"The model is {size:.2f} studs large; 1 unit is 1 stud", hint="Was it exported in centimetres?"))
    if not 0.01 < scale < 100:
        out.append(Finding("SF962", "error", f"The rig was measured at scale {scale:g}"))
    if low[1] > 0.5 * (high[1] - low[1]) or high[1] < -0.5 * (high[1] - low[1]):
        out.append(Finding("SF961", "warning", "The model's pivot is far from the model", hint="Set its pivot to the ground under it"))
    first = next(iter(rig.motion.bones))
    for name, bone in rig.motion.bones.items():
        own = [p for p, h in zip(rig.pieces, rig.holder) if h == name]
        for pattern in bone.parts:
            if not any(parts.matches(pattern, p.name) for p in rig.pieces):
                out.append(Finding("SF931", "error", f"The bone '{name}' holds '{pattern}', but the model has no such part"))
        if not own:
            if not any(b.parent == name for b in rig.motion.bones.values()):
                out.append(Finding("SF932", "warning", f"The bone '{name}' holds no part"))
            continue
        a, b = _bounds(own)
        off = float(np.linalg.norm(np.maximum(0, np.maximum(a - bone.at, np.array(bone.at) - b))))
        if name != first and off > 0.12 * size:
            out.append(Finding("SF961", "warning", f"The bone '{name}' turns around a point {off:.2f} studs away from its parts"))
    pairs = [(n, n[:-1] + "r") for n in rig.motion.bones if n.endswith("l") and n[:-1] + "r" in rig.motion.bones and n != n[:-1] + "r"]
    for left, right in pairs:
        gap = np.abs(np.array(rig.motion.bones[left].at) * [-1, 1, 1] - rig.motion.bones[right].at + [low[0] + high[0], 0, 0]).max()
        if gap > 0.08 * size:
            out.append(Finding("SF961", "warning", f"'{left}' and '{right}' are not mirrored: {gap:.2f} studs apart"))
    if kind and kind != "blob" and len(rig.motion.bones) == 1:
        out.append(Finding("SF960", "warning", f"Only the body was found for a rig of type '{kind}'", hint="Name parts (Head, LegL, ...), or write the bones yourself"))
    return out


# --- reaching

def reach(rig: parts.Rig, clip_at: Callable[[float], dict[str, tuple]], chain: parts.Chain, target: np.ndarray, time: float) -> tuple[float, float]:
    """Degrees around x for the upper and lower bone, so that the end of the limb is at `target` (from the pivot)."""
    bones = rig.motion.bones
    parent = bones[chain.upper].parent
    hip, knee, end = (np.array(x, float) for x in (bones[chain.upper].at, bones[chain.lower].at, chain.end))
    at, turn, _ = clip_at(time)[parent] if parent else (np.zeros(3), np.eye(3), 1)
    origin = np.array(bones[parent].at, float) if parent else np.zeros(3)
    want = turn.T @ (target - at) + origin - hip
    a, b = (knee - hip)[1:], (end - knee)[1:]  # y and z
    la, lb, d = np.hypot(*a), np.hypot(*b), min(max(np.hypot(*want[1:]), 1e-6), (np.hypot(*a) + np.hypot(*b)) * 0.9999)
    d = max(d, abs(la - lb) * 1.0001)

    def angle(v) -> float:  # around x, from down toward -z
        return math.atan2(-v[1], -v[0])

    swing = math.acos(np.clip((la * la + d * d - lb * lb) / (2 * la * d), -1, 1)) * chain.bend
    upper = angle(want[1:]) + swing
    tip = np.array([math.cos(upper) * -la, -math.sin(upper) * la])
    lower = angle(want[1:] / max(np.hypot(*want[1:]), 1e-9) * d - tip)
    first = upper - angle(a)
    return math.degrees(first), math.degrees(lower - angle(b) - first)
