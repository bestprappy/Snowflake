"""Writes effects/fighter_duel.sfx.yaml and its four acts. Change numbers here, then run: python make_effect.py

Studs from the middle of the arena: -Z runs from the fighter to the spearman, +X toward the camera, the floor is y = -3.
The same places are used by FighterDuel.luau, which moves the bodies.
"""
import math
from pathlib import Path

import yaml

OUT = Path(__file__).parent / "effects"
GOLD = {"primary": "#B4AC7C", "secondary": "#F1ECCB", "core": "#FFFFFF", "shadow": "#38341F"}
BLUE = {"primary": "#4F78D0", "secondary": "#C4D8FF", "core": "#FFFFFF", "shadow": "#14224A"}
WHITE = {"primary": "#F3F0E2", "secondary": "#FBFAF2", "core": "#FFFFFF", "shadow": "#B9B49A"}
WARM = {"primary": "#C98A2C", "secondary": "#F2C76A", "core": "#FFF0C4", "shadow": "#4A2C08"}
DUST = {"primary": "#6E6A68", "secondary": "#9C9893", "core": "#C4C0B8", "shadow": "#2C2A2C"}
ROCK = {"primary": "#2B2829", "secondary": "#454142", "core": "#5E595A", "shadow": "#121112"}
SOOT = {"primary": "#0B0A0B", "secondary": "#0E0D0E", "core": "#121011", "shadow": "#070607"}
A, B, C, P = (-1.5, 2.5), (0, -5), (0.5, -12), (0, 0)  # charge spot, pillar, first crater, last stand
S = (0.5, -11)  # the spearman after he gets up
FLOOR = -3.0

acts, layers = {}, []


def act(name):
    global layers
    layers = acts[name] = []


def add(name, kind, **k):
    layers.append({"name": name, "type": kind, **k})


def mesh(name, start, life, geometry, texture, pal, at=(0, 0, 0), rot=(0, 0, 0), bright=2.0, **anim):
    extra = {k: anim.pop(k) for k in ("solid", "copies", "vary", "glow") if k in anim}
    texture = {"resolution": 256, **texture}
    add(name, "mesh", geometry=geometry, texture=texture, timing={"start": start, "lifetime": life}, palette=pal,
        transform={"position": list(at), "rotation": list(rot)}, brightness=bright, animation=anim, **extra)


def ground(name, start, life, gen, width, pal, xz, y=0.05, bright=2.0, res=256, mask="none", turn=0, material=None, **anim):
    tex = dict(resolution=res, mask=mask, **({"material": material} if material else {"generator": gen}))
    mesh(name, start, life, {"shape": "plane", "width": width}, tex, pal, (xz[0], FLOOR + y, xz[1]), (0, turn, 0), bright, **anim)


def sprite(name, start, life, gen, size, pal, at, bright=3.0, res=256, toward=1.0, **anim):
    add(name, "sprite", texture={"generator": gen, "resolution": res}, size=size, palette=pal, brightness=bright,
        toward_camera=toward, timing={"start": start, "lifetime": life}, transform={"position": list(at)}, animation=anim)


def parts(name, start, count, pal, at, gen="spark", bright=3.0, res=64, **k):
    anim = k.pop("animation", {"opacity": [[0, 1], [0.7, 0.9], [1, 0]], "scale": [[0, 1], [1, 0.3]]})
    look = {} if "flipbook" in k else {"texture": {"generator": gen, "resolution": res}}
    add(name, "particles", start=start, count=count, palette=pal, brightness=bright,
        transform={"position": list(at)}, animation=anim, **look, **k)


def smoke(name, start, count, at, size=(3, 6), life=(0.9, 1.6), area=2.0, speed=(1, 4), pal=DUST, opacity=0.5, emit=0.1, **k):
    parts(name, start, count, pal, at, bright=1.0, flipbook={"simulation": "smoke", "frames": 16, "resolution": 128},
          size=list(size), lifetime=list(life), area="disc", spawn_radius=area, velocity=list(speed), spread=80, drag=1.5,
          emit_duration=emit, spin=25,
          animation={"opacity": [[0, 0], [0.12, opacity], [0.5, opacity * 0.6], [1, 0]], "scale": [[0, 0.5], [1, 1.5, "out_quad"]]}, **k)


def light(name, start, life, at, color, rng, bright, opacity=((0, 1), (1, 0))):
    # A PointLight in Studio is far stronger than in `snowflake render`.
    add(name, "light", color=color, range=rng, brightness=round(bright * 0.16, 3), timing={"start": start, "lifetime": life},
        transform={"position": list(at)}, animation={"opacity": [list(o) for o in opacity]})


def shake(name, start, life, strength, turn):
    add(name, "camera_shake", timing={"start": start, "lifetime": life}, strength=strength, rotation=turn, frequency=16,
        range=400, animation={"opacity": [[0, 1], [1, 0, "out_quad"]]})


def sound(name, start, which, volume=0.5, pitch=1.0):
    add(name, "sound", sound=which, start=start, volume=volume, pitch=pitch)


def aim(d):
    """Rotation that points a layer's own +Y along d."""
    n = math.dist(d, (0, 0, 0))
    x, y, z = (v / n for v in d)
    return [round(math.degrees(math.atan2(z, y)), 3), 0, round(math.degrees(-math.asin(max(-1, min(1, x)))), 3)]


HEAD, WAKE = 11.0, 20.0


def comet(name, t, a, b, dur=0.13, wide=1.0, blue=True):
    """A blade of light that flies from a to b in 3D: a hollow head of streaks, a hot core and a wake that lingers."""
    d = [q - p for p, q in zip(a, b)]
    long, turn = math.dist(a, b), aim(d)
    fly = [[0, [0, -HEAD * 0.7, 0]], [1, [0, long - HEAD * 0.9, 0]]]
    fade = [[0, 0.6], [0.1, 1], [0.75, 1], [1, 0]]
    mesh(f"{name}_head", t, dur * 1.25, {"shape": "shell", "radius": 1.5, "top_radius": 0.12, "height": HEAD, "bulge": 0.35, "twist": 40, "segments": 20},
         {"generator": "shockwave", "resolution": 256}, BLUE if blue else GOLD, a, turn, 4.0, move=fly, opacity=fade,
         scale=[[0, [wide, 1, wide]]], spin=[[0, 0], [1, 200]])
    mesh(f"{name}_core", t, dur * 1.25, {"shape": "shell", "radius": 0.55, "top_radius": 0.08, "height": HEAD, "bulge": 0.2, "twist": 0, "segments": 12},
         {"generator": "gradient", "resolution": 64}, GOLD, a, turn, 6.0, move=fly, opacity=fade, scale=[[0, [wide, 0.95, wide]]])
    mesh(f"{name}_wake", t + dur * 0.35, 0.42, {"shape": "shell", "radius": 0.5, "top_radius": 0.06, "height": WAKE, "bulge": 0.75, "twist": 25, "segments": 14},
         {"generator": "shockwave", "resolution": 256}, GOLD, a, turn, 4.5,
         opacity=[[0, 0], [0.12, 1], [0.45, 0.7], [1, 0]],
         scale=[[0, [wide, long / WAKE * 0.6, wide]], [0.15, [wide, long / WAKE, wide]], [1, [wide * 0.35, long / WAKE, wide * 0.35]]])


