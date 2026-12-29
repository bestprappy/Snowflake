"""Snowflake Model: shapes, building, texture coordinates, checks, simplifying, weights, files and commands."""

import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest
import yaml
from test_cli import run_json

from snowflake_vfx.diagnostics import CODES
from snowflake_vfx.model import builder, checks, export, preview, simplify, skin, solid
from snowflake_vfx.model.commands import LIBRARY
from snowflake_vfx.model.spec import ModelSpec

LUNE = os.environ.get("LUNE") or shutil.which("lune")
READY = sorted(p.name.split(".")[0] for p in LIBRARY.glob("*.model.yaml"))


def raw(name="donut", **changes):
    return yaml.safe_load((LIBRARY / f"{name}.model.yaml").read_text(encoding="utf-8")) | changes


def made(name="donut", **changes):
    return builder.build(ModelSpec.model_validate(raw(name, **changes)))


def one(shape, **more):
    component = {k: v for k, v in more.items() if k in ("ops", "at", "turn", "array", "mirror", "scatter", "smooth", "group")}
    rest = {k: v for k, v in more.items() if k not in component}
    return builder.build(ModelSpec.model_validate({"name": "x", "components": [{"name": "a", "shape": shape, "color": "#FF0000", **component}], **rest}))


def closed(m):
    f = checks.measure(m)
    return not any(f[k] for k in ("open_edges", "crowded_edges", "inward_pieces", "twisted_edges", "empty_triangles"))


def volume(m):
    a, b, c = (m.v[m.tris[:, i]] for i in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


SHAPES = {
    "box": {"kind": "box", "size": [1, 2, 3], "cuts": [2, 1, 3]}, "sphere": {"kind": "sphere", "size": [1, 2, 1]}, "capsule": {"kind": "capsule", "radius": 0.3, "height": 2},
    "cylinder": {"kind": "cylinder", "radius": 1, "height": 2}, "cone": {"kind": "cylinder", "radius": 1, "height": 2, "top": 0},
    "torus": {"kind": "torus", "radius": 2, "tube": [0.5, 0.5]}, "lathe": {"kind": "lathe", "profile": [[0, 0], [1, 0], [0.5, 1], [0, 1.5]]},
    "pipe": {"kind": "lathe", "closed": True, "profile": [[0.5, 0], [1, 0], [1, 2], [0.5, 2]]},
    "extrude": {"kind": "extrude", "depth": 0.5, "outline": {"shape": "rect", "size": [3, 2], "round": 0.3}, "holes": [{"shape": "circle", "radius": 0.5, "steps": 8}]},
    "star": {"kind": "extrude", "depth": 0.5, "outline": {"shape": "star", "radius": 1, "inner": 0.5}},
    "sweep": {"kind": "sweep", "outline": {"shape": "circle", "radius": 0.2, "steps": 6}, "path": [[0, 0, 0], [0, 1, 0], [1, 1.5, 0]], "scale": [1, 0.5]},
    "loft": {"kind": "loft", "sections": [{"z": -1, "size": [1, 1]}, {"z": 0, "size": [2, 1], "square": 1}, {"z": 1, "size": [0.5, 0.5]}]},
}


@pytest.mark.parametrize("name", SHAPES)
def test_every_shape_is_closed_and_faces_outward(name):
    m = one(SHAPES[name])
    assert closed(m) and volume(m) > 0


def test_sizes_are_what_the_file_says():
    assert np.ptp(one(SHAPES["box"]).v, axis=0) == pytest.approx([1, 2, 3])
    assert volume(one(SHAPES["box"])) == pytest.approx(6)
    m = one(SHAPES["box"], size=9, pivot="center")
    assert np.ptp(m.v, axis=0).max() == pytest.approx(9) and m.v.min(0) == pytest.approx(-m.v.max(0))
    assert one(SHAPES["box"], at=[5, 5, 5]).v[:, 1].min() == pytest.approx(0)


@pytest.mark.parametrize("op", [{"op": "bevel", "width": 0.1, "segments": 2}, {"op": "extrude", "faces": "top", "amount": 0.5, "inset": 0.2}, {"op": "inset", "faces": "front", "amount": 0.2},
                                {"op": "twist", "amount": 40}, {"op": "taper", "amount": 0.5}, {"op": "bend", "amount": 60}, {"op": "bulge", "amount": 0.4, "axis": "z"}, {"op": "jitter", "amount": 0.03}])
def test_operations_keep_the_mesh_closed(op):
    before, after = one(SHAPES["box"]), one(SHAPES["box"], ops=[op])
    assert closed(after) and volume(after) > 0 and after.digest() != before.digest()


def test_the_hole_of_a_donut_goes_through():
    m = made()
    a, b, c = (m.v[m.tris[:, i]][:, [0, 2]] for i in range(3))
    # A line straight down through the middle meets no triangle.
    side = [np.sign(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]) for p, q in ((a, b), (b, c), (c, a))]
    assert not (np.abs(sum(side)) == 3).any()
    with pytest.raises(ValueError, match="close the hole"):
        one({"kind": "torus", "radius": 0.5, "tube": [0.5, 0.2]})


