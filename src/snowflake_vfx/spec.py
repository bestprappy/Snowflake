"""SFX, the Snowflake Effect Specification: schema, loading and error reporting."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import curves, sounds
from .curves import EASINGS
from .diagnostics import Diagnostic, SnowflakeError


def _check_name(v: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", v):
        raise ValueError("use letters, digits and underscores, starting with a letter (max 64)")
    return v


def _check_color(v: str) -> str:
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        raise ValueError("use a hex color such as '#65CFFF'")
    return v.upper()


def _check_range(v: Any) -> Any:
    if isinstance(v, tuple) and v[0] > v[1]:
        raise ValueError("a [min, max] range must have min <= max")
    return v


def _check_track(keys: list) -> list:
    last = -1.0
    for key in keys:
        if key[0] < last:
            raise ValueError("keyframe times must not go backwards")
        last = key[0]
        if len(key) == 3 and key[2] not in EASINGS:
            raise ValueError(f"unknown easing '{key[2]}'; use one of: {', '.join(sorted(EASINGS))}")
    return keys


class TrackPreset(BaseModel):
    """A ready-made curve; see `snowflake animate`."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    preset: Literal["fade_in", "fade_out", "fade", "pulse", "blink", "flicker", "spring", "bounce", "pop"]
    low: float = 0.0
    high: float = 1.0
    count: Annotated[int, Field(ge=1, le=16)] = 3
    seed: Annotated[int, Field(ge=0)] = 0


def _expand(v: Any) -> Any:
    return curves.preset(v.preset, v.low, v.high, v.count, v.seed) if isinstance(v, TrackPreset) else v


def _check_trigger(v: str) -> str:
    if v in "RGWASD":
        raise ValueError("R and G control the preview and W, A, S, D move the character; pick another key")
    return v


Name = Annotated[str, AfterValidator(_check_name)]
Color = Annotated[str, AfterValidator(_check_color)]
Vec3 = tuple[float, float, float]
Unit = Annotated[float, Field(ge=0, le=1)]
Positive = Annotated[float, Field(gt=0)]
NonNegative = Annotated[float, Field(ge=0)]
PositiveRange = Annotated[Positive | tuple[Positive, Positive], AfterValidator(_check_range)]
NonNegativeRange = Annotated[NonNegative | tuple[NonNegative, NonNegative], AfterValidator(_check_range)]

Keys = Annotated[list[tuple[Unit, float] | tuple[Unit, float, str]], Field(min_length=1), AfterValidator(_check_track)]
VecKeys = Annotated[list[tuple[Unit, Vec3] | tuple[Unit, Vec3, str]], Field(min_length=1), AfterValidator(_check_track)]
MixedKeys = Annotated[list[tuple[Unit, float | Vec3] | tuple[Unit, float | Vec3, str]], Field(min_length=1),
                      AfterValidator(_check_track)]
ScalarTrack = Annotated[
    Keys | TrackPreset, AfterValidator(_expand),
    Field(description="Keyframes [time 0..1 of the lifetime, value, easing into this key], or a preset such as "
                      "{ preset: pulse, low: 0.5, high: 1, count: 2 }"),
]
ScaleTrack = Annotated[
    MixedKeys | TrackPreset, AfterValidator(_expand),
    Field(description="Like a scalar track, but a value may also be [x, y, z]"),
]

TextureKind = Literal[
    "event_horizon", "rapids", "gaze", "splinter",
    "ice_crack", "voronoi", "noise", "slash", "shockwave", "glow", "flare", "spark", "smoke",
    "crystal", "frost", "snowflake", "gradient", "bolt", "wisp", "rune", "streak",
    "ring", "void", "swirl", "clock", "hologram", "bubble", "crescent", "jellyfish", "flames",
    "strokes", "lash", "liquid", "lava", "matte", "water", "leaf", "bark", "brass", "dial", "gleam",
    "rim_metal", "ember_sky", "rift", "abyss_rift", "abyss", "maelstrom", "rend", "hide", "rim", "nebula", "shreds", "throat", "jaws",
    "smolder",
    "fibers", "starfield", "cloudbank", "shaft",
]
MaskKind = Literal["auto", "none", "slash", "radial", "band", "outside"]
ShapeKind = Literal["arc", "ring", "cone", "cylinder", "plane", "crystal", "shard", "spikes", "contour", "shell", "bolt",
                    "lash", "gear", "hand", "numeral", "horn", "lens", "quad",
                    "conduit", "helix", "braid", "spring", "loft", "fabric", "tube", "strip", "polygon"]