def impact(name, t, at, size=1.0, blue=False, ring=True):
    sprite(f"{name}_flare", t, 0.17, "flare", 8 * size, BLUE if blue else GOLD, at, 6.0, 256, 2.5,
           opacity=[[0, 1], [0.4, 1], [1, 0]], scale=[[0, 0.4], [0.25, 1.1], [1, 0.75]])
    parts(f"{name}_sparks", t, round(14 * size), GOLD, at, velocity=[10 * size, 26 * size], spread=180, drag=4, gravity=14,
          size=[0.25, 0.7], lifetime=[0.2, 0.55], spawn_radius=0.4, spin=90)
    if ring:
        sprite(f"{name}_ring", t + 0.02, 0.26, "bubble", 4.2 * size, BLUE, at, 2.0, 256, 1.5,
               opacity=[[0, 0.7], [0.5, 0.35], [1, 0]], scale=[[0, 0.3], [1, 1.15, "out_quad"]])


def crater(name, t, life, xz, radius, glow=1.0, force=9):
    """Soot, glowing cracks, and slabs that are thrown up and stay."""
    hide = [[0, 0], [0.01, 0.62], [0.93, 0.62], [1, 0]]
    ground(f"{name}_soot", t, life, "smoke", radius * 3.0, SOOT, xz, 0.05, 0.0, 256, opacity=hide)
    hot = min(0.9, 0.55 / life)
    ground(f"{name}_cracks", t, life, None, radius * 2.2, GOLD, xz, 0.3, 3.2 * glow, 256, "radial", 20,
           material={"layers": [{"generator": "voronoi", "scale": 1.7}, {"generator": "noise", "blend": "mask", "amount": 0.75, "scale": 1.4},
                                 {"generator": "noise", "blend": "distort", "amount": 0.35}]},
           opacity=[[0, 0], [0.01, 1], [hot, 0.75], [min(0.95, hot * 2.4), 0.42], [0.9, 0.3], [1, 0]])
    add(f"{name}_slabs", "simulation", simulation="ground_break", start=t, palette=ROCK, brightness=0.0,
        settings={"radius": radius * 0.72, "pieces": 60, "force": force, "thickness": 0.32, "hole": 0.5, "seconds": 1.2, "fps": 15, "outward": 0.3, "gravity": 60},
        hold=max(0.0, life - 1.2), texture={"generator": "matte", "resolution": 128, "mask": "none"},
        transform={"position": [xz[0], FLOOR + 0.12, xz[1]]})


# ---------------------------------------------------------------------------------------------------------------- stage
act("fd_stage")
floor = {"resolution": 1024, "mask": "none", "material": {"solid": True, "layers": [
    {"generator": "glow"}, {"generator": "noise", "scale": 14, "amount": 0.22}, {"generator": "noise", "scale": 40, "amount": 0.18}]}}
mesh("floor", 0, 12, {"shape": "gear", "radius": 120, "height": 0.4, "teeth": 0, "segments": 64}, floor,
     {"primary": "#4A484B", "secondary": "#5B595B", "core": "#656264", "shadow": "#2C2B34"}, (6, FLOOR - 0.2, -9), bright=0.0, solid=True, opacity=[[0, 1]])
mesh("horizon", 0, 12, {"shape": "gear", "radius": 900, "height": 0.4, "teeth": 0, "segments": 48}, {"generator": "matte", "resolution": 64, "mask": "none"},
     {"primary": "#2A2932", "secondary": "#2A2932", "core": "#2A2932", "shadow": "#2A2932"}, (0, FLOOR - 0.23, 0), bright=0.0, solid=True, opacity=[[0, 1]])
# One shot from the side that creeps in, swings with the fight and pulls back for the beam.
eye = lambda t, d: [t[0] + 0.814 * d, t[1] + 0.342 * d, t[2] - 0.47 * d]
shots = [(0, (0, -0.6, -8), 37), (1.7, (0, -0.6, -7.5), 35), (2.4, (0, 0, -8), 36), (3.0, (0, 0.9, -9), 40), (3.6, (0, 0.2, -8.5), 37),
         (4.3, (0, 0.8, -8), 36), (5.2, (0, -0.6, -7.5), 35), (6.7, (0, -0.8, -7.5), 34), (7.9, (0, -0.6, -8), 38), (8.7, (0, -0.8, -7.5), 35),
         (9.1, (0, -0.7, -7), 33), (9.25, (0, -0.4, -9), 39), (10, (0, -0.8, -10), 39), (12, (0, -0.8, -10), 38)]
add("camera", "camera", timing={"start": 0, "lifetime": 12}, view=[[0, 34], [0.755, 34], [0.768, 41], [0.83, 35, "smooth"], [1, 34]],
    path=[[t / 12, eye(p, d), "smooth"] for t, p, d in shots], look_at=[[t / 12, list(p), "smooth"] for t, p, _ in shots])

# --------------------------------------------------------------------------------- 1.0 to 3.5 s: hits, afterimages, slam
act("fd_combo")
sprite("fist_glint", 1.08, 0.16, "flare", 3.6, BLUE, (0.2, 1.3, -2.6), 5, opacity=[[0, 0], [0.3, 1], [1, 0]], scale=[[0, 0.4], [1, 1.1]])
mesh("jab_arc", 1.1, 0.16, {"shape": "arc", "radius": 2.6, "width": 1.3, "angle": 150, "segments": 24}, {"generator": "slash"}, BLUE,
     (0, 1.1, -2.4), (0, 0, 14), 4, sweep=[[0, 0.1], [1, 0.9]], opacity=[[0, 1], [0.6, 0.9], [1, 0]])
