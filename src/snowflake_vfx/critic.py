"""Review actual MP4 frames. A reviewer supplies bounded edits, never executable code."""

import base64
import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw

from . import project, render, sounds, spec
from .diagnostics import SnowflakeError

AXES = ("shape", "detail", "atmosphere", "color", "timing", "character")
ACTIONS = (
    "lift_shadows",
    "separate_horizon",
    "vary_orbits",
    "soften_glare",
    "hold_peak",
    "frame_orbit",
    "cool_fill",
    "short_tail",
)


def sample(movie: Path, seconds: float, folder: Path, fps: int):
    """Measure decoded frames rather than an independently rendered still."""
    count = max(1, round(seconds * fps))
    indices = np.linspace(0, count - 1, 12).round().astype(int)
    unique, inverse = np.unique(indices, return_inverse=True)
    select = "+".join(f"eq(n,{i})" for i in unique)
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(movie),
            "-an",
            "-vf",
            f"select='{select}',scale=320:180",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    frames = np.frombuffer(data, np.uint8).reshape(-1, 180, 320, 3)
    if len(frames) != len(unique):
        raise SnowflakeError.make("SF005", "Preview is missing frames. Check the render before review.")
    sheet = Image.new("RGB", (960, 800), "#0c0e18")
    pen = ImageDraw.Draw(sheet)
    result = []
    prev = None
    for j, idx in enumerate(indices):
        f = frames[inverse[j]]
        at = round(float(idx) / fps, 3)
        x, y = j % 3 * 320, j // 3 * 200
        sheet.paste(Image.fromarray(f), (x, y))
        pen.text((x + 6, y + 181), f"{at:.2f} s", fill="white")
        light = f @ [0.2126, 0.7152, 0.0722]
        center = light[98:139, 151:169]
        result.append(
            {
                "seconds": at,
                "dark_pct": round(float((light < 24).mean() * 100), 2),
                "white_pct": round(float((light > 240).mean() * 100), 2),
                "center_lower_luma": round(float(center.mean()), 2),
                "edge_strength": round(float(abs(np.diff(light, axis=1)).mean()), 2),
                "rgb": f.mean((0, 1)).round(1).tolist(),
                "change": round(float(abs(light - prev).mean()), 2) if prev is not None else 0,
            }
        )
        prev = light
    sheet.save(folder / "frames.png")
    (folder / "metrics.json").write_text(json.dumps(result, indent=2))
    return result


