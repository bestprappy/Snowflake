"""Writes the template `torn_portal`: python make_effect.py

Every time, place and color of the effect is here; never edit the template by hand. The shapes follow the offline test that the
owner approved (docs/research/torn-portal on the branch claude/project-thread-5dvwd2), with fewer triangles.
"""

import math
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "src/snowflake_vfx/templates/torn_portal.sfx.yaml"

SIZE = 1.5  # the test had small figures; this makes the portal as tall next to a real character as it was next to them
PLACE = np.array([1.8, -3.0, -10.0])  # the foot of the portal, from the caster; it faces back to the caster
SEAM = 0.5  # the portal opens from this x and is sewn shut there
TARGET = np.array([6.45, 0.0, 2.1])  # the feet of whoever is grabbed, from the foot of the portal
LENGTH = 7.6
rng = np.random.default_rng(11)

# Moments: [seconds, value, easing]
WIDE = [(0, .02), (.32, .03), (.48, .30, "out_quad"), (.60, .24, "smooth"), (.86, 1.07, "out_quad"), (1.08, 1, "smooth"), (5.75, 1),
        (6.0, .74, "smooth"), (6.12, .78), (6.38, .42, "smooth"), (6.5, .46), (6.82, .035, "in_quad"), (7.4, .02)]
TALL = [(0, 0), (.30, 1, "out_quad"), (7.0, 1), (7.32, 0.02, "in_quad"), (7.4, 0)]
DEEP = [(0, .15), (.45, .25), (.95, 1, "out_back"), (6.1, 1), (6.85, .25, "in_quad"), (7.4, .15)]
GRAB, LET_GO = 2.3, 4.35
SEW = 4.85

ROCK = {"primary": "#8A2BE8", "secondary": "#C27BFF", "core": "#FFF4FF", "shadow": "#170639"}
NIGHT = {"primary": "#6A1EDC", "secondary": "#A040FF", "core": "#FBF4FF", "shadow": "#030109"}
VIOLET = {"primary": "#6420E0", "secondary": "#6A24E8", "core": "#7A32F0", "shadow": "#4A14B8"}
SLAB = {"primary": "#8F84B4", "secondary": "#A79CCC", "core": "#C6BCE4", "shadow": "#857AAA"}
STAR = {"primary": "#C9A0FF", "secondary": "#EBDDFF", "core": "#FFFFFF", "shadow": "#8A48F0"}
WALLS = {"primary": "#3A1280", "secondary": "#8A30EC", "core": "#C080FF", "shadow": "#07020F"}
THREAD = {"primary": "#C58CFF", "secondary": "#E6CCFF", "core": "#FFFFFF", "shadow": "#8A3CF0"}


def r(x, digits=3):
    return [r(i, digits) for i in x] if np.ndim(x) else round(float(x), digits)


def value(keys, t):
    from snowflake_vfx import curves

    return curves.evaluate([(max(k[0], 0) / LENGTH, *k[1:]) for k in keys], t / LENGTH)


def track(start, life, make, extra=()):
    """Samples a function of the effect's time, as keyframes of one layer, and leaves out what lies on straight lines."""
    ts = np.unique(np.r_[np.linspace(start, start + life, 97), [t for t in extra if start < t < start + life]])
    vs = np.array([np.atleast_1d(make(t)) for t in ts], float)
    keep, last = [0], 0
    for i in range(2, len(ts)):
        f = ((ts[last + 1:i] - ts[last]) / (ts[i] - ts[last]))[:, None]
        if np.abs(vs[last] + (vs[i] - vs[last]) * f - vs[last + 1:i]).max() > 0.012:
            last = i - 1
            keep.append(last)
    keep.append(len(ts) - 1)
    return [[r((ts[i] - start) / life, 4), r(vs[i]) if vs.shape[1] > 1 else r(vs[i, 0])] for i in keep]