impact("jab", 1.2, (0.3, 0.9, -4.2), 0.75)
impact("cross", 1.4, (0.3, 0.5, -5.0), 0.85)
sprite("cross_blue", 1.3, 0.12, "flare", 4.2, BLUE, (0.3, 0.9, -3.6), 5, scale=[[0, 0.6], [1, 1]], opacity=[[0, 1], [1, 0]])
sound("s_jab", 1.2, "snap", 0.5, 0.8)
sound("s_cross", 1.4, "snap", 0.6, 0.65)
sprite("flash_step", 1.77, 0.2, "glow", 9, BLUE, (-0.5, 1.8, 0), 3, opacity=[[0, 0.3], [0.3, 0.8], [1, 0]], scale=[[0, 0.4], [0.3, 1], [1, 0.8]])
sprite("flash_star", 1.77, 0.2, "flare", 10, GOLD, (-0.5, 1.8, 0), 6, opacity=[[0, 0.4], [0.3, 1], [1, 0]], scale=[[0, 0.3], [0.3, 1], [1, 0.6]])
light("flash_light", 1.77, 0.25, (0, 2, 0), "#F1EABB", 24, 5)
mesh("burst_flame", 1.97, 0.24, {"shape": "shell", "radius": 1.7, "top_radius": 0.35, "height": 6.5, "bulge": 0.4, "twist": 50, "segments": 24}, {"generator": "flames"},
     GOLD, (0, FLOOR, -3), bright=6, copies=3, opacity=[[0, 1], [0.5, 1], [1, 0]], scale=[[0, [0.6, 0.5, 0.6]], [0.4, [1, 1, 1], "out_quad"], [1, [1.2, 1.1, 1.2]]])
light("burst_light", 1.97, 0.3, (0, -1, -3), "#F6F1C8", 30, 7)
# The charge: flames, wisps and dust that whirl around the fighter
mesh("charge_shell", 2.06, 0.42, {"shape": "shell", "radius": 1.6, "top_radius": 1.0, "height": 6, "bulge": 0.5, "twist": 90, "segments": 24}, {"generator": "flames"}, GOLD,
     (A[0], FLOOR, A[1]), bright=4, copies=3, spin=[[0, 0], [1, 160]], opacity=[[0, 0], [0.2, 0.9], [0.7, 0.6], [1, 0]], scale=[[0, 0.8], [1, [1.25, 1, 1.25]]])
for i in range(3):
    mesh(f"charge_lash{i}", 2.08 + i * 0.07, 0.24, {"shape": "lash", "radius": 2.0, "top_radius": 1.4, "height": 4.5, "twist": 220, "width": 0.7, "segments": 22},
         {"generator": "lash"}, GOLD, (A[0], FLOOR + 0.3 * i, A[1]), (0, 120 * i, 0), 5, spin=[[0, 0], [1, 240]], opacity=[[0, 0], [0.25, 1], [1, 0]])
parts("charge_wisps", 2.05, 20, GOLD, (A[0], FLOOR, A[1]), "spark", 4, area="column", spawn_radius=1.6, area_height=5, velocity=[1, 5], spread=30,
      size=[0.2, 0.6], lifetime=[0.25, 0.7], emit_duration=0.35)
smoke("charge_dust", 2.12, 12, (A[0], FLOOR + 0.8, A[1]), (3, 5.5), (0.8, 1.7), 2.2, (1, 4), emit=0.4)
ground("charge_scar", 2.3, 4.5, "smoke", 7, SOOT, A, 0.05, 0.0, opacity=[[0, 0], [0.05, 0.9], [0.8, 0.8], [1, 0]])
ground("charge_scar_hot", 2.3, 4.0, "splinter", 4.6, GOLD, A, 0.1, 4, 128, turn=60, opacity=[[0, 0], [0.05, 1], [0.7, 0.8], [1, 0]])
SP = (0.2, -0.2, -9)
comet("rush1", 2.36, (A[0], -0.6, A[1]), (0.5, 0, -13.5), 0.15, 1.1)
impact("rush1_hit", 2.42, SP, 1.05, True)
comet("rush2", 2.5, (3.5, -0.4, 0), (-2, 0.2, -13), 0.13, 1.0, False)
impact("rush2_hit", 2.55, (0.2, 0.3, -8.6), 0.9)
impact("rush3_hit", 2.65, (-0.4, 1.0, -9.6), 1.15, ring=False)
ground("rush_light", 2.4, 0.42, "glow", 24, GOLD, (0, -8), 0.14, 1.2, 128, opacity=[[0, 0], [0.2, 0.42], [0.7, 0.36], [1, 0]])
light("rush_glow", 2.4, 0.5, (2, 1, -8), "#F1EABB", 30, 4, ((0, 0.6), (0.3, 1), (1, 0)))
for i, (y, turn) in enumerate(((0.2, 0), (1.2, 130), (-1.0, 250))):
    mesh(f"rush_lash{i}", 2.6 + i * 0.05, 0.24, {"shape": "lash", "radius": 3.2, "top_radius": 2.8, "height": 1.4, "twist": 200, "width": 0.8, "segments": 22},
         {"generator": "lash"}, GOLD if i else BLUE, (0, y - 1.5, -9), (8 * i - 8, turn, 0), 5, spin=[[0, 0], [1, 260]], opacity=[[0, 0], [0.25, 1], [1, 0]])
sound("s_rush", 2.38, "lunge", 0.7, 1.1)
sound("s_rush2", 2.55, "swing", 0.7, 0.8)
# The uppercut that launches the spearman
for i in range(2):
    mesh(f"upper_flame{i}", 2.76 + i * 0.04, 0.26, {"shape": "shell", "radius": 2.2 - i * 0.7, "top_radius": 3.0 - i, "height": 8, "bulge": -0.3, "twist": 70, "segments": 24}, {"generator": "flames"},
         GOLD, (0, FLOOR, -9.5), (6, 90 * i, -5), 4 + i * 2, copies=2, spin=[[0, 0], [1, 120]], opacity=[[0, 0.8], [0.4, 1], [1, 0]], scale=[[0, [1, 0.4, 1]], [0.4, [1, 1, 1], "out_quad"], [1, [1.1, 1.25, 1.1]]])
