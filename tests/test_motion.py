"""Character animation: the skeleton, the checks, the repair, the Roblox files and the commands."""

import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
import yaml
from test_cli import run, run_json
from test_studio import calls, fake  # noqa: F401

from snowflake_vfx import roblox
from snowflake_vfx.diagnostics import CODES, SnowflakeError
from snowflake_vfx.motion import export, generate, repair, rig, spec, validate
from snowflake_vfx.motion import transforms as tf
from snowflake_vfx.motion.evaluate import Animator

LUNE = os.environ.get("LUNE") or shutil.which("lune")
R15 = rig.block_r15()
KINDS = sorted(generate.kinds())


def animator(kind, name=None, **options):
    return Animator(generate.generate(kind, name or kind, **options), R15)


@pytest.fixture
def project(tmp_path):
    return tmp_path


def changed(kind, **fields):
    return spec.parse(generate.generate(kind, kind).model_dump() | fields)


# --- the maths and the skeleton

def test_turns_round_trip():
    q = np.random.default_rng(1).normal(size=(200, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    m = tf.matrix(q)
    np.testing.assert_allclose(m @ m.swapaxes(1, 2), np.broadcast_to(np.eye(3), m.shape), atol=1e-12)
    np.testing.assert_allclose(tf.matrix(tf.quaternion(m)), m, atol=1e-9)
    np.testing.assert_allclose(tf.euler(tf.to_euler(m)), m, atol=1e-6)


@pytest.mark.parametrize("kind", KINDS)
def test_joints_never_come_apart(kind):
    a = animator(kind)
    s = a.at(np.linspace(0, a.motion.duration, 40))
    for j in R15.joints:
        above = s.at[j.parent] + np.einsum("nij,j->ni", s.turn[j.parent], j.at0[:3, 3])
        below = s.at[j.part] + np.einsum("nij,j->ni", s.turn[j.part], j.at1[:3, 3])
        moved = s.joints[j.name][1] if j.name == "Root" else 0
        np.testing.assert_allclose(above + moved, below, atol=1e-6, err_msg=j.name)


# --- the checks

@pytest.mark.parametrize("kind", KINDS)
def test_library_passes_every_check(kind):
    report = validate.validate(animator(kind))
    assert not report.flagged, [f.message for f in report.findings]


def codes(motion):
    return {f.code for f in validate.validate(Animator(motion, R15)).findings}


def pose(**fields):
    return {"version": 1, "name": "x", "duration": 0.5, "poses": {"p": fields}, "keys": [{"time": 0, "pose": "p"}, {"time": 0.5, "pose": "p"}]}


def test_checks_find_planted_mistakes():
    assert "SF914" in codes(spec.parse(pose(joints={"RightElbow": [-70, 0, 0]})))
    assert "SF912" in codes(spec.parse(pose(joints={"RightShoulder": [0, 0, -60]})))
    assert "SF915" in codes(spec.parse(pose(root={"move": [0, -2.5, 0]}, left_foot={"at": [-0.5, -0.5, 0]})))
    inside = pose(right_hand={"at": [0.3, 0.2, -0.6], "points": [0, 0, 1]}) | {"weapon": {"type": "sword"}}
    assert "SF911" in codes(spec.parse(inside))


def test_loop_that_does_not_close():
    data = pose(joints={"RightShoulder": [0, 0, 10]}) | {"loop": True}
    data["poses"]["q"] = {"joints": {"RightShoulder": [80, 0, 10]}}
    data["keys"][1]["pose"] = "q"
    with pytest.raises(ValueError, match="pose that it starts with"):
        Animator(spec.parse(data), R15)
    data["keys"] = [{"time": 0, "pose": "p"}, {"time": 0.49, "pose": "q"}]  # one hundredth of a second to come back
    assert codes(spec.parse(data)) & {"SF917", "SF918"}


def broken_swing():
    """A sword slash with the hand through the head in one pose, and too far to the side in another."""
    motion = generate.generate("sword_slash", "s")
    poses = motion.model_dump()["poses"]
    for key, off in ((1, (-0.9, -0.7, 0.4)), (4, (-0.8, 0.5, 0.9))):
        hand = poses[motion.keys[key].pose]["right_hand"]
        hand["at"] = [a + b for a, b in zip(hand["at"], off, strict=True)]
    return spec.parse(motion.model_dump() | {"poses": poses})


TRIES = 150


def test_repair_makes_a_broken_swing_better():
    done = repair.repair(broken_swing(), R15, tries=TRIES)
    assert done.before.flagged and 1 < done.tried <= TRIES
    assert repair.badness(done.after) < 0.5 * repair.badness(done.before)
    assert repair.badness(validate.validate(Animator(done.motion, R15))) == pytest.approx(repair.badness(done.after))


def test_repair_always_gives_the_same_motion():
    """Also in another process, where Python orders sets differently."""
    done = repair.repair(broken_swing(), R15, tries=TRIES)
    again = repair.repair(broken_swing(), R15, tries=TRIES)
    assert (again.motion, again.tried, again.complete) == (done.motion, done.tried, done.complete)
    code = "import test_motion as t; d = t.repair.repair(t.broken_swing(), t.R15, tries=t.TRIES); print(d.tried, d.motion.model_dump_json())"
    path = os.pathsep.join([str(Path(__file__).parent), str(Path(repair.__file__).parents[2])])
    other = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=120,
                           env=os.environ | {"PYTHONHASHSEED": "7", "PYTHONPATH": path})
    assert other.stdout.strip() == f"{done.tried} {done.motion.model_dump_json()}"


def test_repair_says_when_it_stopped_early(project):
    assert not repair.repair(broken_swing(), R15, tries=3).complete
    (project / "animations").mkdir()
    (project / "animations" / "s.motion.yaml").write_text(generate.to_yaml(broken_swing(), "x"), encoding="utf-8")
    result = run("animation", "repair", "s", "--tries", "3", "-C", project)
    assert "Stopped after 3 versions" in result.output and "--tries 12" in result.output


def test_solved_poses_change_nothing():
    motion, solved = broken_swing(), {}
    Animator(motion, R15, solved)
    kept, fresh = Animator(motion, R15, solved), Animator(motion, R15)
    times = np.linspace(0, motion.duration, 30)
    for part, at in fresh.at(times).at.items():
        np.testing.assert_array_equal(kept.at(times).at[part], at)
    assert kept.short == fresh.short


def test_every_finding_has_a_documented_code():
    source = Path(validate.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r"SF9\d\d", source))
    assert used and used <= set(CODES)


