"""The text file that describes a model."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

STYLES = {"low_poly": "flat faces and few of them", "stylized": "round, chunky and smooth, like a toy"}
NOT_YET = ("anime", "realistic")
Number = Annotated[float, Field(allow_inf_nan=False)]
Size = Annotated[float, Field(gt=0, le=2048)]
Vec2 = tuple[Number, Number]
Vec3 = tuple[Number, Number, Number]
Axis = Literal["x", "y", "z"]
Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")]
Color = Annotated[str, Field(pattern=r"^(#[0-9A-Fa-f]{6}|[A-Za-z][A-Za-z0-9_-]*)$", description="A palette name or #RRGGBB")]
Faces = Literal["all", "top", "bottom", "left", "right", "front", "back", "sides"]
Sides = Annotated[int, Field(ge=3, le=96)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- shapes

class Box(Strict):
    kind: Literal["box"]
    size: tuple[Size, Size, Size]
    cuts: tuple[int, int, int] = (1, 1, 1)


class Sphere(Strict):
    kind: Literal["sphere"]
    size: tuple[Size, Size, Size]
    sides: Sides = 14
    rings: Annotated[int, Field(ge=2, le=48)] = 8


class Capsule(Strict):
    kind: Literal["capsule"]
    radius: Size
    height: Size
    sides: Sides = 8
    rings: Annotated[int, Field(ge=1, le=16)] = 2


class Cylinder(Strict):
    kind: Literal["cylinder"]
    radius: Size
    height: Size
    top: Annotated[float, Field(ge=0)] | None = Field(None, description="Radius at the top, 0 for a cone. Left out: the same")
    sides: Sides = 16


class Torus(Strict):
    kind: Literal["torus"]
    radius: Size = Field(description="From the middle of the hole to the middle of the ring")
    tube: tuple[Size, Size] = Field(description="Half the width and half the height of the ring")
    sides: Sides = 24
    tube_sides: Sides = 10

    @model_validator(mode="after")
    def _open(self):
        if self.tube[0] >= self.radius:
            raise ValueError("the ring is thicker than its radius, so it would close the hole; make tube[0] smaller than radius")
        return self


class Lathe(Strict):
    kind: Literal["lathe"]
    profile: Annotated[list[tuple[Annotated[float, Field(ge=0)], Number]], Field(min_length=2)] = Field(
        description="[radius, height] points along the outside, from the bottom to the top")
    sides: Sides = 16
    closed: bool = Field(False, description="The profile is a closed outline, as for a pipe or a cup")


class Outline(Strict):
    shape: Literal["rect", "circle", "star", "slice", "points"]
    size: tuple[Size, Size] = (1, 1)
    radius: Size = 0.5
    round: Annotated[float, Field(ge=0)] = 0
    inner: Size = 0.25
    count: Annotated[int, Field(ge=3, le=64)] = 5
    angle: Annotated[float, Field(gt=0, lt=360)] = 45
    steps: Annotated[int, Field(ge=3, le=96)] = 12
    points: list[Vec2] = []
    at: Vec2 = (0, 0)


class Extrude(Strict):
    kind: Literal["extrude"]
    outline: Outline
    depth: Size
    holes: list[Outline] = []


class Sweep(Strict):
    kind: Literal["sweep"]
    outline: Outline
    path: Annotated[list[Vec3], Field(min_length=2)]
    scale: list[Size] | None = Field(None, description="Sizes along the path, spread evenly")
    closed: bool = False


class Section(Strict):
    z: Number
    size: tuple[Size, Size]
    at: Vec2 = (0, 0)
    square: Annotated[float, Field(ge=0, le=1)] = 0


class Loft(Strict):
    kind: Literal["loft"]
    sections: Annotated[list[Section], Field(min_length=2)]
    sides: Sides = 12


Shape = Annotated[Box | Sphere | Capsule | Cylinder | Torus | Lathe | Extrude | Sweep | Loft, Field(discriminator="kind")]


# --- operations, in the order of the file

class ExtrudeOp(Strict):
    op: Literal["extrude"]
    faces: Faces = "top"
    amount: Number
    inset: Annotated[float, Field(ge=0)] = 0


class InsetOp(Strict):
    op: Literal["inset"]
    faces: Faces = "top"
    amount: Size


class BevelOp(Strict):
    op: Literal["bevel"]
    width: Size
    angle: Annotated[float, Field(gt=1, lt=180)] = 30
    segments: Annotated[int, Field(ge=1, le=3)] = 1


class DeformOp(Strict):
    op: Literal["taper", "twist", "bend", "bulge", "jitter"]
    amount: Number = Field(description="taper: size at the far end. twist, bend: degrees. bulge: extra width. jitter: studs")
    axis: Axis = "y"


class MirrorOp(Strict):
    op: Literal["mirror"]
    axis: Axis = "x"


class PaintOp(Strict):
    op: Literal["paint"]
    faces: Faces = "top"
    color: Color


Operation = Annotated[ExtrudeOp | InsetOp | BevelOp | DeformOp | MirrorOp | PaintOp, Field(discriminator="op")]


class Array(Strict):
    count: Annotated[int, Field(ge=1, le=256)]
    step: Vec3 | None = Field(None, description="Studs between copies in a row")
    around: Axis | None = Field(None, description="Copies in a circle around this axis of the model")

    @model_validator(mode="after")
    def _one(self):
        if (self.step is None) == (self.around is None):
            raise ValueError("an array needs either step (a row) or around (a circle)")
        return self


class Scatter(Strict):
    target: Name = Field(description="The component to lie on. It must come earlier in the file")
    count: Annotated[int, Field(ge=1, le=256)]
    spacing: Annotated[float, Field(ge=0)] = 0
    up: Annotated[float, Field(ge=-1, le=1)] = Field(0.3, description="Only where the surface looks up at least this much")
    sink: Number = Field(0, description="Studs below the surface")
    colors: list[Color] = Field([], description="Taken in turn")
    lean: bool = Field(True, description="Follow the surface. Off: copies stay upright")


class Component(Strict):
    name: Name
    shape: Shape
    ops: list[Operation] = []
    color: Color
    at: Vec3 = (0, 0, 0)
    turn: Vec3 = Field((0, 0, 0), description="Degrees around x, then y, then z")
    array: Array | None = None
    scatter: Scatter | None = None
    mirror: Axis | None = Field(None, description="Adds a mirrored copy on the other side of the model")
    smooth: Annotated[float, Field(ge=0, le=180)] | None = Field(None, description="Edges flatter than this look round. The style decides when left out")
    group: Name = Field("Body", description="Components of a group become one MeshPart, so that a rig can move it")


class Budget(Strict):
    max_triangles: Annotated[int, Field(ge=4, le=20000)] = 1500
    texture: Literal[16, 32, 64, 128, 256, 512, 1024] = 128


class Bone(Strict):
    at: Vec3
    parent: Name | None = None


class ModelSpec(Strict):
    version: Literal[1] = 1
    name: Name
    type: Literal["food", "weapon", "prop", "creature", "vehicle", "building", "accessory"] = "prop"
    description: str = ""
    style: str = "stylized"
    seed: Annotated[int, Field(ge=0)] = 0
    mode: Literal["guided", "automatic", "manual"] = "guided"
    target: Literal["roblox"] = "roblox"
    palette: dict[Name, Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]] = {}
    texture: Literal["palette", "baked"] = Field("palette", description="palette: a few colours that many models can share. baked: every face has its own place")
    shade: Annotated[float, Field(ge=0, le=1)] = Field(0.25, description="Darker at the bottom of a component and lighter at the top")
    pivot: Literal["bottom", "center", "origin"] = "bottom"
    size: Size | None = Field(None, description="Scale the finished model so that its longest side has this many studs")
    components: Annotated[list[Component], Field(min_length=1)]
    reduce_to: Annotated[int, Field(ge=4)] | None = Field(None, description="Simplify the finished model to this many triangles; `snowflake model optimize` sets it")
    lods: list[Annotated[float, Field(gt=0, lt=1)]] = Field([0.5, 0.25], description="Share of the triangles in each simpler version")
    collision: Literal["none", "box", "hull"] = "box"
    bones: dict[Name, Bone] = Field({}, description="For one bending mesh: joints in studs, before pivot and size")
    budget: Budget = Budget()

    @model_validator(mode="after")
    def _fits(self):
        seen: set[str] = set()
        for c in self.components:
            if c.name in seen:
                raise ValueError(f"two components are called '{c.name}'")
            if c.scatter and c.scatter.target not in seen:
                raise ValueError(f"'{c.name}' lies on '{c.scatter.target}', which must be an earlier component")
            if c.scatter and c.array:
                raise ValueError(f"'{c.name}' cannot have both array and scatter")
            seen.add(c.name)
            for color in [c.color, *(c.scatter.colors if c.scatter else []), *(o.color for o in c.ops if o.op == "paint")]:
                if not color.startswith("#") and color not in self.palette:
                    raise ValueError(f"'{c.name}' uses the colour '{color}', which is not in the palette")
        for name, bone in self.bones.items():
            chain, now = {name}, bone.parent
            while now is not None:
                if now not in self.bones or now in chain:
                    raise ValueError(f"bone '{name}' has a parent that does not exist, or its parents go in a circle")
                chain.add(now)
                now = self.bones[now].parent
        return self