parts("upper_sparks", 2.82, 26, GOLD, (0, FLOOR + 1, -9.5), bright=4, velocity=[8, 22], direction=[0, 1, 0], spread=35, gravity=30, size=[0.2, 0.5], lifetime=[0.4, 0.9], spawn_radius=1.2)
smoke("upper_dust", 2.82, 6, (0, FLOOR + 0.8, -9.5), (3, 5), (0.6, 1.1), 1.5)
parts("ghost_rise", 2.92, 22, GOLD, (-0.6, FLOOR + 0.5, -7.2), bright=4, area="column", spawn_radius=0.7, area_height=6, velocity=[0.5, 3], spread=40, size=[0.15, 0.4], lifetime=[0.3, 0.8], emit_duration=0.2)
parts("air_ghost_sparks", 3.0, 26, GOLD, (0, 4.6, -19), bright=4, area="burst", spawn_radius=2.2, velocity=[1, 4], spread=180, size=[0.12, 0.35], lifetime=[0.4, 1.0], emit_duration=0.35, gravity=3)
# The axe kick and the slam
mesh("axe_arc", 3.33, 0.15, {"shape": "arc", "radius": 4.6, "width": 2.4, "angle": 150, "segments": 28, "height": 0.5}, {"generator": "slash"}, BLUE, (0, 5.4, -16.5), (0, 0, 90), 5,
     sweep=[[0, 0.1], [1, 0.95]], opacity=[[0, 1], [0.6, 1], [1, 0]])
impact("air_hit", 3.38, (0, 5.4, -14.6), 1.1)
parts("slam_streak", 3.38, 10, GOLD, (0.2, 4, -14), "streak", 5, 64, velocity=[30, 48], direction=[0, -1, 0.35], spread=8, size=[0.5, 1.0], lifetime=[0.1, 0.18], tilt=0)
slam = (C[0], FLOOR + 1.2, C[1])
sprite("slam_star", 3.42, 0.2, "flare", 12.1, GOLD, slam, 7, 256, 13, opacity=[[0, 1], [0.45, 1], [1, 0]], scale=[[0, 0.5], [0.2, 1.1], [1, 0.7]])
sprite("slam_glow", 3.42, 0.24, "glow", 13, GOLD, slam, 3, 128, 2, opacity=[[0, 0.9], [1, 0]])
light("slam_light", 3.42, 0.4, (C[0], 0, C[1]), "#F6F1C8", 45, 8)
parts("slam_sparks", 3.43, 46, GOLD, slam, bright=5, velocity=[12, 34], direction=[0, 1, 0], spread=60, gravity=46, size=[0.2, 0.55], lifetime=[0.5, 1.2], floor=FLOOR + 0.1, spawn_radius=1)
smoke("slam_dust", 3.44, 16, (C[0], FLOOR + 1.4, C[1]), (4.5, 8), (0.9, 1.9), 3, (3, 8), opacity=0.6)
ground("slam_wave", 3.43, 0.4, "ring", 26, DUST, C, 0.16, 1.4, opacity=[[0, 0.3], [1, 0]], scale=[[0, 0.1], [1, 1, "out_quad"]])
crater("slam", 3.43, 5.85, C, 5.2)
shake("slam_shake", 3.42, 0.5, 0.9, 1.6)
sound("s_slam", 3.42, "boom", 0.8, 1.1)

# ----------------------------------------------------------------------------------- 3.6 to 6.8 s: whirl, pillar, eruption
act("fd_pillar")
for i, (gen, w, y, turn, pal, br) in enumerate((("swirl", 15, 0.2, 500, GOLD, 3), ("strokes", 13, 0.7, 760, GOLD, 4), ("rapids", 10, 1.3, 900, DUST, 1.6), ("strokes", 9.5, 2.0, -700, BLUE, 3))):
    ground(f"whirl{i}", 3.55 + i * 0.03, 0.42, gen, w, pal, B, y, br, 256, spin=[[0, 0], [1, turn]], opacity=[[0, 0], [0.2, 0.95], [0.6, 0.8], [1, 0]],
           scale=[[0, 0.35], [0.35, 1, "out_quad"], [1, 0.8]])
for i in range(4):
    mesh(f"whirl_lash{i}", 3.58 + i * 0.05, 0.26, {"shape": "lash", "radius": 5.4, "top_radius": 3.6, "height": 1.7, "twist": 170, "width": 0.8, "segments": 22}, {"generator": "lash"},
         GOLD if i % 2 else BLUE, (B[0], FLOOR + 0.2 + 0.25 * i, B[1]), (0, 95 * i, 0), 5, spin=[[0, 0], [1, 330]], opacity=[[0, 0], [0.25, 1], [1, 0]])
smoke("whirl_dust", 3.6, 9, (B[0], FLOOR + 0.6, B[1]), (3, 5), (0.7, 1.4), 5, (1, 3), opacity=0.4)
sound("s_whirl", 3.58, "swing", 0.6, 0.6)
fist = (B[0] + 0.5, 3.4, B[1])
sprite("fist_ring", 3.77, 0.24, "ring", 5.2, BLUE, (B[0], 1.4, B[1]), 4, opacity=[[0, 0], [0.3, 1], [1, 0]], scale=[[0, 1.3], [1, 0.75, "in_quad"]])
sprite("fist_orb", 3.77, 0.24, "bubble", 5.0, BLUE, (B[0], 1.4, B[1]), 1.6, opacity=[[0, 0], [0.3, 0.7], [1, 0]])
sprite("fist_star", 3.88, 0.26, "flare", 12, GOLD, fist, 7, opacity=[[0, 0.3], [0.25, 1], [1, 0]], scale=[[0, 0.3], [0.25, 1], [1, 0.5]])
sprite("fist_halo", 3.88, 0.3, "glow", 9, GOLD, fist, 2.5, 128, opacity=[[0, 0.3], [0.25, 0.9], [1, 0]])
light("fist_light", 3.86, 0.4, fist, "#F1EABB", 26, 4, ((0, 0), (0.3, 1), (1, 0)))
parts("fist_sparks", 3.95, 16, GOLD, fist, bright=4, velocity=[1, 5], spread=180, size=[0.15, 0.4], lifetime=[0.25, 0.6], spawn_radius=0.8, gravity=8)
tube = {"shape": "shell", "height": 46, "segments": 24}
low = (B[0], FLOOR, B[1])
mesh("shaft", 3.95, 0.4, {**tube, "radius": 1.0, "top_radius": 1.6}, {"generator": "streak", "mask": "none"}, GOLD, low, bright=1.4, opacity=[[0, 0], [0.4, 0.22], [1, 0.3]])
sprite("pillar_crescent", 4.16, 0.15, "crescent", 6.5, BLUE, (B[0], 0.8, B[1]), 5, opacity=[[0, 0.5], [0.3, 1], [1, 0]], scale=[[0, 0.7], [1, 1.1]])
mesh("pillar_fall", 4.17, 0.13, {**tube, "radius": 1.5, "top_radius": 2.4}, {"generator": "shockwave"}, BLUE, low, bright=5,
     move=[[0, [0, 42, 0]], [1, [0, 0, 0], "in_quad"]], spin=[[0, 0], [1, 200]], opacity=[[0, 1]])
