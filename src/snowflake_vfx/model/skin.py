"""Automatic weights: which bones move each point of one bending mesh.

The nearest bones win, by the distance to the line from a joint to its children. That suits simple shapes such as a
tail, a tentacle, a blob or a chunky arm. It does not know about muscles, clothes or two limbs that lie side by side.
"""

from __future__ import annotations

import numpy as np

from ..diagnostics import Diagnostic
from .builder import Model

MOST = 4  # bones for one point, in Roblox


def bones(m: Model) -> dict[str, tuple[np.ndarray, str | None]]:
    """Places in the finished model, parents first."""
    todo, out = dict(m.spec.bones), {}
    while todo:
        for name, b in list(todo.items()):
            if b.parent is None or b.parent in out:
                out[name] = (np.asarray(b.at, float) + m.move) * m.scale, b.parent
                del todo[name]
    return out


def distances(points: np.ndarray, rig) -> np.ndarray:
    names = list(rig)
    out = np.zeros((len(points), len(names)))
    for i, name in enumerate(names):
        at = rig[name][0]
        ends = [rig[c][0] for c in names if rig[c][1] == name] or [at]
        each = []
        for end in ends:
            line = end - at
            t = np.clip((points - at) @ line / max(line @ line, 1e-12), 0, 1)[:, None]
            each.append(np.linalg.norm(points - at - t * line, axis=1))
        out[:, i] = np.min(each, axis=0)
    return out


def weights(points: np.ndarray, rig, sharp: float = 4) -> np.ndarray:
    """[points, bones], at most four above zero in a row, and every row adds up to 1."""
    d = distances(points, rig)
    w = 1 / np.maximum(d, 1e-3 * max(float(np.ptp(points, axis=0).max()), 1e-6)) ** sharp
    w /= w.sum(1, keepdims=True)
    if w.shape[1] > MOST:
        w[w < np.sort(w, 1)[:, -MOST][:, None]] = 0
    w[w < 0.02] = 0
    return w / w.sum(1, keepdims=True)


def check(m: Model) -> list[Diagnostic]:
    """Where nearest-bone weights are known to go wrong."""
    rig = bones(m)
    if not rig:
        return []
    out, names, points = [], list(rig), m.v[np.unique(m.tris)]
    w = weights(points, rig)
    unused = [n for i, n in enumerate(names) if w[:, i].max() < 0.5]
    if unused:
        out.append(Diagnostic("SF963", "warning", f"Hardly any point follows {', '.join(unused)}", None, "Move the joint into the mesh, or remove it"))

    def related(a, b):
        return rig[a][1] == b or rig[b][1] == a or (rig[a][1] is not None and rig[a][1] == rig[b][1])

    top = np.argsort(-w, 1)[:, :2]
    if len(names) > 1:
        mixed = [(names[a], names[b]) for (a, b), row in zip(top, w) if row[b] > 0.25 and not related(names[a], names[b])]
        if len(mixed) > 0.02 * len(points):
            a, b = max(set(mixed), key=mixed.count)
            out.append(Diagnostic("SF963", "warning", f"{len(mixed)} of {len(points)} points follow both '{a}' and '{b}', which are not neighbours: they will stick together",
                                  None, "Keep the limbs further apart in the rest pose, or make them separate groups"))
    long = distances(points, rig).min(1)
    if long.max() > 0.45 * np.ptp(points, axis=0).max():
        out.append(Diagnostic("SF963", "warning", "Some points are far from every bone and will swing widely", None, "Add a bone there"))
    return out


def bend(points: np.ndarray, rig, w: np.ndarray, turns: dict[str, np.ndarray]) -> np.ndarray:
    """The points after turning bones, as Roblox blends them. For pictures and tests."""
    moved = {}
    for name, (at, parent) in rig.items():
        base = moved[parent] if parent else (np.eye(3), np.zeros(3))
        r = turns.get(name, np.eye(3))
        moved[name] = base[0] @ r, base[0] @ (at - r @ at) + base[1]
    return sum(w[:, i : i + 1] * (points @ r.T + t) for i, (r, t) in enumerate(moved.values()))
