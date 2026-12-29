"""Writes effects/world_cut.sfx.yaml. Change numbers here, then run: python make_effect.py

The effect follows a reference video of 19.6 s. Places are given as the reference shows them: pixels of a 480 x 360 picture
plus the distance from the camera, turned into studs by the camera of that moment. The caster stands at the origin and
faces -Z; the first and the fifth shot look at the front, the others stand behind.
"""

import math
from pathlib import Path

import numpy as np
import yaml

OUT = Path(__file__).parent / "effects"
FLOOR, FOV, HALF = -3.0, 50.0, math.tan(math.radians(25))
VOID = {"primary": "#240A66", "secondary": "#CC0608", "core": "#FFEBD2", "shadow": "#030007"}
WALL = {"primary": "#340A44", "secondary": "#DC1030", "core": "#FFC8A8", "shadow": "#040007"}
FIRE = {"primary": "#5A0418", "secondary": "#EC103E", "core": "#FFC8C0", "shadow": "#050004"}
HIDE = {"primary": "#1E124C", "secondary": "#C82206", "core": "#FF9A3C", "shadow": "#06040F"}
HORN = {"primary": "#560810", "secondary": "#B4100C", "core": "#FF7A2A", "shadow": "#120105"}
LINE = {"primary": "#FF4A2C", "secondary": "#FFDCC8", "core": "#FFFFFF", "shadow": "#B81408"}
EMBER = {"primary": "#FF5A1E", "secondary": "#FFB060", "core": "#FFF0C8", "shadow": "#7A1404"}
SMOKE = {"primary": "#0C0A20", "secondary": "#171338", "core": "#2A2050", "shadow": "#030208"}
SOOT = {"primary": "#2A0508", "secondary": "#5C0C10", "core": "#8A1C14", "shadow": "#080104"}
END = 19.6
layers = []


def add(name, kind, **k):
    layers.append({"name": name, "type": kind, **k})


# ----------------------------------------------------------------------------------------------------------- the camera


class View:
    """A camera given by what the picture shows of the caster."""

    def __init__(self, distance, height, x, horizon, side, front):
        a = math.radians(side)
        self.eye = np.array(
            [distance * math.sin(a), FLOOR + height, distance * math.cos(a) * (-1 if front else 1)]
        )
        yaw = math.atan2(-self.eye[0], -self.eye[2]) + math.atan((x - 240) / 180 * HALF)
        pitch = math.atan((horizon - 0.5) * 2 * HALF)
        self.fwd = np.array(
            [math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)]
        )
        self.right = np.cross(self.fwd, [0, 1, 0])
        self.right /= np.linalg.norm(self.right)
        self.up = np.cross(self.right, self.fwd)

    def at(self, x, y, depth):
        return self.eye + depth * (
            self.fwd + self.right * (x - 240) / 180 * HALF + self.up * (180 - y) / 180 * HALF
        )

    def ground(self, x, y, height=0.03):
        ray = self.at(x, y, 1.0) - self.eye
        return self.eye + ray * (FLOOR + height - self.eye[1]) / ray[1]


def studs(pixels, depth):
    return pixels / 180 * HALF * depth


# time, distance, height above the floor, x of the caster, horizon (0 top, 1 bottom), degrees off the axis
FRONT = [
    (0, 13.4, 1.66, 200, 0.714, 22),
    (1.7, 15.6, 1.6, 200, 0.77, 22),
    (4.4, 19.0, 1.5, 192, 0.85, 22),
    (5.7, 19.7, 1.5, 192, 0.83, 22),
    (6.6, 11.5, 1.6, 202, 0.72, 22),
    (7.05, 8.3, 1.6, 203, 0.68, 22),
    (7.72, 7.6, 1.6, 205, 0.70, 22),
    (7.87, 8.6, 1.6, 215, 0.80, 22),
    (8.03, 12.5, 1.6, 232, 1.02, 22),
    (8.23, 19.0, 1.6, 242, 1.10, 22),
    (8.53, 29.0, 1.7, 236, 0.97, 22),
    (8.76, 33.0, 1.7, 234, 0.91, 22),
]
BACK = [
    (8.76, 25.7, 2.5, 92, 0.694, 8),
    (9.2, 25.7, 2.4, 118, 0.69, 8),
    (9.55, 26.5, 2.3, 250, 0.68, 8),
    (10.3, 26, 2.3, 300, 0.67, 8),
    (12.0, 25, 2.3, 315, 0.653, 8),
    (13.2, 23, 2.3, 352, 0.60, 8),
    (14.2, 22, 2.3, 364, 0.63, 8),
    (16.68, 22, 2.3, 330, 0.66, 8),
]
# Filmed AWAY studs behind the place of the cut, which would stand in the picture; WorldCut.luau moves the caster there meanwhile.
CLOSE = [(16.68, 6.2, 2.5, 182, 0.54, 22), (17.34, 5.7, 2.5, 184, 0.55, 22)]
AWAY = np.array([0, 0, 60.0])
LAST = [
    (17.34, 22, 2.3, 325, 0.67, 8),
    (18.4, 23, 2.4, 290, 0.65, 8),
    (18.8, 23, 3.2, 252, 0.55, 9),
    (19.6, 19.8, 7.7, 215, 0.33, 12),
]


def view(keys, t, front=False):
    return View(*(np.interp(t, [k[0] for k in keys], [k[i] for k in keys]) for i in range(1, 6)), front)