BodyPart = Literal["root", "head", "torso", "left_hand", "right_hand", "left_foot", "right_foot"]
# Sounds that ship with Roblox, so they need no upload.
SOUNDS = {
    "swing": "rbxasset://sounds/swordslash.wav", "lunge": "rbxasset://sounds/swordlunge.wav",
    "unsheath": "rbxasset://sounds/unsheath.wav", "snap": "rbxasset://sounds/snap.mp3",
    "bass": "rbxasset://sounds/bass.wav", "ping": "rbxasset://sounds/electronicpingshort.wav",
    "splash": "rbxasset://sounds/impact_water.mp3", "splat": "rbxasset://sounds/splat.wav",
    "boom": "rbxasset://sounds/impact_explosion_03.mp3",
}


def _check_sound(v: str) -> str:
    if v in SOUNDS or re.fullmatch(r"rbxassetid://\d+", v):
        return v
    raise ValueError(f"use rbxassetid://<id>, or a built-in sound: {', '.join(SOUNDS)}")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Palette(Strict):
    primary: Color = "#65CFFF"
    secondary: Color = "#D5F5FF"
    core: Color = Field("#FFFFFF", description="Hottest color, used where a texture is most intense")
    shadow: Color | None = Field(None, description="Darkest color; derived from primary when omitted")


class MaterialLayer(Strict):
    """One image in a material. The first layer sets the shape; every other one changes what is below it."""

    generator: TextureKind = "noise"
    image: str | None = Field(None, description="A PNG next to the file instead of a generator. Its brightness is used, "
                              "and its transparency when it is the first layer")
    scale: Annotated[float, Field(gt=0, le=64)] = 1.0
    seed: int | None = None
    blend: Literal["over", "add", "subtract", "multiply", "screen", "max", "min", "mask", "distort"] = Field(
        "multiply", description="mask cuts holes where this layer is dark. distort bends everything below it")
    amount: Annotated[float, Field(ge=0, le=1)] = 1.0
    invert: bool = False


class Material(Strict):
    """Several textures combined into one. The palette of the effect still colors it."""

    description: str | None = None
    layers: Annotated[list[MaterialLayer], Field(min_length=1, max_length=16)]
    solid: bool = Field(False, description="Fill the gaps that the first layer leaves open")
    contrast: Annotated[float, Field(gt=0, le=8)] = 1.0
    steps: Annotated[int, Field(ge=2, le=16)] | None = Field(None, description="Flat bands of color, as in a cartoon")
    dissolve: Unit = Field(0.0, description="Eats away the dark parts; at 1 nothing is left")
    edge: Unit = Field(0.3, description="Width of the bright rim that dissolve leaves")
    relief: Annotated[float, Field(ge=0, le=4)] = Field(0.0, description="Bright parts stand out: a normal map, for "
                                                        "mesh layers and solid particles")
    roughness: Unit | tuple[Unit, Unit] | None = Field(None, description="0 is a mirror. [dark parts, bright parts]")
    metalness: Unit | None = None


class Texture(Strict):
    generator: TextureKind = "glow"
    material: Material | str | None = Field(None, description="Replaces the generator: a material, or the name of one "
                                            "in materials/<name>.mat.yaml or in `snowflake material list`")
    resolution: Annotated[int, Field(ge=16, le=4096)] = 512
    scale: Annotated[float, Field(gt=0, le=64)] = Field(1.0, description="Detail density multiplier")
    intensity: Annotated[float, Field(gt=0, le=8)] = 1.0
    mask: MaskKind = Field("auto", description="Alpha falloff; auto picks one that suits the geometry. outside: solid only outside "
                           "the outline of a polygon with a window, like the walls of a hole at that depth")
    seed: int | None = Field(None, description="Overrides the seed derived from the effect")


class Timing(Strict):
    start: NonNegative = 0.0
    lifetime: Positive = 0.5


class Transform(Strict):
    position: Vec3 = Field((0, 0, 0), description="Studs from the effect origin: +X right, +Y up, -Z forward")
    rotation: Vec3 = Field((0, 0, 0), description="Degrees, applied as CFrame.Angles(x, y, z)")


class Animation(Strict):
    opacity: ScalarTrack | None = None
    scale: ScaleTrack | None = None
    spin: ScalarTrack | None = Field(None, description="Degrees around the geometry's own Y axis")
    sweep: ScalarTrack | None = Field(None, description="0 = before the start of an arc, 1 = past its end")
    move: VecKeys | None = Field(None, description="Keyframes [time, [x, y, z] in studs, easing]: how far the layer is "
                                 "from its position. Flying particles use it while they spawn, so they leave a trace")


class Strand(Strict):
    """One thick line through space: part of a tube or strip."""

    path: Annotated[tuple[Vec3, ...], Field(min_length=2, max_length=256)] = Field(description="Points along its middle, in studs")
    radius: Positive | Annotated[tuple[NonNegative, ...], Field(min_length=2, max_length=256)] = Field(
        0.3, description="Half its thickness. Several numbers are spread evenly along it, so 0 at the end makes a point")
    sides: Annotated[int, Field(ge=3, le=48)] = Field(8, description="Sides of a tube; a strip is flat")
    rough: Unit = Field(0.15, description="How much the sides stick out differently, which leaves ridges along the tube")