for i, (r, gen, pal, br, op, life) in enumerate(((0.55, "matte", WHITE, 7, 1.0, 0.24), (1.15, "flames", GOLD, 4, 0.8, 0.3), (1.9, "shockwave", BLUE, 3, 0.75, 0.32), (2.7, "wisp", BLUE, 1.6, 0.5, 0.42))):
    mesh(f"pillar{i}", 4.27, life, {**tube, "radius": r, "top_radius": r * 1.05, "twist": 120 * i}, {"generator": gen, "mask": "none"}, pal, low, bright=br,
         spin=[[0, 0], [1, 260 - 130 * i]], opacity=[[0, op], [0.5, op], [1, 0]], scale=[[0, [1.5, 1, 1.5]], [0.3, [1, 1, 1]], [1, [0.25, 1, 0.25], "in_quad"]])
sprite("pillar_flash", 4.27, 0.18, "flare", 13.4, GOLD, (B[0], FLOOR + 1.5, B[1]), 8, toward=14, opacity=[[0, 1], [0.4, 1], [1, 0]], scale=[[0, 0.6], [0.2, 1.1], [1, 0.7]])
light("pillar_light", 4.25, 0.5, (B[0], 1, B[1]), "#F4F3E2", 55, 9)
ground("pillar_floor", 4.27, 0.4, "glow", 34, GOLD, B, 0.17, 1.4, 128, opacity=[[0, 0.6], [1, 0]])
for i in range(3):
    mesh(f"pillar_petals{i}", 4.28 + 0.02 * i, 0.26, {"shape": "shell", "radius": 1.0, "top_radius": 4.2 - i, "height": 4.5 + i, "bulge": -0.5, "twist": 30, "segments": 24}, {"generator": "flames"},
         GOLD if i else BLUE, low, (0, 70 * i, 0), 5, opacity=[[0, 1], [0.4, 0.9], [1, 0]], scale=[[0, [0.4, 0.3, 0.4]], [0.5, [1, 1, 1], "out_quad"], [1, [1.2, 0.8, 1.2]]])
parts("pillar_sparks", 4.3, 40, GOLD, (B[0], FLOOR + 0.6, B[1]), bright=5, velocity=[12, 32], spread=50, gravity=44, size=[0.2, 0.55], lifetime=[0.4, 1.0], floor=FLOOR + 0.1, spawn_radius=1)
parts("pillar_embers", 4.5, 26, GOLD, low, bright=3, area="column", spawn_radius=0.8, area_height=22, velocity=[0.5, 3], spread=60, size=[0.12, 0.3], lifetime=[0.5, 1.8], emit_duration=0.4, gravity=-1)
mesh("pillar_ghost", 4.52, 0.5, {**tube, "radius": 1.1, "top_radius": 1.3, "twist": 180}, {"generator": "wisp", "mask": "none"}, BLUE, low, bright=1.2, spin=[[0, 0], [1, 120]], opacity=[[0, 0.45], [1, 0]])
smoke("pillar_dust", 4.32, 9, (B[0], FLOOR + 1.2, B[1]), (3.5, 6), (0.7, 1.4), 2.4, (2, 6), opacity=0.5)
crater("pillar_pit", 4.28, 4.95, B, 3.4, 1.0, 11)
shake("pillar_shake", 4.27, 0.5, 1.0, 1.8)
sound("s_pillar", 4.25, "boom", 1.0, 0.85)
smoke("fall_dust", 4.93, 6, (C[0], FLOOR + 0.8, C[1]), (3, 5), (0.6, 1.1), 2)
sound("s_fall", 4.92, "splat", 0.35, 0.7)
# Cracks of light that crawl around the fighter
web = {"layers": [{"generator": "ice_crack", "scale": 1.1}, {"generator": "noise", "blend": "mask", "amount": 0.85, "scale": 1.5}, {"generator": "noise", "blend": "distort", "amount": 0.4}]}
for i, (w, y, turn) in enumerate(((13, 0.1, 14), (11.5, 0.22, -20), (9, 0.36, 26))):
    ground(f"web{i}", 5.0 + 0.05 * i, 0.55, None, w, GOLD if i < 2 else BLUE, P, y, 3.2, 256, "radial", 40 * i, material=web, spin=[[0, 0], [1, turn]],
           opacity=[[0, 0], [0.25, 0.9], [0.45, 0.5], [0.65, 0.95], [1, 0]], scale=[[0, 0.55], [0.3, 1, "out_quad"], [1, 1.04]])
light("web_light", 5.0, 0.6, (0, 0, 0), "#DAD9A8", 26, 2.4, ((0, 0), (0.3, 1), (0.7, 0.7), (1, 0)))
for i in range(2):
    mesh(f"halo_petals{i}", 5.38, 0.22, {"shape": "ring", "radius": 5.6 - i, "width": 3.4, "segments": 48}, {"generator": "flames"}, GOLD, (0, FLOOR + 0.2 + 0.25 * i, 0), (0, 40 * i, 0), 7,
         spin=[[0, 0], [1, 40]], opacity=[[0, 0.6], [0.3, 1], [1, 0]], scale=[[0, 0.5], [0.4, 1, "out_quad"], [1, 1.1]])
sprite("halo_star", 5.46, 0.16, "flare", 7, GOLD, (0, FLOOR + 0.5, 0), 4, opacity=[[0, 0], [0.4, 1], [1, 0]])
# The fighter lights up
for i in range(2):
    mesh(f"aura{i}", 5.52 + 0.04 * i, 0.5, {"shape": "shell", "radius": 1.5 + 0.4 * i, "top_radius": 0.9, "height": 6.6, "bulge": 0.5, "twist": 40, "segments": 24}, {"generator": "flames"}, GOLD, (0, FLOOR, 0), bright=4,
         copies=3, spin=[[0, 0], [1, 90 - 180 * i]], opacity=[[0, 0], [0.2, 0.42], [0.7, 0.28], [1, 0]], scale=[[0, 0.8], [0.3, 1], [1, [1.1, 1.12, 1.1]]])
