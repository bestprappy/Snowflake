"""Skeletons: how the parts of a character hang together, measured or from Roblox's block body."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..diagnostics import SnowflakeError

ROOT = "HumanoidRootPart"


@dataclass(frozen=True)
class Joint:
    """One joint: child = parent * at0 * Transform * inverse(at1). `at0` and `at1` are 4x4 matrices."""

    name: str
    parent: str
    part: str
    at0: np.ndarray
    at1: np.ndarray
    kind: str = "AnimationConstraint"


@dataclass(frozen=True)
class Rig:
    name: str
    joints: tuple[Joint, ...]  # parents come before children
    sizes: dict[str, np.ndarray]
    hip_height: float
    grips: dict[str, np.ndarray] = field(default_factory=dict)  # where a hand holds something, 4x4 in the hand

    @property
    def floor(self) -> float:
        """Height of the ground below the middle of the root part."""
        return -(self.hip_height + self.sizes[ROOT][1] / 2)

    def joint(self, part: str) -> Joint:
        return next(j for j in self.joints if j.part == part)

    def bone(self, start: str, end: str) -> np.ndarray:
        """From the joint that holds part `start` to the joint that holds `end`, in the axes of `start`."""
        return self.joint(end).at0[:3, 3] - self.joint(start).at1[:3, 3]


def place(x: float, y: float, z: float = 0.0) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def _grip() -> np.ndarray:
    m = place(0, -0.15)
    m[:3, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]  # Roblox's RightGripAttachment: -90 degrees around X
    return m


def block_r15() -> Rig:
    """The classic block body. Characters with other proportions come from `animation rig inspect --studio`."""
    joints = [("Root", ROOT, "LowerTorso", (0, -1), (0, -0.2)), ("Waist", "LowerTorso", "UpperTorso", (0, 0.2), (0, -0.8)),
              ("Neck", "UpperTorso", "Head", (0, 0.8), (0, -0.5))]
    sizes = {ROOT: (2, 2, 1), "LowerTorso": (2, 0.4, 1), "UpperTorso": (2, 1.6, 1), "Head": (1.2, 1.2, 1.2)}
    for side, s in (("Left", -1), ("Right", 1)):
        joints += [(f"{side}Shoulder", "UpperTorso", f"{side}UpperArm", (s, 0.563), (-0.5 * s, 0.394)),
                   (f"{side}Elbow", f"{side}UpperArm", f"{side}LowerArm", (0, -0.334), (0, 0.259)),
                   (f"{side}Wrist", f"{side}LowerArm", f"{side}Hand", (0, -0.501), (0, 0.125)),
                   (f"{side}Hip", "LowerTorso", f"{side}UpperLeg", (0.5 * s, -0.2), (0, 0.421)),
                   (f"{side}Knee", f"{side}UpperLeg", f"{side}LowerLeg", (0, -0.401), (0, 0.379)),
                   (f"{side}Ankle", f"{side}LowerLeg", f"{side}Foot", (0, -0.547), (0, 0.102))]
        sizes |= {f"{side}UpperArm": (1, 1.169, 1), f"{side}LowerArm": (1, 1.052, 1), f"{side}Hand": (1, 0.3, 1),
                  f"{side}UpperLeg": (1, 1.217, 1), f"{side}LowerLeg": (1, 1.193, 1), f"{side}Foot": (1, 0.3, 1)}
    return Rig("R15", tuple(Joint(n, p, c, place(*a), place(*b)) for n, p, c, a, b in joints),
               {k: np.array(v, float) for k, v in sizes.items()}, 2.0, {"LeftHand": _grip(), "RightHand": _grip()})


def from_dict(data: dict) -> Rig:
    """A rig that `animation rig inspect` measured."""
    def m(v) -> np.ndarray:  # position, then the rotation row by row, as CFrame:GetComponents() gives it
        out = np.eye(4)
        out[:3, 3], out[:3, :3] = v[:3], np.reshape(v[3:12], (3, 3))
        return out

    try:
        waiting = [Joint(j["name"], j["parent"], j["part"], m(j["c0"]), m(j["c1"]), j.get("kind", "")) for j in data["joints"]]
        rig = Rig(data["name"], (), {k: np.array(v, float) for k, v in data["sizes"].items()}, float(data["hip_height"]),
                  {k: m(v) for k, v in data.get("grips", {}).items()})
    except (KeyError, TypeError, ValueError) as err:
        raise SnowflakeError.make("SF903", f"The rig file is not complete: {err!r}") from None
    done, known = [], {ROOT}
    while waiting:
        ready = [j for j in waiting if j.parent in known]
        if not ready:
            raise SnowflakeError.make("SF903", f"The part {waiting[0].parent} is not connected to {ROOT}")
        done += ready
        known |= {j.part for j in ready}
        waiting = [j for j in waiting if j.part not in known]
    if missing := {j.part for j in block_r15().joints} - known:
        raise SnowflakeError.make("SF903", f"This is not an R15 character; it lacks {', '.join(sorted(missing))}",
                                  hint="Only R15 is supported so far")
    grips = {h: rig.grips.get(h, _grip()) for h in ("LeftHand", "RightHand")}
    return Rig(rig.name, tuple(done), rig.sizes, rig.hip_height, grips)


def load(name: str, folder: Path) -> Rig:
    """`R15`, or the name of a file `<name>.rig.json` in the project's rigs/."""
    if name.upper() == "R15":
        return block_r15()
    from .. import project as files

    path = folder / "rigs" / f"{name}.rig.json"
    if not path.is_file():
        raise SnowflakeError.make("SF903", f"No rig named '{name}'", "rig",
                                  "Use R15, or measure one with `snowflake animation rig inspect --studio`")
    return from_dict(files.read(path))


def to_text(data: dict) -> str:
    return json.dumps(data, indent=1) + "\n"
