"""Turns key poses into the skeleton at any moment.

Hands are placed with inverse kinematics at the keys and then move along arcs, because the joints are what is interpolated.
Feet are placed with inverse kinematics in every frame, so a planted foot stays where it is.
All lengths are in studs from the middle of the root part; the character looks along -Z.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import transforms as tf
from .rig import ROOT, Rig
from .spec import Foot, Hand, Motion, Pose, Root

SIDES = ("Left", "Right")
# How many steps of `overlap` a joint is ahead of the wrist.
LEAD = {"Root": 2.5, "Waist": 2.0, "Neck": 2.0, "Shoulder": 1.0, "Elbow": 0.5, "Wrist": 0.0}
REACH = 0.985  # legs never stretch completely, because the knee would snap
WEAPONS = {  # boxes in the grip: name, middle, size; the blade goes along +Y, its edge along Z
    "sword": (3.6, [("handle", 1.0, 0.26), ("guard", 0.18, 1.0)], 0.42),
    "greatsword": (4.8, [("handle", 1.7, 0.3), ("guard", 0.22, 1.4)], 0.62),
    "dagger": (1.5, [("handle", 0.8, 0.22), ("guard", 0.14, 0.5)], 0.3),
    "staff": (3.4, [("handle", 3.4, 0.28)], 0.28),
}


@dataclass
class Skeleton:
    """The character in N frames. Rotations are [N, 3, 3], positions [N, 3]."""

    times: np.ndarray
    turn: dict[str, np.ndarray]  # rotation of each part
    at: dict[str, np.ndarray]  # middle of each part
    joints: dict[str, tuple[np.ndarray, np.ndarray]]  # Transform of each joint: rotation and position
    local: dict[str, np.ndarray]  # how far each joint is turned, in the axes of the parent part
    short: dict[str, np.ndarray] = field(default_factory=dict)  # studs that a limb is too short for its target


@dataclass
class _Key:
    time: float
    joints: dict[str, np.ndarray]
    root_turn: np.ndarray
    root_move: np.ndarray
    feet: dict[str, Foot]
    two_hands: float


def pchip(times: np.ndarray, values: np.ndarray, at: np.ndarray, loop: float | None = None) -> np.ndarray:
    """A smooth curve through the keys that never swings past them (Fritsch-Carlson). values: [K, C], at: [N]."""
    if len(times) == 1:
        return np.repeat(values, len(at), 0)
    if loop:  # two keys of the neighbouring rounds make the seam smooth
        n = min(2, len(times) - 1)
        times = np.concatenate([times[-1 - n:-1] - loop, times, times[1:1 + n] + loop])
        values = np.concatenate([values[-1 - n:-1], values, values[1:1 + n]])
    h = np.diff(times)[:, None]
    slope = np.diff(values, axis=0) / h
    m = np.zeros_like(values)
    a, b = slope[:-1], slope[1:]
    w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
    same = a * b > 0
    m[1:-1] = np.where(same, (w1 + w2) / (w1 / np.where(same, a, 1) + w2 / np.where(same, b, 1)), 0)
    if loop:
        m[0], m[-1] = slope[0], slope[-1]
    i = np.clip(np.searchsorted(times, at, "right") - 1, 0, len(times) - 2)
    t = np.clip((at - times[i]) / h[i, 0], 0, 1)[:, None]
    h = h[i]
    return ((1 + 2 * t) * (1 - t) ** 2 * values[i] + t * (1 - t) ** 2 * h * m[i]
            + t * t * (3 - 2 * t) * values[i + 1] + t * t * (t - 1) * h * m[i + 1])


def limb(u: np.ndarray, v: np.ndarray, target: np.ndarray, pole: np.ndarray, bend: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Two bones that meet in a hinge: the rotation of the upper bone, the angle of the hinge, and how much is missing.

    u, v: the bones in their own axes. target: from the first joint to the end, [N, 3]. pole: where the elbow or knee points.
    bend: +1 for an elbow, which folds forward, -1 for a knee.
    """
    wide = np.linalg.norm(target, axis=-1)
    a, b = u[1] * v[1] + u[2] * v[2], u[2] * v[1] - u[1] * v[2]
    size, phase = np.hypot(a, b), np.arctan2(b, a)
    c = (wide**2 - u @ u - v @ v) / 2 / size
    angle = phase + bend * np.arccos(np.clip(c, -1, 1))
    angle = (angle + np.pi) % (2 * np.pi) - np.pi
    reach = u + tf.apply(tf.turn_x(angle), v)
    missing = np.abs(wide - np.linalg.norm(reach, axis=-1))
    inner = tf.frame(reach, np.array([0, 0, float(bend)]))
    outer = tf.frame(np.where(wide[:, None] < 1e-6, [0, -1.0, 0], target), pole)
    return outer @ np.swapaxes(inner, -1, -2), angle, missing