sprite("aura_star", 5.54, 0.2, "flare", 9, GOLD, (0, 0, 0), 5, opacity=[[0, 0.3], [0.3, 0.9], [1, 0]])
light("aura_light", 5.5, 0.6, (1, 1, 0), "#F1EABB", 22, 3.5, ((0, 0), (0.2, 1), (1, 0.5)))
parts("aura_sparks", 5.55, 30, GOLD, (0, FLOOR, 0), bright=4, area="column", spawn_radius=1.5, area_height=6, velocity=[1, 6], spread=40, size=[0.15, 0.4], lifetime=[0.25, 0.7], emit_duration=0.45)
smoke("aura_smoke", 5.6, 6, (0, 1, 0), (2.5, 4), (0.5, 1), 1.4, (1, 3), pal=WARM, opacity=0.25, emit=0.3)
# It bursts out of the ground
E0 = (0, -2.5)
ground("erupt_glow", 5.97, 0.34, "glow", 26, GOLD, E0, 0.2, 3, 128, opacity=[[0, 0.5], [0.25, 1], [1, 0]], scale=[[0, 0.5], [0.3, 1]])
sprite("erupt_star", 5.97, 0.24, "flare", 11.3, GOLD, (0, FLOOR + 1.2, -1), 6, toward=12, opacity=[[0, 0.6], [0.3, 1], [1, 0]], scale=[[0, 0.5], [0.3, 1], [1, 0.8]])
light("erupt_light", 5.96, 0.55, (0, 0, -2), "#F6F1C8", 50, 7)
for i, (w, y) in enumerate(((24, 0.12), (20, 0.3), (15, 0.5))):
    ground(f"erupt_web{i}", 5.98 + 0.03 * i, 0.75 - 0.08 * i, None, w, GOLD, E0, y, 4.5 - i, 256, "radial", 70 * i + 10, material=web,
           opacity=[[0, 0.6], [0.12, 1], [0.4, 0.6], [1, 0]], scale=[[0, 0.35], [0.25, 1, "out_quad"], [1, 1.03]])
mesh("erupt_ring", 5.98, 0.4, {"shape": "ring", "radius": 15, "width": 6, "segments": 64}, {"generator": "shockwave"}, GOLD, (0, FLOOR + 0.35, E0[1]), bright=2.5, opacity=[[0, 0.35], [1, 0]], scale=[[0, 0.2], [1, 1, "out_quad"]])
parts("erupt_sparks", 6.0, 36, GOLD, (0, FLOOR + 0.3, E0[1]), bright=4, area="disc", spawn_radius=7, velocity=[3, 15], spread=30, gravity=18, size=[0.15, 0.45], lifetime=[0.4, 1.1])
smoke("erupt_smoke", 6.02, 14, (0, FLOOR + 0.8, E0[1]), (4, 7), (0.7, 1.5), 8, (1, 4), opacity=0.4)
ground("erupt_left", 6.2, 0.75, "crack", 20, GOLD, E0, 0.08, 1.6, 256, "radial", 200, material=web, opacity=[[0, 0.6], [0.6, 0.35], [1, 0]])
shake("erupt_shake", 5.97, 0.4, 0.55, 1.0)
sound("s_erupt", 5.97, "boom", 0.6, 1.4)

# ------------------------------------------------------------------------------------- 6.8 to 9.1 s: comets from everywhere
act("fd_storm")
H = (S[0], -0.2, S[1])