class Geometry(Strict):
    shape: ShapeKind = Field("plane", description="lens has pointed ends. tube: thick lines along `strands`. strip: the same, but flat and facing up. "
                             "polygon: a flat surface with any `outline`; with `width`, only a band along the inside of it")
    strands: Annotated[tuple[Strand, ...], Field(min_length=1, max_length=128)] | None = Field(
        None, description="The lines of a tube or strip. All of them are one mesh")
    outline: Annotated[tuple[tuple[float, float], ...], Field(min_length=3, max_length=256)] | None = Field(
        None, description="Corners (x, z) of a polygon in studs, in order. It lies flat")
    tear_at: Unit | None = None
    flow: float = Field(1, ge=-16, le=16)
    sections: list[tuple[float, float, float, Positive, Positive]] | None = Field(None, min_length=2, max_length=100)
    path: list[Vec3] | None = Field(None, min_length=2, max_length=64)
    segments: Annotated[int, Field(ge=3, le=512)] = 32
    angle: Annotated[float, Field(gt=0, le=360)] = Field(120.0, description="Sweep of an arc, or how far a horn curls, in degrees")
    radius: Positive = 6.0
    width: Positive | None = Field(None, description="Radial width of an arc or ring; plane/contour width")
    height: float | None = Field(None, description="Height of a cone, crystal or spikes; bow of an arc; thickness of a "
                                 "gear, clock hand or numeral, which all lie flat")
    count: Annotated[int, Field(ge=1, le=64)] = Field(9, description="Number of crystals in spikes")
    top_radius: NonNegative | None = Field(None, description="Radius at the top of a shell or bolt, as radius by default. "
                                          "A horn is pointed by default")
    rough: Annotated[float, Field(ge=0, le=1)] = Field(1.0, description="How uneven a horn is; 0 makes a smooth blade or handle")
    bulge: float = Field(0.0, description="How far the middle of a shell stands out")
    twist: float = Field(0.0, description="Degrees that the top of a shell or bolt is turned against its bottom")
    teeth: Annotated[int, Field(ge=0, le=96)] = Field(0, description="Teeth of a gear; 0 makes a plain disc or ring")
    hole: Annotated[float, Field(ge=0, lt=1)] = Field(0.0, description="Hole of a gear, as a share of its radius")
    spokes: Annotated[int, Field(ge=0, le=16)] = Field(0, description="Spokes of a gear; 0 leaves it solid")
    number: Annotated[int, Field(ge=1, le=12)] = Field(12, description="A numeral shows this number in Roman letters")
    corners: tuple[tuple[float, float], ...] | None = Field(None, min_length=4, max_length=4, description="Corners (x, z) of a flat quad "
                                                            "in studs: lower left, lower right, upper right and upper left "
                                                            "of its texture (up is -z)")
    max_triangles: Annotated[int, Field(ge=2, le=20000)] = Field(100, description="Limit for contour meshes")
    threshold: Annotated[float, Field(gt=0, lt=1)] = Field(0.06, description="Alpha cut-off for contour")

    @model_validator(mode="after")
    def _has_points(self):
        if self.shape in ("tube", "strip") and not self.strands:
            raise ValueError(f"a {self.shape} needs strands")
        if self.shape == "polygon" and not self.outline:
            raise ValueError("a polygon needs an outline")
        return self


class Glow(Strict):
    strength: Annotated[float, Field(gt=0, le=3)] = 1.0
    size: Annotated[float, Field(gt=0, le=1)] = Field(0.3, description="Reach of the glow, as a share of the "
                                                      "layer's own width")
    color: Color | None = Field(None, description="Default: the palette's primary color")


class LayerBase(Strict):
    name: Name
    enabled: bool = True
    attach: BodyPart = Field("root", description="Body part that carries the layer when the effect plays on a "
                             "character; the position is then relative to that part")
    follow: bool = Field(True, description="Move along with a character. When off, the layer stays where it began")
    transform: Transform = Transform()
    color: Color | None = Field(None, description="Tint multiplied over the texture")
    palette: Palette | None = Field(None, description="Colors of this layer, instead of the effect's")
    seed: Annotated[int, Field(ge=0, lt=2**32)] | None = Field(None, description="Instead of the effect's seed")
    brightness: Annotated[float, Field(ge=0, le=10)] = Field(1.5, description="Self-illumination strength")


class GlowingLayer(LayerBase):
    glow: Glow | bool | None = Field(None, description="A soft halo of light around the layer. true uses the "
                                     "defaults, false turns the effect's own glow off for this layer")