# --- changing motions

def test_stretch_and_mirror():
    slow = generate.stretch(generate.generate("sword_slash", "s"), 2)
    assert slow.duration == pytest.approx(1.8)
    assert {m.name: m.time for m in slow.markers}["Impact"] == pytest.approx(0.8)
    punch = generate.generate("punch", "p")
    left = Animator(generate.mirror(punch), R15).at(np.linspace(0, punch.duration, 20))
    right = Animator(punch, R15).at(np.linspace(0, punch.duration, 20))
    np.testing.assert_allclose(left.at["LeftHand"] * [-1, 1, 1], right.at["RightHand"], atol=0.03)


@pytest.mark.parametrize("kind", KINDS)
def test_yaml_round_trip(kind):
    motion = generate.generate(kind, kind)
    assert spec.parse(yaml.safe_load(generate.to_yaml(motion, "x"))) == motion


# --- the Roblox files

def poses_of(xml):
    """What Roblox reads: the time of each keyframe, and by part the position and rotation of its pose."""
    root = ET.fromstring(xml)
    out = []
    for frame in root.iter("Item"):
        if frame.get("class") != "Keyframe":
            continue
        found, parents = {}, {}

        def walk(item, parent, found=found, parents=parents):
            for child in item.findall("Item"):
                if child.get("class") != "Pose":
                    continue
                props = child.find("Properties")
                name = props.find("string[@name='Name']").text
                c = {e.tag: float(e.text) for e in props.find("CoordinateFrame")}
                found[name] = (np.array([[c[f"R{r}{k}"] for k in range(3)] for r in range(3)]), np.array([c["X"], c["Y"], c["Z"]]))
                parents[name] = parent
                walk(child, name)

        walk(frame, None)
        out.append((float(frame.find("Properties/float[@name='Time']").text), found, parents))
    return out


@pytest.mark.parametrize("kind", ["sword_slash", "run", "heavy_slash"])
def test_keyframes_rebuild_the_movement(kind, project):
    """Puts the skeleton together from the file alone, the way Roblox does, and compares it with the solver."""
    a = animator(kind)
    made = export.package(a, project)
    frames = poses_of(made.files[f"{kind}.rbxmx"])
    assert frames[0][0] == 0 and frames[-1][0] == pytest.approx(a.motion.duration)
    s = a.at(np.array([f[0] for f in frames]))
    for i, (_, poses, parents) in enumerate(frames):
        assert len(poses) == len(R15.joints) + 1
        world = {rig.ROOT: np.eye(4)}
        for j in R15.joints:
            assert parents[j.part] == j.parent
            t = np.eye(4)
            t[:3, :3], t[:3, 3] = poses[j.part]
            world[j.part] = world[j.parent] @ j.at0 @ t @ np.linalg.inv(j.at1)
            np.testing.assert_allclose(world[j.part][:3, 3], s.at[j.part][i], atol=2e-3)