def test_arrays_mirrors_and_scatter():
    row = one(SHAPES["sphere"], array={"count": 3, "step": [4, 0, 0]})
    assert checks.measure(row)["pieces"] == 3 and np.ptp(row.v[:, 0]) == pytest.approx(9, abs=0.1)
    ring = one(SHAPES["sphere"], at=[5, 0, 0], array={"count": 4, "around": "y"}, pivot="origin")
    assert ring.v[:, 0].max() == pytest.approx(ring.v[:, 2].max(), abs=0.1)
    pair = one(SHAPES["box"], at=[3, 0, 0], mirror="x", pivot="origin")
    assert closed(pair) and pair.v[:, 0].min() == pytest.approx(-pair.v[:, 0].max())
    donut = made()
    icing, sprinkles = donut.v[np.unique(donut.tris[donut.component == 1])], donut.v[np.unique(donut.tris[donut.component == 2])]
    assert checks.measure(donut)["pieces"] == 24 and sprinkles[:, 1].min() > icing[:, 1].min()


@pytest.mark.parametrize("name", READY)
def test_ready_models_are_clean_and_always_the_same(name):
    m = made(name)
    assert m.digest() == made(name).digest()
    found = [d for d in checks.check(m) + skin.check(m)]
    assert not found, found
    assert closed(m)
    if name in ("donut", "pizza"):
        assert m.digest() != made(name, seed=99).digest()


@pytest.mark.parametrize("name", READY)
def test_simpler_versions_stay_whole(name):
    m = made(name, texture="baked", budget={"max_triangles": 3000, "texture": 256})
    assert checks.measure(m)["uv_overlap"] < 0.002
    for share, x in zip(m.spec.lods, simplify.lods(m)):
        assert x.triangles <= m.triangles * share * 1.15
        assert not [d for d in checks.check(x) if d.severity == "error"]
        assert np.ptp(x.v, axis=0) == pytest.approx(np.ptp(m.v, axis=0), rel=0.12)


def test_simplifying_a_flat_box_changes_nothing_you_can_see():
    m = one({"kind": "box", "size": [2, 2, 2], "cuts": [6, 6, 6]}, smooth=0)
    x = simplify.simplify(m, 12)
    assert x.triangles < 60 and volume(x) == pytest.approx(8) and closed(x)


def test_baked_texture_has_every_colour_and_no_empty_seams():
    m = made("blaster", texture="baked", shade=0, budget={"max_triangles": 3000, "texture": 256})
    for t in range(0, len(m.tris), 37):
        uv = np.mean([m.uv[int(p), int(m.chart[t])] for p in m.tris[t]], 0)
        x, y = np.clip((uv * 256).astype(int), 0, 255)
        near = m.texture[max(y - 1, 0) : y + 2, max(x - 1, 0) : x + 2, :3].reshape(-1, 3) / 255
        assert np.abs(near - builder.rgb_of(m, m.colors[m.paint[t]])).sum(1).min() < 0.02


def test_smooth_and_flat_light():
    round_, flat = one(SHAPES["sphere"], style="stylized"), one(SHAPES["sphere"], style="low_poly")
    n = flat.corner_normals()
    assert np.allclose(n[:, 0], n[:, 1]) and not np.allclose(round_.corner_normals()[:, 0], round_.corner_normals()[:, 1])


def broken(m, **changes):
    return {d.code for d in checks.check(builder.replace(m, **changes))}