class Window(Strict):
    """Turns a flat mesh into an opening. Its texture is seen through it, as if it lay some way behind."""
    depth: NonNegative = Field(4.0, description="How far behind the opening the texture lies, in studs. It shifts against the edge "
                               "when the camera moves, from both sides. Several layers with different depths make a room")
    size: Positive | tuple[Positive, Positive] | None = Field(
        None, description="Studs that one copy of the texture covers; it repeats. By default as large as the geometry")
    hold: Literal["world", "opening", "shape"] = Field(
        "world", description="What the texture stays with while the layer moves, turns and grows. world: it stays in its place, "
        "and the opening passes over it. opening: it moves along. shape: it also grows along, like walls behind the edge")
    drift: tuple[float, float] = Field((0.0, 0.0), description="Studs per second along X and Z, without an end")
    turn: float = Field(0.0, description="Degrees per second around the middle, without an end")


class MeshLayer(GlowingLayer):
    pitch: ScalarTrack | None = None
    demo_only: bool = False
    hop: Annotated[int, Field(ge=1, le=8)] | None = None
    type: Literal["mesh"]
    geometry: Geometry = Geometry()
    texture: Texture = Texture()
    timing: Timing = Timing()
    animation: Animation = Animation()
    copies: Annotated[int, Field(ge=1, le=32)] = Field(1, description="Plays the layer this many times, one after the "
                                                       "other: over the whole loop, or over one lifetime. Each copy is "
                                                       "turned differently. Several overlapping copies of a rising shell "
                                                       "look like one stream of flames")
    vary: Unit = Field(0.15, description="How much the size of copies differs")
    sweep: bool | None = Field(None, description="Wipe the texture along an arc; on by default for arcs")
    solid: bool = Field(False, description="Not see-through: things behind it are hidden, and it hides what is inside it")
    representation: Literal["auto", "mesh", "silhouette"] = Field(
        "auto", description="auto trims a plane to its texture silhouette when that saves enough area"
    )
    window: Window | None = Field(None, description="Look through the mesh, into a depth behind it. For flat shapes: lens, polygon, plane, "
                                  "arc, ring. Needs `Allow Mesh / Image APIs`; without it the texture lies on the surface")

    @model_validator(mode="after")
    def _clear_window(self):
        if self.window and self.geometry.shape == "fabric":
            raise ValueError("fabric and windows both control the texture coordinates")
        if self.window and (self.sweep or self.animation.sweep or self.copies > 1):
            raise ValueError("a window cannot have a sweep or copies")
        if self.texture.mask == "outside" and not (self.window and self.geometry.outline):
            raise ValueError("the mask outside needs a polygon with a window")
        return self


class Flipbook(Strict):
    simulation: str = Field("fire", description="A flat simulation, see `snowflake simulations`")
    settings: dict[str, Any] = {}
    frames: Annotated[int, Field(ge=2, le=64)] = 16
    resolution: Annotated[int, Field(ge=16, le=1024)] = Field(128, description="Pixels per frame")
    turbulence: Annotated[float, Field(ge=0, le=4)] = 1.0
    buoyancy: Annotated[float, Field(ge=-4, le=4)] = 1.0


class FacingLayer(GlowingLayer):
    toward_camera: float = Field(0.0, description="Moves sprites this many studs to the camera without making them "
                                 "larger. A negative value puts them behind the character from every side")


class ParticlesLayer(FacingLayer):
    type: Literal["particles"]
    count: Annotated[int, Field(ge=1, le=500)] = 24
    geometry: Literal["crystal", "shard", "sprite"] = "sprite"
    texture: Texture | None = None
    flipbook: Flipbook | None = Field(None, description="Every sprite plays a simulation instead of showing a texture")
    velocity: NonNegativeRange = (8.0, 16.0)
    direction: Vec3 = (0, 1, 0)
    spread: Annotated[float, Field(ge=0, le=180)] = Field(70.0, description="Cone half-angle in degrees")
    gravity: float = Field(0.0, description="Downward acceleration in studs per second squared")
    drag: NonNegative = 0.0
    size: PositiveRange = (0.3, 0.8)
    spawn_radius: NonNegative = 0.5
    spin: float = Field(360.0, description="Maximum spin in degrees per second")
    tilt: Annotated[float, Field(ge=0, le=180)] = Field(180.0, description="Largest starting angle in degrees; 0 keeps "
                                                        "every particle upright")
    floor: float | None = Field(None, description="Height, relative to the origin, where particles stop")
    start: NonNegative = 0.0
    lifetime: PositiveRange = (0.4, 0.8)
    emit_duration: NonNegative = Field(0.0, description="Spread the spawns over this many seconds")
    area: Literal["burst", "disc", "ring", "column"] = Field(
        "burst", description="Where particles spawn. burst: a point, or a ball of spawn_radius. disc and ring: flat, "
        "with spawn_radius. column: around an upright cylinder of spawn_radius and area_height")
    area_height: NonNegative = Field(5.0, description="Height of a column")
    locked: bool = Field(False, description="Flying particles move along with the character instead of trailing behind")
    animation: Animation = Animation()

    @model_validator(mode="after")
    def _direction(self):
        if not any(self.direction):
            raise ValueError("direction must not be [0, 0, 0]")
        if self.flipbook and (self.texture or self.geometry != "sprite"):
            raise ValueError("flipbook works on sprites, and replaces the texture")
        return self