def test_dropped_keyframes_are_not_missed():
    a = animator("heavy_slash")
    clip = export.compile_clip(a)
    assert len(clip.times) < clip.samples
    times = np.linspace(0, a.motion.duration, 400)
    true = a.at(times)
    k = np.clip(np.searchsorted(clip.times, times, side="right") - 1, 0, len(clip.times) - 2)
    t = (times - clip.times[k]) / (clip.times[k + 1] - clip.times[k])
    for j in R15.joints:
        q = clip.turns[j.part]
        off = tf.angle_between(tf.matrix(tf.slerp(q[k], q[k + 1], t)), true.joints[j.name][0])
        assert off.max() < 3, j.name  # between the 60 samples the fast blade bends a little more


def test_markers_and_effects(project):
    a = animator("sword_slash")
    made = export.package(a, project)
    marks = {(n, v): t for t, n, v in made.clip.markers}
    assert marks["Swing", ""] == marks["Snowflake", "effect 1"] == pytest.approx(0.33)
    assert marks["Snowflake", "trail on"] < marks["Impact", ""] < marks["Snowflake", "trail off"]
    assert [r.module.name for r in made.effects] == ["sword_slash_effect_1"]
    tree = ET.fromstring(made.files["sword_slash.preview.rbxlx"])
    names = {e.text for e in tree.iter("string") if e.get("name") == "Name"}
    assert {"sword_slash", "sword_slash_effect_1", "Motion", "Data", "SnowflakePreview"} <= names
    assert 'Enum.KeyCode["F"]' in made.files["sword_slash.preview.rbxlx"].decode()


