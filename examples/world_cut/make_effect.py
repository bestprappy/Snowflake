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
WALL = {"primary": "#3E0A36", "secondary": "#CC1038", "core": "#FFC0A0", "shadow": "#050006"}
FIRE = {"primary": "#5A0418", "secondary": "#EC103E", "core": "#FFC8C0", "shadow": "#050004"}
HIDE = {"primary": "#1E124C", "secondary": "#C82206", "core": "#FF9A3C", "shadow": "#06040F"}
HORN = {"primary": "#560810", "secondary": "#B4100C", "core": "#FF7A2A", "shadow": "#120105"}
LINE = {"primary": "#FF4A2C", "secondary": "#FFDCC8", "core": "#FFFFFF", "shadow": "#B81408"}
EMBER = {"primary": "#FF5A1E", "secondary": "#FFB060", "core": "#FFF0C8", "shadow": "#7A1404"}
SMOKE = {"primary": "#0C0A20", "secondary": "#171338", "core": "#2A2050", "shadow": "#030208"}
SOOT = {"primary": "#2A0508", "secondary": "#5C0C10", "core": "#8A1C14", "shadow": "#080104"}
ROCK = {"primary": "#3A1A6A", "secondary": "#8A48C8", "core": "#FF8A5A", "shadow": "#0A0318"}
STONE = {"primary": "#4A1A78", "secondary": "#A83C9A", "core": "#FFB0A0", "shadow": "#08020E"}
RIM = {"primary": "#6A0402", "secondary": "#E01404", "core": "#FFF2DC", "shadow": "#1A0000"}
BLADES = {"primary": "#320E74", "secondary": "#7A0A30", "core": "#FFE8D0", "shadow": "#06000C"}
THROAT = {"primary": "#26083E", "secondary": "#8A1060", "core": "#E85A90", "shadow": "#050008"}
ASH = {"primary": "#22061C", "secondary": "#A00A20", "core": "#FF7A50", "shadow": "#040006"}
FUME = {"primary": "#1C0838", "secondary": "#B00C22", "core": "#FF7A50", "shadow": "#05010C"}
GORE = {"primary": "#4A0616", "secondary": "#C80A18", "core": "#FFB088", "shadow": "#070004"}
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


def flow(points, t):
    """The value at t of a smooth curve through [time, value...]. It has no corners, and never swings past a point (PCHIP)."""
    x, y = np.array([p[0] for p in points], float), np.array([p[1:] for p in points], float)
    h, d = np.diff(x), np.diff(y, axis=0) / np.diff(x)[:, None]
    m = np.zeros_like(y)
    m[0], m[-1] = d[0], d[-1]
    if len(x) > 2:
        w1, w2 = (2 * h[1:] + h[:-1])[:, None], (h[1:] + 2 * h[:-1])[:, None]
        same = d[:-1] * d[1:] > 0
        safe = np.where(same, d[:-1], 1), np.where(same, d[1:], 1)
        m[1:-1] = np.where(same, (w1 + w2) / (w1 / safe[0] + w2 / safe[1]), 0)
    i = int(np.clip(np.searchsorted(x, t, "right") - 1, 0, len(h) - 1))
    s = float(np.clip((t - x[i]) / h[i], 0, 1))
    out = (1 + 2 * s) * (1 - s) ** 2 * y[i] + s**2 * (3 - 2 * s) * y[i + 1]
    out = out + h[i] * (s * (1 - s) ** 2 * m[i] - s**2 * (1 - s) * m[i + 1])
    return out if len(out) > 1 else float(out[0])


def moments_of(start, end, rate=60):
    return np.linspace(start, end, max(2, round((end - start) * rate) + 1))


def view(keys, t, front=False):
    return View(*flow(keys, t), front)


