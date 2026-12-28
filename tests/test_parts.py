"""Animation of models made of parts: the file, the checks, the pictures, the commands and the player."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml
from test_cli import run, run_json

from snowflake_vfx.diagnostics import CODES, SnowflakeError
from snowflake_vfx.motion import parts
from snowflake_vfx.motion.part_commands import STARTER

LUNE = os.environ.get("LUNE") or shutil.which("lune")


def starter(**change):
    data = yaml.safe_load(STARTER.format(name="chum"))
    data.update(change)
    return data


def rig(data=None, root=Path(".")):
    return parts.load_rig(parts.parse(data or starter()), root)


def codes(data):
    return {f.code for f in parts.check(rig(data), Path("."))}


def test_starter_is_clean_and_poses_follow_the_parent():
    r = rig()
    assert parts.check(r, Path(".")) == [] and r.holder == ["body", "head", "head"]
    clip = r.motion.clips["hit"]
    at, _, scale = r.bones_at(clip, 0.08)["head"]
    np.testing.assert_allclose(at, [0, 3 * 0.78, 0.8])  # carried along and squashed with the body
    np.testing.assert_allclose(scale, [1.2, 0.78, 1.2])
    for (at, turn, size), p in zip(r.pieces_at(clip, 0), r.pieces):
        np.testing.assert_allclose(at, p.at)
        np.testing.assert_allclose(turn, p.turn)
        np.testing.assert_allclose(size, p.size)


@pytest.mark.parametrize(("pattern", "name", "found"), [("P2..P10", "P9", True), ("P2..P10", "P11", False), ("P2..P10", "P", False),
                                                        ("Ear*", "EarLeft", True), ("P?", "P12", False), ("P1", "P1", True)])
def test_part_names(pattern, name, found):
    assert parts.matches(pattern, name) is found


def with_track(channel, keys, clip="hit", **more):
    data = starter()
    data["clips"][clip]["tracks"]["body"] = {channel: keys}
    data.update(more)
    return data


@pytest.mark.parametrize(("data", "code"), [
    (with_track("scale", [[0, [1, 1, 1]], [0.2, [3, 1, 1]], [0.4, [1, 1, 1]]]), "SF933"),
    (with_track("turn", [[0, [0, 0, 0]], [0.005, [40, 0, 0]], [0.4, [0, 0, 0]]]), "SF934"),
    (with_track("move", [[0, [0, 0, 0]], [1.6, [0, 1, 0]]], "idle"), "SF935"),
    (with_track("move", [[0, [0, 0, 0]], [0.2, [0, -1, 0]], [0.4, [0, 0, 0]]]), "SF936"),
    (starter(clips={"nothing": {"duration": 1, "tracks": {}}}, sequences={}), "SF937"),
    (starter(bones={"body": {"parts": ["Tail"]}, "head": {"parent": "body"}}), "SF931"),
    (starter(boxes=[]), "SF932"),
])
def test_checks_find(data, code):
    assert code in codes(data) and code in CODES


def test_full_turn_closes_a_loop():
    keys = [[0, [0, 0, 0]], [1.6, [0, 360, 0]]]
    data = with_track("turn", keys, "idle")
    data["bones"]["body"]["limits"] = {"turn": 360}
    assert codes(data) == set()


@pytest.mark.parametrize("change", [
    {"bones": {"a": {"parent": "b"}, "b": {}}}, {"sequences": {"x": [{"clip": "nope"}]}}, {"sequences": {"idle": [{"clip": "hit"}]}},
    {"clips": {"a": {"duration": 1, "tracks": {"body": {"move": [[2, [0, 0, 0]]]}}}}},
    {"clips": {"a": {"duration": 1, "tracks": {"body": {"move": [[0, [0, 0, 0]], [1, [0, 0, 0], "wobbly"]]}}}}},
])
def test_wrong_files_are_refused(change):
    with pytest.raises(SnowflakeError) as err:
        parts.parse(starter(**change))
    assert err.value.diagnostics[0].code == "SF930"


def test_commands(tmp_path):
    run("animation", "parts", "create", "chum", "--project", tmp_path)
    assert run_json("animation", "parts", "validate", "chum", "--project", tmp_path)["findings"] == []
    assert Path(run_json("animation", "parts", "render", "chum", "--count", "2", "--project", tmp_path)["paths"][0]).stat().st_size > 2000
    first = run_json("animation", "parts", "bake", "chum", "--project", tmp_path)
    folder = Path(first["folder"])
    old = {f: (folder / f).read_bytes() for f in first["files"]}
    run("animation", "parts", "bake", "chum", "--project", tmp_path)
    assert {f: (folder / f).read_bytes() for f in old} == old and set(old) == {"chum.package.rbxmx", "chum.preview.rbxlx"}


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
def test_player_moves_like_the_pictures(tmp_path):
    r = rig()
    package = tmp_path / "p.rbxmx"
    package.write_bytes(parts.package(r, tmp_path)["chum.package.rbxmx"])
    actions = [{"play": "idle"}, {"step": 0.5}, {"play": "hit", "options": {"add": True}}, {"step": 0.1}, {"step": 1}, {"stop": True},
               {"play": "react"}, {"step": 0.1}, {"step": 0.35}, {"step": 3}]
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"name": "chum", "actions": actions, "parts": [
        {"name": p.name, "size": list(p.size), "cframe": [*p.at, *p.turn.ravel()]} for p in r.pieces]}))
    done = subprocess.run([LUNE, "run", str(Path(__file__).parent / "luau" / "parts.luau"), str(package), str(job)],
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr or done.stdout
    seen = json.loads(done.stdout)

    def same(moment, clip, time):
        for got, (at, turn, size) in zip(seen["moments"][moment]["parts"], r.pieces_at(r.motion.clips[clip], time)):
            np.testing.assert_allclose(got["cframe"], [*at, *turn.ravel()], atol=0.02)
            np.testing.assert_allclose(got["size"], size, atol=0.02)

    same(1, "idle", 0.5)
    same(4, "idle", 0)  # 1.6 s later: the hit is over, the loop goes on
    for got, p in zip(seen["moments"][5]["parts"], r.pieces):  # stop: the resting shape
        np.testing.assert_allclose(got["cframe"][:3], p.at, atol=1e-5)
        np.testing.assert_allclose(got["size"], p.size, atol=1e-5)
    same(7, "hit", 0.1)
    assert [m.get("base") for m in seen["moments"]][6:] == ["hit", "hit", "idle", "idle"]
    assert seen["marks"] == ["hit:Impact", "hit:Impact"]