def shot(name, keys, front=False, moved=(0, 0, 0)):
    a, b = keys[0][0], keys[-1][0]
    path, look = [], []
    for t in np.unique(
        np.round(np.concatenate([np.linspace(a, b, max(2, round((b - a) * 6))), [k[0] for k in keys]]), 4)
    ):
        v = view(keys, t, front)
        share = round(float((t - a) / (b - a)), 5)
        path.append([share, (v.eye + np.array(moved)).round(3).tolist()])
        look.append([share, (v.eye + np.array(moved) + v.fwd * 20).round(3).tolist()])
    add(
        name,
        "camera",
        timing={"start": a, "lifetime": round(b - a, 4)},
        path=path,
        look_at=look,
        view=[[0, FOV]],
    )


shot("shot_front", FRONT, True)
shot("shot_behind", BACK)
shot("shot_close", CLOSE, True, AWAY)
shot("shot_last", LAST)


# ------------------------------------------------------------------------------------------------------------- the tools


def angles(m):
    """CFrame.Angles(x, y, z) in degrees for a matrix whose columns are the layer's own axes."""
    y = math.asin(max(-1, min(1, m[0, 2])))
    return [
        round(math.degrees(a), 3) for a in (math.atan2(-m[1, 2], m[2, 2]), y, math.atan2(-m[0, 1], m[0, 0]))
    ]


def flat(v, tilt):
    """Turns a flat layer to the camera. `tilt` turns it clockwise in the picture."""
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    x = v.right * c - v.up * s
    return np.stack([x, -v.fwd, np.cross(x, -v.fwd)], 1)


def mesh(name, start, end, geometry, texture, pal, at, turn, bright=1.5, seed=None, solid=False, **anim):
    extra = {"seed": seed} if seed is not None else {}
    if solid:
        extra["solid"] = True
    add(
        name,
        "mesh",
        geometry=geometry,
        texture={"resolution": 512} | {"mask": "none"} | texture,
        palette=pal,
        sweep=False,
        timing={"start": round(start, 4), "lifetime": round(end - start, 4)},
        transform={"position": np.round(at, 3).tolist(), "rotation": angles(turn)},
        brightness=bright,
        animation=anim,
        **extra,
    )


def black(generator, resolution, scale=1.0, rough=0.0):
    """A texture whose dark parts stay dark in the sun. A metal has no highlight of its own, only its color, and a smooth
    surface keeps what is left of the sun in one small spot; a rough one turned the whole torn ground gray."""
    return {
        "material": {
            "layers": [{"generator": generator, "scale": scale}],
            "roughness": rough,
            "metalness": 1.0,
        },
        "resolution": resolution,
    }


def keys(start, end, points):
    """[seconds, value, easing] to shares of a lifetime."""
    return [
        [
            round(max(0.0, min(1.0, (p[0] - start) / (end - start))), 5),
            *(np.round(q, 4).tolist() if isinstance(q, np.ndarray) else q for q in p[1:]),
        ]
        for p in points
    ]


def beam(name, start, end, a, b, thick, normal, pal, bright, opacity, grow=None, move=None):
    """A thin, straight line of light between two places, as a flat strip."""
    a, b = np.array(a), np.array(b)
    x = (b - a) / np.linalg.norm(b - a)
    y = normal - x * (normal @ x)
    y /= np.linalg.norm(y)
    turn = np.stack([x, y, np.cross(x, y)], 1)
    track = {"opacity": keys(start, end, opacity)}
    if grow:
        track["scale"] = keys(start, end, [[t, [w, 1, h]] for t, w, h in grow])
    if move:
        track["move"] = keys(start, end, [[t, turn.T @ m] for t, m in move])
    mesh(
        name,
        start,
        end,
        {"shape": "plane", "width": round(float(np.linalg.norm(b - a)), 3), "height": thick},
        {"generator": "streak", "resolution": 128},
        pal,
        (a + b) / 2,
        turn,
        bright,
        **track,
    )


def particles(
    name,
    start,
    count,
    pal,
    at,
    bright=3.0,
    gen="spark",
    res=64,
    opacity=((0, 1), (0.7, 0.9), (1, 0)),
    scale=((0, 1), (1, 0.3)),
    **k,
):
    look = {} if "flipbook" in k else {"texture": {"generator": gen, "resolution": res}}
    add(
        name,
        "particles",
        start=start,
        count=count,
        palette=pal,
        brightness=bright,
        transform={"position": np.round(at, 3).tolist()},
        animation={"opacity": [list(o) for o in opacity], "scale": [list(s) for s in scale]},
        **look,
        **k,
    )


def smoke(
    name,
    start,
    emit,
    count,
    at,
    size,
    pal=SMOKE,
    radius=0.8,
    life=(0.9, 1.5),
    speed=(0.3, 1.2),
    thick=1.0,
    seed=5,
):
    particles(
        name,
        start,
        count,
        pal,
        at,
        0.35,
        flipbook={"simulation": "smoke", "frames": 16, "resolution": 128},
        size=list(size),
        lifetime=list(life),
        spawn_radius=radius,
        velocity=list(speed),
        spread=90,
        drag=1.0,
        emit_duration=emit,
        spin=20,
        seed=seed,
        opacity=((0, 0), (0.1, thick), (0.6, thick), (1, 0)),
        scale=((0, 0.55), (0.3, 1.0), (1, 1.25)),
    )


def sprite(
    name, start, end, gen, size, pal, at, bright, opacity, scale=((0, 1),), move=None, toward=0.0, res=128
):
    anim = {"opacity": [list(o) for o in opacity], "scale": [list(s) for s in scale]}
    if move:
        anim["move"] = move
    add(
        name,
        "sprite",
        texture={"generator": gen, "resolution": res},
        size=round(size, 3),
        palette=pal,
        brightness=bright,
        toward_camera=toward,
        timing={"start": round(start, 4), "lifetime": round(end - start, 4)},
        transform={"position": np.round(at, 3).tolist()},
        animation=anim,
    )