class FlipbookLayer(FacingLayer):
    type: Literal["flipbook"]
    simulation: str = Field("smoke", description="A flat simulation, see `snowflake simulations`")
    settings: dict[str, Any] = Field({}, description="Settings of the simulation; `snowflake simulations <name>` lists them")
    frames: Annotated[int, Field(ge=2, le=64)] = 16
    resolution: Annotated[int, Field(ge=16, le=1024)] = Field(256, description="Pixels per frame")
    timing: Timing = Timing(lifetime=1.0)
    repeats: Annotated[int, Field(ge=1, le=100)] = Field(1, description="How often it is played, one after the other. "
                                                         "The layer lasts `repeats` times as long")
    size: Positive = Field(8.0, description="Billboard size in studs")
    count: Annotated[int, Field(ge=1, le=32)] = 1
    spawn_radius: NonNegative = 0.0
    turbulence: Annotated[float, Field(ge=0, le=4)] = 1.0
    buoyancy: Annotated[float, Field(ge=-4, le=4)] = 1.0
    animation: Animation = Animation()


class SpriteLayer(FacingLayer):
    type: Literal["sprite"]
    texture: Texture = Texture()
    timing: Timing = Timing(lifetime=0.3)
    size: Positive = 8.0
    animation: Animation = Animation()


class SimulationLayer(FacingLayer):
    """Physics that is worked out while baking and played back in the game."""

    type: Literal["simulation"]
    simulation: str = Field(description="See `snowflake simulations`")
    settings: dict[str, Any] = Field({}, description="Settings of the simulation; `snowflake simulations <name>` lists them")
    texture: Texture = Texture(generator="noise", mask="none")
    start: NonNegative = 0.0
    lifetime: Positive | None = Field(None, description="Seconds for one playback; as long as the recording by default. "
                                      "A shorter time plays it faster")
    repeats: Annotated[int, Field(ge=1, le=100)] = Field(1, description="How often a looping simulation is played, one "
                                                         "after the other. The layer lasts `repeats` times as long")
    hold: NonNegative = Field(0.0, description="Seconds that the last frame stays")
    scale: Positive = Field(1.0, description="Makes the whole simulation larger or smaller")
    size: Positive = Field(10.0, description="Width in studs of a flat simulation, which lies on the ground here. "
                           "A layer of type flipbook turns it to the camera instead")
    geometry: Literal["sprite", "crystal", "shard"] = Field("sprite", description="What a simulation of points shows")
    animation: Animation = Animation()


class LightLayer(LayerBase):
    type: Literal["light"]
    range: Annotated[float, Field(gt=0, le=60)] = 18.0
    timing: Timing = Timing(lifetime=0.4)
    animation: Animation = Animation()


class BeamLayer(LayerBase):
    type: Literal["beam"]
    start_point: Vec3 = Field((0, 0, 0), description="Where the beam begins, relative to the layer's position")
    end_point: Vec3 = (0, 0, -20)
    bend: Vec3 = Field((0, 0, 0), description="Pushes the middle of the beam sideways, in studs")
    width: Positive = 1.5
    end_width: NonNegative | None = Field(None, description="Width at the end point; the same as width by default")
    texture: Texture = Texture(generator="streak", resolution=256)
    texture_speed: float = Field(1.0, description="Texture lengths per second, toward the end point")
    timing: Timing = Timing()
    animation: Animation = Animation()


class Orbit(Strict):
    radius: NonNegative = 3.0
    end_radius: NonNegative | None = Field(None, description="Radius at the end of the lifetime")
    turns: float = Field(1.0, description="Rounds during the lifetime; negative goes the other way")
    rise: float = Field(0.0, description="How far it climbs during the lifetime")
    wave: float = Field(0.0, description="Height of an up and down motion")
    waves: Annotated[int, Field(ge=0, le=16)] = 2
    phase: float = Field(0.0, description="Starting angle in degrees")


