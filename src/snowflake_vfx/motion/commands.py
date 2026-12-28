"""The `snowflake animation` commands."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Annotated, Any

import typer

from .. import cli, studio
from .. import project as files
from ..cli import Force, JsonFlag, Root, choices, command, emit, say, write_file
from ..diagnostics import SnowflakeError
from . import draw, export, generate, repair, rig, spec, validate
from .evaluate import Animator
from .part_commands import app as parts_app

SUFFIXES = (".motion.yaml", ".motion.yml", ".motion.json")
View = choices("View", draw.VIEWS)

app = typer.Typer(no_args_is_help=True, help="Animate characters: key poses, inverse kinematics, frame-by-frame checks, Roblox clips.")
rig_app = typer.Typer(no_args_is_help=True, help="Skeletons of characters.")
app.add_typer(rig_app, name="rig")
app.add_typer(parts_app, name="parts")
MotionName = Annotated[str, typer.Argument(help="Name of a motion in animations/, or a path to a .motion.yaml or .motion.json file")]


def find(name: str, root: Path) -> Path:
    direct = Path(name)
    if direct.is_file():
        return files.inside(direct)
    for folder in (root / "animations", root):
        for suffix in SUFFIXES:
            if (folder / (name + suffix)).is_file():
                return files.inside(folder / (name + suffix))
    known = sorted({p.name.split(".motion.")[0] for d in (root / "animations", root) for p in d.glob("*.motion.*")})
    raise SnowflakeError.make("SF001", f"No animation named '{name}'", hint=f"Known animations: {', '.join(known)}" if known else
                              f"Create it with `snowflake animation generate {name} --from sword_slash`")


def load(name: str, root: Path) -> tuple[spec.Motion, Animator, Path]:
    path = find(name, root)
    motion = spec.parse(files.read(path), path.name)
    try:
        return motion, Animator(motion, rig.load(motion.rig, root)), path
    except ValueError as err:
        raise SnowflakeError.make("SF901", f"{path.name}: {err}") from None


def _save(motion: spec.Motion, root: Path, force: bool, heading: str = "") -> Path:
    path = root / "animations" / f"{motion.name}.motion.yaml"
    write_file(path, generate.to_yaml(motion, heading).encode(), force)
    return path


def _finding(f: validate.Finding) -> str:
    where = f"frame {f.first_frame}" if f.first_frame == f.last_frame else f"frames {f.first_frame}-{f.last_frame}"
    return f"  {f.severity} {f.code} {where}: {f.message}" + (f"\n    hint: {f.hint}" if f.hint else "")


def _summary(report: validate.Report) -> str:
    bad = len(report.flagged)
    return f"{report.frames - bad} of {report.frames} frames passed, {bad} flagged ({report.looks} poses checked at {report.rate} fps)"


@command(app, "list")
def list_motions(project: Root = Path("."), json_out: JsonFlag = False):
    """List the ready-made movements and the animations of this project."""
    own = sorted({p.name.split(".motion.")[0] for p in (project / "animations").glob("*.motion.*")})
    if json_out:
        return emit({"status": "success", "movements": generate.kinds(), "animations": own})
    for name, text in generate.kinds().items():
        say(f"{name:<14}{text}")
    say(f"\nIn this project: {', '.join(own) or 'none'}")


@command(app)
def schema():
    """Print the JSON schema of the motion format, for editors and AI agents."""
    say(json.dumps(spec.Motion.model_json_schema() | {"title": "Snowflake Motion Specification"}, indent=2))


@command(app)
def create(name: Annotated[str, typer.Argument(help="Name of the animation")],
           rig_name: Annotated[str, typer.Option("--rig", help="R15, or a rig measured with `rig inspect`")] = "R15",
           project: Root = Path("."), force: Force = False, json_out: JsonFlag = False):
    """Start an animation with one standing pose, to write your own poses into."""
    rig.load(rig_name, project)
    motion = spec.parse({"version": 1, "name": name, "rig": rig_name, "duration": 1, "keys": [{"time": 0, "pose": "stand"}, {"time": 1, "pose": "stand"}], "poses": {
        "stand": {"root": {"move": [0, -0.06, 0]}, "joints": {"RightShoulder": [6, 0, 8], "LeftShoulder": [6, 0, -8], "RightElbow": [14, 0, 0], "LeftElbow": [14, 0, 0]}}}})
    path = _save(motion, project, force, "Poses are explained by `snowflake animation schema`")
    if json_out:
        return emit({"status": "success", "animation": name, "path": str(path)})
    say(f"Created {path}\nNext: write poses and keys, then snowflake animation render {name}")


@command(app, "generate")
def generate_command(
    name: Annotated[str, typer.Argument(help="Name of the new animation; also the movement, unless --from says another")],
    kind: Annotated[str | None, typer.Option("--from", help="Movement to start from; see `snowflake animation list`")] = None,
    rig_name: Annotated[str, typer.Option("--rig", help="R15, or a rig measured with `rig inspect`")] = "R15",
    speed: Annotated[float | None, typer.Option(help="walk and run: studs per second")] = None,
    energy: Annotated[float, typer.Option(help="walk, run, idle and jump: how large the movement is, 0.3 to 1.2")] = 1.0,
    seconds: Annotated[float | None, typer.Option(min=0.1, max=60, help="How long it takes")] = None,
    weapon: Annotated[str | None, typer.Option(help="Replace the weapon: sword, greatsword, dagger or staff")] = None,
    project: Root = Path("."), force: Force = False, json_out: JsonFlag = False,
):
    """Make an animation from a ready-made movement."""
    rig.load(rig_name, project)
    motion = generate.generate(kind or name, name, speed, energy, seconds)
    change: dict[str, Any] = {"rig": rig_name}
    if weapon:
        if not motion.weapon:
            raise SnowflakeError.make("SF005", f"'{kind or name}' does not use a weapon")
        change["weapon"] = {"type": weapon}
    motion = spec.parse(motion.model_dump() | change)
    path = _save(motion, project, force, motion.description or "")
    if json_out:
        return emit({"status": "success", "animation": name, "path": str(path)})
    say(f"Created {path}\nNext: snowflake animation bake {name}")


@command(app, "validate")
def validate_command(
    name: MotionName, project: Root = Path("."),
    sample_rate: Annotated[int, typer.Option("--sample-rate", min=10, max=240, help="Frames per second to look at")] = 60,
    subframes: Annotated[bool, typer.Option("--subframes/--no-subframes", help="Also look between frames where the weapon is fast")] = True,
    json_out: JsonFlag = False,
):
    """Look at every frame: collisions, grip, joints, ground, feet, jumps, loop, balance and timing."""
    motion, animator, _ = load(name, project)
    report = validate.validate(animator, sample_rate, subframes)
    if json_out:
        emit({"status": "error" if report.errors else "success", "animation": motion.name, **report.to_dict()})
    else:
        say(f"{motion.name}: {_summary(report)}")
        for f in report.findings:
            say(_finding(f))
        if report.errors:
            say(f"\nTry: snowflake animation repair {name}")
    if report.errors:
        raise typer.Exit(1)


@command(app, "repair")
def repair_command(
    name: MotionName, project: Root = Path("."), in_place: Annotated[bool, typer.Option("--in-place", help="Change the file itself instead of writing <name>_fixed")] = False,
    tries: Annotated[int, typer.Option(min=1, max=20000, help="How many versions to try at most")] = repair.TRIES, force: Force = False, json_out: JsonFlag = False,
):
    """Move hands, feet and joints of the key poses a little until the checks find less. Writes a new file and a comparison."""
    motion, animator, path = load(name, project)
    done = repair.repair(motion, animator.rig, tries=tries)
    fixed, before, after = done.motion, done.before, done.after
    more = f"Stopped after {done.tried} versions, before everything was tried. To search further, use --tries {4 * tries}"
    if fixed is motion:
        raise SnowflakeError.make("SF902", f"No small change makes this better ({done.tried} versions tried)",
                                  hint="Change the poses that `snowflake animation validate` names" if done.complete else more)
    if in_place:
        write_file(path, (json.dumps(fixed.model_dump(exclude_defaults=True) | {"version": 1}, indent=2) if path.suffix == ".json" else
                          generate.to_yaml(fixed, fixed.description or "")).encode(), True)
    else:
        fixed = fixed.model_copy(update={"name": f"{motion.name}_fixed"})
        path = _save(fixed, project, force, f"{motion.name}, repaired by `snowflake animation repair`")
    picture = files.inside(project / "build" / "animations" / fixed.name / "before_after.png")
    picture.parent.mkdir(parents=True, exist_ok=True)
    _compare(animator, before, Animator(fixed, animator.rig), after).save(picture)
    if json_out:
        return emit({"status": "success", "animation": fixed.name, "path": str(path), "comparison": str(picture), "versions_tried": done.tried, "complete": done.complete,
                     "before": before.to_dict(), "after": after.to_dict()})
    say(f"Flagged frames: {len(before.flagged)} -> {len(after.flagged)} ({done.tried} versions tried)\nWrote {path}\nWrote {picture}")
    for f in after.findings:
        say(_finding(f))
    if not done.complete:
        say(more)


def _worst(report: validate.Report, animator: Animator, count: int = 6) -> tuple[list[float], list[set[str]]]:
    """The worst moment of each problem, with the parts that are involved."""
    found: dict[float, set[str]] = {}
    for f in [f for f in report.findings if f.severity != "info"][:count]:
        found.setdefault(round(f.worst_time, 4), set()).update(f.parts)
    times = sorted(found) or draw.interesting(animator, count)[0]
    return times, [found.get(t, set()) for t in times]


def _compare(old: Animator, before, new: Animator, after):
    from PIL import Image

    times, flags = _worst(before, old)
    still = [set().union(*[f.parts for f in after.findings if f.severity != "info" and abs(f.worst_time - t) < 0.05] or [set()]) for t in times]
    rows = [draw.sheet(a, draw.stage(a, None), times, [label] * len(times), ("front", "side"), flags=f)
            for a, label, f in ((old, "before", flags), (new, "after", still))]
    out = Image.new("RGB", (rows[0].width, rows[0].height * 2))
    out.paste(rows[0], (0, 0))
    out.paste(rows[1], (0, rows[0].height))
    return out


@command(app)
def bake(name: MotionName, project: Root = Path("."), key: Annotated[str, typer.Option(help="Key that plays it in the preview place")] = "F",
         json_out: JsonFlag = False):
    """Check an animation and compile it: a KeyframeSequence, a module that plays it with its effects, and a preview place."""
    motion, animator, _ = load(name, project)
    report = validate.validate(animator)
    made = export.package(animator, project, key, cli.cache_for(project, False))
    folder = project / "build" / "animations" / motion.name
    for file, content in made.files.items():
        write_file(folder / file, content, True)
    manifest = {"animation": motion.name, "rig": motion.rig, "duration": motion.duration, "loop": motion.loop, "priority": motion.priority,
                "keyframes": len(made.clip.times), "frames": made.clip.samples, "markers": [{"time": t, "name": n} for t, n, _ in made.clip.markers if n != export.HIDDEN],
                "effects": [e.effect for e in motion.effects], "files": sorted(made.files), "check": report.to_dict()}
    write_file(folder / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode(), True)
    if json_out:
        return emit({"status": "success", "folder": str(folder), **manifest})
    say(f"Baked {motion.name} to {folder}")
    say(f"  {len(made.clip.times)} keyframes instead of {made.clip.samples}, {motion.duration:g} s{', loops' if motion.loop else ''}")
    say(f"  {_summary(report)}")
    for f in report.findings:
        say(_finding(f))


@command(app, "render")
def render_command(
    name: MotionName, project: Root = Path("."),
    view: Annotated[list[View] | None, typer.Option(help="Can be given more than once. Default: front and side")] = None,
    frame: Annotated[int | None, typer.Option(min=0, help="Only this frame, as `validate` counts them (60 per second)")] = None,
    count: Annotated[int, typer.Option(min=1, max=32, help="How many moments the sheet shows")] = 8,
    flagged: Annotated[bool, typer.Option("--flagged", help="Show the worst moment of every problem, with the parts in red")] = False,
    video: Annotated[bool, typer.Option("--video", help="Write an MP4: normal speed, then slow. Needs ffmpeg")] = False,
    with_effects: Annotated[bool, typer.Option("--effects/--no-effects", help="Draw the effects that belong to the animation")] = True,
    json_out: JsonFlag = False,
):
    """Draw an animation without Studio, together with its effects."""
    motion, animator, _ = load(name, project)
    views = tuple(v.value for v in view) if view else ("front", "side")
    folder = files.inside(project / "build" / "animations" / motion.name)
    folder.mkdir(parents=True, exist_ok=True)
    build = draw.stage(animator, export.together(motion, project) if with_effects else None, cache=cli.cache_for(project, False))
    if video:
        if not shutil.which("ffmpeg"):
            raise SnowflakeError.make("SF005", "--video needs ffmpeg", hint="Install it from ffmpeg.org, or leave out --video")
        path = folder / f"{motion.name}.mp4"
        _video(motion, animator, build, views, path)
    elif frame is not None:
        time = frame / 60
        if time > motion.duration + 1e-6:
            raise SnowflakeError.make("SF005", f"The animation ends at frame {math.floor(motion.duration * 60)}")
        path = folder / f"frame_{frame}.png"
        draw.sheet(animator, build, [time], [f"frame {frame}"], views, 640, 600).save(path)
    elif flagged:
        path = folder / "flagged.png"
        times, parts = _worst(validate.validate(animator), animator, 8)
        draw.sheet(animator, build, times, [f"frame {round(t * 60)}" for t in times], views, flags=parts).save(path)
    else:
        path = folder / "sheet.png"
        times, labels = draw.interesting(animator, count)
        if motion.loop:
            times, labels = [motion.duration * i / count for i in range(count)], [""] * count
        draw.sheet(animator, build, times, labels, views).save(path)
    if json_out:
        return emit({"status": "success", "animation": motion.name, "paths": [str(path)]})
    say(f"Wrote {path}")


def _video(motion, animator, build, views, path: Path) -> None:
    rounds = max(1, math.ceil(2 / motion.duration)) if motion.loop else 1
    size = 480
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size * len(views)}x{size}", "-r", "30", "-i", "-",
               "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    long = motion.duration if motion.loop else max(motion.duration, min(build.effect.duration, motion.duration + 1.5)) + 0.3
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for slow, times in ((1.0, 1 if motion.loop else 2), (4.0, 1)):
            for _ in range(rounds * times if slow == 1 else 1):
                for picture in draw.frames(animator, build, long, 30, views, size, size, slow):
                    encoder.stdin.write(picture.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise OSError("ffmpeg could not write the video")


@command(app)
def preview(
    name: MotionName, key: Annotated[str, typer.Option(help="Key that plays the animation")] = "F", project: Root = Path("."),
    open_studio: Annotated[bool, typer.Option("--open/--no-open", help="Open the place in Roblox Studio")] = True,
    live: Annotated[bool, typer.Option("--live", help="Play it in the place that is already open in Studio")] = False,
    place: Annotated[str | None, typer.Option("--studio", help="With --live: part of the open place's name, or its place id")] = None,
    restart: Annotated[bool, typer.Option("--restart", help="With --live: stop a running playtest first")] = False,
    remove: Annotated[bool, typer.Option("--remove", help="With --live: take the animation and its preview script out again")] = False,
    shots: Annotated[int, typer.Option(min=0, max=12, help="With --live: how many screenshots to take")] = 4, json_out: JsonFlag = False,
):
    """Play an animation in Roblox Studio on an R15 character. Nothing is uploaded."""
    if not key.isalnum():
        raise SnowflakeError.make("SF005", "--key is a letter")
    motion, animator, _ = load(name, project)
    made = export.package(animator, project, key, cli.cache_for(project, False))
    if not live:
        if place or restart or remove:
            raise SnowflakeError.make("SF005", "--studio, --restart and --remove need --live")
        path = project / "build" / "animations" / motion.name / f"{motion.name}.preview.rbxlx"
        write_file(path, made.files[path.name], True)
        opened = open_studio and cli.open_place(path)
        if json_out:
            return emit({"status": "success", "animation": motion.name, "place": str(path), "opened": opened, "trigger": key.upper()})
        return say(f"Preview place: {path}\n" + ("Opening Roblox Studio..." if opened else "Open this file in Roblox Studio.")
                   + f"\nPress Play, then: {key.upper()} play, R stop, G slow motion")
    with studio.StudioClient() as client:
        title = str(client.choose(place).get("name"))
        if client.mode() != "Edit":
            if not restart:
                raise SnowflakeError.make("SF505", f"A playtest is running in {title}", hint="Stop it, or pass --restart")
            client.call("start_stop_play", is_start=False)
        modules = [made.module, *(r.module for r in made.effects)]
        if remove:
            for m in modules:
                studio.remove(client, m.name)
            if json_out:
                return emit({"status": "success", "animation": motion.name, "place": title, "removed": True})
            return say(f"Removed {motion.name} from {title}")
        script = export.preview_script(motion, key)
        for m in reversed(modules):  # the motion last, when its effects are there
            studio.install(client, m, script)
        studio.start(client)
        times = [motion.duration * (i + 0.5) / shots for i in range(shots)]
        paths = studio.capture(client, times, draw.VIEWS["front"], files.inside(project / "build" / "animations" / motion.name / "studio")) if shots else []
    if json_out:
        return emit({"status": "success", "animation": motion.name, "place": title, "trigger": key.upper(), "screenshots": [str(p) for p in paths]})
    say(f"✓ Playing in {title}. Press {key.upper()} to play, R to stop and G for slow motion.")
    for p in paths:
        say(f"  Screenshot {p}")


def _changed(name: str, project: Path, new: str, change, force: bool, json_out: bool) -> None:
    motion, _, _ = load(name, project)
    motion = change(motion).model_copy(update={"name": new})
    path = _save(motion, project, force, motion.description or "")
    if json_out:
        return emit({"status": "success", "animation": new, "path": str(path)})
    say(f"Created {path}")


@command(app)
def mirror(name: MotionName, new: Annotated[str, typer.Argument(help="Name of the mirrored animation")], project: Root = Path("."),
           force: Force = False, json_out: JsonFlag = False):
    """Swap left and right."""
    _changed(name, project, new, generate.mirror, force, json_out)


@command(app)
def stretch(name: MotionName, new: Annotated[str, typer.Argument(help="Name of the new animation")],
            seconds: Annotated[float, typer.Option(min=0.1, max=60, help="How long it takes afterwards")], project: Root = Path("."),
            force: Force = False, json_out: JsonFlag = False):
    """Make an animation faster or slower, markers and effects included."""
    _changed(name, project, new, lambda m: generate.stretch(m, seconds / m.duration), force, json_out)


@command(app)
def marker(name: MotionName, marker_name: Annotated[str, typer.Option("--name", help="Name of the marker")],
           time: Annotated[float, typer.Option(min=0, help="Seconds")], effect: Annotated[str | None, typer.Option(help="Also start this effect there")] = None,
           project: Root = Path("."), json_out: JsonFlag = False):
    """Add or move a marker, and optionally start a Snowflake effect at it."""
    motion, _, path = load(name, project)
    if effect:
        files.find_part(effect, project / "effects")
    data = motion.model_dump(exclude_defaults=True, exclude_none=True)
    data["markers"] = sorted([*(m for m in data.get("markers", []) if m["name"] != marker_name), {"name": marker_name, "time": time}], key=lambda m: m["time"])
    if effect:
        data["effects"] = [*(e for e in data.get("effects", []) if (e["effect"], e["marker"]) != (effect, marker_name)), {"effect": effect, "marker": marker_name}]
    motion = spec.parse({"version": 1, **data})
    write_file(path, (json.dumps({"version": 1, **data}, indent=2) if path.suffix == ".json" else generate.to_yaml(motion, motion.description or "")).encode(), True)
    if json_out:
        return emit({"status": "success", "animation": motion.name, "path": str(path), "markers": data["markers"]})
    say(f"{marker_name} is at {time:g} s" + (f" and starts {effect}" if effect else ""))


INSPECT = """-- snowflake: inspect rig
local HttpService = game:GetService("HttpService")
local model
if game:GetService("RunService"):IsRunning() then
	model = game:GetService("Players").LocalPlayer.Character