# ------------------------------------------------------------------------- 0 to 7.6 s: five rifts, drawn into the scabbard
HILT = np.array([-1.075, -0.55, -0.49])  # the mouth of the scabbard at the left hip


def rift(name, line, out, seen, center, pixels, tilt, depth, thin=0.29, bow=1, thread_from=None):
    """`line` is when a thin white line appears, `out` when it is pulled away, `seen` the moment that center and pixels describe."""
    v = view(FRONT, seen, True)
    at, long, turn = v.at(*center, depth), studs(pixels, depth) / 0.97, flat(v, tilt)
    open_, end = line + 0.10, out + 0.22
    reach = turn[:, 0] * long / 2 * 0.95
    beam(
        f"{name}_line",
        line,
        line + 0.20,
        at - reach,
        at + reach,
        0.055 * depth / 10,
        -v.fwd,
        LINE,
        3.0,
        [[line, 0], [line + 0.02, 1], [line + 0.12, 1], [line + 0.2, 0]],
        [[line, 0.05, 1], [line + 0.07, 1, 1], [line + 0.2, 1, 1]],
    )
    mesh(
        name,
        open_,
        end,
        {"shape": "plane", "width": round(long, 3), "height": round(long * thin, 3)},
        {"generator": "rift", "resolution": 512},
        VOID,
        at,
        turn,
        2.0,
        seed=11,
        opacity=keys(open_, end, [[open_, 1], [out + 0.12, 1], [end, 0]]),
        scale=keys(
            open_,
            end,
            [
                [open_, [1, 1, 0.02]],
                [open_ + 0.06, [1, 1, 0.30 * bow]],
                [open_ + 0.13, [1, 1, 1.12 * bow], "out_quad"],
                [open_ + 0.3, [1, 1, bow], "smooth"],
                [out, [1, 1, 0.86 * bow]],
                [end, [1.1, 1, 0.10], "in_quad"],
            ],
        ),
    )
    # The thread that is pulled into the scabbard: long at first, and gone at the hilt.
    way = HILT - (at if thread_from is None else v.at(*thread_from, depth))
    length = float(np.linalg.norm(way)) + long * 0.4
    x = way / np.linalg.norm(way)
    y = -v.fwd - x * (-v.fwd @ x)
    y /= np.linalg.norm(y)
    turn = np.stack([x, y, np.cross(x, y)], 1)
    a, b = out + 0.10, out + 0.52
    mesh(
        f"{name}_thread",
        a,
        b,
        {"shape": "plane", "width": round(length, 3), "height": round(length * 0.075, 3)},
        {"generator": "rift", "resolution": 512},
        VOID,
        HILT - x * length / 2,
        turn,
        2.0,
        seed=11,
        opacity=keys(a, b, [[a, 0], [a + 0.05, 1], [b - 0.02, 1], [b, 0]]),
        scale=keys(a, b, [[a, [0.8, 1, 0.9]], [a + 0.12, [1, 1, 1]], [b, [0.03, 1, 0.3], "in_quad"]]),
        move=keys(
            a, b, [[a, [-length * 0.1, 0, 0]], [a + 0.12, [0, 0, 0]], [b, [length / 2, 0, 0], "in_quad"]]
        ),
    )
    sprite(
        f"{name}_swallowed",
        b - 0.08,
        b + 0.14,
        "flare",
        1.6,
        EMBER,
        HILT,
        3.0,
        ((0, 0), (0.3, 1), (1, 0)),
        ((0, 0.4), (0.3, 1), (1, 0.6)),
        toward=0.6,
    )


rift("rift_1", 0.30, 5.02, 0.67, (390, 109), 156, 66, 9.5)
rift("rift_2", 1.63, 5.62, 2.0, (198, 121), 258, -40, 13.5)
rift("rift_3", 2.55, 5.34, 4.33, (445, 226), 235, -29, 15.0)
rift("rift_4", 3.25, 5.98, 4.33, (0, 180), 250, 64, 14.0)
rift("rift_5", 4.18, 6.62, 4.40, (270, 44), 760, 7.5, 12.0, thin=0.155, thread_from=(-10, 20))

# ------------------------------------------------------------------------------------- 7.67 s: the sword is drawn, a slash
sprite(
    "draw_spark",
    7.70,
    7.84,
    "flare",
    1.7,
    EMBER,
    HILT,
    4.0,
    ((0, 1), (1, 0)),
    ((0, 0.5), (0.4, 1), (1, 0.4)),
    toward=0.8,
)
R1 = 11.4
v0 = view(FRONT, 8.2, True)
slash_turn = flat(v0, 35)


def crescent(name, start, end, radius, width, angle, turn, places, opacity, scale, seed):
    """An arc whose tips have their middle at the given places: (time, x, y, depth, camera)."""
    deep = radius * math.cos(
        math.radians(angle / 2)
    )  # from the center of the circle to the line between both tips
    world = [(t, v.at(x, y, d) + turn[:, 2] * deep) for t, x, y, d, v in places]
    first = world[0][1]
    mesh(
        name,
        start,
        end,
        {
            "shape": "arc",
            "radius": radius,
            "width": width,
            "angle": angle,
            "segments": 24 if radius < 9 else 48,
        },
        {"generator": "rend", "resolution": 1024},
        VOID,
        first,
        turn,
        2.0,
        seed=seed,
        opacity=keys(start, end, opacity),
        scale=keys(start, end, scale),
        move=keys(start, end, [[t, turn.T @ (w - first)] for t, w in world]),
    )