class TrailLayer(LayerBase):
    type: Literal["trail"]
    path: Annotated[list[tuple[Unit, Vec3] | tuple[Unit, Vec3, str]], Field(min_length=1),
                    AfterValidator(_check_track)] | None = Field(None, description="Keyframes of the moving point. "
                    "Without path or orbit, the trail follows the body part it is attached to")
    orbit: Orbit | None = Field(None, description="Circle around the layer's position")
    width: Positive = 1.0
    edge: Vec3 = Field((0, 1, 0), description="Direction from one edge of the ribbon to the other")
    face_camera: bool = Field(True, description="Turn the ribbon to the camera")
    length: Annotated[float, Field(ge=0.05, le=20)] = Field(0.4, description="Seconds until the tail disappears")
    texture: Texture = Texture(generator="streak", resolution=256)
    timing: Timing = Timing()

    @model_validator(mode="after")
    def _one_motion(self):
        if self.path and self.orbit:
            raise ValueError("use either path or orbit, not both")
        if not any(self.edge):
            raise ValueError("edge must not be [0, 0, 0]")
        return self


class SoundPart(Strict):
    """One generated sound in a recipe."""

    generator: str = Field(description="See `snowflake sound list`")
    at: Annotated[float, Field(ge=-20, le=20)] = Field(0.0, description="Seconds after the hit; negative comes before it")
    gain: Annotated[float, Field(ge=-60, le=12)] = Field(0.0, description="Decibels; -6 is about half")
    seconds: Annotated[float, Field(ge=0.02, le=20)] | None = None
    pitch: Annotated[float, Field(ge=15, le=12000)] | None = Field(None, description="Main tone in Hz")
    brightness: Unit = 0.5
    weight: Unit = Field(0.5, description="How heavy and deep it is")
    seed: Annotated[int, Field(ge=0)] | None = None
    fade_in: NonNegative = 0.0
    fade_out: NonNegative = 0.0
    low_cut: Annotated[float, Field(ge=20, le=20000)] | None = Field(None, description="Removes what is below, in Hz")
    high_cut: Annotated[float, Field(ge=20, le=20000)] | None = Field(None, description="Removes what is above, in Hz")
    drive: Unit = Field(0.0, description="Saturation, which makes it rough and dense")
    pan: Annotated[float, Field(ge=-1, le=1)] = Field(0.0, description="-1 is left, 1 is right")
    reverse: bool = Field(False, description="Play it backwards, to be sucked into the hit")

    @model_validator(mode="after")
    def _known(self):
        if self.generator not in sounds.GENERATORS:
            raise ValueError(f"unknown generator '{self.generator}'; use one of: {', '.join(sounds.GENERATORS)}")
        return self


def _check_stock(v: str) -> str:
    if v not in SOUNDS:
        raise ValueError(f"unknown sound '{v}'; use one of: {', '.join(SOUNDS)}")
    return v


class StandIn(Strict):
    sound: Annotated[str, AfterValidator(_check_stock)]
    volume: Annotated[float, Field(ge=0, le=10)] = 0.5
    pitch: Annotated[float, Field(ge=0.1, le=10)] = 1.0


class SoundLayer(LayerBase):
    type: Literal["sound"]
    sound: Annotated[str, AfterValidator(_check_sound)] = Field("swing", description="rbxassetid://<id>, or a sound "
                                                                "that ships with Roblox: " + ", ".join(SOUNDS))
    start: NonNegative = 0.0
    volume: Annotated[float, Field(ge=0, le=10)] = 0.5
    pitch: Annotated[float, Field(ge=0.1, le=10)] = 1.0
    # Everything below belongs to sounds that Snowflake makes itself.
    design: str | None = Field(None, description="A ready-made sound, see `snowflake sound list`. Its hit is at `start`")
    recipe: Annotated[list[SoundPart], Field(min_length=1, max_length=32)] | None = Field(
        None, description="Your own sound, from generators. Their hits are at `start`")
    fallback: StandIn | None = Field(None, description="A sound that ships with Roblox, heard in the game until the soundtrack "
                                 "is imported")
    times: Annotated[list[NonNegative], Field(min_length=1, max_length=200)] | None = Field(
        None, description="Several hits, in seconds after `start`")
    repeats: Annotated[int, Field(ge=1, le=200)] = 1
    every: Annotated[float, Field(gt=0)] = Field(0.25, description="Seconds between repeats")
    variation: Unit = Field(0.0, description="How much repeats differ in tone and loudness")
    room: Unit = Field(0.0, description="Reverb")
    room_seconds: Annotated[float, Field(ge=0.1, le=10)] = Field(1.8, description="How long the reverb rings")
    width: Annotated[float, Field(ge=0, le=2)] = Field(1.0, description="0 is mono, 1 as generated")
    duck: Unit = Field(0.0, description="How far the other designed sounds are lowered at the hit")
    duck_seconds: Annotated[float, Field(ge=0.05, le=10)] = 0.8
    hush: Annotated[float, Field(ge=0, le=10)] = Field(0.0, description="Seconds of complete silence before the hit")

    @model_validator(mode="after")
    def _one_source(self):
        if self.design and self.recipe:
            raise ValueError("use either design or recipe, not both")
        if self.design and self.design not in sounds.DESIGNS:
            raise ValueError(f"unknown design '{self.design}'; use one of: {', '.join(sounds.DESIGNS)}")
        if self.designed and "sound" in self.model_fields_set:
            raise ValueError("use `fallback` instead of `sound` next to a design or recipe")
        if self.times and self.repeats > 1:
            raise ValueError("use either times or repeats, not both")
        extra = self.model_fields_set & {"fallback", "times", "repeats", "every", "variation", "room", "room_seconds", "width", "duck",
                                         "duck_seconds", "hush"}
        if extra and not self.designed:
            raise ValueError(f"{', '.join(sorted(extra))}: only for a sound with a design or recipe")
        return self

    @property
    def designed(self) -> bool:
        return bool(self.design or self.recipe)

    @property
    def hits(self) -> list[float]:
        return [round(self.start + t, 6) for t in self.times or [i * self.every for i in range(self.repeats)]]

    @property
    def parts(self) -> list[SoundPart]:
        return self.recipe or [SoundPart(**p) for p in sounds.DESIGNS[self.design][1]]


