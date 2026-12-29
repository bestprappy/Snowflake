"""Rigs for anything: proposals, checks, ready-made movements, reaching, blending, libraries, and the player's joints and layers."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml
from test_cli import run_json

from snowflake_vfx import roblox
from snowflake_vfx.diagnostics import CODES, SnowflakeError
from snowflake_vfx.motion import bones, moves, parts
from snowflake_vfx.motion.rig_commands import rig_of

LUNE = os.environ.get("LUNE") or shutil.which("lune")


def piece(name, size, at):
    return parts.Piece(name, np.array(size, float), np.array(at, float), np.eye(3), (1, 1, 1))


def both(size, at, first):
    return [piece(f"P{first}", size, [-at[0], *at[1:]]), piece(f"P{first + 1}", size, at)]


PET = [piece("P1", [2, 1.6, 2.4], [0, 1, 0.2]), piece("P2", [1.6, 1.5, 1.5], [0, 2.4, -0.4]), *both([.5, .6, .6], [.6, .25, -.5], 3), *both([.5, .6, .6], [.6, .25, .9], 5),
       *both([.4, .8, .3], [.5, 3.4, -.3], 7), piece("P9", [.4, .4, .6], [0, 1.2, 1.7]), *both([.2, .3, .1], [.35, 2.5, -1.2], 10)]
GUN = [piece("P1", [.6, .7, 2], [0, .4, .5]), piece("P2", [.3, .3, 1.4], [0, .4, -1.1]), piece("P3", [.4, .8, .4], [0, -.2, -.1]), piece("P4", [.3, .2, .8], [0, .85, .3]),
       piece("P5", [.4, .9, .4], [0, -.2, .9])]
BOX = [piece("P1", [4, 3, 3], [0, 1.5, 0]), piece("P2", [4.4, .4, 3.4], [0, 3.2, 0]), piece("P3", [1, 1, 1], [0, 3.9, 0])]
BOSS = [piece("P1", [6, 6, 6], [0, 3.5, 0]), *both([2, 2, 2], [4, 2.5, -1], 2), piece("P4", [2.5, .8, 2.5], [0, 7, 0])]


def holders(pieces, kind):
    rig = bones.propose("x", pieces, kind)
    motion = parts.parse({k: v for k, v in rig.items() if k in parts.PartMotion.model_fields and k != "model"} | {"clips": {"n": {"duration": 1, "tracks": {}}}})
    return dict(zip([p.name for p in pieces], parts.Rig(motion, pieces).holder)), rig


@pytest.mark.parametrize(("pieces", "kind", "want"), [
    (PET, "quadruped", {"P1": "body", "P2": "head", "P3": "leg_fl", "P4": "leg_fr", "P5": "leg_bl", "P6": "leg_br", "P7": "ear_l", "P8": "ear_r", "P9": "tail", "P10": "head"}),
    (GUN, "gun", {"P1": "body", "P2": "barrel", "P3": "magazine", "P4": "slide", "P5": "body"}),
    (BOX, "box", {"P1": "body", "P2": "lid", "P3": "lid"}),
    (BOSS, "boss", {"P1": "body", "P2": "arm_l", "P3": "arm_r", "P4": "crown"}),
    (PET, "blob", {"P1": "body", "P9": "body"}),
])
def test_proposals(pieces, kind, want):
    held, rig = holders(pieces, kind)
    assert {k: held[k] for k in want} == want
    if kind == "box":
        assert rig["bones"]["lid"]["at"] == [0, 3, 1.7]  # the back edge


def test_ring_has_no_head_and_names_win():
    ring = [piece(f"P{i}", [1, 1, 1], [2 * np.cos(i), 3 + 2 * np.sin(i), 0]) for i in range(1, 8)]
    assert set(holders(ring, "boss")[0].values()) == {"body"}
    assert holders([*ring, piece("HeadTop", [.1, .1, .1], [0, 0, 0])], "biped")[0]["HeadTop"] == "head"


@pytest.mark.parametrize("kind", moves.MOVES)
@pytest.mark.parametrize(("weight", "energy", "speed"), [(1, 1, 1), (3, 1, 1), (0.4, 1.3, 1.2)])
def test_movements_pass_their_own_checks(kind, weight, energy, speed):
    tree = {n: {**bones.ANY, **({"parent": p} if p else {})} for n, p in bones.PRESETS[kind][1].items()}
    motion = parts.parse({"version": 1, "name": "x", "boxes": [{"name": "P1", "size": [1, 1, 1], "at": [0, 0.5, 0]}], "bones": tree,
                          "clips": moves.make(kind, weight, speed, energy, bones=list(tree)), "sequences": moves.SEQUENCES.get(kind, {})})
    assert [f for f in parts.check(parts.load_rig(motion, Path(".")), Path(".")) if f.code != "SF932" and f.severity == "error"] == []


def test_movements_scale_with_size():
    small, big = (moves.make("boss", size=s, only=["intro"])["intro"]["tracks"]["body"]["move"][0][1][1] for s in (2, 20))
    assert big == pytest.approx(10 * small)
    with pytest.raises(SnowflakeError):
        moves.make("boss", only=["moonwalk"])


def test_foot_stays_while_the_body_moves():
    data = {"version": 1, "name": "leg", "ground": None, "bones": {"body": {"at": [0, 2, 0]}, "thigh": {"parent": "body", "at": [0.5, 2, 0]}, "shin": {"parent": "thigh", "at": [0.5, 1.05, -0.1]}},
            "chains": {"leg": {"upper": "thigh", "lower": "shin", "end": [0.5, 0, 0]}},
            "clips": {"bob": {"duration": 1, "tracks": {"body": {"move": [[0, [0, 0, 0]], [0.5, [0, -0.5, 0.2], "smooth"], [1, [0, 0, 0], "smooth"]]}}, "reach": {"leg": [[0, [0, 0, 0]]]}}}}
    rig = parts.load_rig(parts.parse(data), Path("."))
    for t in np.linspace(0, 1, 9):
        at, turn, _ = rig.bones_at(rig.motion.clips["bob"], t)["shin"]
        np.testing.assert_allclose(at + turn @ (np.array([0.5, 0, 0]) - [0.5, 1.05, -0.1]), [0.5, 0, 0], atol=0.01)


def project(tmp_path):
    (tmp_path / "rigs").mkdir()
    for name, pieces in (("pet", PET), ("gun", GUN), ("box", BOX)):
        rows = [{"name": p.name, "size": list(p.size), "cframe": [*p.at, *p.turn.ravel()], "color": [1, 1, 1]} for p in pieces]
        (tmp_path / "rigs" / f"{name}.parts.json").write_text(json.dumps({"scale": 1, "parts": rows}))
    return tmp_path


def test_check_finds_wrong_rigs(tmp_path):
    root = project(tmp_path)
    run_json("animation", "rig", "propose", "pet", "--type", "quadruped", "--project", root)
    assert bones.check(rig_of("pet", root)[0], "quadruped") == []
    path = root / "rigs" / "pet.bones.yaml"
    good = yaml.safe_load(path.read_text())

    def codes(**change):
        path.write_text(yaml.safe_dump(good | {"bones": {**good["bones"], **change}}, sort_keys=False))
        return {f.code for f in bones.check(rig_of("pet", root)[0], "quadruped")}

    assert "SF961" in codes(tail=good["bones"]["tail"] | {"at": [0, 9, 0]})
    assert "SF931" in codes(tail=good["bones"]["tail"] | {"parts": ["Nope"]})
    assert "SF932" in codes(extra={"parent": "body", "at": [0, 0, 0]})
    with pytest.raises(SnowflakeError):  # a cycle
        codes(body=good["bones"]["body"] | {"parent": "head"})
    path.write_text(yaml.safe_dump(good, sort_keys=False))
    assert {f.code for f in bones.check(rig_of("pet", root)[0], "quadruped", 5000)} == {"SF962"} and {"SF960", "SF961", "SF962", "SF963"} <= set(CODES)


def test_file_with_rig_and_movements(tmp_path):
    root = project(tmp_path)
    run_json("animation", "rig", "propose", "gun", "--type", "gun", "--project", root)
    (root / "animations").mkdir()
    (root / "animations" / "toy.parts.yaml").write_text("version: 1\nname: toy\nrig: gun\nground: null\nmovements: {weight: 1.5, only: [fire, heavy_fire]}\n")
    assert run_json("animation", "parts", "validate", "toy", "--project", root)["clips"] == ["fire", "heavy_fire"]
    out = run_json("animation", "parts", "blend", "toy", "fire", "heavy_fire", "--as", "medium", "--project", root)
    motion = parts.parse(parts.expand(yaml.safe_load(Path(out["path"]).read_text()), root))
    a, m, b = (motion.clips[n].duration for n in ("fire", "medium", "heavy_fire"))
    assert m == pytest.approx((a + b) / 2, abs=1e-3)


def lune(tmp_path, job):
    path = tmp_path / "job.json"
    path.write_text(json.dumps(job))
    done = subprocess.run([LUNE, "run", str(Path(__file__).parent / "luau" / "rigs.luau"), str(tmp_path / "lib.rbxmx"), str(path)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr or done.stdout
    return json.loads(done.stdout)


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
def test_library_moves_parts_joints_and_bones_alike(tmp_path):
    project(tmp_path)
    run_json("animation", "rig", "propose", "pet", "--type", "quadruped", "--project", tmp_path)
    rig = rig_of("pet", tmp_path)[1]
    (tmp_path / "lib.rbxmx").write_text(roblox.to_xml([parts.library("lib", {"pet": rig, "calm": rig | {"style": "calm"}}, {"calm": {"type": "quadruped", "energy": 0.5}})]))
    rows = [{"name": p.name, "size": list(p.size), "cframe": [*p.at, *p.turn.ravel()]} for p in PET]
    base = {"rig": "pet", "parts": rows}
    walk = [{"play": "walk"}, {"step": 0.15}]
    by_parts = lune(tmp_path, base | {"actions": walk})
    by_joints = lune(tmp_path, base | {"joints": True, "actions": walk})
    a, b = (np.array([r[:3] for r in x["moments"][-1]]) for x in (by_parts, by_joints))
    rest = np.array([p.at for p in PET])
    assert by_parts["drive"] == "parts" and by_joints["drive"] == "joints" and np.abs(a - rest).max() > 0.1
    # Joints cannot scale, so compare the parts that turn: the squash moves places by at most its amount.
    np.testing.assert_allclose(a, b, atol=0.35)
    np.testing.assert_allclose([r[3:] for r in by_parts["moments"][-1]], [r[3:] for r in by_joints["moments"][-1]], atol=1e-3)
    # A layer with a mask leaves the other bones alone; a finished layer is gone.
    layer = lune(tmp_path, base | {"actions": [*walk, {"play": "hit", "options": {"layer": "x", "mask": ["tail", "ear_l"], "fade": 0}}, {"step": 0}, {"step": 3}]})
    np.testing.assert_allclose(layer["moments"][3][0], by_parts["moments"][1][0], atol=1e-4)
    assert layer["layers"] == 0
    # Blending: 0 and 1 are the clips themselves, a half is in between.
    lift = [lune(tmp_path, base | {"actions": [{"blend": ["idle", "walk", w]}, {"step": 0.15}]})["moments"][-1][0][1] for w in (0, 0.5, 1)]
    assert min(lift[0], lift[2]) < lift[1] < max(lift[0], lift[2])
    # A model whose named parts are somewhere else is moved in one piece.
    changed = [r | {"cframe": [r["cframe"][0], 9, *r["cframe"][2:]]} if r["name"] == "P9" else r for r in rows]
    whole = lune(tmp_path, {"rig": "pet", "parts": changed, "actions": walk})["moments"][-1]
    turns = np.array([r[3:] for r in whole])
    np.testing.assert_allclose(turns, turns[:1].repeat(len(turns), 0), atol=1e-4)