def fly(points, camera, front):
    return [(t, x, y, d, view(camera, t, front)) for t, x, y, d in points]


crescent(
    "slash",
    7.70,
    8.66,
    R1,
    4.9,
    126,
    slash_turn,
    fly(
        [
            (7.70, 170, 50, 14),
            (7.80, 235, 55, 14),
            (8.0, 270, 90, 16.5),
            (8.2, 250, 168, 16.5),
            (8.4, 288, 182, 13.5),
            (8.53, 330, 215, 10.5),
            (8.66, 460, 380, 7),
        ],
        FRONT,
        True,
    ),
    [[7.70, 0.9], [7.76, 1], [8.60, 1], [8.66, 0]],
    [[7.70, [0.3, 1, 0.7]], [7.80, [0.92, 1, 0.96], "out_quad"], [8.0, [1, 1, 1]], [8.66, [1.05, 1, 1.05]]],
    21,
)
for n, (x, y, d, size, turn_) in enumerate(
    [
        (127, 140, 15, 0.7, 80),
        (190, 162, 14, 1.5, 18),
        (226, 156, 13.5, 2.3, 36),
        (276, 198, 13.5, 1.9, 58),
        (170, 158, 15, 1.0, 8),
        (60, 60, 15, 1.2, 75),
    ]
):
    a, b = 7.86 + n * 0.015, 8.74
    track = [
        (t, x + (x - 240) * k, y + (y - 190) * k, d - 3 * k) for t, k in ((a, -0.35), (8.2, 0.0), (b, 0.65))
    ]
    crescent(
        f"slash_piece_{n + 1}",
        a,
        b,
        size * 1.6,
        size * 0.26,
        44,
        flat(v0, turn_),
        fly(track, FRONT, True),
        [[a, 0], [a + 0.05, 1], [b - 0.08, 1], [b, 0]],
        [[a, 0.6], [8.2, 1], [b, 1.15]],
        22,
    )

vb = view(BACK, 8.9)
crescent(
    "slash_away",
    8.76,
    9.62,
    27.0,
    3.4,
    50,
    flat(vb, 134),
    fly([(8.76, 318, 160, 28), (9.0, 322, 190, 46), (9.2, 292, 217, 78), (9.62, 232, 246, 190)], BACK, False),
    [[8.76, 1], [9.5, 1], [9.62, 0]],
    [[8.76, 1]],
    21,
)
for n, (x, y, size) in enumerate([(256, 208, 2.2), (240, 222, 1.6)]):
    crescent(
        f"away_piece_{n + 1}",
        8.76,
        9.2,
        size * 1.6,
        size * 0.26,
        44,
        flat(vb, 132),
        fly([(8.76, x, y, 26), (9.2, x + 10, y + 20, 60)], BACK, False),
        [[8.76, 1], [9.05, 1], [9.2, 0]],
        [[8.76, 1]],
        22,
    )

# ------------------------------------------------------------------------------------------------ 9.5 s: the world is cut
# The cut runs from near the camera on the left to far away on the right. Its lower edge stays where the line was drawn and its
# upper edge is lifted. Left of the point where it meets the ground, a strip of the ground opens too.
cam = view(BACK, 13.2)
near, far = cam.at(40, 341, 25.0), cam.at(520, 26, 70.0)
along = (far - near) / np.linalg.norm(far - near)
up = -np.cross(along, -(cam.fwd + 0.35 * cam.right) / np.linalg.norm(cam.fwd + 0.35 * cam.right))
up /= np.linalg.norm(up)
cut_turn = np.stack([along, np.cross(-up, along), -up], 1)
face = cut_turn[:, 1]
start_, stop_ = near - along * 14, far + along * 60
LONG = float(np.linalg.norm(stop_ - start_))
OPEN = [
    (11.30, 0.05),
    (11.38, 1.9),
    (11.60, 0.8),
    (11.80, 0.5),
    (11.92, 0.8),
    (12.02, 2.7),
    (12.25, 1.6),
    (12.45, 1.0),
    (12.65, 1.8),
    (12.85, 3.6),
    (13.10, 7.4),
    (13.3, 8.0),
    (13.60, 7.4),
    (14.0, 7.6),
    (14.60, 8.4),
    (15.2, 8.8),
    (15.60, 11.0),
    (15.85, 13.5),
    (16.1, 18.5),
    (16.4, 21.0),
    (16.75, 21.0),
    (17.3, 12.5),
    (17.36, 10.0),
    (17.41, 3.5),
    (17.47, 1.6),
    (17.62, 1.5),
    (17.80, 0.9),
    (17.95, 0.05),
]
WIDE = 21.0


def opened(t):
    return float(np.interp(t, [o[0] for o in OPEN], [o[1] for o in OPEN]))


def bottom(x):
    """The place on the lower edge that the picture shows at x."""
    best = min(np.linspace(0, LONG, 800), key=lambda k: abs(project(start_ + along * k)[0] - x))
    return start_ + along * best


def project(p):
    c = p - cam.eye
    z = max(float(c @ cam.fwd), 0.05)
    return 240 + float(c @ cam.right) / z / HALF * 180, 180 - float(c @ cam.up) / z / HALF * 180, z