class ShakeLayer(LayerBase):
    type: Literal["camera_shake"]
    timing: Timing = Timing(lifetime=0.4)
    strength: Annotated[float, Field(ge=0, le=5)] = Field(0.4, description="Largest movement in studs")
    rotation: Annotated[float, Field(ge=0, le=20)] = Field(0.8, description="Largest turn in degrees")
    frequency: Annotated[float, Field(gt=0, le=60)] = 14.0
    range: Positive = Field(80.0, description="Cameras farther away than this do not shake")
    animation: Animation = Animation()


class CameraLayer(LayerBase):
    """Takes over the camera, for a cinematic. Only for the player who wears the effect, and off for `camera = false`."""

    type: Literal["camera"]
    timing: Timing = Timing()
    path: Annotated[VecKeys, Field(description="Keyframes of where the camera is, relative to the layer's position")] = [(0, (6, 6, 12))]
    look_at: VecKeys = [(0, (0, 0, 0))]
    view: ScalarTrack = Field([(0, 60.0)], description="Vertical field of view in degrees")
    blend_in: NonNegative = Field(0.0, description="Seconds to move there from the player's own camera; 0 cuts")
    blend_out: NonNegative = Field(0.0, description="Seconds to move back at the end; 0 cuts")


class WorldLayer(LayerBase):
    """Drains the light and color of the game's world. Effects shine by themselves, so they keep their own colors."""

    type: Literal["world"]
    color: Color = Field("#2A1C10", description="What little light is left")
    timing: Timing = Timing()
    amount: ScalarTrack = Field([(0, 0.0), (0.2, 1.0), (0.8, 1.0), (1, 0.0)], description="0 is the normal world, 1 is drained")


class EffectLayer(LayerBase):
    """Another effect file, played as part of this one."""

    type: Literal["effect"]
    effect: str = Field(description="Name of an effect in the same folder, or of a template")
    start: NonNegative = 0.0
    scale: Annotated[float, Field(gt=0, le=20)] = Field(1.0, description="Makes everything in it larger or smaller")
    recolor: Literal[False, True, "dark"] = Field(False, description="true uses this file's palette instead of the "
                                                  "effect's own; dark uses its darkest shades, for smoke and ink")


Layer = Annotated[
    MeshLayer | ParticlesLayer | FlipbookLayer | SpriteLayer | SimulationLayer | LightLayer | BeamLayer | TrailLayer | SoundLayer
    | ShakeLayer | CameraLayer | WorldLayer | EffectLayer, Field(discriminator="type")
]


class Budget(Strict):
    triangles: Annotated[int, Field(gt=0)] | None = None
    package_size_mb: Positive | None = None
    active_particles: Annotated[int, Field(gt=0)] | None = None


class Preview(Strict):
    framing: Literal["aura", "overhead_aura"] | None = Field(
        None, description="Offline render framing for body-level or tall auras. An explicit camera overrides this.")
    trigger: Annotated[str, Field(pattern=r"^[A-Z]$"), AfterValidator(_check_trigger)] = "F"
    camera: Literal["third_person", "side", "front", "top"] = "third_person"
    stage: Literal["grid", "meadow", "baseplate"] = Field(
        "grid", description="What `render` puts around the effect. meadow has colors, to see what a world layer does to them. "
        "baseplate looks like an empty place in Studio: a gray floor, a blue sky and a white figure")
    target: Vec3 | None = Field(None, description="Where `render` puts the feet of a second figure, for effects that reach for "
                                "somebody. The floor is at y = -3")
    arm: ScalarTrack | None = Field(None, description="How far the figure in `render` holds up its right arm, over the whole "
                                    "effect. In the game, your own animation does that")