class Animator:
    """Evaluates one motion on one rig."""

    def __init__(self, motion: Motion, rig: Rig, solved: dict[str, tuple] | None = None):
        """`solved` keeps finished poses, for a caller that tries many versions of a motion on the same rig."""
        self.motion, self.rig = motion, rig
        self.solved = {} if solved is None else solved
        self.keys: list[_Key] = []
        self.short: dict[str, list[tuple[float, float]]] = {}
        for k in motion.keys:
            key = self._solve(k.time, k.pose)
            self.keys.append(key)
            if k.hold:
                self.keys.append(_Key(k.time + k.hold, key.joints, key.root_turn, key.root_move, key.feet, key.two_hands))
        if motion.loop:
            first = self.keys[0]
            if self.keys[0].time > 1e-6:
                raise ValueError("a loop starts with a key at time 0")
            if abs(motion.keys[-1].time - motion.duration) < 1e-6 and motion.keys[-1].pose != motion.keys[0].pose:
                raise ValueError("a loop ends with the pose that it starts with; leave out the key at the end, or use that pose")
            if self.keys[-1].time < motion.duration - 1e-6:
                self.keys.append(_Key(motion.duration, first.joints, first.root_turn, first.root_move, first.feet, first.two_hands))
        self.times = np.array([k.time for k in self.keys])
        self.tracks = {j: self._signs(np.stack([k.joints[j] for k in self.keys])) for j in self.keys[0].joints}
        self.tracks["Root"] = self._signs(np.stack([k.root_turn for k in self.keys]))
        self.moves = np.stack([k.root_move for k in self.keys])
        self.two = np.array([[k.two_hands] for k in self.keys])
        self.feet = {s: (np.array([k.feet[s].at for k in self.keys], float),
                         self._signs(tf.quaternion(np.stack([self._foot_turn(k.feet[s]) for k in self.keys]))))
                     for s in SIDES}
        self.boxes = weapon_boxes(motion)

    # --- Keys ---

    @staticmethod
    def _signs(q: np.ndarray) -> np.ndarray:
        q = q.copy()
        for i in range(1, len(q)):
            if q[i] @ q[i - 1] < 0:
                q[i] *= -1
        return q

    @staticmethod
    def _foot_turn(foot: Foot) -> np.ndarray:
        return tf.euler((0, foot.yaw, 0)) @ tf.euler((foot.pitch, 0, 0))

    def _rest_foot(self, side: str) -> Foot:
        x = self.rig.joint(f"{side}UpperLeg").at0[0, 3]
        return Foot(at=(x, 0, 0))

    def _solve(self, time: float, name: str) -> _Key:
        pose = self.motion.full_pose(name)
        known = pose.model_dump_json()
        if known not in self.solved:
            self.solved[known] = self._solve_pose(pose)
        parts, short = self.solved[known]
        for hand, missing in short.items():
            self.short.setdefault(hand, []).append((time, missing))
        return _Key(time, *parts)

    def _solve_pose(self, pose: Pose) -> tuple[tuple, dict[str, float]]:
        """Everything in a _Key but its time, and which hands do not reach their place."""
        short = {}
        root = pose.root or Root()
        joints = {j: tf.euler(pose.joints.get(j, (0, 0, 0)))[None] for j in
                  ("Waist", "Neck", *(f"{s}{j}" for s in SIDES for j in ("Shoulder", "Elbow", "Wrist")))}
        feet = {s: getattr(pose, f"{s.lower()}_foot") or self._rest_foot(s) for s in SIDES}
        root_turn, move = tf.euler(root.turn)[None], np.array([root.move], float)
        soles = {s: self._sole(s, np.array([feet[s].at], float), self._foot_turn(feet[s])[None]) for s in SIDES}
        move[:, 1] -= self._sink(root_turn, move, joints["Waist"], soles)
        turn, at = self._torso(root_turn, move, joints["Waist"])
        two = 0.0
        for side in ("Right", "Left"):
            hand = getattr(pose, f"{side.lower()}_hand")
            if isinstance(hand, Hand):
                solved, missing = self._arm(side, hand, turn, at)
                joints |= solved
                if missing > 0.05:
                    short[f"{side}Hand"] = missing
            two = max(two, float(hand == "weapon"))
        return ({k: tf.quaternion(v)[0] for k, v in joints.items()}, tf.quaternion(root_turn)[0], move[0], feet, two), short

    def _sole(self, side: str, at: np.ndarray, turn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The turn of a foot and where its ankle is."""
        foot, joint = self.rig.sizes[f"{side}Foot"], self.rig.joint(f"{side}Foot")
        # A tilted foot stands on its toes or its heel, not in the ground.
        corners = np.array([[x, 0, z] for x in (-1, 1) for z in (-1, 1)]) * foot / 2
        low = np.einsum("nij,kj->nki", turn, corners)[..., 1].min(1)
        at = at + np.stack([0 * low, self.rig.floor - low, 0 * low], -1)
        # It turns around its toes or its heel, whichever is down, so that this end stays where it was.
        ahead = tf.unit(np.cross(np.array([0.0, 1, 0]), turn[..., 0]))
        end = np.where(turn[:, 1, 2] > 0, foot[2] / 2, -foot[2] / 2)[:, None]
        at = at + (ahead + turn[..., 2]) * [1, 0, 1] * end
        return turn, at + tf.apply(turn, joint.at1[:3, 3] + [0, foot[1] / 2, 0])

    def _leg(self, side: str) -> tuple[np.ndarray, np.ndarray]:
        return self.rig.bone(f"{side}UpperLeg", f"{side}LowerLeg"), self.rig.bone(f"{side}LowerLeg", f"{side}Foot")

    def _sink(self, root_turn, move, waist, soles) -> np.ndarray:
        """How far the hips must go down for both legs to reach the ground."""
        turn, at = self._torso(root_turn, move, waist)
        sink = np.zeros(len(move))
        for side in SIDES:
            hip = at["LowerTorso"] + tf.apply(turn["LowerTorso"], self.rig.joint(f"{side}UpperLeg").at0[:3, 3])
            gap = soles[side][1] - hip
            long = REACH * sum(np.linalg.norm(b) for b in self._leg(side))
            flat = np.minimum((gap[:, [0, 2]] ** 2).sum(-1), long**2)
            sink = np.maximum(sink, -gap[:, 1] - np.sqrt(long**2 - flat))
        return sink

    def _torso(self, root_turn, root_move, waist):
        """Rotation and position of both torso parts."""
        turn, at = {ROOT: np.broadcast_to(np.eye(3), root_turn.shape)}, {ROOT: np.zeros((len(root_turn), 3))}
        self._hang("LowerTorso", root_turn, turn, at, root_move)
        self._hang("UpperTorso", waist, turn, at)
        return turn, at

    def _hang(self, part: str, local: np.ndarray, turn: dict, at: dict, move=0.0) -> None:
        """Places a part from its parent. `local` is the turn in the parent's axes."""
        j = self.rig.joint(part)
        rest = j.at0[:3, :3] @ j.at1[:3, :3].T
        turn[part] = turn[j.parent] @ local @ rest
        at[part] = at[j.parent] + tf.apply(turn[j.parent], j.at0[:3, 3] + move) - tf.apply(turn[part], j.at1[:3, 3])

    def _arm(self, side: str, hand: Hand, turn, at) -> tuple[dict[str, np.ndarray], float]:
        torso, middle = turn["UpperTorso"], at["UpperTorso"]
        place = np.array([hand.at], float)
        out = 1 if side == "Right" else -1

        def aim(v):
            return tf.unit(np.array([v], float)) if hand.space == "body" else tf.apply(torso, tf.unit(np.array([v], float)))

        if hand.space == "torso":
            place = middle + tf.apply(torso, place)
        points = aim(hand.points) if hand.points else None
        edge = aim(hand.edge) if hand.edge else None
        if hand.elbow:
            pole = aim(hand.elbow)
        else:
            pole = self._comfortable(side, torso, middle, place, points, edge, tf.unit(np.array([0.45 * out, -1, 0.55])))
        upper, angle, wrist, missing = self._reach(side, torso, middle, place, pole, points, edge)
        local = np.swapaxes(torso, -1, -2) @ upper
        return {f"{side}Shoulder": local, f"{side}Elbow": tf.turn_x(angle), f"{side}Wrist": wrist}, float(missing[0])

    def _comfortable(self, side, torso, middle, place, points, edge, usual) -> np.ndarray:
        """Where the elbow points when nobody says so: the usual place, unless the wrist would have to twist too far."""
        a = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        reach = tf.unit(tf.apply(np.swapaxes(torso, -1, -2), place - middle))
        ring = tf.frame(reach, usual)[0]  # directions around the line from the chest to the hand
        poles = np.cos(a)[:, None] * ring[:, 1] + np.sin(a)[:, None] * ring[:, 2]

        def many(v):
            return None if v is None else np.repeat(v, len(a), 0)

        upper, _, wrist, _ = self._reach(side, many(torso), many(middle), many(place), tf.apply(many(torso), poles), many(points), many(edge))
        swing, twist = tf.swing_twist(wrist)
        elbow = tf.apply(np.swapaxes(many(torso), -1, -2) @ upper, self.rig.bone(f"{side}UpperArm", f"{side}LowerArm"))
        out = 1 if side == "Right" else -1
        cost = (np.maximum(swing - 45, 0) / 25) ** 2 + (np.maximum(np.abs(twist) - 50, 0) / 25) ** 2 + 1.2 * (1 - poles @ usual)
        cost = cost + 8 * np.maximum(-0.1 - elbow[:, 0] * out, 0)  # not through the chest
        return tf.apply(torso, poles[[cost.argmin()]])

    def _reach(self, side, torso, middle, grip_at, pole, points, edge):
        """An arm that puts its grip at a place, with the blade along `points`."""
        rig = self.rig
        shoulder = middle + tf.apply(torso, rig.joint(f"{side}UpperArm").at0[:3, 3])
        u, v = rig.bone(f"{side}UpperArm", f"{side}LowerArm"), rig.bone(f"{side}LowerArm", f"{side}Hand")
        grip = rig.grips[f"{side}Hand"]
        hand_grip = grip[:3, 3] - rig.joint(f"{side}Hand").at1[:3, 3]  # from the wrist
        lower = None
        for _ in range(8):  # the comfortable turn of the wrist depends on the forearm, and the other way round
            if points is None:
                turn = lower if lower is not None else torso
            else:
                fingers = edge if edge is not None else -lower[..., 1] if lower is not None else tf.unit(grip_at - shoulder)
                # In the grip, +Y is the blade and the fingertips point along the hand's -Y.
                tip, down = grip[:3, 1], np.array([0, -1.0, 0])
                turn = tf.frame(points, fingers) @ tf.frame(tip, down).T
            wrist_at = grip_at - tf.apply(turn, hand_grip)
            upper, angle, missing = limb(u, v, wrist_at - shoulder, pole, 1)
            lower = upper @ tf.turn_x(angle)
            if points is not None and edge is not None:
                break
        wrist = np.swapaxes(lower, -1, -2) @ turn
        return upper, angle, wrist, missing

    # --- Frames ---

    def _track(self, name: str, times: np.ndarray, lead: float) -> np.ndarray:
        """Quaternions of a joint; joints near the hips are ahead by a few hundredths of a second."""
        return tf.matrix(pchip(self.times, self.tracks[name], self._ahead(times, lead), self._period))

    @property
    def _period(self) -> float | None:
        return self.motion.duration if self.motion.loop else None

    def _ahead(self, times: np.ndarray, lead: float) -> np.ndarray:
        times = times + lead * self.motion.overlap
        return times % self.motion.duration if self.motion.loop else np.clip(times, 0, self.times[-1])

    def _foot(self, side: str, times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Place and turn of a sole. A foot that goes somewhere else is lifted on the way."""
        places, turns = self.feet[side]
        if self.motion.ground_speed:
            t = times % self.motion.duration if self.motion.loop else times
            return pchip(self.times, places, t, self._period), tf.matrix(pchip(self.times, turns, t, self._period))
        if len(self.times) == 1:
            return np.repeat(places, len(times), 0), np.repeat(tf.matrix(turns), len(times), 0)
        i = np.clip(np.searchsorted(self.times, times, "right") - 1, 0, len(self.times) - 2)
        t = np.clip((times - self.times[i]) / (self.times[i + 1] - self.times[i]), 0, 1)
        t = t * t * t * (t * (6 * t - 15) + 10)
        at = places[i] + (places[i + 1] - places[i]) * t[:, None]
        far = np.linalg.norm((places[i + 1] - places[i])[:, [0, 2]], axis=-1)
        at[:, 1] += np.minimum(0.32 * far, 0.55) * 4 * t * (1 - t)
        return at, tf.matrix(tf.slerp(turns[i], turns[i + 1], t))

    def at(self, times) -> Skeleton:
        rig, times = self.rig, np.atleast_1d(np.asarray(times, float))
        if self.motion.loop:
            times = np.where(times >= self.motion.duration, times - self.motion.duration, times)
        local = {n: self._track(n, times, LEAD[n.removeprefix("Left").removeprefix("Right")]) for n in self.tracks}
        move = pchip(self.times, self.moves, self._ahead(times, LEAD["Root"]), self._period)
        soles = {side: self._sole(side, *self._foot(side, times)) for side in SIDES}
        sink = self._sink(local["Root"], move, local["Waist"], soles)
        move = move - np.stack([0 * sink, sink, 0 * sink], -1)
        turn, at = self._torso(local["Root"], move, local["Waist"])
        self._hang("Head", local["Neck"], turn, at)
        short = {}
        for side in SIDES:
            sole, ankle = soles[side]
            hips = turn["LowerTorso"]
            hip = at["LowerTorso"] + tf.apply(hips, rig.joint(f"{side}UpperLeg").at0[:3, 3])
            out = 1 if side == "Right" else -1
            # The knee points where the foot and the hips are turned to, a little outward, however the foot is tilted.
            ahead = tf.unit(np.cross([0.0, 1, 0], sole[..., 0]))
            pole = tf.unit(ahead - 0.7 * hips[..., 2] + 0.12 * out * hips[..., 0])
            upper, angle, short[f"{side}Foot"] = limb(*self._leg(side), ankle - hip, pole, -1)
            local[f"{side}Hip"] = np.swapaxes(hips, -1, -2) @ upper
            local[f"{side}Knee"] = tf.turn_x(angle)
            local[f"{side}Ankle"] = np.swapaxes(upper @ local[f"{side}Knee"], -1, -2) @ sole
        for j in rig.joints:
            if j.part not in turn and not j.part.startswith("Left"):
                self._hang(j.part, local[j.name], turn, at)
        share = pchip(self.times, self.two, self._ahead(times, 0), self._period)[:, 0]
        if self.motion.weapon and share.max() > 0:
            short["LeftHand"] = self._second_hand(local, turn, at, share)
        for j in rig.joints:
            if j.part not in turn:
                self._hang(j.part, local[j.name], turn, at)
        joints = {}
        for j in rig.joints:
            a = j.at0[:3, :3]
            # Transform works in the axes of the joint, not in those of the parent part.
            shift = tf.apply(np.broadcast_to(a.T, (len(times), 3, 3)), move) if j.name == "Root" else np.zeros((len(times), 3))
            joints[j.name] = a.T @ local[j.name] @ a, shift
        return Skeleton(times, turn, at, joints, local, short)

    def _second_hand(self, local, turn, at, share) -> np.ndarray:
        """Puts the left hand on the handle, below the right one."""
        hand_turn, hand_at = self.grip_frame(turn, at)
        place = hand_at - hand_turn[..., 1] * self.second_grip
        torso, middle = turn["UpperTorso"], at["UpperTorso"]
        pole = tf.apply(torso, np.broadcast_to(tf.unit(np.array([-0.45, -1, 0.45])), (len(share), 3)))
        upper, angle, wrist, missing = self._reach("Left", torso, middle, place, pole, hand_turn[..., 1], None)
        goal = {"LeftShoulder": np.swapaxes(torso, -1, -2) @ upper, "LeftElbow": tf.turn_x(angle), "LeftWrist": wrist}
        for name, m in goal.items():
            local[name] = tf.matrix(tf.slerp(tf.quaternion(local[name]), tf.quaternion(m), share))
        return np.where(share > 0.99, missing, 0)

    @property
    def second_grip(self) -> float:
        """How far the left hand is below the right one on the handle."""
        return 0.75 if self.motion.weapon and self.motion.weapon.type in ("greatsword", "staff") else 0.5

    def grip_frame(self, turn, at) -> tuple[np.ndarray, np.ndarray]:
        """Turn and place of the weapon: the blade goes along +Y."""
        g = self.rig.grips["RightHand"]
        return turn["RightHand"] @ g[:3, :3], at["RightHand"] + tf.apply(turn["RightHand"], g[:3, 3])

    def tip(self, s: Skeleton) -> np.ndarray:
        """The end of the blade, or the right hand."""
        turn, at = self.grip_frame(s.turn, s.at)
        if not self.boxes:
            return at
        _, middle, size = self.boxes[-1]
        return at + turn[..., 1] * (middle[1] + size[1] / 2)


def weapon_boxes(motion: Motion) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """The parts of the weapon in the axes of the grip: name, middle, size (x: thickness, y: along the blade, z: edge)."""
    if not motion.weapon:
        return []
    long, parts, wide = WEAPONS[motion.weapon.type]
    long = motion.weapon.length or long
    handle = parts[0]
    out = [("handle", np.array([0, -0.15 * handle[1], 0]), np.array([handle[2], handle[1], handle[2]]))]
    top = 0.35 * handle[1]
    for name, thick, broad in parts[1:]:
        out.append((name, np.array([0, top + thick / 2, 0]), np.array([0.3, thick, broad])))
        top += thick
    out.append(("blade", np.array([0, top + long / 2, 0]), np.array([0.14 if motion.weapon.type != "staff" else wide, long, wide])))
    return out