def jag(points, n, amount):
    points = np.array(points, float)
    s = np.linspace(0, len(points) - 1, n)
    i = np.minimum(s.astype(int), len(points) - 2)
    out = points[i] + (points[i + 1] - points[i]) * (s - i)[:, None]
    out[1:-1] += rng.normal(0, amount, (n - 2, 3))
    return out


LEFT = jag([(-1.3, 0, 0), (-1.6, 1.5, 0), (-2.6, 2.7, .1), (-1.3, 3.4, .1), (-.8, 4.4, 0), (-.95, 5.3, 0), (.2, 6.3, .1), (1.7, 7.5, 0)], 22, .08)
RIGHT = jag([(.6, 0, 0), (.8, 1.4, 0), (2.0, 2.2, .1), (1.75, 3.5, .15), (2.7, 4.3, .1), (2.85, 5.4, 0), (2.3, 6.7, 0), (1.7, 7.5, 0)], 22, .08)
FROM_SEAM = np.array([SEAM, 0, 0])
layers = []


def mesh(name, geometry, texture, start, life, place, brightness=1.5, **more):
    animation = more.pop("animation", {})
    layer = {"name": name, "type": "mesh", "geometry": geometry, "texture": texture, "timing": {"start": r(start), "lifetime": r(life)},
             "transform": {"position": r(place), **({"rotation": r(more.pop("rotation"))} if "rotation" in more else {})},
             "animation": animation, "brightness": brightness, **more}
    layers.append(layer)


def strand(path, radius, sides, rough=.15):
    return {"path": r(path), "radius": r(radius), "sides": sides, "rough": rough}


def on_rim(point):
    """Where a point of the open rim is at a time, from the foot of the portal."""
    return lambda t: np.array([SEAM + (point[0] - SEAM) * value(WIDE, t), point[1] * value(TALL, t), point[2] * value(DEEP, t)])


STREAKS = {"generator": "fibers", "resolution": 256, "seed": 5}


# --- The night inside, far to near ---
OPENING = np.concatenate([LEFT, RIGHT[-2::-1]]) - FROM_SEAM
flat = {"shape": "polygon", "outline": r(np.stack([OPENING[:, 0], -OPENING[:, 1]], 1))}
life = 7.35


def opens(t):
    return [value(WIDE, t), 1, max(value(TALL, t), .001)]


def night(name, generator, depth, size, drift, lift, seed, resolution, scale, brightness, tint=None, **more):
    look = {"resolution": resolution, "mask": "none", "seed": seed, "scale": scale,
            "material": {"layers": [{"generator": generator}], "metalness": 1, "roughness": 0}}  # stays black in the sun
    mesh(name, flat, look, 0, life, PLACE + FROM_SEAM + [0, 0, lift], brightness, rotation=[90, 0, 0], palette=NIGHT,
         window={"depth": depth, "size": size, "drift": list(drift)}, animation={"opacity": [[0, 1]], "scale": track(0, life, opens)},
         **({"color": tint} if tint else {}), **more)


night("night_far", "starfield", 16, 22, (.10, .04), 0, 3, 256, 1.0, 1.5, solid=True)
night("night_middle", "cloudbank", 6, 12, (-.16, .10), .03, 8, 256, 1.0, 1.7)
night("night_near", "cloudbank", 1.8, 9, (.24, .13), .06, 8, 256, 1.0, 1.2, "#B49AE0")
mesh("night_edge", {**flat, "width": .5}, {"generator": "gradient", "resolution": 32, "mask": "none"}, 0, life, PLACE + FROM_SEAM + [0, 0, .09],
     1.2, rotation=[90, 0, 0], palette=VIOLET, animation={"opacity": [[0, .9]], "scale": track(0, life, opens)})

# --- The rim and its horns ---
taper = (.35 + .65 * np.sin(np.linspace(.25, math.pi - .12, 22))) * (1 + .25 * np.sin(np.arange(22) * 1.7))
strands = []
for i, side in enumerate((LEFT, RIGHT)):
    strands.append(strand(side - FROM_SEAM + [0, 0, .12], .36 * taper, 14))
    strands.append(strand(side - FROM_SEAM + rng.normal(0, .10, side.shape) + [[-.24, .24][i], 0, .32], .13 * taper, 5))