def test_builds_are_repeatable(project):
    assert export.package(animator("cast"), project).files == export.package(animator("cast"), project).files


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
def test_player_in_luau(project):
    a = animator("sword_slash")
    made = export.package(a, project)
    path = project / "package.rbxmx"
    path.write_bytes(made.files["sword_slash.package.rbxmx"])
    done = subprocess.run([LUNE, "run", str(Path(__file__).parent / "luau" / "motion.luau"), str(path), "sword_slash"],
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr or done.stdout
    seen = json.loads(done.stdout)
    assert seen["priority"] == "Action" and seen["loop"] is False
    assert seen["log"]["play"] == [0.1, 1, 0.5] and seen["log"]["id"] == "rbxassetid://local"
    assert seen["log"]["destroyed"] and seen["listeners"] == 0 and seen["trail"] is False
    assert seen["trails"] == [True, True, False]  # on, the effect, off
    # The effect stands in front of the character, wherever that looks.
    effect = seen["played"][0]
    assert effect["name"] == "sword_slash_effect_1" and effect["stopped"] and effect["speed"] == 0.2
    turn = tf.euler([0, np.degrees(0.7), 0])
    e = a.motion.effects[0]
    np.testing.assert_allclose(effect["at"][:3], np.array([10, 3, -5]) + turn @ np.array(e.position), atol=1e-4)
    np.testing.assert_allclose(np.reshape(effect["at"][3:], (3, 3)), turn @ tf.euler(list(e.rotation)), atol=1e-4)
    # The clip that the module builds is the clip in the file.
    for (time, poses, _), frame in zip(poses_of(made.files["sword_slash.rbxmx"]), seen["frames"], strict=True):
        assert frame["time"] == pytest.approx(time, abs=1e-4)
        for part, (turned, at) in poses.items():
            np.testing.assert_allclose(frame["poses"][part], [*at, *turned.ravel()], atol=2e-4)


def test_rotated_frames_in_xml():
    assert "<R00>1</R00>" in roblox.to_xml([roblox.Node("Pose", "p", [("CoordinateFrame", "CFrame", [1, 2, 3, 1, 0, 0, 0, 1, 0, 0, 0, 1])])])


# --- rigs

def test_measured_rig_with_other_proportions(project):
    data = {"name": "tall", "hip_height": 2.6, "sizes": {k: list(v) for k, v in R15.sizes.items()}, "grips": {}, "joints": []}
    for j in R15.joints:
        c0, c1 = j.at0.copy(), j.at1.copy()
        if "Knee" in j.name or "Hip" in j.name:
            c0[:3, 3] *= 1.25
            c1[:3, 3] *= 1.25
        data["joints"].append({"name": j.name, "kind": "AnimationConstraint", "parent": j.parent, "part": j.part,
                               "c0": [*c0[:3, 3], *c0[:3, :3].ravel()], "c1": [*c1[:3, 3], *c1[:3, :3].ravel()]})
    (project / "rigs").mkdir()
    (project / "rigs" / "tall.rig.json").write_text(rig.to_text(data))
    tall = rig.load("tall", project)
    a = Animator(generate.generate("walk", "w"), tall)
    s = a.at(np.linspace(0, a.motion.duration, 30))
    assert np.isfinite(s.at["RightFoot"]).all()
    assert tall.floor < R15.floor
    with pytest.raises(SnowflakeError) as err:
        rig.load("nobody", project)
    assert err.value.diagnostics[0].code == "SF903"


# --- the commands

def test_acceptance(project):
    """The three commands that the first version had to run."""
    run("animation", "generate", "sword_slash", "--rig", "R15", "-C", project)
    baked = run_json("animation", "bake", "sword_slash", "-C", project, "--json")
    assert baked["check"]["passed"] and baked["check"]["frames_flagged"] == 0
    folder = project / "build" / "animations" / "sword_slash"
    assert {p.name for p in folder.iterdir()} >= {"sword_slash.rbxmx", "sword_slash.package.rbxmx", "sword_slash.preview.rbxlx", "manifest.json"}
    shown = run_json("animation", "preview", "sword_slash", "--key", "F", "--no-open", "-C", project, "--json")
    assert Path(shown["place"]).is_file() and shown["trigger"] == "F"


def test_editing_commands(project):
    run("animation", "generate", "jab", "--from", "punch", "-C", project)
    run("animation", "mirror", "jab", "left_jab", "-C", project)
    run("animation", "stretch", "jab", "slow_jab", "--seconds", "1.5", "-C", project)
    run("animation", "marker", "jab", "--name", "Hit", "--time", "0.2", "--effect", "fire_burst", "-C", project)
    motion = spec.parse(yaml.safe_load((project / "animations" / "jab.motion.yaml").read_text(encoding="utf-8")))
    assert "Hit" in [m.name for m in motion.markers] and motion.effects[-1].marker == "Hit"
    assert run_json("animation", "list", "-C", project, "--json")["animations"] == ["jab", "left_jab", "slow_jab"]
    assert run_json("animation", "generate", "jab", "--from", "punch", "-C", project, "--json", code=1)["errors"][0]["code"] == "SF004"
    assert run_json("animation", "bake", "nothing", "-C", project, "--json", code=1)["errors"][0]["code"] == "SF001"


def test_validate_and_render_commands(project):
    run("animation", "generate", "idle", "-C", project)
    assert run_json("animation", "validate", "idle", "-C", project, "--json")["status"] == "success"
    for extra, name in (([], "sheet.png"), (["--frame", "10"], "frame_10.png"), (["--flagged"], "flagged.png")):
        path = Path(run_json("animation", "render", "idle", *extra, "-C", project, "--json")["paths"][0])
        assert path.name == name and path.stat().st_size > 5000
    (project / "animations" / "bad.motion.yaml").write_text(json.dumps(pose(joints={"RightElbow": [-70, 0, 0]}) | {"name": "bad"}))
    result = run_json("animation", "validate", "bad", "-C", project, "--json", code=1)
    assert result["status"] == "error" and any(f["code"] == "SF914" for f in result["findings"])
    fixed = run_json("animation", "repair", "bad", "-C", project, "--json")
    assert Path(fixed["comparison"]).is_file() and not any(f["code"] == "SF914" for f in fixed["after"]["findings"])


def test_live_preview(fake, project):  # noqa: F811
    log = fake()
    run("animation", "generate", "punch", "-C", project)
    done = run_json("animation", "preview", "punch", "--live", "--shots", "2", "-C", project, "--json")
    assert len(done["screenshots"]) == 2
    assert "start_stop_play" in [c[0] for c in calls(log)]
    fake(mode="Play")
    assert run_json("animation", "preview", "punch", "--live", "-C", project, "--json", code=1)["errors"][0]["code"] == "SF505"