middle = (start_ + stop_) / 2
O1, O2 = OPEN[0][0], OPEN[-1][0]
mesh(
    "cut_wall",
    O1,
    O2,
    {"shape": "plane", "width": round(LONG, 3), "height": WIDE},
    black("abyss", 1024, 1.6),
    WALL,
    middle,
    cut_turn,
    1.0,
    seed=31,
    opacity=[[0, 1]],
    scale=keys(O1, O2, [[t, [1, 1, w / WIDE]] for t, w in OPEN]),
    move=keys(O1, O2, [[t, [0, 0, -w / 2]] for t, w in OPEN]),
)
beam(
    "cut_edge_low",
    11.05,
    18.45,
    start_,
    stop_,
    0.8,
    face,
    LINE,
    3.0,
    [[11.05, 0], [11.15, 0.9], [17.4, 0.9], [17.6, 1], [18.0, 0.8], [18.45, 0]],
    [[11.05, 1, 0.7], [11.3, 1, 1], [17.9, 1, 1], [18.45, 1, 0.25]],
)
beam(
    "cut_edge_high",
    O1,
    O2,
    start_ + face * 0.05,
    stop_ + face * 0.05,
    0.6,
    face,
    LINE,
    2.2,
    [[O1, 0], [O1 + 0.08, 0.8], [O2 - 0.1, 1], [O2, 0]],
    move=[(t, up * w) for t, w in OPEN],
)
beam(
    "line_sky",
    9.52,
    11.35,
    start_,
    stop_,
    0.24,
    face,
    dict(LINE, primary="#FFFFFF", shadow="#FFD0C8"),
    3.0,
    [[9.52, 0], [9.56, 1], [11.25, 1], [11.35, 0]],
    [[9.52, 0.02, 1], [9.75, 0.45, 1], [9.95, 1, 1]],
)

# The line on the ground begins as the straight continuation of the line in the sky. It turns to the right while it opens.
kink = cam.ground(194, 238)
GL, GW = 40.0, 26.0


def heading(t):
    """Direction of the torn edge on the ground, from the camera to the point where the cut leaves the ground."""
    share = float(np.clip((opened(t) - 2.8) / 4.5, 0, 1))
    d = kink - (cam.ground(0, 372) * (1 - share) + cam.ground(84, 358) * share)
    return d / np.linalg.norm(d)


def torn(t):
    w = opened(t)
    return max(0.03, w * float(np.interp(w, [2.8, 7.3], [0.36, 1.0])))


run = heading(0)
ground_turn = np.stack([run, [0, 1, 0], np.cross(run, [0, 1, 0])], 1)
moments = sorted({o[0] for o in OPEN} | {12.7, 12.75, 12.8, 12.9, 13.0, 17.46})


def aside(t):
    return np.cross([0, 1, 0], heading(t))  # to the left of the line, seen from the camera


def lies(t, extra=0.0):
    """Middle of a strip along the edge at that moment, and its turn in degrees."""
    d = heading(t)
    return kink - d * GL / 2 + aside(t) * extra, math.degrees(
        math.atan2(d @ ground_turn[:, 0] * 0 + -(d @ ground_turn[:, 2]), d @ ground_turn[:, 0])
    )


base_ = lies(0)[0]
# The torn ground leans toward the camera around its glowing edge, or it would be too thin a line from so low.
DEEP = {"primary": "#1C0428", "secondary": "#8A0818", "core": "#FF9A78", "shadow": "#030005"}
LEAN = math.radians(24)


def torn_ground(name, start, end, reference):
    x = heading(reference)
    s = np.cross([0, 1, 0], x) * math.cos(LEAN) + np.array([0, math.sin(LEAN), 0])
    turn = np.stack([x, np.cross(-s, x), -s], 1)
    places, spins, scales = [], [], []
    for t in sorted({start, end} | {m for m in moments if start < m < end}):
        d = heading(t) - turn[:, 1] * (
            heading(t) @ turn[:, 1]
        )  # the edge at that moment, within the leaning plane
        d /= np.linalg.norm(d)
        left = np.cross(turn[:, 1], d)
        middle_ = kink - d * GL / 2 + left * torn(t) / 2 + [0, 0.05, 0]
        places.append([t, turn.T @ (middle_ - base_)])
        spins.append([t, math.degrees(math.atan2(-(d @ turn[:, 2]), d @ turn[:, 0]))])
        scales.append([t, [1, 1, torn(t) / GW]])
    mesh(
        name,
        start,
        end,
        {"shape": "plane", "width": GL, "height": GW},
        black("abyss", 1024, 0.8),
        DEEP,
        base_,
        turn,
        1.0,
        seed=32,
        opacity=[[0, 1]],
        scale=keys(start, end, scales),
        move=keys(start, end, places),
        spin=keys(start, end, spins),
    )


torn_ground("cut_ground_thin", O1, 12.80, 11.5)
torn_ground("cut_ground", 12.80, 17.46, 14.0)
late = [11.05, *moments, 18.3]
mesh(
    "ground_edge",
    11.05,
    18.3,
    {"shape": "plane", "width": GL, "height": 0.55},
    {"generator": "streak", "resolution": 128},
    LINE,
    base_ + [0, 0.03, 0],
    ground_turn,
    3.0,
    opacity=keys(11.05, 18.3, [[11.05, 0], [11.15, 0.9], [17.9, 0.9], [18.3, 0]]),
    move=keys(11.05, 18.3, [[t, ground_turn.T @ (lies(t)[0] - base_)] for t in late]),
    spin=keys(11.05, 18.3, [[t, lies(t)[1]] for t in late]),
    scale=keys(
        11.05,
        18.3,
        [
            [11.05, [1, 1, 0.4]],
            [12.6, [1, 1, 0.5]],
            [13.1, [1, 1, 1]],
            [17.5, [1, 1, 1]],
            [17.7, [1, 1, 0.4]],
        ],
    ),
)
beam(
    "line_ground",
    9.7,
    11.35,
    kink - run * GL + [0, 0.02, 0],
    kink + [0, 0.02, 0],
    0.07,
    np.array([0, 1.0, 0]),
    LINE,
    3.0,
    [[9.7, 0], [9.9, 1], [11.25, 1], [11.35, 0]],
)
for n, (p, q) in enumerate(
    ((11.33, 11.62), (11.98, 12.18), (17.38, 17.75))
):  # heat runs along the edge whenever the cut jerks
    beam(
        f"cut_heat_{n + 1}",
        p,
        q,
        start_ + face * 0.1,
        stop_ + face * 0.1,
        2.4,
        face,
        EMBER,
        4.0,
        [[p, 0], [p + 0.04, 1], [p + 0.18, 1], [q, 0]],
    )

