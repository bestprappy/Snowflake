"""What every simulation has in common: its result, the list of simulations, and how settings are checked."""

from __future__ import annotations

import inspect
import io
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

from ..diagnostics import SnowflakeError
from ..mesh import Mesh
from .usage import USAGE, Usage


@dataclass
class Take:
    """A recorded simulation.

    `meshes` alone: one mesh per frame. With `tracks`: one mesh per moving piece, or no mesh for points. A track is
    (frames, things, 8): position, rotation as a quaternion x, y, z, w, and size.
    """

    fps: float
    loop: bool
    meshes: list[Mesh] = field(default_factory=list)
    tracks: np.ndarray | None = None

    @property
    def frames(self) -> int:
        return len(self.meshes) if self.tracks is None else len(self.tracks)

    @property
    def duration(self) -> float:
        return self.frames / self.fps

    def pack(self) -> np.ndarray:
        """Everything in one array, for the cache."""
        arrays = {"about": np.array([self.fps, self.loop, len(self.meshes)], float)}
        if self.meshes:
            arrays |= {
                "vertices": np.concatenate([m.vertices for m in self.meshes]).astype(np.float32),
                "uvs": np.concatenate([m.uvs for m in self.meshes]).astype(np.float32),
                "normals": np.concatenate([m.normals for m in self.meshes]).astype(np.float32),
                "faces": np.concatenate([m.faces for m in self.meshes]).astype(np.int32),
                "sizes": np.array([[len(m.vertices), len(m.faces)] for m in self.meshes], np.int32)}
        if self.tracks is not None:
            arrays["tracks"] = self.tracks.astype(np.float32)
        out = io.BytesIO()
        np.savez_compressed(out, **arrays)
        return np.frombuffer(out.getvalue(), np.uint8)

    @staticmethod
    def unpack(packed: np.ndarray) -> Take:
        with np.load(io.BytesIO(packed.tobytes()), allow_pickle=False) as data:
            fps, loop, count = data["about"]
            meshes = []
            if count:
                ends = np.cumsum(data["sizes"], 0)
                vertices, uvs, normals, faces = (data[k] for k in ("vertices", "uvs", "normals", "faces"))
                for (v, f), (dv, df) in zip(ends, data["sizes"]):
                    meshes.append(Mesh(vertices[v - dv:v], uvs[v - dv:v], faces[f - df:f],
                                       normals[v - dv:v].astype(np.float64)))
            tracks = data["tracks"].astype(np.float64) if "tracks" in data else None
        return Take(float(fps), bool(loop), meshes, tracks)


@dataclass(frozen=True)
class Simulation:
    name: str
    kind: str  # "mesh", "pieces", "points" or "flipbook"
    about: str
    run: Callable[..., Any]
    look: dict[str, Any]  # layer fields that suit it, for new effects

    @property
    def usage(self) -> Usage:
        return USAGE.get(self.name, Usage())

    @property
    def settings(self) -> dict[str, inspect.Parameter]:
        return dict(inspect.signature(self.run, eval_str=True).parameters)

    def describe(self) -> dict[str, dict[str, Any]]:
        out = {}
        for name, p in self.settings.items():
            choices = typing.get_args(p.annotation) if typing.get_origin(p.annotation) is Literal else None
            out[name] = {"default": p.default, **({"choices": list(choices)} if choices else {}),
                         **({"range": LIMITS[name]} if name in LIMITS and not choices else {})}
        return out

    def check(self, given: dict[str, Any], path: str | None = None) -> dict[str, Any]:
        """The settings with their defaults, or an error that names the wrong one."""
        known = self.settings
        out = {name: p.default for name, p in known.items()}
        for name, value in given.items():
            if name not in known:
                raise SnowflakeError.make("SF003", f"'{self.name}' has no setting '{name}'", path,
                                          f"Settings: {', '.join(known)}")
            kind, default = known[name].annotation, known[name].default
            problem = None
            if typing.get_origin(kind) is Literal:
                if value not in typing.get_args(kind):
                    problem = f"use {', '.join(map(str, typing.get_args(kind)))}"
            elif kind is bool:
                problem = None if isinstance(value, bool) else "use true or false"
            elif isinstance(default, tuple):
                if not (isinstance(value, (list, tuple)) and len(value) == len(default) and all(map(_is_number, value))):
                    problem = f"use {len(default)} numbers"
                else:
                    value = tuple(float(x) for x in value)
            elif not _is_number(value):
                problem = "use a number"
            elif kind is int:
                problem, value = (None, int(value)) if float(value).is_integer() else ("use a whole number", value)
            else:
                value = float(value)
            low, high = LIMITS.get(name, (None, None))
            if not problem and low is not None and _is_number(value) and not low <= value <= high:
                problem = f"use {low:g} to {high:g}"
            if problem:
                raise SnowflakeError.make("SF003", f"Setting '{name}' of '{self.name}' is {value}: {problem}", path)
            out[name] = value
        return out


