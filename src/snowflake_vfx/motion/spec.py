"""The motion file: key poses, contacts, markers and effects. This is what people and AI agents write."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..diagnostics import Diagnostic, SnowflakeError

Vec3 = tuple[float, float, float]
Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$", max_length=64)]
NonNegative = Annotated[float, Field(ge=0)]
JointName = Literal["Waist", "Neck", "LeftShoulder", "LeftElbow", "LeftWrist", "RightShoulder", "RightElbow", "RightWrist"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Hand(Strict):
    at: Vec3 = Field(description="Where the middle of the grip is")
    space: Literal["body", "torso"] = Field("body", description="body: from the character's root part, which stays in place. "
                                            "torso: from the middle of the chest, and turning with it")
    points: Vec3 | None = Field(None, description="Direction of the blade, or of the thumb side of an empty hand")
    edge: Vec3 | None = Field(None, description="Direction of the cutting edge, or of the fingertips. Default: what is most "
                              "comfortable for the wrist")
    elbow: Vec3 | None = Field(None, description="Direction in which the elbow points. Default: down, back and outward")


class Foot(Strict):
    at: Vec3 = Field(description="Middle of the sole; y is the height above the ground")
    yaw: float = Field(0, description="Degrees; positive turns the toes to the character's left")
    pitch: float = Field(0, description="Degrees; positive lifts the toes, negative lifts the heel")


class Root(Strict):
    move: Vec3 = Field((0, 0, 0), description="How far the hips are from standing straight, in studs")
    turn: Vec3 = Field((0, 0, 0), description="Degrees around x (positive leans back), y (positive turns left), z (positive "
                       "tilts to the left)")


class Pose(Strict):
    based_on: str | None = Field(None, description="Start from another pose of this file")
    root: Root | None = None
    joints: dict[JointName, Vec3] = Field({}, description="Degrees around x (positive swings an arm or bends an elbow "
                                          "forward, and leans the torso back), y (positive turns left) and z (positive lifts "
                                          "the right arm sideways and the left arm across)")
    left_hand: Hand | Literal["weapon", "free"] | None = Field(None, description="A place, `weapon` to hold the handle with "
                                                               "both hands, or `free` to use the joints again")
    right_hand: Hand | Literal["free"] | None = None
    left_foot: Foot | None = None
    right_foot: Foot | None = None


class Key(Strict):
    time: NonNegative
    pose: str
    hold: NonNegative = Field(0, description="Seconds that the pose stays")


class Weapon(Strict):
    type: Literal["sword", "greatsword", "dagger", "staff"] = "sword"
    length: Annotated[float, Field(gt=0.3, le=12)] | None = Field(None, description="Studs from the guard to the tip")


class Marker(Strict):
    name: Name
    time: NonNegative


class EffectAt(Strict):
    effect: str = Field(description="Name of a Snowflake effect of this project, or of a template")
    marker: Name
    offset: float = Field(0, description="Seconds after the marker; negative starts it before")
    position: Vec3 = (0, 0, 0)
    rotation: Vec3 = (0, 0, 0)
    scale: Annotated[float, Field(gt=0, le=20)] = 1


class Rules(Strict):
    allowed_contacts: list[tuple[str, str]] = Field([], description="Pairs of parts that may touch, such as [LeftHand, Head]")
    body_overlap: Annotated[float, Field(ge=0, le=1)] = Field(0.3, description="How deep parts of a block body may sink into each other")


class Motion(Strict):
    version: Literal[1]
    name: Name
    description: str | None = None
    rig: str = "R15"
    duration: Annotated[float, Field(gt=0, le=60)]
    loop: bool = False
    priority: Literal["Idle", "Movement", "Action", "Action2", "Action3", "Action4"] = "Action"
    ground_speed: float = Field(0, description="Studs per second that the character would walk; the animation itself stays in "
                                "place, so planted feet move backward this fast")
    overlap: Annotated[float, Field(ge=0, le=0.2)] = Field(0.02, description="Seconds by which the hips lead the chest, the chest "
                                                           "the arm, and the arm the wrist")
    weapon: Weapon | None = None
    asset: Annotated[int, Field(gt=0)] | None = Field(None, description="Asset id after a person has uploaded the animation; "
                                                      "without it, it plays only in Studio")
    poses: dict[Name, Pose]
    keys: Annotated[list[Key], Field(min_length=1, max_length=200)]
    markers: list[Marker] = []
    effects: list[EffectAt] = []
    rules: Rules = Rules()

    @model_validator(mode="after")
    def _fits_together(self):
        def need(ok: bool, text: str):
            if not ok:
                raise ValueError(text)

        last = -1.0
        for k in self.keys:
            need(k.pose in self.poses, f"there is no pose '{k.pose}'; there are {', '.join(self.poses)}")
            need(k.time > last + 1e-6, "keys must come one after the other, and after the previous hold")
            last = k.time + k.hold
        need(last <= self.duration + 1e-6, "a key comes after the end")
        names = [m.name for m in self.markers]
        need(len(set(names)) == len(names), "two markers have the same name")
        for m in self.markers:
            need(m.time <= self.duration, f"the marker '{m.name}' comes after the end")
        for e in self.effects:
            need(e.marker in names, f"there is no marker '{e.marker}'")
            need(0 <= self.start_of(e) <= self.duration, f"the effect '{e.effect}' would start outside the animation")
        for name in self.poses:
            seen, at = set(), name
            while at:
                need(at not in seen, f"the pose '{name}' is based on itself")
                need(at in self.poses, f"there is no pose '{at}'")
                seen.add(at)
                at = self.poses[at].based_on
            need(self.weapon is not None or self.poses[name].left_hand != "weapon", f"the pose '{name}' holds a weapon, but there is none")
        return self

    def start_of(self, effect: EffectAt) -> float:
        return next(m.time for m in self.markers if m.name == effect.marker) + effect.offset

    def full_pose(self, name: str) -> Pose:
        """The pose with everything it takes from the poses it is based on."""
        pose = self.poses[name]
        if not pose.based_on:
            return pose
        base = self.full_pose(pose.based_on)
        own = {k: getattr(pose, k) for k in ("root", "left_hand", "right_hand", "left_foot", "right_foot") if getattr(pose, k) is not None}
        return base.model_copy(update=own | {"joints": base.joints | pose.joints, "based_on": None})


def parse(data: Any, label: str = "motion") -> Motion:
    try:
        return Motion.model_validate(data)
    except ValidationError as err:
        raise SnowflakeError(*(Diagnostic("SF901", "error", f"{label}: {'.'.join(map(str, e['loc']))}: {e['msg'].removeprefix('Value error, ')}",
                                          ".".join(map(str, e["loc"])) or None) for e in err.errors())) from None
