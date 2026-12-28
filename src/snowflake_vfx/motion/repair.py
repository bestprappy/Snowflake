"""Changes key poses a little until the checks find less. The way the motion was meant stays the strongest pull."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from ..diagnostics import SnowflakeError
from . import transforms as tf
from .evaluate import Animator
from .rig import Rig
from .spec import Hand, Motion, parse
from .validate import Report, validate

WEIGHT = {"error": 3.0, "warning": 1.0, "info": 0.0}
SCALE = {"studs": 1.0, "degrees": 1 / 60, "studs/s": 1 / 15, "degrees/s": 1 / 1500, "seconds": 0.0, "joints": 0.0}
TRIES = 1000


def badness(report: Report) -> float:
    """One number for everything that is wrong: how bad, and for how long."""
    return sum(WEIGHT[f.severity] * (0.05 + f.amount * SCALE.get(f.unit, 0)) * (2 + f.last_frame - f.first_frame) ** 0.5
               for f in report.findings if SCALE.get(f.unit, 0))


def _handles(motion: Motion) -> list[tuple[str, str, int, float]]:
    """Everything that may be changed: pose, what, which number, and the first step."""
    out = []
    used = {k.pose for k in motion.keys}
    for name in sorted(used):
        full, own = motion.full_pose(name), motion.poses[name]
        for hand in ("right_hand", "left_hand"):
            value = getattr(full, hand)
            if isinstance(value, Hand) and (getattr(own, hand) is not None or own.based_on not in used):
                out += [(name, hand, i, 0.2) for i in range(3)]
                if value.points:
                    out += [(name, f"{hand}.points", i, 14.0) for i in range(3)]
        out += [(name, "root.move", i, 0.12) for i in range(3)]
        out += [(name, f"{foot}_foot", i, 0.15) for foot in ("left", "right") for i in (0, 2)]
        out += [(name, f"joints.{j}", i, 10.0) for j, v in full.joints.items() for i in range(3) if v[i] or i == 0]
    return out


def _shifted(motion: Motion, moves: dict[tuple[str, str, int], float], animator: Animator) -> Motion:
    poses = dict(motion.poses)
    for name in sorted({m[0] for m in moves}):
        pose = motion.full_pose(name)
        change: dict[str, Any] = {"joints": dict(pose.joints)}
        for what in sorted({m[1] for m in moves if m[0] == name}):
            by = np.array([moves.get((name, what, i), 0.0) for i in range(3)])
            if not by.any():
                continue
            field, _, part = what.partition(".")
            if field == "joints":
                change["joints"][part] = tuple(round(float(x), 2) for x in np.array(pose.joints[part]) + by)
            elif field == "root":
                root = change.get("root") or pose.root
                move = np.array(root.move if root else (0, 0, 0)) + by
                from .spec import Root

                change["root"] = (root or Root()).model_copy(update={"move": tuple(round(float(x), 3) for x in move)})
            elif field.endswith("_foot"):
                foot = getattr(pose, field) or animator._rest_foot("Left" if field.startswith("left") else "Right")
                change[field] = foot.model_copy(update={"at": tuple(round(float(x), 3) for x in np.array(foot.at) + by)})
            else:
                hand = change.get(field) or getattr(pose, field)
                if part:
                    new = tf.euler(by) @ tf.unit(np.array(hand.points))
                    change[field] = hand.model_copy(update={"points": tuple(round(float(x), 3) for x in new)})
                else:
                    change[field] = hand.model_copy(update={"at": tuple(round(float(x), 3) for x in np.array(hand.at) + by)})
        poses[name] = pose.model_copy(update=change)
    return motion.model_copy(update={"poses": poses})


@dataclass
class Repair:
    motion: Motion  # the same object as before when nothing better was found
    before: Report
    after: Report
    tried: int  # versions of the motion that were built and checked
    complete: bool  # False: `tries` ran out while there was more to try


def repair(motion: Motion, rig: Rig, rounds: int = 4, tries: int = TRIES) -> Repair:
    """Stops after a number of versions, never after a time: a slow computer must find the same motion."""
    solved: dict[str, tuple] = {}
    animator = Animator(motion, rig, solved)
    before = validate(animator)
    handles = _handles(motion)
    moves: dict[tuple[str, str, int], float] = {}
    first = {(p, w, i): s for p, w, i, s in handles}

    def score(moves) -> tuple[float, Report | None]:
        try:
            report = validate(Animator(_shifted(motion, moves, animator), rig, solved), 30)
        except (ValueError, FloatingPointError):
            return np.inf, None
        # Changes cost something, so that nothing moves without a reason.
        return badness(report) + 0.02 * sum((v / first[k]) ** 2 for k, v in moves.items()), report

    best, report = score(moves)
    if report and report.findings:  # start with the poses around the worst moment
        worst = max(report.findings, key=lambda f: badness(replace(report, findings=[f]))).worst_time
        away = {k.pose: abs(k.time - worst) for k in sorted(motion.keys, key=lambda k: -abs(k.time - worst))}
        handles.sort(key=lambda h: away[h[0]])
    tried, size, complete = 1, 1.0, True
    for _ in range(rounds):
        gained = False
        for p, w, i, step in handles:
            if badness(report) < 1e-9 or not complete:
                break
            for sign in (1, -1):
                if tried >= tries:
                    complete = False
                    break
                new = moves | {(p, w, i): moves.get((p, w, i), 0.0) + sign * step * size}
                value, found = score(new)
                tried += 1
                if value < best - 1e-4:
                    best, moves, report, gained = value, new, found, True
                    far = sign * step * size
                    while badness(report) > 1e-9 and tried < tries:  # go on while it helps
                        far *= 1.5
                        new = moves | {(p, w, i): moves[p, w, i] + far}
                        value, found = score(new)
                        tried += 1
                        if value >= best - 1e-4:
                            break
                        best, moves, report = value, new, found
                    break
        if badness(report) < 1e-9 or not complete:
            break
        size *= 1.0 if gained and size < 0.6 else 0.6
    fixed = parse(_shifted(motion, moves, animator).model_dump(exclude_none=True))
    after = validate(Animator(fixed, rig))
    if badness(after) >= badness(before):
        if not before.findings:
            raise SnowflakeError.make("SF902", "There is nothing to repair")
        return Repair(motion, before, before, tried, complete)
    return Repair(fixed, before, after, tried, complete)
