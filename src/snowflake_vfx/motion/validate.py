"""Motion QA: looks at every frame of an animation, and between frames where something moves fast."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from . import transforms as tf
from .evaluate import SIDES, Animator, Skeleton
from .rig import ROOT

# Largest angles in degrees: away from the rest direction, and around the limb's own length.
LIMITS = {"Root": (100, 360), "Waist": (55, 65), "Neck": (60, 85), "Shoulder": (181, 130), "Wrist": (80, 110), "Hip": (125, 65), "Ankle": (60, 45)}
HINGES = {"Elbow": (-6, 152), "Knee": (-152, 6)}
STEP = 0.35  # studs that the weapon may move between two looks
FASTEST = 2600.0  # degrees per second; a hard sword swing reaches about 1500


@dataclass
class Finding:
    """One problem over a stretch of frames."""

    code: str
    severity: str
    message: str
    first_frame: int
    last_frame: int
    worst_time: float
    amount: float
    unit: str
    parts: list[str]
    hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in asdict(self).items() if v is not None}
        return out | {"worst_time": round(self.worst_time, 4), "amount": round(self.amount, 3)}


@dataclass
class Report:
    findings: list[Finding]
    frames: int
    looks: int
    rate: int
    measures: dict[str, Any]

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def flagged(self) -> set[int]:
        return {i for f in self.findings if f.severity != "info" for i in range(f.first_frame, f.last_frame + 1)}

    def to_dict(self) -> dict[str, Any]:
        return {"passed": not self.errors, "frames": self.frames, "frames_flagged": len(self.flagged), "poses_checked": self.looks,
                "frames_per_second": self.rate, "findings": [f.to_dict() for f in self.findings], "measures": self.measures}


def overlap(turn_a, at_a, half_a, turn_b, at_b, half_b) -> np.ndarray:
    """How deep two turned boxes are in each other (separating axes); 0 when they do not touch."""
    near = np.linalg.norm(at_b - at_a, axis=-1) < np.linalg.norm(half_a) + np.linalg.norm(half_b)
    out = np.zeros(len(near))
    if near.any():
        out[near] = _depth(turn_a[near], at_a[near], half_a, turn_b[near], at_b[near], half_b)
    return out


def _depth(turn_a, at_a, half_a, turn_b, at_b, half_b) -> np.ndarray:
    rel = np.swapaxes(turn_a, -1, -2) @ turn_b
    size = np.abs(rel) + 1e-9
    d = tf.apply(np.swapaxes(turn_a, -1, -2), at_b - at_a)
    deep = [half_a[i] + (size[:, i] * half_b).sum(-1) - np.abs(d[:, i]) for i in range(3)]
    deep += [half_b[j] + (size[:, :, j] * half_a).sum(-1) - np.abs((d * rel[:, :, j]).sum(-1)) for j in range(3)]
    for i in range(3):
        for j in range(3):
            i1, i2, j1, j2 = (i + 1) % 3, (i + 2) % 3, (j + 1) % 3, (j + 2) % 3
            long = np.sqrt(np.maximum(1 - rel[:, i, j] ** 2, 0))
            both = (half_a[i1] * size[:, i2, j] + half_a[i2] * size[:, i1, j] + half_b[j1] * size[:, i, j2] + half_b[j2] * size[:, i, j1]
                    - np.abs(d[:, i2] * rel[:, i1, j] - d[:, i1] * rel[:, i2, j]))
            deep.append(np.where(long > 0.05, both / np.maximum(long, 0.05), np.inf))
    return np.maximum(np.min(deep, 0), 0)


class Validator:
    def __init__(self, animator: Animator, rate: int = 60, subframes: bool = True):
        self.a, self.rate = animator, rate
        self.motion, self.rig = animator.motion, animator.rig
        self.times = self._moments(subframes)
        self.s: Skeleton = animator.at(self.times)
        self.findings: list[Finding] = []

    def _moments(self, subframes: bool) -> np.ndarray:
        """Every frame, and as many moments in between as the weapon's speed asks for."""
        end = self.motion.duration
        frames = np.linspace(0, end, max(2, round(end * self.rate) + 1))
        if self.motion.loop:
            frames[-1] = end - 1e-6
        self.frame_count = len(frames)
        if not subframes:
            return frames
        far = np.linalg.norm(np.diff(self.a.tip(self.a.at(frames)), axis=0), axis=-1)
        many = np.clip(np.ceil(far / STEP), 1, 12).astype(int)
        return np.concatenate([*(np.linspace(frames[i], frames[i + 1], n, endpoint=False) for i, n in enumerate(many)), frames[-1:]])

    def run(self) -> Report:
        self._limits()
        self._collisions()
        self._weapon()
        self._reach()
        self._ground()
        self._jumps()
        self._loop()
        measures = self._timing() | self._balance() | self._life()
        order = {"error": 0, "warning": 1, "info": 2}
        self.findings.sort(key=lambda f: (order[f.severity], f.worst_time, f.code))
        return Report(self.findings, self.frame_count, len(self.times), self.rate, measures)

    def _add(self, code: str, amount: np.ndarray, allowed: float, unit: str, parts: list[str], message: str, hint: str | None = None,
             severity: str = "error", times: np.ndarray | None = None) -> None:
        """One finding for each stretch of time in which `amount` is more than allowed. `message` may use {amount}."""
        times = self.times if times is None else times
        bad = np.flatnonzero(amount > allowed)
        if not len(bad):
            return
        near = 2.5 / self.rate
        for run in np.split(bad, np.flatnonzero(np.diff(times[bad]) > near) + 1):
            worst = run[amount[run].argmax()]
            self.findings.append(Finding(
                code, severity, message.format(amount=float(amount[worst])), int(times[run[0]] * self.rate + 1e-6),
                int(np.ceil(times[run[-1]] * self.rate - 1e-6)), float(times[worst]), float(amount[worst]), unit, parts, hint))

    # --- The checks ---

    def _limits(self) -> None:
        for name, turn in self.s.local.items():
            kind = name.removeprefix("Left").removeprefix("Right")
            part = next(j.part for j in self.rig.joints if j.name == name)
            if kind in HINGES:
                angle = np.degrees(np.arctan2(turn[:, 2, 1], turn[:, 1, 1]))
                low, high = HINGES[kind]
                self._add("SF914", np.maximum(low - angle, angle - high), 0.5, "degrees", [part],
                          f"{name} bends {{amount:.0f}} degrees too far", "Move the hand or foot further away from the body")
                side = np.degrees(np.arccos(np.clip(turn[:, 0, 0], -1, 1)))
                self._add("SF914", side, 20, "degrees", [part], f"{name} is turned {{amount:.0f}} degrees sideways; it can only bend",
                          f"Give {name} only an x angle and turn the shoulder or hip instead")
                continue
            swing, twist = tf.swing_twist(turn)
            most, around = LIMITS[kind]
            twist = np.where(swing > 150, 0, np.abs(twist))
            self._add("SF914", swing - most, 0.5, "degrees", [part], f"{name} bends {{amount:.0f}} degrees too far",
                      "Turn the hips or the chest as well" if kind != "Wrist" else "Change where the weapon points, or where the elbow points")
            self._add("SF914", twist - around, 0.5, "degrees", [part], f"{name} is twisted {{amount:.0f}} degrees too far",
                      "Change where the elbow points" if kind in ("Shoulder", "Wrist") else "Share the turn between hips and chest")
            if kind == "Shoulder":  # an arm cannot go across the back
                inward = turn[:, 0, 1] * (1 if name.startswith("Right") else -1)
                behind = np.minimum(inward - 0.25, -turn[:, 2, 1] - 0.45)
                self._add("SF914", behind * 60, 0.5, "degrees", [part], f"{name} reaches behind the back", "Keep the hand beside the body")

    def _box(self, part: str):
        return self.s.turn[part], self.s.at[part], self.rig.sizes[part] / 2

    def _related(self, a: str, b: str) -> bool:
        """Neighbours always overlap at the joint, and block bodies also with the neighbour's neighbour."""
        parent = {j.part: j.parent for j in self.rig.joints}
        up = {a: [a], b: [b]}
        for p in (a, b):
            while up[p][-1] in parent:
                up[p].append(parent[up[p][-1]])
        for steps_a, p in enumerate(up[a]):
            if p in up[b]:
                return steps_a + up[b].index(p) <= 2 or p == ROOT
        return False

    def _allowed(self, a: str, b: str) -> bool:
        if {a[-4:], b[-4:]} <= {"Hand", "rArm"} and a[:4] != b[:4] and self.a.two.max() > 0:
            return True  # both hands on one handle
        return any({a, b} == {x, y} for x, y in self.motion.rules.allowed_contacts)

    def _collisions(self) -> None:
        parts = [j.part for j in self.rig.joints]
        for i, a in enumerate(parts):
            for b in parts[i + 1:]:
                if self._related(a, b) or self._allowed(a, b):
                    continue
                far = np.linalg.norm(self.s.at[a] - self.s.at[b], axis=-1)
                if far.min() > np.linalg.norm(self.rig.sizes[a]) / 2 + np.linalg.norm(self.rig.sizes[b]) / 2:
                    continue
                arm = any("Arm" in p or "Hand" in p for p in (a, b))
                self._add("SF912", overlap(*self._box(a), *self._box(b)), self.motion.rules.body_overlap + (0 if arm else 0.15), "studs", [a, b],
                          f"{a} is {{amount:.2f}} studs inside {b}", "Move the hand outward or forward, or the feet apart", "warning")

    def _weapon(self) -> None:
        if not self.a.boxes:
            return
        turn, at = self.a.grip_frame(self.s.turn, self.s.at)
        two = np.interp(self.times, self.a.times, self.a.two[:, 0]) > 0.02
        for name, middle, size in self.a.boxes:
            place = at + tf.apply(turn, middle)
            for j in self.rig.joints:
                part = j.part
                if part == "RightHand" or self._allowed(name, part) or (name == "handle" and part == "RightLowerArm"):
                    continue
                deep = overlap(turn, place, size / 2, *self._box(part))
                if part in ("LeftHand", "LeftLowerArm") and name != "blade":
                    deep = np.where(two, 0, deep)
                if part == "RightLowerArm" and name == "guard":
                    deep = deep - 0.25  # it sits right above the wrist
                self._add("SF911", deep, 0.12 if name == "blade" else 0.2, "studs", [name, part], f"The {name} is {{amount:.2f}} studs inside {part}",
                          "Move the hand away from the body, or change where the blade points")
            corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * size / 2 + middle
            low = (at[:, None] + np.einsum("nij,kj->nki", turn, corners))[..., 1].min(1)
            if not self._allowed(name, "Ground"):
                self._add("SF915", self.rig.floor - low, 0.05, "studs", [name], f"The {name} goes {{amount:.2f}} studs into the ground",
                          "Raise the hand or the blade")

    def _reach(self) -> None:
        for part, missing in self.s.short.items():
            text = "The left hand is {amount:.2f} studs away from the handle" if part == "LeftHand" and self.motion.weapon else \
                f"{part} cannot reach its place; {{amount:.2f}} studs are missing"
            self._add("SF913" if "Hand" in part else "SF919", missing, 0.12, "studs", [part], text,
                      "Bring the weapon closer to the middle of the chest, or turn the chest" if "Hand" in part else "Move the hips closer")
        for part, wrong in self.a.short.items():
            for time, missing in wrong:
                frame = round(time * self.rate)
                self.findings.append(Finding("SF919", "warning", f"{part} is {missing:.2f} studs short of its place at {time:g} s", frame, frame, time,
                                             missing, "studs", [part], "The arm is stretched; bring the place closer or turn the chest"))

    def _ground(self) -> None:
        for j in self.rig.joints:
            half = self.rig.sizes[j.part] / 2
            low = self.s.at[j.part][:, 1] - (np.abs(self.s.turn[j.part][:, 1]) * half).sum(-1)
            # The square end of a block shin dips into the ground when the leg leans; round legs do not.
            self._add("SF915", self.rig.floor - low, 0.35 if "LowerLeg" in j.part else 0.12, "studs", [j.part], f"{j.part} goes {{amount:.2f}} studs into the ground",
                      "Raise the hips or bend the leg more")
        # Feet that touch the ground may only move as fast as the ground does.
        step = np.diff(self.times)
        for side in SIDES:
            part = f"{side}Foot"
            corners = np.array([[x, -1, z] for x in (-1, 1) for z in (-1, 1)]) * self.rig.sizes[part] / 2
            corners = self.s.at[part][:, None] + np.einsum("nij,kj->nki", self.s.turn[part], corners)
            touching = corners[..., 1].argmin(1)[:-1]  # a tilted foot stands on its toes or its heel
            frame = np.arange(len(touching))
            moved = corners[frame + 1, touching] - corners[frame, touching]
            low = self.s.at[part][:, 1] - (np.abs(self.s.turn[part][:, 1]) * self.rig.sizes[part] / 2).sum(-1) - self.rig.floor
            planted = (low[1:] < 0.02) & (low[:-1] < 0.02)
            slide = moved[:, [0, 2]] / step[:, None] - [0, self.motion.ground_speed]
            speed = np.where(planted, np.linalg.norm(slide, axis=-1), 0)
            # The first and last millimetres of a step do not count, only what adds up to a visible slide.
            allowed = max(1.5, 0.5 * self.motion.ground_speed)
            for run in np.split(np.arange(len(speed)), np.flatnonzero(np.diff((speed > allowed).astype(int))) + 1):
                if (speed[run] * step[run]).sum() < 0.06:
                    speed[run] = 0
            self._add("SF916", speed, allowed, "studs/s", [part], f"{part} slides on the ground at {{amount:.1f}} studs per second",
                      "Give the foot the same place in both keys, or more time to step", "warning", self.times[1:])

    def _jumps(self) -> None:
        step = np.diff(self.times)
        for name, turn in self.s.local.items():
            speed = tf.angle_between(turn[1:], turn[:-1]) / step
            part = next(j.part for j in self.rig.joints if j.name == name)
            self._add("SF917", speed, FASTEST, "degrees/s", [part], f"{name} turns at {{amount:.0f}} degrees per second",
                      "Leave more time between the keys, or put a key in between", "warning", self.times[1:])

    def _loop(self) -> None:
        if not self.motion.loop:
            return
        end = self.motion.duration
        e = 1 / 240
        s = self.a.at([0, end - 1e-6, e, end - e])
        steps = self.a.at(np.arange(0, end, e))
        last = self.frame_count - 1
        # A foot that lands also changes speed at once, so the seam is compared with the rest of the round.
        usual = max(float(np.abs(np.diff(tf.angle_between(t[1:], t[:-1]))).max()) / e for t in steps.local.values())
        for name, turn in s.local.items():
            gap = float(tf.angle_between(turn[0], turn[1]))
            kink = float(np.abs(tf.angle_between(turn[2], turn[0]) - tf.angle_between(turn[1], turn[3])) / e)
            for wrong, amount, unit, text in ((gap > 1, gap, "degrees", "jumps by {0:.0f} degrees"), (kink > max(260, 2 * usual), kink, "degrees/s", "changes speed by {0:.0f} degrees per second")):
                if wrong:
                    self.findings.append(Finding("SF918", "warning", f"{name} {text.format(amount)} where the loop starts again", 0, last, 0.0, amount,
                                                 unit, [name], "Make the last key equal to the first"))
                    break

    # --- What it feels like ---

    def _timing(self) -> dict[str, Any]:
        tip = self.a.tip(self.s)
        speed = np.linalg.norm(np.diff(tip, axis=0), axis=-1) / np.diff(self.times)
        middle = (self.times[1:] + self.times[:-1]) / 2
        out = {"fastest_hand_or_blade": {"time": round(float(middle[speed.argmax()]), 3), "studs_per_second": round(float(speed.max()), 1)}}
        # From when the blade reaches most of its speed until it has lost it again.
        hot = middle[speed > 0.35 * speed.max()]
        peak = middle[speed.argmax()]
        for m in self.motion.markers:
            if m.name.lower() in ("impact", "hit") and speed.max() > 8:
                late = 0.0 if len(hot) and hot.min() - 0.02 <= m.time <= hot.max() + 0.05 else abs(m.time - peak)
                if late:
                    frame = int(m.time * self.rate)
                    self.findings.append(Finding("SF920", "warning", f"The marker {m.name} is at {m.time:g} s, but the swing is fastest at {peak:.2f} s",
                                                 frame, frame, m.time, late, "seconds", ["marker"], f"Move the marker to about {peak:.2f} s"))
        return out

    def _balance(self) -> dict[str, Any]:
        mass = {p: float(np.prod(self.rig.sizes[p])) for p in self.s.at if p != ROOT}
        middle = sum(self.s.at[p] * m for p, m in mass.items()) / sum(mass.values())
        feet = [self.s.at[f"{s}Foot"] for s in SIDES]
        a, b = feet[0][:, [0, 2]], feet[1][:, [0, 2]]
        line = b - a
        t = np.clip(((middle[:, [0, 2]] - a) * line).sum(-1) / np.maximum((line**2).sum(-1), 1e-6), 0, 1)[:, None]
        off = np.linalg.norm(middle[:, [0, 2]] - a - line * t, axis=-1)
        # In a fast move the body may fall forward, so only slow moments count.
        slow = np.linalg.norm(np.gradient(middle, self.times, axis=0), axis=-1) < 1.0
        self._add("SF921", np.where(slow, off, 0), 1.0, "studs", ["LowerTorso"], "The weight is {amount:.2f} studs beside the feet while the body is almost still",
                  "Move the hips over the feet, or put a foot under the body", "warning")
        return {"weight_beside_feet": round(float(off.max()), 2)}

    def _life(self) -> dict[str, Any]:
        moved = {n: float(tf.angle_between(t, t[:1]).max()) for n, t in self.s.local.items()}
        dead = sorted(n for n, m in moved.items() if m < 1 and "Wrist" not in n and "Ankle" not in n)
        if len(dead) > 3 and len(self.motion.keys) > 1:
            self.findings.append(Finding("SF922", "info", f"These joints do not move at all: {', '.join(dead)}", 0, self.frame_count - 1, 0.0,
                                         len(dead), "joints", dead, "A little movement everywhere makes a body look alive"))
        return {"largest_turns": {n: round(m) for n, m in sorted(moved.items(), key=lambda x: -x[1])[:5]}}


def validate(animator: Animator, rate: int = 60, subframes: bool = True) -> Report:
    return Validator(animator, rate, subframes).run()