for n, t in enumerate((11.32, 11.98, 17.42)):  # sparks fly where the cut meets the ground
    particles(
        f"cut_sparks_{n + 1}",
        t,
        60,
        EMBER,
        cam.at(90, 300, 11),
        3.5,
        gen="streak",
        velocity=[8, 22],
        direction=(run * -0.4 + np.array([0, 0.5, 0]) + cam.right * 0.8).round(3).tolist(),
        spread=28,
        gravity=26,
        drag=0.6,
        size=[0.10, 0.45],
        lifetime=[0.25, 0.7],
        spawn_radius=1.8,
        emit_duration=0.3,
        spin=60,
    )

# Splinters stand along the lower edge and in the torn ground.
rng = np.random.default_rng(4)
for n in range(3):
    x = 8 + n * 44
    at = cam.at(x, 330 - n * 14, 8.6 + n * 1.2)
    mesh(
        f"splinters_{n + 1}",
        12.75 + n * 0.05,
        17.6,
        {"shape": "spikes", "radius": 1.3, "height": 1.5, "count": 9},
        {"generator": "hide", "resolution": 256},
        HIDE | {"primary": "#2C0A3C"},
        [at[0], FLOOR - 0.2, at[2]],
        np.eye(3),
        1.2,
        seed=40 + n,
        opacity=[[0, 1]],
        scale=[[0, 0.01], [0.08, 1, "out_back"], [0.94, 1], [1, 0.01]],
    )

# --------------------------------------------------------------------------------------------- 12.6 s: something looks out
heart = bottom(238)
spot = float((heart - start_) @ along)
V1, V2, DISC = 12.55, 17.62, 22.0


def centered(w):
    """How far along the cut the middle of the opening has to go, so that the picture shows it at the same place."""
    return min(
        np.linspace(-5, 25, 301), key=lambda k: abs(project(heart + up * w * 0.5 + along * k)[0] - 238)
    )


SHIFT = {round(w, 2): centered(w) for w in {round(o[1], 2) for o in OPEN} | {1.0, 2.0}}


def swirl(name, share, lift, spin, seed, pal, bright, strength):
    pts = [(V1, 1.0)] + [o for o in OPEN if V1 <= o[0] <= V2]
    mesh(
        name,
        V1,
        V2,
        {"shape": "plane", "width": DISC, "height": DISC},
        {"generator": "maelstrom", "resolution": 1024},
        pal,
        heart + face * lift,
        cut_turn,
        bright,
        seed=seed,
        opacity=keys(V1, V2, [[V1, 0], [13.0, strength * 0.9], [17.4, strength], [V2, 0]]),
        scale=keys(V1, V2, [[t, round(max(w * share / DISC, 0.02), 4)] for t, w in pts]),
        move=keys(V1, V2, [[t, [SHIFT[round(w, 2)], 0, -w * 0.5]] for t, w in pts]),
        spin=keys(V1, V2, [[V1, 0], [V2, spin]]),
    )


swirl("maelstrom_back", 1.25, 0.25, 240, 51, FIRE | {"secondary": "#A00830"}, 1.6, 0.85)
swirl("maelstrom", 1.2, 0.5, 420, 52, FIRE, 2.4, 1.0)
sprite(
    "heart",
    12.9,
    17.6,
    "flare",
    5.0,
    FIRE | {"core": "#FFFFFF"},
    heart + up * 4.2 + face * 1.0,
    3.0,
    ((0, 0), (0.1, 0.5), (0.4, 1), (0.9, 1), (1, 0)),
    ((0, 0.3), (0.4, 0.8), (0.7, 1.3), (1, 0.4)),
    [
        [round((t - 12.9) / 4.7, 4), (up * (w * 0.5 - 4.2) + along * SHIFT[round(w, 2)]).round(3).tolist()]
        for t, w in OPEN
        if 12.9 <= t <= 17.6
    ],
)


def curve(curl, n=60):
    """End of a horn of length 1 that grows up and curls to the right; the same formula as mesh.horn."""
    t = (np.arange(n) + 0.5) / n
    a = np.radians(curl) * t**1.4
    return np.array([np.sin(a).mean(), np.cos(a).mean()])