# What keeps a simulation from running for minutes or filling a phone.
LIMITS = {
    "frames": (2, 64), "resolution": (16, 1024), "waves": (3, 60), "seeds": (1, 20), "stems": (1, 12), "strikes": (1, 10),
    "feed": (0, 0.12), "kill": (0, 0.08), "hole": (0, 30), "turbulence": (0, 4), "buoyancy": (-4, 4), "rise": (-4, 4),
    "seconds": (0.1, 10), "fps": (4, 30), "segments": (3, 40), "pieces": (2, 80), "count": (1, 300), "width": (0.2, 60),
    "height": (0.2, 60), "depth": (0.05, 60), "radius": (0.1, 60), "size": (0.1, 60), "detail": (0.3, 2), "links": (2, 40), "tails": (0, 6), "rings": (0, 6), "lines": (1, 40), "drops": (1, 12), "turns": (-12, 12),
    "rows": (1, 12), "columns": (1, 12), "branches": (1, 60), "arms": (1, 8), "gravity": (-200, 200), "speed": (0, 100),
    "thickness": (0.02, 10), "tightness": (0, 1), "bounce": (0, 1), "friction": (0, 2), "stiffness": (0, 1),
}

SIMULATIONS: dict[str, Simulation] = {}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def simulation(name: str, kind: str, about: str, **look: Any):
    def register(fn):
        SIMULATIONS[name] = Simulation(name, kind, about, fn, look)
        return fn
    return register


def find(name: str, path: str | None = None) -> Simulation:
    if name not in SIMULATIONS:
        raise SnowflakeError.make("SF003", f"No simulation named '{name}'", path, f"Use {', '.join(sorted(SIMULATIONS))}")
    return SIMULATIONS[name]


def code() -> str:
    """Changes when a solver changes, so that old recordings are not used again."""
    import hashlib

    h = hashlib.sha256()
    for file in sorted(Path(__file__).parent.glob("*.py")):
        h.update(file.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


# --- Tools that several solvers share ---


def looped(recorded: np.ndarray, frames: int) -> np.ndarray:
    """Lets the frames after the end run over into the beginning, so that the last frame leads to the first."""
    fade = len(recorded) - frames
    share = (np.arange(fade) / fade).reshape(-1, *[1] * (recorded.ndim - 1))
    share = share * share * (3 - 2 * share)
    out = recorded[:frames].copy()
    out[:fade] = out[:fade] * share + recorded[frames:] * (1 - share)
    return out


def neighbors(x: np.ndarray, reach: float) -> tuple[np.ndarray, np.ndarray]:
    """All pairs of points that are closer than `reach`, each pair once."""
    cell = np.floor((x - x.min(0)) / reach).astype(np.int64) + 1
    span = cell.max(0) + 2
    key = (cell[:, 0] * span[1] + cell[:, 1]) * span[2] + cell[:, 2]
    order = np.argsort(key, kind="stable")
    ordered = key[order]
    first, second = [], []
    for dx, dy, dz in ((0, 0, 0), (1, 0, 0), (-1, 1, 0), (0, 1, 0), (1, 1, 0), (-1, -1, 1), (0, -1, 1), (1, -1, 1),
                       (-1, 0, 1), (0, 0, 1), (1, 0, 1), (-1, 1, 1), (0, 1, 1), (1, 1, 1)):
        want = key + (dx * span[1] + dy) * span[2] + dz
        low, high = np.searchsorted(ordered, want), np.searchsorted(ordered, want, "right")
        many = high - low
        i = np.repeat(np.arange(len(x)), many)
        j = order[np.arange(many.sum()) - np.repeat(np.cumsum(many) - many, many) + np.repeat(low, many)]
        if (dx, dy, dz) == (0, 0, 0):
            i, j = i[i < j], j[i < j]
        first.append(i)
        second.append(j)
    i, j = np.concatenate(first), np.concatenate(second)
    near = ((x[i] - x[j]) ** 2).sum(1) < reach * reach
    return i[near], j[near]


def quaternions(r: np.ndarray) -> np.ndarray:
    """Rotation matrices (..., 3, 3) as x, y, z, w."""
    m = r.reshape(-1, 3, 3)
    t = np.stack([1 + m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] + m[:, 1, 1] - m[:, 2, 2],
                  1 - m[:, 0, 0] - m[:, 1, 1] + m[:, 2, 2], 1 + m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]], 1)
    x, y, z = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    xy, xz, yz = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    options = np.stack([np.stack([t[:, 0], xy, xz, x], 1), np.stack([xy, t[:, 1], yz, y], 1),
                        np.stack([xz, yz, t[:, 2], z], 1), np.stack([x, y, z, t[:, 3]], 1)], 1)
    q = options[np.arange(len(m)), t.argmax(1)]
    return (q / np.linalg.norm(q, axis=1, keepdims=True)).reshape(*r.shape[:-2], 4)


def matrices(q: np.ndarray) -> np.ndarray:
    x, y, z, w = np.moveaxis(q / np.linalg.norm(q, axis=-1, keepdims=True), -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                     2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                     2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(*q.shape[:-1], 3, 3)


def steady(q: np.ndarray) -> np.ndarray:
    """q and -q are the same rotation. Keeps each (frames, things, 4) track on one side, so frames can be mixed."""
    sign = np.where((q[1:] * q[:-1]).sum(-1) < 0, -1.0, 1.0)
    return q * np.concatenate([np.ones_like(sign[:1]), np.cumprod(sign, 0)])[..., None]
