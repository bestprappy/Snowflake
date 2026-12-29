"""Offline, deterministic short briefs. Produce normal editable effects, never runtime-only layers."""

import re

from .diagnostics import SnowflakeError

SUBJECTS = {
    "gravity": ("black hole", "blackhole", "singularity", "หลุมดำ", "หลุมดํา"),
    "frost": ("frost", "ice", "snowstorm", "น้ำแข็ง", "หิมะ"),
    "flame": ("fire", "flame", "inferno", "ไฟระเบิด", "เปลวไฟ"),
    "cut": ("slash", "sword", "sky cut", "split the sky", "ฟันดาบ", "คมดาบ", "ฟ้าขาด", "ฟันท้องฟ้า"),
}
COLORS = {
    "gravity": ("#6633CF", "#BC86FF", "#FFF0DA", "#040212"),
    "frost": ("#1674C3", "#52D4FF", "#EEFFFF", "#031C38"),
    "flame": ("#DE3811", "#FF9B23", "#FFF2A5", "#350617"),
    "cut": ("#2352A7", "#57FFF2", "#FAFFFF", "#07142C"),
}


def plan(name: str, prompt: str, *, draft: bool = False) -> dict:
    text = " ".join(prompt.casefold().split())

    def asks(*keys):
        return any(re.search(r"\b" + k + r"\b", text) if k.isascii() else k in text for k in keys)

    subject = next((s for s, words in SUBJECTS.items() if asks(*words)), None)
    if not subject:
        raise SnowflakeError.make("SF005", "Choose a black hole, ice, fire or sword slash for this scene.")
    sky_cut = subject == "cut" and asks("sky", "ท้องฟ้า", "ฟ้าขาด")
    primary, secondary, core, shadow = COLORS[subject]
    if sky_cut:
        primary, secondary, core, shadow = "#551F95", "#F94A39", "#FFF3CA", "#090319"
    for words, pair in [
        (("gold", "golden", "สีทอง"), ("#D36C16", "#FFCC56")),
        (("blue", "สีน้ำเงิน", "สีฟ้า"), ("#205DEB", "#66E7FF")),
        (("red", "สีแดง"), ("#AC1236", "#FF6242")),
        (("purple", "violet", "สีม่วง"), ("#6434D6", "#D086FF")),
    ]:
        if asks(*words):
            primary, secondary = pair
            break
    gravity = subject == "gravity"
    duration = 5 if gravity else 3
    if asks("fast", "quick", "รวดเร็ว"):
        duration *= 0.75
    elif asks("slow", "slowly", "ช้า"):
        duration *= 1.35
    size = 1.23 if asks("giant", "massive", "ยักษ์") else 1
    center = [0, 6 if gravity or sky_cut else 2, 2]
    layers = []

    def add(label, kind, start, end, **data):
        layers.append(
            dict(
                name=label,
                type=kind,
                timing={"start": duration * start, "lifetime": round(duration * (end - start), 5)},
                **data,
            )
        )

    def tex(gen, resolution=256):
        return {"generator": gen, "resolution": resolution}

    fade = [[0, 0], [0.13, 1], [0.85, 1], [1, 0]]
    envelope = [[0, 0.03], [0.32, 0.84, "out_quad"], [0.74, 1, "smooth"], [0.91, 0.06, "in_quad"], [1, 0.01]]
    far = (24 if gravity else 18) * size
    add(
        "orbit",
        "camera",
        0,
        1,
        path=[
            [0, [4, 2, -14]],
            [0.49, [-4, 3, -far], "smooth"],
            [0.79, [-6, 1.8, -far * 0.88], "smooth"],
            [1, [0, 2, -far], "out_quad"],
        ],
        look_at=[[0, [0, 1, 0]], [0.39, [0, center[1] * 0.65, 1], "smooth"], [1, [0, 1, 0], "smooth"]],
        view=[[0, 44], [0.46, 49], [0.78, 43], [1, 55]],
    )
    add(
        "atmosphere",
        "world",
        0,
        1,
        color=shadow,
        amount=[[0, 0], [0.29, 0.91, "smooth"], [0.81, 0.97], [1, 0, "smooth"]],
    )
    add(
        "rim",
        "light",
        0.04,
        0.96,
        color=secondary,
        range=14,
        brightness=3,
        transform={"position": [-2, 4, -3]},
        animation={"opacity": fade},
    )
    if gravity:
        add(
            "horizon",
            "sprite",
            0.06,
            0.86,
            size=16 * size,
            texture=tex("void", 512),
            transform={"position": center},
            brightness=1.32,
            animation={"spin": [[0, 0], [1, 204]], "scale": envelope, "opacity": fade},
        )
        for i, (radius, length, tilt, roll, angle) in enumerate(
            [(6, 212, 14, -15, 60), (7.6, 118, 18, -15, 230), (8.4, 74, 28, -9, 145)]
        ):
            add(
                f"accretion_{i}",
                "mesh",
                0.07,
                0.87,
                texture=tex("slash"),
                sweep=False,
                geometry={
                    "shape": "arc",
                    "radius": radius * size,
                    "width": (2.2 - 0.48 * i) * size,
                    "angle": length,
                    "segments": 42,
                },
                transform={"position": center, "rotation": [tilt, 0, roll]},
                brightness=2.5,
                animation={
                    "scale": envelope,
                    "opacity": fade,
                    "spin": [[0, angle], [1, angle + 770 - i * 137, "in_quad"]],
                },
            )
        add(
            "undertow",
            "mesh",
            0.05,
            0.84,
            geometry={"shape": "plane", "width": 15},
            texture=tex("swirl"),
            transform={"position": [0, -2.6, 0]},
            brightness=1.8,
            animation={"spin": [[0, 0], [1, -370]], "opacity": fade, "scale": envelope},
        )
    elif sky_cut:
        # The eye reads one hairline before the two smaller cuts open at different depths.
        for i, (x, y, z, angle, width) in enumerate(
            [(0, 6, 6, 17, 29), (-6, 7, 9, 52, 12), (6, 5, 4, -32, 9)]
        ):
            add(
                f"rift_{i}", "mesh", 0.15 + 0.09 * i, 0.93 - 0.04 * i,
                geometry={"shape": "plane", "width": width * size, "height": (4.2 - i) * size},
                texture={**tex("rift", 512 if not i else 256), "seed": 911 + i},
                representation="mesh",
                transform={"position": [x, y, z], "rotation": [-90, angle, 0]},
                brightness=1.75,
                animation={
                    "opacity": [[0, 0], [0.045, 1], [0.87, 1], [1, 0]],
                    "scale": [[0, [0.02, 1, 0.08]], [0.14, [1, 1, 0.08], "out_quad"],
                              [0.38, [1, 1, 1], "out_quad"], [0.78, [1, 1, 0.85]], [1, [1, 1, 0.01], "in_quad"]],
                },
            )
    else:
        generator = {"frost": "ice_crack", "flame": "flames", "cut": "slash"}[subject]
        for i in range(3):
            add(
                f"{subject}_{i}",
                "mesh",
                0.13 + i * 0.14,
                0.59 + i * 0.14,
                texture=tex(generator),
                geometry={
                    "shape": "arc",
                    "radius": (4 + i) * size,
                    "width": 2 + i,
                    "angle": 140 + i * 35,
                    "segments": 40,
                },
                transform={"position": center, "rotation": [40 * i, 0, -25 + i * 27]},
                brightness=2.4,
                animation={"spin": [[0, 0], [1, 210]], "opacity": fade},
            )
    if not asks("no particles", "no dust", "ไม่มีฝุ่น"):
        layers.append(
            {
                "name": "infall" if gravity else "embers",
                "type": "particles",
                "count": 88,
                "area": "disc",
                "spawn_radius": 4,
                "velocity": [3, 6],
                "spread": 8,
                "start": 0.14 * duration,
                "emit_duration": duration * 0.48,
                "transform": {"position": [0, -2, 1]},
                "texture": tex("glow", 64),
                "size": [0.09, 0.28],
                "lifetime": [0.45, duration * 0.35],
                "brightness": 2.5,
            }
        )
    add(
        "release",
        "sprite",
        0.79,
        0.96,
        texture=tex("flare"),
        size=13 * size,
        brightness=2.6,
        transform={"position": center},
        animation={"opacity": [[0, 0], [0.12, 1], [1, 0]], "scale": [[0, 0.15], [1, 1.45, "out_quad"]]},
    )
    if not asks("silent", "no sound", "เงียบ", "ไม่มีเสียง"):
        layers.extend(
            [
                {
                    "type": "sound",
                    "name": "draw",
                    "start": 0.75 * duration,
                    "design": "charge",
                    "volume": 0.46,
                },
                {
                    "type": "sound",
                    "name": "resolve",
                    "start": 0.81 * duration,
                    "volume": 0.82,
                    "design": {
                        "gravity": "heavy_impact",
                        "cut": "sword_swing",
                        "frost": "ice_hit",
                        "flame": "explosion",
                    }[subject],
                },
            ]
        )
    doc = {
        "version": 1,
        "name": name,
        "target": "roblox",
        "duration": duration,
        "description": prompt,
        "seed": 812,
        "palette": {"primary": primary, "secondary": secondary, "core": core, "shadow": shadow},
        "preview": {
            "camera": "third_person",
            "stage": "meadow",
            "arm": [[0, 0], [0.2, 1], [0.78, 1], [1, 0]],
        },
        "layers": layers,
    }

    if (gravity or sky_cut) and not draft:
        # The review edits shared positions separately, as they appear in a parsed scene.
        import json

        from .critic import apply_actions

        doc = json.loads(json.dumps(doc))
        if sky_cut:
            apply_actions(doc, ["lift_shadows", "cool_fill"])
        else:
            apply_actions(doc, ["lift_shadows", "separate_horizon", "vary_orbits", "hold_peak"])
            apply_actions(doc, ["frame_orbit", "cool_fill", "short_tail"])
    return doc