mesh("rim", {"shape": "tube", "strands": strands}, STREAKS, 0, life, PLACE + FROM_SEAM, 2.2, solid=True, palette=ROCK, animation={
    "opacity": [[0, 1]], "scale": track(0, life, lambda t: [value(WIDE, t), max(value(TALL, t), .001), value(DEEP, t)])})

HORNS = [(0, 8, (-.8, .8, .7), 1.6, .26), (0, 12, (-.55, 1, .5), 2.7, .30), (0, 13, (-1, .75, .9), 1.7, .2), (0, 16, (-.35, 1, .6), 1.9, .24),
         (0, 18, (-1, .1, .7), 1.5, .17), (0, 5, (-1, .2, 1.), 1.2, .16), (0, 1, (-1, .1, .9), .9, .14), (1, 12, (-.1, 1, .8), 2.3, .28),
         (1, 13, (1, .15, .9), 1.7, .2), (1, 16, (1, .5, .6), 1.3, .16), (1, 7, (.6, -.5, 1.), 1.1, .16), (1, 2, (1, .1, 1.), 1.1, .13),
         (1, 18, (.9, .8, .4), 1.2, .14)]
for j, (side, i, way, long, thick) in enumerate(HORNS):
    base = (LEFT, RIGHT)[side][i] + [0, 0, .12]
    s = np.linspace(0, 1, 6)[:, None]
    way = np.array(way, float) / np.linalg.norm(way)
    path = way * long * s + rng.uniform(-.5, .5, 3) * s**2 * long * .35 + rng.normal(0, .04, (6, 3)) * s * (1 - s) * 4
    start, end = .62 + .045 * j, 6.75
    grow = [(start, 0), (start + .38, 1, "out_back"), (5.7 + .03 * j, 1), (6.55, 0, "in_quad"), (LENGTH, 0)]
    mesh(f"horn_{j + 1}", {"shape": "tube", "strands": [strand(path, thick * (1 - np.linspace(0, 1, 6))**.8, 6)]}, STREAKS, start,
         end - start, PLACE, 2.2, solid=True, palette=ROCK, animation={"opacity": [[0, 1]], "move": track(start, end - start, on_rim(base)),
                                                         "scale": track(start, end - start, lambda t, g=grow: max(value(g, t), .001))})

# --- The spikes that grab, in eight groups ---
COUNT, GROUPS = 40, 8
tip = TARGET + [-.65, 0, .3]
spikes = []
for i in range(COUNT):
    a = RIGHT[4 + int(i / COUNT * 9)] + rng.normal(0, .12, 3)
    e = tip + [0, rng.uniform(1.0, 3.4), 0] + rng.normal(0, .30, 3)
    f = np.linspace(0, 1, 5)[:, None]
    path = a + (e - a) * f * rng.uniform(.62, 1.05) + rng.normal(0, .16, 3) * np.sin(np.pi * f)
    spikes.append((path, rng.uniform(.07, .19) * np.array([.6, 1, .85, .5, 0])))