def horn(
    name,
    start,
    end,
    base,
    tip,
    thick,
    depth,
    curl,
    pal,
    seed,
    grow=0.35,
    hang=False,
    left=False,
    edge=None,
    dies=None,
):
    """A claw between two places of the picture. `left` curls it to the left. With an edge ("high" or "low") only the x of its base
    counts: it grows out of that edge of the cut, and rides on the upper one."""
    v = view(BACK, 14.6)
    root = None
    if edge:
        w = opened(14.6) - 0.7 if edge == "high" else 0.6
        root = (
            min(
                (start_ + along * k + up * w for k in np.linspace(0, LONG, 900)),
                key=lambda p: abs(project(p)[0] - base[0]),
            )
            + face * 0.7
        )
        shown = project(root)
        tip, base, depth = (tip[0] - base[0] + shown[0], tip[1] - base[1] + shown[1]), shown[:2], shown[2]
    want = np.array([tip[0] - base[0], base[1] - tip[1]], float)
    e = curve(curl) * ([-1, 1] if left else [1, 1])
    long = studs(np.linalg.norm(want) / np.linalg.norm(e), depth)
    turn_ = math.atan2(want[0], want[1]) - math.atan2(e[0], e[1])  # clockwise in the picture
    c, s = math.cos(turn_), math.sin(turn_)
    x, y = v.right * c - v.up * s, v.right * s + v.up * c
    if left:  # seen from behind it curls the other way
        m = np.stack([-x, y, np.cross(-x, y)], 1)
    else:
        m = np.stack([x, y, np.cross(x, y)], 1)
    at = v.at(*base, depth) if root is None else root
    dies = dies or end - 0.45
    pts = [(start, np.zeros(3))]
    if edge == "high":
        pts += [(t, up * (w - opened(14.6))) for t, w in OPEN if start < t < 17.3]
    last = up * (opened(14.6) * 0.0)
    fall = v.right * studs(want[0] * 0.5, depth) + np.array([0, studs(-want[1] * 0.35 - 14, depth), 0])
    pts += [(17.42 if edge == "high" else dies - 0.1, last), (dies, last * 0), (end, fall)]
    pts = sorted(pts, key=lambda p: p[0])
    mesh(
        name,
        start,
        end,
        {
            "shape": "horn",
            "radius": round(studs(thick, depth), 3),
            "height": round(long, 3),
            "angle": max(curl, 1),
            "segments": 14,
        },
        black("hide", 512),
        pal,
        at,
        m,
        1.1,
        seed=seed,
        solid=True,
        opacity=[[0, 1]],
        scale=keys(
            start,
            end,
            [
                [start, 0.01],
                [start + grow * 0.7, 1.1, "out_quad"],
                [start + grow, 1, "smooth"],
                [start + grow + 0.6, 0.96, "smooth"],
                [start + grow + 1.4, 1.03, "smooth"],
                [dies, 1],
                [end, 0.05, "in_quad"],
            ],
        ),
        move=keys(start, end, [[t, m.T @ p] for t, p in pts]),
    )
    size = studs(thick * 3.4, depth)
    sprite(
        f"{name}_burns",
        dies - 0.12,
        end,
        "glow",
        size,
        EMBER,
        at + v.up * studs(want[1] * 0.15, depth),
        3.5,
        ((0, 0), (0.25, 1), (0.8, 0.9), (1, 0)),
        ((0, 1), (1, 0.35)),
        [[0, [0, 0, 0]], [0.2, [0, 0, 0]], [1, fall.round(3).tolist()]],
        toward=1.0,
        res=64,
    )


E = 18.32
for n, (b, t, r, s, c) in enumerate(
    [
        ((160, 160), (112, 118), 9, 13.80, 18),
        ((184, 140), (136, 74), 11, 14.02, 14),
        ((212, 112), (184, 34), 12, 13.72, 10),
        ((243, 96), (241, 30), 11, 14.40, 8),
    ]
):
    horn(f"horn_{n + 1}", s, E + 0.05 * n, b, t, r, 27, c, HORN, 60 + n % 2, left=n < 2, edge="high")
for n, (b, t, r, s) in enumerate(
    [
        ((198, 188), (226, 246), 11, 13.95),
        ((230, 166), (270, 224), 12, 13.78),
        ((264, 146), (310, 192), 11, 13.90),
        ((300, 126), (324, 168), 9, 14.10),
        ((338, 106), (352, 150), 8, 14.35),
        ((370, 86), (384, 124), 7, 14.55),
    ]
):
    horn(f"spike_{n + 1}", s, E + 0.04 * n, b, t, r, 26, 22, HIDE, 62 + n % 2, left=True, edge="low")
horn("arm_rise", 13.75, 18.10, (40, 345), (52, 104), 34, 10.0, 26, HIDE, 64, 0.45)
horn("arm_claw", 13.62, 18.30, (-14, 352), (246, 302), 44, 8.7, 150, HIDE, 65, 0.6)
horn("arm_finger_1", 13.95, 18.28, (150, 210), (206, 300), 22, 8.6, 60, HIDE, 64, 0.4)
horn("arm_finger_2", 14.05, 18.24, (118, 214), (166, 294), 21, 8.5, 60, HIDE, 65, 0.4)
horn("arm_finger_3", 14.2, 18.20, (84, 226), (122, 300), 20, 8.4, 56, HIDE, 64, 0.4)
horn("arm_arch", 14.35, 18.05, (-70, 262), (112, 254), 40, 9.6, 176, HIDE, 65, 0.6)
horn("arm_back", 14.6, 18.15, (150, 262), (270, 232), 24, 14.5, 110, HIDE, 64, 0.5)

v = view(BACK, 14.6)
for n, (x, y, d, size, s, emit, count) in enumerate(
    [
        (30, 262, 11.5, (2.0, 3.6), 13.75, 3.4, 26),
        (130, 222, 14, (2.0, 3.4), 14.0, 3.3, 24),
        (292, 196, 26, (5.0, 8.5), 14.3, 3.1, 28),
        (220, 70, 32, (5.0, 9.0), 14.2, 3.2, 30),
        (400, 116, 32, (5.0, 9.0), 14.0, 3.5, 28),
        (345, 160, 28, (3.4, 6.0), 14.8, 2.7, 24),
    ]
):
    smoke(f"smoke_{n + 1}", s, emit, count, v.at(x, y, d), size, radius=size[0] * 0.6)