def through(angle, near, far, y0=-0.4, y1=0.2):
    """A path through the spearman; at 0 degrees it comes from the fighter, at 90 from the camera."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return (H[0] + s * near, y0, H[2] + c * near), (H[0] - s * far, y1, H[2] - c * far)


DASH = [(6.86, 25, 17, 12), (7.02, 200, 20, 15), (7.12, 150, 17, 17), (7.26, 330, 14, 15),
        (7.92, 62, 15, 14), (8.0, 215, 15, 14), (8.08, 20, 16, 13), (8.15, 120, 15, 14), (8.22, 300, 14, 15), (8.3, 40, 16, 13), (8.38, 165, 14, 16), (8.46, 255, 14, 15)]
for i, (t, angle, near, far) in enumerate(DASH):
    a, b = through(angle, near, far)
    comet(f"dash{i}", t, a, b, 0.12, 1.15 if i > 3 else 1.3, i % 3 != 2)
    impact(f"hit{i}", t + 0.07, (H[0] + 0.6 * math.sin(i * 2.1), H[1] + 0.7 * math.cos(i * 1.7), H[2] + 0.5 * math.sin(i)), 0.95 + 0.12 * (i % 3), i % 2 == 0, i % 3 == 0)
    parts(f"left{i}", t + 0.1, 22, GOLD, (b[0], -0.6, b[2]), bright=4, area="column", spawn_radius=0.9, area_height=3.5, velocity=[0.5, 4], spread=120, drag=2, gravity=5,
          size=[0.15, 0.45], lifetime=[0.4, 1.1], emit_duration=0.3, floor=FLOOR + 0.1)
    if i % 2 == 0:
        sound(f"s_dash{i}", t, "lunge" if i % 4 else "swing", 0.55, 1.2 + 0.05 * i)
light("storm_light0", 6.9, 0.6, (3, 1, S[1]), "#EDEBD0", 28, 3.5, ((0, 0.2), (0.2, 1), (0.6, 0.8), (1, 0)))
light("storm_light", 7.92, 0.75, (3, 1, S[1]), "#F4F2E0", 34, 5, ((0, 0.3), (0.2, 1), (0.85, 0.9), (1, 0)))
smoke("storm_dust", 7.0, 12, (S[0], FLOOR + 0.8, S[1]), (3.5, 6), (0.8, 1.5), 4, (1, 4), opacity=0.3, emit=1.5)
# Gold ground and the sphere of energy
ground("gold_floor", 7.44, 0.95, "glow", 40, WARM, (0, -3), 0.13, 0.9, 128, opacity=[[0, 0], [0.12, 0.4], [0.6, 0.3], [1, 0]])
light("gold_light", 7.44, 0.95, (0, 2.5, -1), "#D9B25A", 48, 2.2, ((0, 0), (0.12, 1), (0.7, 0.75), (1, 0)))
light("gold_light_far", 7.44, 0.95, (1, 1.5, -7), "#D9B25A", 30, 1.0, ((0, 0), (0.12, 1), (0.7, 0.75), (1, 0)))
for i in range(2):
    ground(f"gold_ring{i}", 7.5 + 0.22 * i, 0.55, "ring", 15 + 3 * i, WARM, P, 0.2, 2.2, 256, opacity=[[0, 0], [0.3, 0.7], [1, 0]], scale=[[0, 0.4], [1, 1.1, "out_quad"]])
ground("gold_runes", 7.5, 0.8, "strokes", 13, WARM, P, 0.24, 2.4, 256, spin=[[0, 0], [1, 160]], opacity=[[0, 0], [0.3, 0.7], [0.75, 0.55], [1, 0]])
parts("gold_embers", 7.5, 30, WARM, (0, FLOOR + 0.3, -5), bright=4, area="disc", spawn_radius=16, velocity=[1, 4], spread=60, size=[0.15, 0.4], lifetime=[0.5, 1.2], emit_duration=0.8)
orb = (0, 0.1, 0)
add("orb_energy", "flipbook", simulation="energy", frames=16, resolution=128, size=6.0, palette=BLUE, brightness=2.2, repeats=2, timing={"start": 7.56, "lifetime": 0.42},
    transform={"position": list(orb)}, animation={"opacity": [[0, 0], [0.15, 0.75], [0.7, 0.6], [1, 0]], "scale": [[0, 0.4], [0.15, 1.05, "out_quad"], [1, 0.9]]})
sprite("orb_bubble", 7.55, 0.85, "bubble", 7.0, BLUE, orb, 2.0, opacity=[[0, 0], [0.12, 0.6], [0.75, 0.45], [1, 0]], scale=[[0, 0.3], [0.12, 1.05, "out_quad"], [0.8, 1], [1, 1.2]])
for i, (tilt, turn) in enumerate(((20, 520), (75, -460), (-50, 480))):
    mesh(f"orb_band{i}", 7.57, 0.85, {"shape": "shell", "radius": 2.7, "top_radius": 2.7, "height": 2.6, "bulge": 0.75, "segments": 28}, {"generator": "rapids" if i else "wisp", "mask": "band"}, BLUE if i else DUST, (0, 0.1, 0), (tilt, 40 * i, 0), 4.5,
         move=[[0, [0, -1.3, 0]]], spin=[[0, 0], [1, turn]], opacity=[[0, 0], [0.15, 0.7], [0.75, 0.6], [1, 0]], scale=[[0, 0.4], [0.15, 1, "out_quad"], [0.8, 0.95], [1, 1.35]])
add("orb_absorb", "simulation", simulation="absorb", start=7.55, lifetime=0.7, settings={"radius": 6, "count": 40, "size": 0.28, "turns": 0.9, "seconds": 0.7, "loop": False, "flat": 0.2}, palette=BLUE,
    brightness=4, texture={"generator": "spark", "resolution": 64}, transform={"position": list(orb)})
sprite("orb_break", 8.36, 0.22, "flare", 8, BLUE, orb, 5, opacity=[[0, 0.4], [0.3, 1], [1, 0]])
parts("orb_shards", 8.34, 22, BLUE, orb, "crystal", 3, 64, geometry="shard", velocity=[6, 16], spread=180, drag=2, gravity=14, size=[0.2, 0.55], lifetime=[0.35, 0.8], spawn_radius=2.2)
sound("s_orb", 7.52, "bass", 0.6, 0.7)
# He gathers it in his fist, in the quiet before the beam
palm = (0.4, 0.9, -1.0)
sprite("gather_star", 8.55, 0.24, "flare", 11, GOLD, palm, 7, opacity=[[0, 0.2], [0.35, 1], [1, 0]], scale=[[0, 0.3], [0.35, 1], [1, 0.4]])
add("gather", "simulation", simulation="absorb", start=8.6, lifetime=0.52, settings={"radius": 4.5, "count": 34, "size": 0.22, "turns": 0.7, "seconds": 0.5, "loop": False, "flat": 0.1}, palette=GOLD,
    brightness=5, texture={"generator": "spark", "resolution": 64}, transform={"position": [0.2, 0.2, -0.8]})
sprite("gather_glow", 8.65, 0.5, "glow", 3.6, GOLD, (0.2, 0.2, -1), 3, 128, opacity=[[0, 0], [0.7, 0.35], [1, 0.9]], scale=[[0, 1.4], [1, 0.5]])
sound("s_gather", 8.62, "ping", 0.3, 0.5)

# --------------------------------------------------------------------------------- 9.12 to 12 s: the beam and what it leaves
act("fd_beam")
T = 9.12
muzzle, along = (0, 0, -2.2), (-90, 0, 0)
sprite("beam_white", T, 0.2, "glow", 25, GOLD, (0, 0, -4), 9, 128, 24, opacity=[[0, 1], [0.35, 0.95], [1, 0]], scale=[[0, 0.5], [0.3, 1], [1, 0.8]])
sprite("beam_star", T, 0.34, "flare", 21, GOLD, muzzle, 10, 512, 20, opacity=[[0, 1], [0.4, 1], [1, 0]], scale=[[0, 0.4], [0.2, 1], [1, 0.45]])
sprite("beam_star_blue", T + 0.05, 0.42, "flare", 17, BLUE, muzzle, 6, 256, 14, opacity=[[0, 0.8], [0.4, 0.8], [1, 0]], scale=[[0, 0.6], [1, 0.8]])
light("beam_light", T, 0.8, (2, 1, -5), "#FFFBE6", 60, 6.5, ((0, 1), (0.4, 0.8), (1, 0)))
light("beam_light2", T, 0.8, (3, 1, -22), "#FFFBE6", 60, 6.5, ((0, 1), (0.4, 0.8), (1, 0)))
bar = {"shape": "shell", "height": 60, "segments": 28}
for i, (r, gen, pal, br, op, life, twist) in enumerate(((1.0, "matte", WHITE, 10, 1.0, 0.5, 0), (1.9, "flames", WHITE, 7, 0.95, 0.52, 200), (2.8, "shockwave", GOLD, 5, 0.85, 0.5, 320), (3.8, "wisp", BLUE, 3, 0.7, 0.46, -260), (4.8, "rapids", GOLD, 2, 0.5, 0.4, 140))):
    mesh(f"beam{i}", T, life, {**bar, "radius": r, "top_radius": r * 1.35, "twist": twist}, {"generator": gen, "mask": "none"}, pal, muzzle, along, br, spin=[[0, 0], [1, 420 - 190 * i]],
         opacity=[[0, op], [0.55, op], [1, 0]], scale=[[0, [0.5, 0.35, 0.5]], [0.12, [1.25, 1, 1.25], "out_quad"], [0.5, [0.8, 1, 0.8]], [1, [0.12, 1, 0.12], "in_quad"]])
mesh("beam_thread", T + 0.42, 0.75, {**bar, "radius": 0.09, "top_radius": 0.16}, {"generator": "matte", "mask": "none", "resolution": 128}, WHITE, muzzle, along, 5, opacity=[[0, 1], [0.5, 0.7], [1, 0]], scale=[[0, [1.6, 1, 1.6]], [1, [0.3, 1, 0.3]]])
for i, (z, w, d) in enumerate(((-4, 9, 0.03), (-8, 11, 0.07), (-13, 12, 0.11), (-3, 6.5, 0.16))):
    mesh(f"beam_ring{i}", T + d, 0.4, {"shape": "ring", "radius": w / 2, "width": 1.6, "segments": 48}, {"generator": "shockwave"}, BLUE if i != 1 else GOLD, (0, 0, z), along, 5,
         spin=[[0, 0], [1, 90]], opacity=[[0, 0.9], [0.4, 0.8], [1, 0]], scale=[[0, 0.35], [1, 1.35, "out_quad"]], move=[[0, [0, 0, 0]], [1, [0, 5, 0], "out_quad"]])
ground("beam_floor", T, 0.62, "glow", 92, GOLD, (0, -16), 0.18, 1.6, 128, opacity=[[0, 0.95], [0.45, 0.6], [1, 0]])
parts("beam_sparks", T + 0.05, 60, GOLD, (0, -0.6, -3), "streak", 6, 64, velocity=[25, 70], direction=[0, 0.12, -1], spread=24, drag=1.2, gravity=16, size=[0.3, 0.9], lifetime=[0.3, 0.9], spawn_radius=1.6, emit_duration=0.3, floor=FLOOR + 0.1, tilt=20)
for i, z in enumerate((-5, -14, -23)):
    parts(f"trail_sparks{i}", T + 0.15 + 0.05 * i, 24, GOLD, (0, FLOOR + 1, z), bright=4, area="disc", spawn_radius=5, velocity=[4, 15], spread=60, gravity=15, size=[0.14, 0.42], lifetime=[0.6, 1.7], emit_duration=0.4, floor=FLOOR + 0.1)
    for side in (-1, 1):
        smoke(f"trail_smoke{i}{'ab'[side > 0]}", T + 0.08 + 0.05 * i, 7, (side * 3.4, FLOOR + 1.6, z), (6, 10), (1.2, 2.3), 3.6, (2, 6), opacity=0.5, emit=0.25)
smoke("back_smoke", T + 0.06, 9, (0, FLOOR + 1.6, 3), (5, 9), (1.1, 2.0), 3, (3, 8), opacity=0.55)
for i in range(4):
    mesh(f"wisp{i}", T + 0.25 + 0.08 * i, 0.8, {"shape": "lash", "radius": 4 + 0.6 * i, "top_radius": 3, "height": 4, "twist": 120, "width": 0.6, "segments": 22}, {"generator": "lash"}, ROCK, (0, FLOOR + 1, -5 - 5.5 * i), (0, 80 * i, 20), 0.6,
         spin=[[0, 0], [1, 90]], opacity=[[0, 0], [0.3, 0.55], [1, 0]], move=[[0, [0, 0, 0]], [1, [0, 3, 0]]])
shake("beam_shake", T, 1.0, 1.3, 1.5)
sound("s_beam", T, "boom", 1.6, 0.6)
sound("s_beam2", T + 0.04, "bass", 1.2, 0.5)
# The scorched trail
burnt = {"layers": [{"generator": "lava", "scale": 3.0}, {"generator": "noise", "blend": "mask", "amount": 0.92, "scale": 1.8}, {"generator": "noise", "blend": "distort", "amount": 0.5}]}
for i in range(6):
    z, w = -3.5 - 4.6 * i, 5.4 + 0.95 * i
    ground(f"scorch{i}", T + 0.05, 12.03 - T - 0.05, "smoke", w * 1.6, SOOT, (0.15 * (-1) ** i, z), 0.05 + 0.012 * i, 0.0, 256, turn=65 * i, opacity=[[0, 0], [0.03, 0.7], [1, 0.7]])
    ground(f"scorch_hot{i}", T + 0.05, 12.03 - T - 0.05, None, w * 1.25, GOLD, (0, z), 0.34 + 0.012 * i, 2.8, 256, "radial", 47 * i, material=burnt,
           opacity=[[0, 0], [0.03, 1], [0.25, 0.4], [0.45, 0.5], [0.65, 0.34], [0.8, 0.42], [1, 0.2]])
for i, z in enumerate((-8, -17, -25)):
    add(f"trail_slabs{i}", "simulation", simulation="ground_break", start=T + 0.05 + 0.03 * i, palette=ROCK, brightness=0.0, hold=1.4,
        settings={"radius": 2.6 + 0.35 * i, "pieces": 70, "force": 10, "thickness": 0.32, "hole": 0.4, "seconds": 1.4, "fps": 15, "outward": 0.5, "gravity": 60, "seed": i}, texture={"generator": "matte", "resolution": 128, "mask": "none"},
        transform={"position": [0, FLOOR + 0.14, z]})
# The spearman turns to light
END = (0.6, -20)
parts("dissolve", 10.55, 60, GOLD, (END[0], FLOOR + 0.1, END[1]), bright=5, area="disc", spawn_radius=2.2, velocity=[1.5, 6], spread=25, size=[0.16, 0.5], lifetime=[0.5, 1.1], emit_duration=0.75, gravity=-2)
sprite("dissolve_glow", 10.55, 0.9, "glow", 8, GOLD, (END[0], FLOOR + 1, END[1]), 1.6, 128, opacity=[[0, 0], [0.4, 0.55], [1, 0]])
light("dissolve_light", 10.55, 1.0, (END[0], 0, END[1]), "#F1EABB", 18, 2.5, ((0, 0), (0.4, 1), (1, 0)))
sound("s_dissolve", 10.6, "ping", 0.2, 0.35)

# --------------------------------------------------------------------------------------------------------------- write it
OUT.mkdir(exist_ok=True)


def write(name, seconds, rows, **extra):
    head = "# Written by make_effect.py; change that file instead.\n"
    data = dict(version=1, name=name, target="roblox", seed=31, duration=seconds, palette=GOLD, **extra, layers=rows)
    (OUT / f"{name}.sfx.yaml").write_text(head + yaml.safe_dump(data, sort_keys=False, default_flow_style=None, width=150), "utf-8")


for name, rows in acts.items():
    write(name, 12.05, rows)
    print(name, len(rows))
write("fighter_duel", 12.05, [{"name": n, "type": "effect", "effect": n} for n in acts],
      description="A duel: hits, afterimages, a pillar, a storm of comets and one white-hot beam", preview={"camera": "side"})
rows = ",\n".join("\t{ " + ", ".join(f"{v:.3f}" for v in (t, *a, *b)) + " }" for t, angle, near, far in DASH for a, b in [through(angle, near, far)])
(Path(__file__).parent / "Dashes.luau").write_text(
    "-- Written by make_effect.py: when each comet flies (s), from where and to where (studs).\nreturn {\n" + rows + ",\n}\n", "utf-8")