class Mix(Strict):
    phone: bool = Field(False, description="Lift speech-band detail and master for small speakers")
    loudness: Annotated[float, Field(ge=-40, le=-8)] = Field(-18.0, description="Of the whole soundtrack, in LUFS. It may stay "
                                                             "quieter to keep the difference between quiet and loud")
    stops: Literal["silent", "ring"] = Field("silent", description="What is heard while everything stands still")


class Stop(Strict):
    at: NonNegative
    seconds: Annotated[float, Field(gt=0, le=20)]


class Chain(Strict):
    tag: str = Field("SnowflakeEnemy", min_length=1, max_length=80)
    reach: float = Field(32, gt=0, le=150)
    lift: float = Field(7, gt=0, le=50)
    rise: NonNegative = 0.8
    slam: Positive = 1.65


class Effect(Strict):
    softer_glow: bool = Field(False, description="Reduce emission and soften the leading edge of slash textures")
    chain: Chain | None = None
    version: Literal[1]
    name: Name
    description: str | None = None
    tags: Annotated[list[Annotated[str, Field(min_length=1, max_length=30)]], Field(max_length=12)] = Field(
        [], description="Words that help to find it as a template")
    target: Literal["roblox"] = "roblox"
    seed: Annotated[int, Field(ge=0, lt=2**32)] = 0
    duration: Positive
    stops: list[Stop] = Field([], description="Moments at which everything stands still. Layers are timed as if there were "
                              "none, and the effect takes that much longer")
    loop: bool = Field(False, description="Repeat without a seam until the game stops it, as an aura does")
    glow: Glow | bool = Field(False, description="Give every layer a glow, unless the layer sets its own")
    palette: Palette = Palette()
    mix: Mix = Field(Mix(), description="The soundtrack made from the sound layers with a design or recipe")
    layers: Annotated[list[Layer], Field(min_length=1, max_length=160)]
    budget: Budget = Budget()
    preview: Preview = Preview()

    @model_validator(mode="after")
    def _unique_names(self):
        hops = {layer.hop for layer in self.layers if isinstance(layer, MeshLayer) and layer.hop}
        if self.chain:
            if not hops or hops != set(range(1, max(hops) + 1)):
                raise ValueError("Chain requires contiguous mesh hops starting at 1")
            if self.stops or not self.chain.rise < self.chain.slam < self.duration:
                raise ValueError("Chain needs rise < slam < duration and no clock stops")
        elif hops:
            raise ValueError("Mesh hops need a chain")
        seen = set()
        for layer in self.layers:
            if layer.name in seen:
                raise ValueError(f"layer name '{layer.name}' is used more than once")
            seen.add(layer.name)
        if self.loop and self.stops:
            raise ValueError("a loop cannot have stops")
        return self

    @property
    def seconds(self) -> float:
        """How long it takes to watch, with the stops."""
        return self.duration + sum(s.seconds for s in self.stops)

    def story(self, time: float) -> float:
        """The moment that is shown after this many seconds."""
        for stop in sorted(self.stops, key=lambda s: s.at):
            if time <= stop.at:
                break
            time = max(stop.at, time - stop.seconds)
        return time


# Pydantic names the member of a union that it tried; those are not part of a field's real path.
UNION_PARTS = {"Glow", "bool", "Material", "str", "TrackPreset"}


def parse_effect(data: Any, source: str = "effect") -> Effect:
    try:
        return Effect.model_validate(data)
    except ValidationError as err:
        kinds = {"mesh", "particles", "flipbook", "sprite", "simulation", "light", "beam", "trail", "sound",
                 "camera_shake", "camera", "world", "effect"}
        out = []
        for e in err.errors():
            loc = [str(p) for p in e["loc"]]
            # Pydantic adds the union member's name after a layer's index; that is not a real path.
            if len(loc) > 2 and loc[0] == "layers" and loc[2] in kinds:
                del loc[2]
            path = ".".join(p for p in loc if "[" not in p and p not in UNION_PARTS) or None
            hint = "Run `snowflake schema` to see every field" if e["type"] == "extra_forbidden" else None
            message = "Unknown field" if hint else e["msg"].removeprefix("Value error, ")
            code = "SF102" if "used more than once" in message else "SF003"
            out.append(Diagnostic(code, "error", f"{path or source}: {message}", path, hint))
        raise SnowflakeError(*out) from None


def parse_material(data: Any, source: str) -> Material:
    try:
        return Material.model_validate(data)
    except ValidationError as err:
        raise SnowflakeError(*(Diagnostic("SF003", "error", f"{source}: {'.'.join(map(str, e['loc']))}: "
                                          + e["msg"].removeprefix("Value error, "), ".".join(map(str, e["loc"])))
                               for e in err.errors())) from None