for k in range(GROUPS):
    members = spikes[k * COUNT // GROUPS:(k + 1) * COUNT // GROUPS]
    base = np.mean([p[0] for p, _ in members], 0)
    way = np.mean([p[-1] for p, _ in members], 0) - base
    way /= np.linalg.norm(way)
    yaw, up = math.atan2(-way[2], way[0]), math.asin(way[1])
    cy, sy, cz, sz = math.cos(yaw), math.sin(yaw), math.cos(up), math.sin(up)
    turn = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    start = GRAB + [0, .05, .02, .09, .03, .12, .07, .15][k]
    end = LET_GO + .5 + .03 * k
    reach = [(start, 0), (start + .13, 1.05, "out_expo"), (start + .22, 1, "smooth"),
             *((round(start + .22 + .22 * n, 3), 1 + (.025 if n % 2 else -.02), "smooth") for n in range(1, 8)), (LET_GO + .03 * k, 1),
             (end, 0, "in_quad"), (LENGTH, 0)]
    mesh(f"spikes_{k + 1}", {"shape": "tube", "strands": [strand((p - base) @ turn, w, 4, .1) for p, w in members]}, STREAKS, start, end - start,
         PLACE + base, 3.4, rotation=[0, math.degrees(yaw), math.degrees(up)], solid=True, palette=ROCK, animation={
             "opacity": [[0, 1]], "scale": track(start, end - start, lambda t, g=reach: [max(value(g, t), .001), 1, 1], [k[0] for k in reach])})

# --- The thread that sews it shut ---
STITCHES = 9
heights = np.linspace(.75, 6.85, STITCHES + 1)


def across(side, y):
    return np.array([np.interp(y, side[:, 1], side[:, c]) for c in range(3)])


for k in range(STITCHES):
    sides = (LEFT, RIGHT) if k % 2 == 0 else (RIGHT, LEFT)
    a, b = across(sides[0], heights[k]), across(sides[1], heights[k + 1])
    f = np.linspace(0, 1, 6)[:, None]
    # Pulled straight, but in front of the rim, and through it at both ends.
    path = (b - a) * f + np.array([0, 0, 1.0]) * (.62 * np.sin(np.pi * np.clip(f, .0, 1)) ** .45)
    start, end = SEW + .09 * k, 7.35
    grow = [(start, 0), (start + .12, 1, "out_quad"), (LENGTH, 1)]
    mesh(f"stitch_{k + 1}", {"shape": "tube", "strands": [strand(path, [.05, .085, .085, .085, .085, .05], 5, .1)]},
         {"generator": "fibers", "resolution": 64, "seed": 5}, start, end - start, PLACE, 2.4, solid=True, palette=THREAD, animation={
             "opacity": [[0, 1]], "move": track(start, end - start, on_rim(a)),
             "scale": track(start, end - start, lambda t, g=grow: [max(value(g, t), .001) * value(WIDE, t), max(value(TALL, t), .001) * value(g, t) + .001,
                                                           max(value(g, t), .001) * (.35 + .65 * value(DEEP, t))])})

# --- The broken floor ---
PIT = np.array([(-1.5, .35), (.6, -.35), (3.0, -.55), (4.9, .9), (3.4, 1.7), (2.0, 3.1), (.3, 1.7)])
middle = (PIT.min(0) + PIT.max(0)) / 2
HOLE = PLACE + [middle[0], 0, middle[1]]
corners = []
for a, b in zip(PIT, np.roll(PIT, -1, 0)):
    side = np.array([-(b - a)[1], (b - a)[0]]) / np.linalg.norm(b - a)
    corners += [a, *(a + (b - a) * f + side * rng.uniform(-.10, .10) for f in (.36, .7))]
hole = {"shape": "polygon", "outline": r(np.array(corners) - middle)}
BREAK = .5
pit = [(BREAK, .02), (BREAK + .16, .5, "out_quad"), (BREAK + .24, .46), (BREAK + .5, 1.03, "out_quad"), (BREAK + .62, 1), (6.2, 1), (7.05, .02, "smooth"),
       (LENGTH, 0)]
pit_life = 7.1 - BREAK
broken = track(BREAK, pit_life, lambda t: value(pit, t))


def floor(name, geometry, texture, lift, brightness, palette, opacity=1.0, **more):
    mesh(name, geometry, texture, BREAK, pit_life, HOLE + [0, lift, 0], brightness, palette=palette,
         animation={"opacity": [[0, opacity]], "scale": broken}, **more)


mesh("floor_light", {"shape": "plane", "width": 19, "height": 16}, {"generator": "glow", "resolution": 64}, .1, 7.2, PLACE + [.8, .015, 1.2], 1.0,
     palette=VIOLET, animation={"opacity": track(.1, 7.2, lambda t: .16 * min(1, value(WIDE, t) + .25) * min(1, 4 * (7.3 - t)))})
DARK = {"layers": [{"generator": "noise"}], "metalness": 1, "roughness": 0}
floor("pit_bottom", hole, {"resolution": 64, "mask": "none", "scale": 1.0, "seed": 4, "material": DARK}, .03, 1.7,
      {"primary": "#5A18C8", "secondary": "#9A48FF", "core": "#C48CFF", "shadow": "#1C0748"}, solid=True, window={"depth": 3.2, "hold": "shape", "size": 9})
# One picture at the foot of the walls and one at the foot of the slab give both edges their exact place from every side.
floor("pit_walls", hole, {"resolution": 512, "mask": "outside", "seed": 4, "material": {**DARK, "layers": [{"generator": "shaft"}]}}, .037, 1.6, WALLS,
      window={"depth": 3.2, "hold": "shape", "size": 28})
floor("pit_slab", hole, {"resolution": 128, "mask": "outside", "scale": 6.0, "seed": 4, "material": {"layers": [{"generator": "noise"}], "solid": True}}, .044, 1.5, SLAB,
      window={"depth": .3, "hold": "shape", "size": 9})
floor("pit_edge", {**hole, "width": .05}, {"generator": "gradient", "resolution": 32, "mask": "none"}, .07, 2.2,
      {"primary": "#E9D6FF", "secondary": "#F4E8FF", "core": "#FFFFFF", "shadow": "#CFA8FF"})

cracks = []


def crack(p, angle, wide, steps):
    points, a = [p], angle
    for _ in range(steps):
        a = a + rng.normal(0, .55)
        a = angle + np.clip(a - angle, -1.1, 1.1)
        points.append(points[-1] + np.array([math.cos(a), math.sin(a)]) * rng.uniform(.35, .85))
        if rng.random() < .24 and wide > .03 and len(points) < steps:
            crack(points[-1], a + rng.choice([-1, 1]) * rng.uniform(.5, 1.1), wide * .6, max(3, steps // 2))
    points = np.array(points)
    cracks.append({"path": r(np.insert(points, 1, 0, 1)), "radius": r(wide * np.linspace(1, 0, len(points)))})


for i in range(15):
    a = i / 15 * 2 * math.pi + rng.uniform(-.15, .15)
    # The nearest corner in that direction is close enough to the edge of the pit.
    local = np.array(corners) - middle
    crack(local[np.argmax(local @ [math.cos(a), math.sin(a)] / np.linalg.norm(local, axis=1))] * .97, a, rng.uniform(.045, .085), int(rng.integers(6, 11)))
crack_life = 7.3 - BREAK
mesh("cracks", {"shape": "strip", "strands": cracks}, {"generator": "gradient", "resolution": 32, "mask": "none"}, BREAK, crack_life, HOLE + [0, .024, 0], 2.0,
     palette={"primary": "#7A22E6", "secondary": "#9A40FF", "core": "#C080FF", "shadow": "#4A12A8"}, animation={
         "opacity": track(BREAK, crack_life, lambda t: (.8 + .2 * math.sin(t * 5)) * min(1, max(0, 7.3 - t) / .9)),
         "scale": track(BREAK, crack_life, lambda t: max(.02, 1 - (1 - min(1, (t - BREAK) / .7)) ** 3))})

# --- Light, stars and dust ---
layers += [
    {"name": "opening_flash", "type": "sprite", "texture": {"generator": "flare", "resolution": 128}, "size": 9, "palette": STAR,
     "timing": {"start": .3, "lifetime": .32}, "transform": {"position": r(PLACE + [.6, 3.6, .8])}, "brightness": 2,
     "animation": {"opacity": [[0, 0], [.2, .9], [.5, .8], [.8, 0]], "scale": [[0, .3], [.3, 1, "out_quad"], [1, .35, "in_quad"]]}},
    {"name": "closing_flash", "type": "sprite", "texture": {"generator": "flare", "resolution": 128}, "size": 7, "palette": STAR,
     "timing": {"start": 6.76, "lifetime": .5}, "transform": {"position": r(PLACE + [.5, 3.6, .8])}, "brightness": 2,
     "animation": {"opacity": [[0, 0], [.16, .9], [.45, .8], [.75, 0]], "scale": [[0, .4], [.25, 1, "out_quad"], [1, .3]]}},
    {"name": "stars", "type": "particles", "count": 9, "geometry": "sprite", "texture": {"generator": "spark", "resolution": 64}, "palette": STAR,
     "transform": {"position": r(PLACE + [.6, 4.6, .8])}, "spawn_radius": 5, "velocity": [.05, .3], "size": [.5, 1.5], "spin": 0, "tilt": 0,
     "start": .7, "emit_duration": 4.2, "lifetime": [1.2, 2.2], "animation": {"opacity": [[0, 0], [.3, 1], [.5, .55], [.7, 1], [1, 0]]}, "brightness": 2},
    {"name": "dust", "type": "particles", "count": 34, "geometry": "sprite", "texture": {"generator": "spark", "resolution": 64}, "palette": STAR,
     "transform": {"position": r(PLACE + [1, 3.4, 1])}, "spawn_radius": 5.5, "velocity": [.1, .5], "size": [.12, .34], "spin": 0, "tilt": 0,
     "start": .5, "emit_duration": 4.4, "lifetime": [1.4, 2.4], "animation": {"opacity": [[0, 0], [.3, 1], [1, 0]]}},
    {"name": "purple_light", "type": "light", "color": "#E2BCE6", "range": 17, "brightness": 7, "timing": {"start": .1, "lifetime": 7.3},
     "transform": {"position": r(PLACE + [1.0, 3.4, 2.4])},
     "animation": {"opacity": track(.1, 7.3, lambda t: min(1.0, .2 + .8 * value(WIDE, t)) * min(1, max(0, 7.4 - t) / .35))}},
]

def enlarged(layer):
    """Everything grows around the foot of the portal."""
    from pydantic import TypeAdapter

    from snowflake_vfx.project import scaled
    from snowflake_vfx.spec import Layer

    foot = PLACE - PLACE / SIZE
    at = layer["transform"]
    at["position"] = [float(c) for c in np.array(at["position"]) - foot]
    big = scaled(TypeAdapter(Layer).validate_python(layer), SIZE)

    def tidy(v):
        return {k: tidy(x) for k, x in v.items()} if isinstance(v, dict) else [tidy(x) for x in v] if isinstance(v, (list, tuple)) else (
            round(v, 4) if isinstance(v, float) else v)

    return {"name": big.name, "type": big.type, **tidy(big.model_dump(exclude_defaults=True, exclude={"name", "type"}))}


EFFECT = {
    "version": 1, "name": "torn_portal",
    "description": "A thick torn gate into the night breaks the floor, grabs a target with spikes and is sewn shut",
    "tags": ["portal", "dark", "summon", "purple"], "target": "roblox", "seed": 11, "duration": LENGTH, "palette": ROCK,
    "preview": {"target": r(PLACE + TARGET * SIZE), "arm": [[0, 0], [.05, .45, "smooth"], [.85, .45], [.95, 0, "smooth"]]},
    "layers": [enlarged(layer) for layer in layers],
}


class Flow(yaml.SafeDumper):
    pass


if __name__ == "__main__":
    head = {k: v for k, v in EFFECT.items() if k != "layers"}
    lines = ["# Written by examples/torn_portal/make_effect.py; change that file instead."]
    lines += [f"{k}: {yaml.dump(v, default_flow_style=True, width=1e9, sort_keys=False).removesuffix(chr(10)).removesuffix(chr(10) + '...')}"
              for k, v in head.items()]
    lines.append("layers:")
    lines += ["  - " + yaml.dump(layer, default_flow_style=True, width=1e9, sort_keys=False).strip() for layer in EFFECT["layers"]]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(layers)} layers, {OUT.stat().st_size // 1024} KiB")