def shot(name, keys, front=False, moved=(0, 0, 0)):
    a, b = keys[0][0], keys[-1][0]
    path, look = [], []
    for t in np.unique(
        np.round(np.concatenate([moments_of(a, b, 30), [k[0] for k in keys]]), 4)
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


def mesh(
    name, start, end, geometry, texture, pal, at, turn, bright=1.5, seed=None, solid=False, window=None, **anim
):
    """`window` looks through the mesh: (depth, size, hold, drift, turn), see Window in spec.py."""
    extra = {"seed": seed} if seed is not None else {}
    if window:
        extra["window"] = dict(zip(("depth", "size", "hold", "drift", "turn"), window))
    if solid:
        extra["solid"] = True
    if "sweep" in anim:
        extra["sweep"] = True
    add(
        name,
        "mesh",
        geometry=geometry,
        texture={"resolution": 512} | {"mask": "none"} | texture,
        palette=pal,
        **{"sweep": False} | extra,
        timing={"start": round(start, 4), "lifetime": round(end - start, 4)},
        transform={"position": np.round(at, 3).tolist(), "rotation": angles(turn)},
        brightness=bright,
        animation=anim,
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
        track["scale"] = keys(start, end, [[t, [w, 1, h], *ease] for t, w, h, *ease in grow])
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
        animation={"opacity": [list(o) for o in opacity], "scale": [[s[0], list(s[1]) if isinstance(s[1], tuple) else s[1], *s[2:]] for s in scale]},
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


def meets(v, p, middle, normal):
    """Where the line of sight to p meets the plane through `middle`."""
    ray = p - v.eye
    return v.eye + ray * ((middle - v.eye) @ normal) / (ray @ normal)


def rift(name, line, out, seen, center, pixels, tilt, depth, thin=0.29, near=1, lean=20):
    """`line` is when a thin white line appears, `out` when it is pulled away, `seen` the moment that center and pixels describe.

    It is one opening from the first moment to the last. Its tip `near` (1 right, -1 left) runs ahead to the scabbard and the
    other one follows, so the opening turns, stretches and gets thin by itself. `lean` turns it away from the camera, so that
    one of the walls behind its edge is seen.
    """
    v = view(FRONT, seen, True)
    at, long, turn = v.at(*center, depth), studs(pixels, depth) / 0.97, flat(v, tilt)
    a = math.radians(lean)
    turn = np.stack(
        [
            turn[:, 0],
            turn[:, 1] * math.cos(a) + turn[:, 2] * math.sin(a),
            turn[:, 2] * math.cos(a) - turn[:, 1] * math.sin(a),
        ],
        1,
    )
    high = long * thin / math.cos(a)
    open_, end = line + 0.08, out + 0.50
    reach = turn[:, 0] * long / 2 * 0.98
    beam(
        f"{name}_line",
        line,
        line + 0.26,
        at - reach,
        at + reach,
        0.10 * depth / 10,
        turn[:, 1],
        LINE,
        3.0,
        [[line, 0], [line + 0.03, 1], [line + 0.14, 1], [line + 0.26, 0]],
        [[line, 0.05, 0.6], [line + 0.08, 1, 1, "out_quad"], [line + 0.26, 1, 1.6]],
    )
    # How wide it is open, as a share of its height
    width = [(open_, 0.02), (open_ + 0.05, 0.22), (open_ + 0.13, 1.02), (open_ + 0.22, 1.10), (open_ + 0.42, 1.0)]
    width += [(out - 0.45, 1.0), (out - 0.10, 0.74), (out + 0.12, 0.34), (out + 0.30, 0.20), (end, 0.10)]
    tips = at + near * turn[:, 0] * long / 2, at - near * turn[:, 0] * long / 2
    moves, spins, scales = [], [], []
    for t in moments_of(open_, end):
        now = view(FRONT, t, True)
        goal = now.eye + (HILT - now.eye) * 0.88  # a little nearer to the camera, in front of the arm
        lead = float(np.clip((t - out + 0.14) / 0.36, 0, 1)) ** 2.4
        tail = float(np.clip((t - out - 0.02) / 0.48, 0, 1)) ** 2.2
        swing = now.up * math.sin(math.pi * lead) * 0.10 * float(np.linalg.norm(goal - tips[0]))
        ends = tips[0] + (goal - tips[0]) * lead - swing * (1 - lead), tips[1] + (goal - tips[1]) * tail
        middle = (ends[0] + ends[1]) / 2
        p, q = (meets(now, e, middle, turn[:, 1]) for e in ends)
        x = (p - q) * near @ turn  # in the plane of the opening
        moves.append([t, turn.T @ ((p + q) / 2 - at)])
        spins.append([t, math.degrees(math.atan2(-x[2], x[0]))])
        breath = 1 + 0.03 * math.sin(2.6 * t + depth)
        scales.append([t, [max(math.hypot(x[0], x[2]) / long, 0.01), 1, float(flow(width, t)) * breath]])
    walls = (long * 1.6, high * 1.6)
    parts = (  # from the back to the front: name, texture, colors, light, how it is seen
        ("void", {"generator": "nebula", "resolution": 512}, VOID, 3.4, (11.0, (17.0, 9.0), "world", (1.3, 0.5), 0)),
        ("smoke", {"generator": "smolder", "resolution": 512}, FUME, 2.0, (6.0, (11.0, 7.0), "world", (-1.6, 0.9), 0)),
        ("shreds", {"generator": "shreds", "resolution": 512}, BLADES, 2.4, (2.6, (15.0, 6.5), "world", (2.4, -0.3), 0)),
        ("deep", {"generator": "throat", "resolution": 512}, THROAT, 2.4, (min(high * 0.45, 1.1), walls, "shape")),
        ("throat", {"generator": "throat", "resolution": 512}, GORE, 2.8, (min(high * 0.16, 0.4), walls, "shape")),
        ("rim", {"generator": "rim", "resolution": 1024}, RIM, 2.8, None),
    )
    for n, (part, texture, pal, bright, window) in enumerate(parts):
        size = {"width": round(long, 3), "height": round(high, 3)}
        mesh(
            f"{name}_{part}",
            open_,
            end,
            {"shape": "lens", "segments": 28, **size} if window else {"shape": "plane", **size},
            texture,
            pal,
            at + turn[:, 1] * n * 0.03,
            turn,
            bright,
            seed=12 if part == "deep" else 11,
            solid=part == "void",
            window=window and (window[0], np.round(window[1], 3).tolist(), *window[2:]),
            opacity=keys(open_, end, [[open_, 1], [end - 0.03, 1], [end, 0]]),
            move=keys(open_, end, moves),
            spin=keys(open_, end, spins),
            scale=keys(open_, end, scales),
        )
    sprite(
        f"{name}_swallowed",
        end - 0.16,
        end + 0.22,
        "flare",
        1.9,
        EMBER,
        HILT,
        3.0,
        ((0, 0), (0.4, 1), (1, 0, "out_quad")),
        ((0, 0.3), (0.4, 1, "out_quad"), (1, 0.5)),
        toward=1.2,
    )


rift("rift_1", 0.30, 5.02, 0.67, (390, 109), 156, 66, 9.5)
rift("rift_2", 1.63, 5.62, 2.0, (198, 121), 258, -40, 13.5, near=-1)
rift("rift_3", 2.55, 5.34, 4.33, (445, 226), 235, -29, 15.0, near=-1)
rift("rift_4", 3.25, 5.98, 4.33, (0, 180), 250, 64, 14.0)
rift("rift_5", 4.18, 6.62, 4.40, (270, 44), 760, 7.5, 12.0, thin=0.155, near=1, lean=-16)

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


def crescent(name, start, end, radius, width, angle, turn, places, opacity, scale, seed, sweep=None):
    """An arc whose tips have their middle at the given places: (time, x, y, depth, camera)."""
    deep = radius * math.cos(
        math.radians(angle / 2)
    )  # from the center of the circle to the line between both tips
    world = [(t, v.at(x, y, d) + turn[:, 2] * deep) for t, x, y, d, v in places]
    first = world[0][1]
    if sweep:
        extra = {"sweep": keys(start, end, sweep)}
    else:
        extra = {}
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
        **extra,
    )


def fly(points, camera, front):
    """Smooth flight through the given places of the picture."""
    times = moments_of(points[0][0], points[-1][0])
    return [(t, *flow(points, t), view(camera, t, front)) for t in times]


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
            (7.70, 214, 120, 14),
            (7.80, 235, 62, 14),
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
    [[t, flow([(7.70, 0.25), (7.80, 0.84), (8.0, 1.0), (8.66, 1.06)], t)] for t in moments_of(7.70, 8.66)],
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
near, far = cam.at(40, 341, 25.0), cam.at(520, 26, 50.0)
along = (far - near) / np.linalg.norm(far - near)
up = -np.cross(along, -(cam.fwd + 0.35 * cam.right) / np.linalg.norm(cam.fwd + 0.35 * cam.right))
up /= np.linalg.norm(up)
cut_turn = np.stack([along, np.cross(-up, along), -up], 1)
face = cut_turn[:, 1]
start_, stop_ = near - along * 14, far + along * 90  # past the side of a wide screen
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
    return flow(OPEN, t)


SMOOTH = [(float(t), round(opened(t), 4)) for t in moments_of(OPEN[0][0], OPEN[-1][0], 30)]


def bottom(x):
    """The place on the lower edge that the picture shows at x."""
    best = min(np.linspace(0, LONG, 800), key=lambda k: abs(project(start_ + along * k)[0] - x))
    return start_ + along * best


def project(p):
    c = p - cam.eye
    z = max(float(c @ cam.fwd), 0.05)
    return 240 + float(c @ cam.right) / z / HALF * 180, 180 - float(c @ cam.up) / z / HALF * 180, z


middle = (start_ + stop_) / 2


def rise(p):
    """How much farther than in the middle of the picture the cut opens at p. It is as wide everywhere in the picture."""
    return project(p)[2] / project(bottom(238))[2]


RISE0, RISE1 = rise(start_), rise(stop_)


def lifted(p, w):
    """The place on the upper edge above p."""
    return p + up * w * rise(p)


def upper_edge(name, thick, toward, share, opacity, bright=2.2):
    """The burning upper edge, or the first `share` of it. `toward` draws it closer to the camera, at the same place of the picture."""
    long = LONG * share * toward
    turns, moves_, times = [], [], moments_of(O1, O2, 30)
    at = None
    for t in times:
        eye = view(BACK, t).eye if toward < 1 else cam.eye
        a, b = (eye + (lifted(q, opened(t)) + face * 0.36 - eye) * toward for q in (start_, start_ + along * LONG * share))
        at = (a + b) / 2 if at is None else at
        d = cut_turn.T @ (b - a)
        turns.append([t, math.degrees(math.atan2(-d[2], d[0]))])
        moves_.append([t, cut_turn.T @ ((a + b) / 2 - at)])
    mesh(
        name,
        O1,
        O2,
        {"shape": "plane", "width": round(long * 1.02, 3), "height": round(thick * toward, 4)},
        {"generator": "streak", "resolution": 128},
        LINE,
        at,
        cut_turn,
        bright,
        opacity=keys(O1, O2, opacity),
        spin=keys(O1, O2, turns),
        move=keys(O1, O2, moves_),
    )


WALLS = [[-LONG / 2, 0], [LONG / 2, 0], [LONG / 2, -WIDE * RISE1], [-LONG / 2, -WIDE * RISE0]]
HIGH = WIDE * max(RISE0, RISE1)
O1, O2 = OPEN[0][0], OPEN[-1][0]
CUT = {
    "opacity": [[0, 1]],
    "scale": keys(O1, O2, [[t, [1, 1, w / WIDE]] for t, w in SMOOTH]),
}
for n, (part, texture, pal, bright, solid, window) in enumerate(
    (
        ("void", black("nebula", 1024), WALL, 1.6, True, (46.0, (74.0, 50.0), "world", (-3.5, 1.6), 0)),
        ("smoke", {"generator": "smolder", "resolution": 1024}, ASH, 1.2, False, (24.0, 44.0, "world", (4.5, 2.2), 0)),
        ("deepest", {"generator": "jaws", "resolution": 1024}, GORE, 1.0, False, (12.0, (52.0, HIGH * 2), "shape")),
        ("deep", {"generator": "jaws", "resolution": 1024}, THROAT, 1.8, False, (6.0, (40.0, HIGH * 2), "shape")),
        ("jaws", {"generator": "jaws", "resolution": 1024}, STONE, 2.0, False, (2.6, (31.0, HIGH * 2), "shape")),
    )
):
    mesh(
        f"cut_{part}",
        O1,
        O2,
        {"shape": "quad", "corners": np.round(WALLS, 3).tolist(), "segments": 24},
        texture,
        pal,
        middle + face * n * 0.04,
        cut_turn,
        bright,
        seed={"deep": 33, "deepest": 35}.get(part, 31),
        solid=solid,
        window=window,
        **CUT,
    )
beam(
    "cut_edge_low",
    11.05,
    18.45,
    start_ + face * 0.36,
    stop_ + face * 0.36,
    0.9,
    face,
    LINE,
    3.0,
    [[11.05, 0], [11.15, 0.9], [17.4, 0.9], [17.6, 1], [18.0, 0.8], [18.45, 0]],
    [[11.05, 1, 0.7], [11.3, 1, 1], [17.9, 1, 1], [18.45, 1, 0.25]],
)
# A little closer than the cut, or its layers would be drawn over half of it.
upper_edge("cut_edge_high", 0.6, 0.85, 1.0, [[O1, 0], [O1 + 0.08, 0.8], [O2 - 0.1, 1], [O2, 0]])

def line_before():
    """The white line before the cut: one straight strip across the whole picture. Its left end is close to the camera, so that the
    floor cannot hide it, and it gets narrower toward it, so that it looks equally thick everywhere."""
    eye, share = view(BACK, 11.2).eye, (0.2, 1.0)
    a, b = (eye + (q - eye) * k for q, k in zip((start_, stop_), share))
    x = (b - a) / np.linalg.norm(b - a)
    y = eye - (a + b) / 2
    y -= x * (x @ y)
    y /= np.linalg.norm(y)
    half, (low, high) = np.linalg.norm(b - a) / 2, (0.42 * k / 2 for k in share)
    s, e_ = 9.52, 11.35
    mesh(
        "line_before",
        s,
        e_,
        {"shape": "quad", "corners": np.round([[-half, low], [half, high], [half, -high], [-half, -low]], 4).tolist(), "segments": 24},
        {"generator": "streak", "resolution": 128},
        dict(LINE, primary="#FFFFFF", shadow="#FFD0C8"),
        (a + b) / 2,
        np.stack([x, y, np.cross(x, y)], 1),
        3.0,
        opacity=keys(s, e_, [[s, 0], [9.56, 1], [11.25, 1], [e_, 0]]),
        scale=keys(s, e_, [[s, [0.02, 1, 1]], [9.75, [0.45, 1, 1]], [9.95, [1, 1, 1]]]),
    )


line_before()

# On the ground the edge goes on where the picture shows the straight line of the cut, from wherever the camera is.
kink = start_ + along * ((FLOOR - start_[1]) / along[1])  # where the cut meets the ground


def sight(t):
    """Normal of the plane through the eye and the lower edge of the cut."""
    eye = view(BACK, t).eye
    n = np.cross(start_ - eye, stop_ - eye)
    return n / np.linalg.norm(n)


def heading(t):
    """Direction of the edge on the ground, from the camera to the point where the cut leaves the ground."""
    d = np.cross(sight(t), [0, 1, 0])
    return d / np.linalg.norm(d) * np.sign(d @ (kink - cam.eye))


run = heading(13.2)
nearest = view(BACK, 14.6)  # the strips on the ground end a little in front of the camera where it is closest, not behind it
GL = float((kink - nearest.eye) @ nearest.fwd - 3.0) / float(run @ nearest.fwd)
ground_turn = np.stack([run, [0, 1, 0], np.cross(run, [0, 1, 0])], 1)
moments = sorted({o[0] for o in SMOOTH} | {12.8, 17.46})


def aside(t):
    return np.cross([0, 1, 0], heading(t))  # to the left of the line, seen from the camera


def lies(t, extra=0.0):
    """Middle of a strip along the edge at that moment, and its turn in degrees."""
    d = heading(t)
    return kink - d * GL / 2 + aside(t) * extra, math.degrees(math.atan2(-(d @ ground_turn[:, 2]), d @ ground_turn[:, 0]))


base_ = lies(13.2)[0]
# The torn ground leans toward the camera around its glowing edge, or it would be too thin a line from so low.
LEAN = math.radians(24)


def ceiling(v, t):
    """The plane through the eye and the upper edge of the cut. The world above it is the one that has slipped."""
    a, b = lifted(start_, opened(t)) - v.eye, lifted(stop_, opened(t)) - v.eye
    n = np.cross(a, b)
    return n / np.linalg.norm(n)


def torn_ground(name, start, end, reference, parts):
    """The hole in the ground: from its glowing edge up to where the picture shows the upper edge of the cut."""
    x = heading(reference)
    s = np.cross([0, 1, 0], x) * math.cos(LEAN) + np.array([0, math.sin(LEAN), 0])
    turn = np.stack([x, np.cross(-s, x), -s], 1)

    def lies_at(t):
        d = np.cross(sight(t), turn[:, 1])  # the edge at that moment, within the leaning plane
        d *= np.sign(d @ x) / np.linalg.norm(d)
        left, v = np.cross(turn[:, 1], d), view(BACK, t)
        n = ceiling(v, t)
        ends = [kink - d * GL, kink]
        return d, [max(float(-((e - v.eye) @ n) / (left @ n)), 0.02) for e in ends]

    _, wide = lies_at(reference)
    full = sum(wide) / 2
    corners = [[-GL / 2, 0], [GL / 2, 0], [GL / 2, -wide[1]], [-GL / 2, -wide[0]]]
    places, spins, scales = [], [], []
    for t in sorted({start, end} | {m for m in moments if start < m < end}):
        d, now = lies_at(t)
        places.append([t, turn.T @ (kink - d * GL / 2 + [0, 0.05, 0] - base_)])
        spins.append([t, math.degrees(math.atan2(-(d @ turn[:, 2]), d @ turn[:, 0]))])
        scales.append([t, [1, 1, sum(now) / 2 / full]])
    for n, (part, texture, pal, bright, window) in enumerate(parts):
        mesh(
            f"{name}_{part}",
            start,
            end,
            {"shape": "quad", "corners": np.round(corners, 3).tolist()},
            texture,
            pal,
            base_ + turn[:, 1] * n * 0.05,
            turn,
            bright,
            seed=31,
            solid=part == "void",
            window=window,
            opacity=[[0, 1]],
            scale=keys(start, end, scales),
            move=keys(start, end, places),
            spin=keys(start, end, spins),
        )


HOLE = (
    ("void", black("nebula", 1024), WALL, 1.5, (16.0, 34.0, "world", (-2.4, 1.2), 0)),
    ("smoke", {"generator": "smolder", "resolution": 1024}, ASH, 1.2, (9.0, 20.0, "world", (2.0, 1.4), 0)),
    ("teeth", {"generator": "jaws", "resolution": 1024}, STONE, 1.8, (1.4, (15.0, 9.0), "opening")),
)
torn_ground("ground_thin", O1, 12.80, 12.1, HOLE[:1])
torn_ground("ground", 12.80, 17.46, 13.8, HOLE)
# On its left the upper edge of the cut would run below the floor. That piece of it is drawn close to the camera.
# It leaves when the arm comes, which it would cross.
upper_edge("near_edge", 0.6, 0.2, 21 / LONG, [[O1, 0], [O1 + 0.08, 0.8], [13.62, 1], [13.85, 0], [O2, 0]])
late = [11.05, *moments, 18.3]


def ground_edge():
    """As thick in the picture as the edge in the sky, of which it is the straight continuation."""
    right = cam.right * [1, 0, 1]
    right /= np.linalg.norm(right)
    lean = abs(math.sin(math.atan2(341 - 26, 520 - 40)))  # of the line in the picture; the strip is measured sideways
    corners = []
    for end, side in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        at = base_ + run * end * GL / 2
        deep = max(float((at - cam.eye) @ cam.fwd), 0.0) / project(kink)[2]
        q = ground_turn.T @ (run * end * GL / 2 + right * side * 0.45 * deep / lean)
        corners.append([round(float(q[0]), 4), round(float(q[2]), 4)])
    mesh(
        "ground_edge",
        11.05,
        18.3,
        {"shape": "quad", "corners": corners, "segments": 24},
        {"generator": "streak", "resolution": 128},
        LINE,
        base_ + [0, 0.03, 0],
        ground_turn,
        3.0,
        opacity=keys(11.05, 18.3, [[11.05, 0], [11.15, 0.9], [17.4, 0.9], [17.6, 1], [18.0, 0.8], [18.3, 0]]),
        move=keys(11.05, 18.3, [[t, ground_turn.T @ (lies(t)[0] - base_)] for t in late]),
        spin=keys(11.05, 18.3, [[t, lies(t)[1]] for t in late]),
        scale=keys(11.05, 18.3, [[11.05, [1, 1, 0.7]], [11.3, [1, 1, 1]], [17.9, [1, 1, 1]], [18.3, [1, 1, 0.25]]]),
    )


ground_edge()
for n, (p, q) in enumerate(
    ((11.33, 11.62), (11.98, 12.18), (17.38, 17.75))
):  # heat runs along the edge whenever the cut jerks
    beam(
        f"cut_heat_{n + 1}",
        p,
        q,
        start_ + face * 0.1,
        stop_ + face * 0.1,
        0.9,
        face,
        EMBER,
        2.4,
        [[p, 0], [p + 0.04, 0.8], [p + 0.14, 0.7], [q, 0]],
    )

for n, t in enumerate((11.32, 11.98, 17.42)):  # sparks fly where the cut meets the ground
    particles(
        f"cut_sparks_{n + 1}",
        t,
        60,
        EMBER,
        cam.at(90, 300, 11),
        3.5,
        gen="glow",
        velocity=[8, 22],
        direction=(run * -0.4 + np.array([0, 0.5, 0]) + cam.right * 0.8).round(3).tolist(),
        spread=28,
        gravity=26,
        drag=0.6,
        size=[0.5, 1.5],
        lifetime=[0.25, 0.7],
        spawn_radius=1.8,
        emit_duration=0.3,
        spin=60,
        scale=((0, (1, 0.07, 1)), (1, (0.25, 0.03, 1))),
    )

# --------------------------------------------------------------------------------------------- 12.6 s: something looks out
# Broken rock floats out of the cut toward the viewer, at many distances.
for n, (x, lift_, out, size, count, s) in enumerate(
    [(120, 2.0, 1.5, (0.5, 1.3), 12, 12.9), (270, 3.5, 3.0, (0.6, 1.9), 14, 13.0), (400, 5.0, 5.0, (0.8, 2.4), 12, 13.1)]
):
    particles(
        f"rocks_{n + 1}",
        s,
        count,
        ROCK,
        bottom(x) + up * lift_ + face * out,
        1.3,
        geometry="shard",
        gen="hide",
        res=256,
        size=list(size),
        lifetime=[3.4, 4.3],
        emit_duration=0.2,
        spawn_radius=[3.0, 5.0, 8.0][n],
        velocity=[0.3, 1.1],
        direction=face.round(3).tolist(),
        spread=50,
        spin=50,
        seed=70 + n,
        opacity=((0, 1), (0.96, 1), (1, 0)),
        scale=((0, 0.01), (0.08, 1, "out_back"), (0.9, 1), (1, 0.01)),
    )
heart = bottom(238)
spot = float((heart - start_) @ along)
V1, V2 = 12.55, 17.62


def centered(w):
    """How far along the cut the middle of the opening has to go, so that the picture shows it at the same place."""
    return min(
        np.linspace(-5, 25, 301), key=lambda k: abs(project(heart + up * w * 0.5 + along * k)[0] - 238)
    )


SPREAD = [(w, centered(w)) for w in np.linspace(0, 22, 45)]


def swirl(name, depth, size, wide, lift, turn, seed, pal, bright, strength, walls=False):
    """A vortex behind the cut. The edge of the opening cuts it off, and it turns without an end. `walls` makes the walls in front
    of it instead, which those of the whole cut cannot be: what is see-through is drawn in the order of its middle."""
    pts = [(V1, 1.0)] + [o for o in SMOOTH if V1 < o[0] < V2]
    top = [WIDE / 2 - WIDE * 0.985 * rise(heart + along * (shift(12) + x)) for x in (wide / 2, -wide / 2)]
    corners = [[-wide / 2, WIDE / 2], [wide / 2, WIDE / 2], [wide / 2, top[0]], [-wide / 2, top[1]]]
    mesh(
        name,
        V1,
        V2,
        {"shape": "quad", "corners": np.round(corners, 3).tolist(), "segments": 8},
        {"generator": "jaws" if walls else "maelstrom", "resolution": 1024},
        pal,
        heart + face * lift,
        cut_turn,
        bright,
        seed=seed,
        window=(depth, (size, round(2 * (WIDE / 2 - min(top)), 3)), "shape") if walls else (depth, size, "opening", (0, 0), turn),
        opacity=keys(V1, V2, [[V1, 0], [13.0, strength * 0.9], [17.4, strength], [V2, 0]]),
        scale=keys(V1, V2, [[t, [1, 1, w / WIDE]] for t, w in pts]),
        move=keys(V1, V2, [[t, [shift(w), 0, -w * 0.5]] for t, w in pts]),
    )


def shift(w):
    return float(np.interp(w, *zip(*SPREAD)))


swirl("maelstrom_back", 13.0, 60.0, 40.0, 0.24, 34, 51, FIRE | {"secondary": "#A00830", "core": "#8A0628"}, 1.4, 0.95)
swirl("maelstrom", 5.0, 34.0, 28.0, 0.28, 62, 53, FIRE | {"secondary": "#B00A2C", "core": "#FF9AA0"}, 2.2, 0.95)
swirl("maelstrom_walls", 2.6, 31.0, 40.0, 0.32, 0, 31, STONE, 2.0, 1.0, walls=True)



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
        w = opened(14.6)
        root = (
            min(
                ((lifted(q, w) - up * 0.7 if edge == "high" else q + up * 0.6) for q in (start_ + along * k for k in np.linspace(0, LONG, 900))),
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
        pts += [(t, up * (w - opened(14.6)) * rise(root)) for t, w in SMOOTH if start < t < 17.3]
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
                [dies - 0.12, 1],
                [end, 0.03, "out_quad"],
            ],
        ),
        move=keys(start, end, [[t, m.T @ p] for t, p in pts]),
    )
    if name.startswith("spike"):
        return
    size = studs(thick * 1.9, depth)
    sprite(
        f"{name}_burns",
        dies - 0.12,
        end,
        "glow",
        size,
        EMBER,
        at,
        2.6,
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


# How the world above the cut has slipped: seconds, studs to the left, studs down, degrees that its horizon is lifted.
# It follows the reference, where the left target jumps with every stroke and the horizon rises when the cut opens wide.
SLIP = [
    (11.30, 0, 0, 0), (11.37, 3.4, 1.2, 0), (11.55, 2.5, 0.9, 0), (11.92, 3.0, 1.1, 0), (12.03, 8.6, 3.3, 0), (12.25, 7.4, 2.8, 0),
    (12.55, 8.4, 2.9, 0.1), (12.85, 11.0, 3.0, 1.5), (13.10, 14.0, 3.0, 3.3), (13.35, 13.4, 2.9, 3.6), (15.4, 14.0, 3.0, 3.6),
    (16.3, 16.0, 3.2, 4.4), (17.34, 16.0, 3.2, 4.4), (17.45, 5.0, 1.6, 1.2), (17.58, 6.0, 2.0, 1.6), (17.76, 3.0, 1.2, 0.8),
    (17.92, 0.6, 0.2, 0.1), (18.04, 0.0, 0.0, 0.0), (18.12, 0, 0, 0),
]  # fmt: skip


def tear():
    """For WorldCut.luau: how the world above the cut is displaced, and where the upper edge of the cut is."""
    side = np.cross(cam.fwd * [1, 0, 1], [0, 1, 0])
    side /= np.linalg.norm(side)
    rows = [[t, *flow(SLIP, t), opened(min(t, O2)) if t >= O1 else 0.05] for t in moments_of(SLIP[0][0], SLIP[-1][0], 60)]

    def vector(v):
        return "Vector3.new(" + ", ".join(f"{x:.4f}" for x in v) + ")"

    return "\n".join(
        (
            "-- Written by make_effect.py; change that file instead.",
            "return {",
            f"\teye = {vector(cam.eye)}, -- the world above the cut turns around this point",
            f"\tright = {vector(side)},",
            f"\tfrom = {vector(start_)}, -- the lower edge of the cut",
            f"\tto = {vector(stop_)},",
            f"\tupFrom = {vector(up * RISE0)}, -- from the lower to the upper edge at both ends, for each stud that it is open",
            f"\tupTo = {vector(up * RISE1)},",
            f"\tkink = {vector([kink[0], FLOOR, kink[2]])}, -- where it meets the ground",
            "\t-- time, how far the world above has slipped to the left and down, degrees that its horizon is lifted, width of the cut",
            "\trows = {",
            *("\t\t{ " + ", ".join(f"{x:.4f}" for x in r) + " }," for r in rows),
            "\t},",
            "}",
            "",
        )
    )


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
        plain(effect), sort_keys=False, width=100000, default_flow_style=None, allow_unicode=True
    )
    (OUT / "world_cut.sfx.yaml").write_text(
        "# Written by make_effect.py; change that file instead.\n" + text, "utf-8", newline="\n"
    )
    (OUT.parent / "Tear.luau").write_text(tear(), "utf-8", newline="\n")
    print(len(layers), "layers")


if __name__ == "__main__":
    main()