def test_checks_find_each_fault():
    m = one(SHAPES["box"])
    assert not checks.check(m)
    keep = {k: getattr(m, k)[1:] for k in ("component", "shell", "paint", "chart")}
    assert "SF973" in broken(m, tris=m.tris[1:], **keep)
    assert "SF975" in broken(m, tris=m.tris[:, ::-1])
    twice = {k: np.concatenate([getattr(m, k), getattr(m, k)[:1]]) for k in ("tris", "component", "shell", "paint", "chart")}
    assert "SF974" in broken(m, **twice)
    v = m.v.copy()
    v[m.tris[0, 0]] = v[m.tris[0, 1]]
    assert "SF976" in broken(m, v=v)
    assert "SF979" in broken(m, v=m.v * 500)
    assert "SF978" in broken(m, v=m.v * [0.005, 1, 1])
    assert "SF972" in broken(m, spec=m.spec.model_copy(update={"budget": m.spec.budget.model_copy(update={"max_triangles": 5})}))
    baked = one(SHAPES["box"], texture="baked")
    assert "SF977" in broken(baked, uv=dict.fromkeys(baked.uv, (0.5, 0.5)) | {k: (x % 0.3, y % 0.3) for k, (x, y) in baked.uv.items()})
    assert "SF980" in {d.code for d in checks.check(one(SHAPES["box"], at=[50, 0, 0], pivot="origin"))}
    assert {f"SF9{i}" for i in range(70, 84)} <= set(CODES)


# --- weights

def test_weights_bend_a_simple_shape():
    m = made("tentacle")
    rig = skin.bones(m)
    points = m.v[np.unique(m.tris)]
    w = skin.weights(points, rig)
    assert w.sum(1) == pytest.approx(1) and ((w > 0).sum(1) <= skin.MOST).all()
    assert skin.bend(points, rig, w, {}) == pytest.approx(points)
    bent = skin.bend(points, rig, w, {"middle": builder.rotation((60, 0, 0))})
    low, high = points[:, 1] < 1.0, points[:, 1] > 4.6
    assert np.abs(bent[low] - points[low]).max() < 0.1 and np.linalg.norm(bent[high] - points[high], axis=1).min() > 1


def test_weights_say_when_they_are_not_good_enough():
    legs = {"kind": "capsule", "radius": 0.5, "height": 3}
    spec = {"name": "legs", "pivot": "origin", "components": [{"name": n, "shape": legs, "color": "#FF0000", "at": [x, 0, 0]} for n, x in (("a", -0.52), ("b", 0.52))],
            "bones": {"left": {"at": [-0.52, 1, 0]}, "left_foot": {"at": [-0.52, -1, 0], "parent": "left"}, "right": {"at": [0.52, 1, 0]}, "right_foot": {"at": [0.52, -1, 0], "parent": "right"},
                      "lost": {"at": [30, 0, 0]}}}
    found = [d.message for d in skin.check(builder.build(ModelSpec.model_validate(spec)))]
    assert any("not neighbours" in x for x in found) and any("lost" in x for x in found)


# --- files

def test_exports_hold_the_whole_model(tmp_path):
    m = made("blaster")
    names = {p.name for p in export.write(m, simplify.lods(m), tmp_path)}
    assert names == {"blaster.obj", "blaster.mtl", "blaster.png", "blaster.glb", "blaster.rbxmx", "blaster_lod1.glb", "blaster_lod2.glb"}
    text = (tmp_path / "blaster.obj").read_text()
    assert text.count("\nf ") == m.triangles and text.count("\no ") == 4
    glb = (tmp_path / "blaster.glb").read_bytes()
    magic, version, length, head, kind = struct.unpack("<4sIII4s", glb[:20])
    scene = json.loads(glb[20 : 20 + head])
    assert (magic, version, length, kind) == (b"glTF", 2, len(glb), b"JSON")
    assert sum(scene["accessors"][x["primitives"][0]["indices"]]["count"] for x in scene["meshes"]) == m.triangles * 3
    assert {x["name"] for x in scene["nodes"]} == {"Body", "Barrel", "Magazine", "Trigger"}
    assert all(len(p.read_text()) < 200_000 or p.suffix != ".luau" for p in tmp_path.iterdir() if p.suffix == ".luau")


def test_runtime_data_carries_bones_and_versions():
    m = made("tentacle")
    d = export.data(m, simplify.lods(m))
    assert [len(v) for v in d["versions"]] == [1, 1, 1] and [b["parent"] for b in d["bones"]] == [None, "root", "low", "middle"]
    group = d["versions"][0][0]
    assert len(group["bones"]) == len(group["weights"]) == len(group["vertices"]) // 3
    assert all(abs(sum(w) - 1) < 0.01 for w in group["weights"])