def review_local(model, folder, metrics):
    """Only use an explicitly selected, already-installed loopback vision model."""
    prompt = (
        f"Review this 12-frame Roblox VFX sheet. Return JSON with these keys: {', '.join(AXES)}. "
        "Each value must be a specific observation mentioning a time in seconds. "
        f"Also include actions, a list of applicable ids from {ACTIONS}. "
        "Use no actions if no changes are needed. Lower center is only a proxy for caster brightness. "
        + json.dumps(metrics)
    )
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(
            {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "images": [base64.b64encode((folder / "frames.png").read_bytes()).decode()],
                "options": {"temperature": 0},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.loads(json.load(response)["response"])
    except (OSError, KeyError, ValueError) as exc:
        raise SnowflakeError.make("SF005", f"Local vision review failed: {exc}") from exc


def revise(doc, notes):
    if not isinstance(notes, dict) or any(
        not isinstance(notes.get(k), str) or not notes[k].strip() for k in AXES
    ):
        raise SnowflakeError.make("SF005", f"Review needs observations for {', '.join(AXES)}")
    actions = notes.get("actions")
    if not isinstance(actions, list) or any(a not in ACTIONS for a in actions):
        raise SnowflakeError.make("SF005", f"Choose actions from {ACTIONS}")
    return apply_actions(doc, actions)


def apply_actions(doc, actions):
    changed = []
    for layer in doc["layers"]:
        name = layer.get("name", "")
        release = name == "release" and layer["type"] == "sprite"
        orbit = name.startswith("accretion_") and layer["type"] == "mesh"
        if "frame_orbit" in actions and name == "orbit" and layer["type"] == "camera" and layer.get("view"):
            for point in layer["view"]:
                point[1] = round(min(90, point[1] * 1.14), 2)
            changed.append(name)
        if "cool_fill" in actions and name == "rim" and layer["type"] == "light":
            layer["color"] = "#A093FF"
            changed.append(name)
        if "short_tail" in actions and release and "lifetime" in layer.get("timing", {}):
            layer["timing"]["lifetime"] *= 0.72
            changed.append(name)
        if "lift_shadows" in actions:
            if layer["type"] == "world" and "amount" in layer:
                for point in layer["amount"]:
                    point[1] = round(point[1] * 0.76, 4)
                changed.append(name)
            if name == "rim" and layer["type"] == "light":
                layer.update(brightness=5, color="#E1DCFF", transform={"position": [-1, 1, -2]})
                changed.append(name)
        if "separate_horizon" in actions and (
            release or orbit or (name == "horizon" and layer["type"] == "sprite")
        ):
            layer.setdefault("transform", {}).setdefault("position", [0, 0, 0])[1] += 1.05
            changed.append(name)
        if "vary_orbits" in actions and orbit and layer.get("geometry", {}).get("width"):
            layer["geometry"]["width"] *= 1.48
            layer["brightness"] = min(10, layer.get("brightness", 1.5) * 1.15)
            changed.append(name)
        if "soften_glare" in actions and layer["type"] == "sprite":
            layer["brightness"] = layer.get("brightness", 1) * 0.78
            changed.append(name)
        if "hold_peak" in actions and release:
            layer.setdefault("animation", {})["opacity"] = [[0, 0], [0.11, 1], [0.26, 0.86], [1, 0]]
            changed.append(name)
    return sorted(set(changed))


def preview(result, folder, fps, jobs):
    folder.mkdir(parents=True, exist_ok=True)
    track = None
    if result.build.score:
        track = folder / "mix.wav"
        track.write_bytes(sounds.wav(sounds.soundtrack(result.build.score, result.cache)))
    movie = folder / "preview.mp4"
    render.video(result.build, movie, fps, width=512, height=288, jobs=jobs, sound=track)
    return sample(movie, result.effect.seconds, folder, fps)


def run(name, root, compile_effect, review, model, fps, jobs):
    if not shutil.which("ffmpeg"):
        raise SnowflakeError.make("SF005", "critic needs ffmpeg")
    if review and model:
        raise SnowflakeError.make("SF005", "Choose a reviewer file or a local model")
    result = compile_effect(name)
    doc = json.loads(json.dumps(project.read(project.find_effect(name, root))))
    if any(layer["type"] == "effect" for layer in doc["layers"]):
        raise SnowflakeError.make("SF005", "Review a standalone effect instead of a composition")
    parent = project.inside(root / "build" / result.effect.name / "reviews")
    number = 1
    while (parent / f"round_{number:02}").exists():
        number += 1
    folder = parent / f"round_{number:02}"
    before = preview(result, folder / "before", fps, jobs)
    report = {"effect": result.effect.name, "folder": str(folder), "before": before}
    if not (model or review):
        report["next"] = "Review before/frames.png and supply --review or --model."
    else:
        notes = review_local(model, folder / "before", before) if model else project.read(review)
        report.update(review=notes, changed=revise(doc, notes))
        if notes["actions"] and not report["changed"]:
            report["next"] = "The selected edits did not match any layers. Review the effect manually."
        if report["changed"]:
            doc["name"] = f"{result.effect.name}_r{number}"
            spec.parse_effect(doc)
            path = folder / "revision.sfx.yaml"
            path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
            after = preview(compile_effect(str(path)), folder / "after", fps, jobs)
            report["after"] = after
            report["center_delta"] = [
                round(b["center_lower_luma"] - a["center_lower_luma"], 2)
                for a, b in zip(before, after, strict=True)
            ]
            if model:
                report["recheck"] = review_local(model, folder / "after", after)
    (folder / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return folder