else
	for _, item in game:GetService("Selection"):Get() do
		model = if item:IsA("Model") then item else item:FindFirstAncestorOfClass("Model")
	end
end
if not model or not model:FindFirstChild("HumanoidRootPart") then return "none" end
local joints, sizes, grips = {}, {}, {}
for _, item in model:GetDescendants() do
	if (item:IsA("Motor6D") or item:IsA("AnimationConstraint")) and item.Part0 and item.Part1 then
		table.insert(joints, { name = item.Name, kind = item.ClassName, parent = item.Part0.Name, part = item.Part1.Name,
			c0 = { item.C0:GetComponents() }, c1 = { item.C1:GetComponents() } })
	elseif item:IsA("BasePart") and item.Parent == model then
		sizes[item.Name] = { item.Size.X, item.Size.Y, item.Size.Z }
		local grip = item:FindFirstChild(string.gsub(item.Name, "Hand", "") .. "GripAttachment")
		if grip then grips[item.Name] = { grip.CFrame:GetComponents() } end
	end
end
local humanoid = model:FindFirstChildOfClass("Humanoid")
return HttpService:JSONEncode({ joints = joints, sizes = sizes, grips = grips, hip_height = humanoid and humanoid.HipHeight or 2 })"""


@command(rig_app, "inspect")
def rig_inspect(
    name: Annotated[str, typer.Argument(help="Name for a measured rig, or the rig to show")] = "R15",
    from_studio: Annotated[bool, typer.Option("--studio", help="Measure the selected character, or in a playtest your own. Changes nothing in Studio")] = False,
    place: Annotated[str | None, typer.Option("--place", help="Part of the open place's name, or its place id")] = None,
    project: Root = Path("."), force: Force = False, json_out: JsonFlag = False,
):
    """Show a skeleton: joints, hierarchy, sizes and limb lengths. With --studio, measure one and save it to rigs/."""
    path = None
    if from_studio:
        if name.upper() == "R15":
            raise SnowflakeError.make("SF005", "Give the measured rig a name of its own, such as `my_character`")
        with studio.StudioClient() as client:
            client.choose(place)
            raw = client.luau(INSPECT, "Edit" if client.mode() == "Edit" else "Client")
        if raw.strip() == "none":
            raise SnowflakeError.make("SF903", "No character found", hint="Select an R15 character in Studio, or start a playtest")
        data = {"name": name, **json.loads(raw)}
        shown = rig.from_dict(data)
        path = project / "rigs" / f"{name}.rig.json"
        write_file(path, rig.to_text(data).encode(), force)
    else:
        shown = rig.load(name, project)
    joints = [{"name": j.name, "type": j.kind, "parent": j.parent, "part": j.part, "position": [round(float(x), 3) for x in j.at0[:3, 3]],
               "size": [round(float(x), 3) for x in shown.sizes[j.part]]} for j in shown.joints]
    limbs = {f"{s}{limb}": round(float(sum(math.hypot(*shown.bone(*b)) for b in ((f"{s}Upper{limb}", f"{s}Lower{limb}"), (f"{s}Lower{limb}", f"{s}{end}")))), 3)
             for s in ("Left", "Right") for limb, end in (("Arm", "Hand"), ("Leg", "Foot"))}
    if json_out:
        return emit({"status": "success", "rig": shown.name, "path": str(path) if path else None, "hip_height": shown.hip_height, "floor": round(shown.floor, 3),
                     "limb_lengths": limbs, "joints": joints})
    for j in joints:
        say(f"{j['name']:<15}{j['parent']:<18}-> {j['part']:<15}{j['type']}")
    say(f"Limb lengths: {', '.join(f'{k} {v:g}' for k, v in limbs.items())}; the ground is {-shown.floor:g} studs below the middle")
    if path:
        say(f"Wrote {path}. Use it with: snowflake animation generate sword_slash --rig {name}")