for n, (x, y, d, size, s, count) in enumerate(
    [
        (24, 236, 12, (1.2, 2.2), 13.55, 14),
        (215, 190, 27, (2.2, 3.8), 13.85, 12),
        (396, 104, 30, (2.4, 3.8), 14.0, 14),
    ]
):
    smoke(f"hot_smoke_{n + 1}", s, 3.2, count, v.at(x, y, d), size, SOOT, size[0] * 0.5, seed=6)

# ------------------------------------------------------------------------------- 17.4 s: the sword is back and the cut shuts
for n, (x, y, d, size) in enumerate(
    [(70, 180, 14, 3.4), (150, 170, 15, 3.2), (300, 150, 27, 6.5), (395, 80, 30, 6.0)]
):
    smoke(
        f"last_smoke_{n + 1}",
        17.36,
        0.2,
        9,
        v.at(x, y, d),
        (size * 0.7, size),
        radius=size * 0.4,
        life=(0.55, 0.85),
        speed=(1, 3),
        thick=0.9,
    )
for n, (x, y, d) in enumerate([(110, 250, 12), (215, 200, 22), (320, 150, 27)]):
    particles(
        f"embers_{n + 1}",
        17.6,
        34,
        EMBER,
        v.at(x, y, d),
        3.5,
        velocity=[2, 9],
        spread=180,
        gravity=4,
        drag=1.6,
        size=[0.10 * d / 12, 0.34 * d / 12],
        lifetime=[0.4, 1.0],
        spawn_radius=1.6 * d / 12,
        emit_duration=0.25,
        spin=60,
    )

# The world gets darker and violet while the cut is open.
add(
    "dusk",
    "world",
    color="#4A3270",
    timing={"start": 12.6, "lifetime": 5.3},
    amount=keys(
        12.6,
        17.9,
        [
            [12.6, 0],
            [14.2, 0.14, "smooth"],
            [15.6, 0.18],
            [16.4, 0.30, "smooth"],
            [17.34, 0.26],
            [17.42, 0.05],
            [17.9, 0, "smooth"],
        ],
    ),
)
for name, start, life, at, color, bright, reach in (
    ("slash_light", 7.72, 0.8, (0, 5, 2), "#FF3A4A", 0.2, 20),
    ("cut_light", 13.0, 4.6, v.at(150, 240, 14), "#D01848", 0.25, 26),
    ("shut_light", 17.5, 0.6, v.at(190, 215, 16), "#FF6A30", 0.4, 24),
):
    add(
        name,
        "light",
        color=color,
        range=reach,
        brightness=bright,
        timing={"start": start, "lifetime": life},
        transform={"position": np.round(at, 3).tolist()},
        animation={"opacity": [[0, 0], [0.15, 1], [0.8, 1], [1, 0]]},
    )
for name, start, life, power in (
    ("shake_slash", 7.74, 0.4, 0.22),
    ("shake_cut", 11.32, 0.35, 0.25),
    ("shake_cut_2", 11.98, 0.35, 0.25),
    ("shake_burst", 13.65, 0.9, 0.22),
    ("shake_grow", 15.6, 1.0, 0.18),
    ("shake_shut", 17.5, 0.5, 0.35),
):
    add(
        name,
        "camera_shake",
        timing={"start": start, "lifetime": life},
        strength=power,
        rotation=power * 1.6,
        frequency=14,
        range=400,
        animation={"opacity": [[0, 1], [1, 0, "out_quad"]]},
    )
for name, start, which, volume, pitch in (
    ("s_rift_1", 0.32, "swing", 0.25, 0.6),
    ("s_rift_2", 1.65, "swing", 0.3, 0.55),
    ("s_rift_3", 2.57, "swing", 0.3, 0.6),
    ("s_rift_4", 3.27, "swing", 0.3, 0.55),
    ("s_rift_5", 4.2, "bass", 0.5, 0.6),
    ("s_draw", 7.66, "unsheath", 0.8, 1.0),
    ("s_slash", 7.72, "lunge", 0.8, 0.7),
    ("s_cut", 11.32, "snap", 0.6, 0.6),
    ("s_cut_2", 11.98, "swing", 0.7, 0.5),
    ("s_open", 13.0, "bass", 0.9, 0.45),
    ("s_burst", 13.7, "boom", 0.6, 0.6),
    ("s_sheath", 17.3, "snap", 0.7, 1.4),
    ("s_shut", 17.55, "boom", 0.7, 0.9),
):
    add(name, "sound", sound=which, start=start, volume=volume, pitch=pitch)


def plain(x):
    """Numbers of NumPy as ordinary ones, for the file."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    return x.item() if isinstance(x, np.generic) else x


def main() -> None:
    effect = {
        "version": 1,
        "name": "world_cut",
        "description": "Five rifts are drawn into a scabbard; one stroke cuts the world open, and something reaches out until the sword is sheathed",
        "target": "roblox",
        "seed": 77,
        "duration": END,
        "palette": VOID,
        "preview": {"stage": "baseplate"},
        "layers": layers,
    }
    text = yaml.safe_dump(
        plain(effect), sort_keys=False, width=170, default_flow_style=None, allow_unicode=True
    )
    (OUT / "world_cut.sfx.yaml").write_text(
        "# Written by make_effect.py; change that file instead.\n" + text, "utf-8", newline="\n"
    )
    print(len(layers), "layers")


if __name__ == "__main__":
    main()