def run_module(m, folder, budget=80):
    export.write(m, simplify.lods(m), folder)
    script = Path(__file__).parent / "luau" / "model.luau"
    run = subprocess.run([LUNE, "run", str(script), str(folder / f"{m.spec.name}.rbxmx"), str(budget)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr or run.stdout
    return json.loads(run.stdout)


@pytest.mark.skipif(not LUNE, reason="needs Lune")
@pytest.mark.parametrize("name", READY)
def test_the_roblox_module_builds_the_same_model(name, tmp_path):
    m = made(name)
    out = run_module(m, tmp_path)
    assert [sum(p["triangles"] for p in v) for v in out["versions"]] == [m.triangles, *(x.triangles for x in simplify.lods(m))]
    parts = out["versions"][0]
    low = np.min([np.subtract(p["at"], np.divide(p["size"], 2)) for p in parts], 0)
    assert low == pytest.approx(m.v[np.unique(m.tris)].min(0), abs=0.01) and all(p["textured"] for p in parts)
    # Made once and shared, one mesh in memory at a time, and nothing editable stays behind.
    assert out["again"] == 0 and out["images"] == 1 and out["left"] == 0 and out["peakMiB"] < 11
    assert [b["name"] for b in parts[0]["bones"]] == list(m.spec.bones)


@pytest.mark.skipif(not LUNE, reason="needs Lune")
def test_the_roblox_module_says_when_there_is_no_memory(tmp_path):
    out = run_module(made("donut"), tmp_path, budget=1)
    assert not out["versions"] and "memory" in out["why"]


def test_pictures_show_the_colours():
    img = np.asarray(preview.picture(made(), size=120)).astype(int)
    assert ((img[..., 0] - img[..., 1]) > 90).sum() > 500  # the icing
    assert preview.sheet(made("tentacle"), size=64).size == (256, 256)


# --- commands

def test_guided_mode_stops_for_every_approval(tmp_path):
    p = ("--project", tmp_path)
    run_json("model", "create", "ring", "--from", "donut", *p)
    blocked = lambda *a: run_json("model", *a, *p, code=1)["errors"][0]["code"]
    assert blocked("blockout", "ring") == "SF981" and blocked("approve", "ring", "topology") == "SF981"
    run_json("model", "approve", "ring", "design", *p)
    assert blocked("build", "ring") == "SF981"
    run_json("model", "blockout", "ring", *p)
    run_json("model", "approve", "ring", "blockout", *p)
    out = run_json("model", "build", "ring", *p)
    assert out["stats"]["open_edges"] == 0 and blocked("export", "ring") == "SF981"
    run_json("model", "approve", "ring", "topology", *p)
    assert len(run_json("model", "export", "ring", *p)["files"]) == 7
    # A new colour keeps the approvals; a new shape takes the last one back; a new size takes the sizes back too.
    assert run_json("model", "revise", "ring", "--set", "components.icing.color=blue", *p)["approved"] == {"design": True, "blockout": True, "topology": True}
    assert run_json("model", "revise", "ring", "--set", "components.sprinkles.shape.rings=2", *p)["approved"] == {"design": True, "blockout": True, "topology": False}
    assert run_json("model", "revise", "ring", "--set", "components.dough.shape.radius=1.6", *p)["approved"]["blockout"] is False
    assert len(list((tmp_path / "models" / "history").iterdir())) == 3


def test_automatic_mode_runs_through(tmp_path):
    p = ("--project", tmp_path)
    run_json("model", "create", "crate", "--mode", "automatic", "--style", "low_poly", *p)
    assert run_json("model", "build", "crate", *p)["status"] == "success"
    for c in ("unwrap", "texture", "validate", "inspect", "preview", "export"):
        assert run_json("model", c, "crate", *p)["status"] == "success", c
    small = run_json("model", "create", "ring", "--from", "donut", "--mode", "automatic", *p) and run_json("model", "optimize", "ring", "--triangles", "600", *p)
    assert small["before"] > 1000 and small["stats"]["triangles"] <= 600
    assert run_json("model", "build", "ring", *p)["stats"]["triangles"] <= 600


def test_mistakes_are_explained(tmp_path):
    p = ("--project", tmp_path)
    error = lambda *a: run_json("model", *a, *p, code=1)["errors"][0]
    assert error("build", "nothing")["code"] == "SF001"
    assert "planned" in error("create", "a", "--style", "anime")["message"] and "not known" in error("create", "a", "--style", "clay")["message"]
    run_json("model", "create", "a", "--mode", "automatic", *p)
    assert error("revise", "a", "--set", "components.nobody.color=main")["code"] == "SF005"
    assert "palette" in error("revise", "a", "--set", "components.body.color=pink")["message"]
    assert error("revise", "a", "--set", "components.body.shape.size=[1, -2, 1]")["code"] == "SF970"
    run_json("model", "revise", "a", "--set", "budget.max_triangles=20", *p)
    assert error("build", "a")["code"] == "SF972" and error("export", "a")["code"] == "SF972"


def test_bevel_needs_a_closed_mesh():
    s = solid.box((1, 1, 1))
    with pytest.raises(ValueError, match="closed"):
        solid.bevel(solid.Solid(s.v, s.faces[1:]), 0.1)
