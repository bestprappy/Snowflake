"""Runs the generated Luau and checks that it matches the Python renderer.

Needs Lune (https://github.com/lune-org/lune) on PATH or in $LUNE, and is skipped without it.
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from snowflake_vfx import assets, curves, mesh, render, roblox
from snowflake_vfx.build import Result
from snowflake_vfx.compiler import item_rows
from snowflake_vfx.emitters import with_emitters
from snowflake_vfx.spec import parse_effect

LUNE = os.environ.get("LUNE") or shutil.which("lune")
pytestmark = pytest.mark.skipif(not LUNE, reason="Lune is not installed")
TIMES = [0.05, 0.2, 0.45, 0.9, 1.0, 1.4, 1.9, 2.15]
ORIGIN, YAW = [10.0, 3.0, -5.0], 0.7


def play(ice, folder, **options):
    model = folder / "effect.rbxmx"
    model.write_bytes(ice.files[f"{ice.effect.name}.rbxmx"])
    request = folder / "request.json"
    request.write_text(json.dumps({"model": str(model), "times": TIMES, "origin": ORIGIN, "yaw": YAW} | options))
    harness = Path(__file__).parent / "luau" / "harness.luau"
    run = subprocess.run([LUNE, "run", str(harness), str(request)], capture_output=True, text=True, timeout=120,
                         check=False)
    assert run.returncode == 0, run.stderr or run.stdout
    return json.loads(run.stdout)


@pytest.fixture(scope="module")
def played(ice, tmp_path_factory):
    return play(ice, tmp_path_factory.mktemp("luau"))


def to_world(p):
    return mesh.rotation(0, YAW, 0) @ np.asarray(p) + ORIGIN


def test_textures_survive_packing(ice, played):
    expected = sorted(hashlib.sha256(t.rgba.tobytes()).hexdigest() for t in ice.build.textures.values())
    assert sorted(played["hashes"]) == expected


def test_meshes_match_the_renderer(ice, played):
    seen = 0
    for time, frame in zip(TIMES, played["frames"], strict=True):
        expected = []
        for verts, uvs, _, _, _, opacity, _, normals in render.Renderer(ice.build, 64, 36).instances(time):
            if normals is None:
                continue
            n = len(verts)
            rows = [x for i in (0, n // 2, n - 1) for x in (to_world(verts[i]), [*uvs[i], 0])]
            expected.append(np.append(np.array(rows).ravel(), max(0.02, 1 - opacity)))
        actual = [np.append(np.array(m["points"]).ravel(), m["transparency"]) for m in frame["meshes"]]
        assert len(actual) == len(expected), f"visible meshes at {time}s"
        # The order of instances is not defined in Luau, so match each part to its nearest counterpart.
        for e in expected:
            best = min(range(len(actual)), key=lambda k: np.abs(actual[k] - e).max())
            np.testing.assert_allclose(actual.pop(best), e, atol=0.02)
            seen += 1
    assert seen > 50


def test_billboards_match(ice, played):
    seen = 0
    for time, frame in zip(TIMES, played["frames"], strict=True):
        expected = []
        for ir in ice.build.layers:
            if ir["kind"] != "particles" or "mesh" in ir:
                continue
            tex = ice.build.textures[ir["texture"]]
            for row in item_rows(ir):
                age = time - row[0]
                t = age / row[1]
                if not 0 <= t < 1:
                    continue
                pos = mesh.rotation(*ir["rotation"]) @ render.particle_offset(ir, row, age) + ir["position"]
                f = min(int(t * tex.frames), tex.frames - 1)
                h, w = tex.rgba.shape[:2]
                rect = [f % tex.cols * w / tex.cols, f // tex.cols * h / tex.rows]
                expected.append([*to_world(pos), curves.lookup(ir["scale"], t, 3, 0) * row[8], *rect,
                                 math.degrees(row[12] + row[13] * age), 1 - curves.lookup(ir["opacity"], t)])
        actual = [[*b["position"], b["size"][0], *b["rect"], b["rotation"], b["transparency"]] for b in frame["boards"]]
        assert len(actual) == len(expected), f"visible billboards at {time}s"
        if expected:
            np.testing.assert_allclose(actual, expected, atol=0.02)
        seen += len(expected)
    assert seen > 30


def test_long_data_is_packed_and_plays_the_same(ice, played, tmp_path, monkeypatch):
    monkeypatch.setattr(roblox, "CHUNK", 9_000)
    packed = Result(ice.effect, cache=ice.cache)
    assert "packed = " in packed.files["luau/Data.luau"].decode()
    names = [c.name for c in packed.module.children]
    assert "Data_2" in names and max(len(c.props[0][2]) for c in packed.module.children if "_" in c.name) < 9_100
    for frame, expected in zip(play(packed, tmp_path)["frames"], played["frames"], strict=True):
        # Instances come in no defined order.
        ours, theirs = (sorted((m["name"], m["transparency"], *np.ravel(m["points"])) for m in f["meshes"])
                        for f in (frame, expected))
        assert [m[0] for m in ours] == [m[0] for m in theirs]
        if ours:
            np.testing.assert_allclose([m[1:] for m in ours], [m[1:] for m in theirs], atol=1e-3)
        assert len(frame["boards"]) == len(expected["boards"]) and frame["light"] == expected["light"]


def test_playback_cleans_up_and_reuses_instances(ice, played):
    assert played["leftovers"] == 0
    assert played["idle"] == 1
    assert played["images"] == len(ice.build.textures) + 1  # plus the shared white emissive mask


def test_destroy_frees_all_editable_memory(played):
    assert played["unfreed"] == 0


def test_live_update_data_plays_the_same(ice, played, tmp_path):
    out = play(ice, tmp_path, data=json.dumps(ice.data, default=lambda v: v.item()))
    def ordered(frames):
        return [(f["boards"], sorted(map(json.dumps, f["meshes"]))) for f in frames]
    assert out["hashes"] and ordered(out["frames"]) == ordered(played["frames"])


def test_editable_memory_stays_far_below_the_limit(played):
    # Regression: keeping every mesh editable used up a playtest's 80 MiB, so ice_combo did not load.
    # Pictures and meshes become static content one at a time, so there is never more than one new mesh and the sweeps.
    assert played["peakMiB"] < 16


def test_effect_still_plays_without_room_for_the_sweep(ice, tmp_path):
    frames = play(ice, tmp_path, budgetMiB=10.5)["frames"]
    assert sum(len(f["meshes"]) for f in frames) > 50


# --- Published effects ---


def publish(effect):
    """A result whose assets are uploaded, and what those uploads contain."""
    ids = {}

    def find(build):
        ids.update({(a.kind, a.local): 1000 + i for i, a in enumerate(assets.needed(build))})
        return ids

    result = Result(effect, find_assets=find)
    return result, {f"rbxassetid://{ids['mesh', k]}": {"vertices": m.mesh.vertices.tolist(), "uvs": m.mesh.uvs.tolist()}
                    for k, m in result.build.meshes.items()}


@pytest.fixture(scope="module")
def published(ice, tmp_path_factory):
    result, uploads = publish(ice.effect)
    return result, uploads, play(result, tmp_path_factory.mktemp("published"), uploads=uploads)


def test_published_effect_carries_no_assets(ice, published):
    result, _, out = published
    assert result.stats["package_bytes"] < ice.stats["package_bytes"] / 20
    assert not out["hashes"] and out["images"] == 0 and out["paused"] and out["surfaces"] > 0


def test_published_meshes_match_the_embedded_ones(played, published):
    for a, b in zip(played["frames"], published[2]["frames"], strict=True):
        def rows(frame):
            return sorted([np.round(np.append(np.ravel(m["points"]), m["transparency"]), 3).tolist() for m in frame["meshes"]])
        assert len(a["meshes"]) == len(b["meshes"])
        np.testing.assert_allclose(rows(a), rows(b), atol=0.05)


def test_emitters_follow_the_effect_file(ice, published):
    result, _, out = published
    glitter = next(ir for ir in result.build.layers if ir["name"] == "glitter")
    source = next(x for x in ice.effect.layers if x.name == "glitter")
    sent = [e for e in out["emitted"] if e["name"] == "glitter"]
    assert 0 < sum(e["count"] for e in sent) <= source.count
    first = min(e["time"] for e in sent)
    assert first == min(t for t in TIMES if t >= item_rows(glitter)[:, 0].min())
    for e in sent:
        np.testing.assert_allclose(e["up"], [0, 1, 0], atol=1e-4)
        assert source.velocity[0] <= e["speed"][0] <= e["speed"][1] <= source.velocity[1]
        assert source.lifetime[0] <= e["life"][0] <= e["life"][1] <= source.lifetime[1]
        assert e["drag"] == pytest.approx(source.drag / math.log(2), abs=1e-3)
        offset = mesh.rotation(0, -YAW, 0) @ (np.array(e["position"]) - ORIGIN) - source.transform.position
        assert np.linalg.norm(offset) <= source.spawn_radius


def test_arc_turns_when_meshes_cannot_be_edited(ice, published, tmp_path):
    """Turning the blade must show the same picture as moving its texture."""
    result, uploads, normal = published
    turned = play(result, tmp_path, uploads=uploads, noEditing=True)
    assert [len(f["meshes"]) for f in turned["frames"]] == [len(f["meshes"]) for f in normal["frames"]]
    ir = next(x for x in result.build.layers if x["name"] == "slash_one")
    time = 0.2
    shift = 1 - 2 * curves.lookup(ir["sweep"], (time - ir["start"]) / ir["life"])
    part = next(m for m in turned["frames"][TIMES.index(time)]["meshes"] if m["name"] == "slash_one")
    # Texture column u is drawn at the arc parameter u - shift.
    u = part["points"][1][0]
    g = next(x for x in ice.effect.layers if x.name == "slash_one").geometry
    theta = math.radians(g.angle) * (0.5 - (u - shift))
    local = np.array([math.sin(theta) * g.radius, g.height, -math.cos(theta) * g.radius])
    world = to_world(mesh.rotation(*ir["rotation"]) @ local + ir["position"])
    np.testing.assert_allclose(part["points"][0], world, atol=0.05)


@pytest.mark.parametrize("direction", [(0, 1, 0), (1, 0, 0), (0, -1, 0), (0.3, -0.5, 0.8), (0, 0, -1)])
def test_emitter_direction(direction, tmp_path):
    effect = parse_effect({"version": 1, "name": "jet", "duration": 3, "layers": [
        {"name": "jet", "type": "particles", "direction": direction, "spawn_radius": 0}]})
    result, uploads = publish(effect)
    out = play(result, tmp_path, uploads=uploads)
    expected = mesh.rotation(0, YAW, 0) @ (np.array(direction) / np.linalg.norm(direction))
    np.testing.assert_allclose(out["emitted"][0]["up"], expected, atol=1e-3)


# --- Loops, characters, beams, trails and sounds ---


def small(*layers, **fields):
    return Result(parse_effect({"version": 1, "name": "small", "duration": 2, "layers": list(layers)} | fields))


def test_beam_and_trail_match_the_renderer(tmp_path):
    result = small(
        {"name": "beam", "type": "beam", "start_point": [1, 2, 0], "end_point": [4, -1, -9], "bend": [0, 3, 1],
         "width": 2, "timing": {"lifetime": 2}, "transform": {"position": [0, 1, 0], "rotation": [10, 40, 5]}},
        {"name": "trail", "type": "trail", "orbit": {"radius": 3, "turns": 2, "rise": 4}, "width": 1.5,
         "timing": {"lifetime": 2}})
    frames = play(result, tmp_path)["frames"]
    beam, trail = result.build.layers
    for time, frame in zip(TIMES, frames, strict=True):
        found = {r["name"]: r for r in frame["ribbons"]}  # the last of the three plain ribbons is the thin one
        if time >= 2:
            assert not found
            continue
        rot = mesh.rotation(*beam["rotation"])
        for end, point in zip(found["beam"]["ends"], beam["points"], strict=True):
            np.testing.assert_allclose(end, to_world(rot @ point + beam["position"]), atol=1e-3)
        arm = (np.array([4, -1, -9]) - [1, 2, 0]) / 3 + [0, 3, 1]
        np.testing.assert_allclose(found["beam"]["arm"], mesh.rotation(0, YAW, 0) @ rot @ arm, atol=2e-3)
        center = np.mean(found["trail"]["ends"], axis=0)
        path = [curves.lookup(trail["path"], time / 2, 3, c) for c in range(3)]
        np.testing.assert_allclose(center, to_world(path), atol=1e-3)


def test_loop_repeats_without_a_seam(tmp_path):
    result = small({"name": "p", "type": "particles", "count": 40, "lifetime": 1, "texture": {"resolution": 16}},
                   {"name": "s", "type": "sound", "sound": "swing", "start": 0.5}, loop=True)
    times = [0.4, 2.4, 4.4, 5.9, 7.9]
    out = play(result, tmp_path, times=times)
    boards = [sorted(np.round(b["position"], 3).tolist() for b in f["boards"]) for f in out["frames"]]
    assert boards[1] == boards[2] and boards[3] == boards[4]
    assert len(boards[0]) < len(boards[1]) == 20  # the first round fills up, later ones are always equally full
    assert [p["time"] for p in out["played"]] == [2.4, 4.4, 5.9, 7.9]
    assert out["leftovers"] == 0


def test_published_loop_keeps_emitting(tmp_path):
    effect = parse_effect({"version": 1, "name": "l", "duration": 2, "loop": True, "layers": [
        {"name": "p", "type": "particles", "count": 40, "lifetime": 1, "spawn_radius": 0}]})
    result, uploads = publish(effect)
    out = play(result, tmp_path, uploads=uploads, times=[1, 2, 3, 4, 10])
    assert [e["count"] for e in out["emitted"]][:4] == [20, 20, 20, 20]


@pytest.mark.parametrize("part, name, drop", [("RightHand", "right_hand", 0), ("Right Arm", "right_hand", 1)])
def test_effect_follows_a_character(tmp_path, part, name, drop):
    lamp = {"type": "sprite", "timing": {"lifetime": 2}, "texture": {"resolution": 16}}
    result = small({"name": "body", **lamp}, {"name": "hand", "attach": name, **lamp},
                   {"name": "stays", "follow": False, **lamp},
                   {"name": "sparks", "type": "particles", "count": 1, "velocity": 0, "spawn_radius": 0, "lifetime": 2})
    body = {"HumanoidRootPart": [0, 0, 0], part: [1.5, 0, 0]}
    out = play(result, tmp_path, walk=5, body=body, times=[0.5, 1.5], vanish=True)
    for time, frame in zip([0.5, 1.5], out["frames"], strict=True):
        at = {b["name"]: np.array(b["position"]) for b in frame["boards"]}
        step = np.array([time * 5, 0, 0])
        np.testing.assert_allclose(at["stays"], ORIGIN, atol=1e-3)
        np.testing.assert_allclose(at["sparks"], ORIGIN, atol=1e-3)  # born at the start, then left behind
        np.testing.assert_allclose(at["hand"], to_world([1.5, -drop, 0]) + step, atol=1e-3)
    assert out["leftovers"] == 0


def test_wear_script_follows_the_attribute():
    here = Path(__file__).parent
    script = here.parent / "src/snowflake_vfx/runtime/Auras.client.luau"
    run = subprocess.run([LUNE, "run", str(here / "luau/auras.luau"), str(script)], capture_output=True, text=True,
                         timeout=60, check=False)
    assert run.returncode == 0, run.stderr or run.stdout
    ordered = [[]]
    for line in json.loads(run.stdout):  # a message can contain a dash too, such as in the path of this folder
        if line == "-":
            ordered.append([])
        else:
            ordered[-1].append(line.replace(" ", "_"))
    ordered = [sorted(step) for step in ordered]
    assert ordered[1] == ["ana_wears_flame", "load_flame", "load_frost", "npc_wears_frost"]
    assert ordered[2] == []
    assert ordered[3] == ["ana_stops_flame", "ana_wears_frost"]
    assert ordered[4] == ["ana2_wears_frost", "ana_stops_frost"]
    assert [s for s in ordered[5] if "stops" in s] == ["ana2_stops_frost", "npc_stops_frost"]
    assert sum("warn" in s for s in ordered[5]) == 2 and ordered[6] == []  # each problem is reported once


def test_emitter_size_is_half_the_studs():
    effect = parse_effect({"version": 1, "name": "s", "duration": 1, "layers": [
        {"name": "p", "type": "particles", "count": 9, "size": [6, 6], "animation": {"scale": [[0, 1], [1, 1]]}}]})
    layer, = with_emitters(Result(effect).build)[0]
    assert all(point[1:] == [3, 0] for spec in layer["emit"] for point in spec["size"])


def test_moving_layers_match_the_renderer(tmp_path):
    move = [[0, [0, 0, 0]], [1, [4, 2, -20], "in_quad"]]
    result = small(
        {"name": "s", "type": "sprite", "texture": {"resolution": 16}, "timing": {"lifetime": 2},
         "animation": {"move": move}},
        {"name": "m", "type": "mesh", "texture": {"resolution": 16, "material": {"layers": [{}], "relief": 1}},
         "representation": "mesh", "timing": {"lifetime": 2}, "animation": {"move": move, "opacity": [[0, 1]]}})
    out = play(result, tmp_path, times=[0.5, 1.5])
    for time, frame in zip([0.5, 1.5], out["frames"], strict=True):
        place = to_world(curves.evaluate(move, time / 2))
        np.testing.assert_allclose(frame["boards"][0]["position"], place, atol=0.02)
        corners = np.array(frame["meshes"][0]["points"][::2])
        np.testing.assert_allclose((corners[0] + corners[1]) / 2, place, atol=0.02)
    assert out["maps"] == 1


@pytest.mark.parametrize("hold", ["world", "opening", "shape"])
def test_a_window_shows_the_same_place_behind_it_as_the_renderer(tmp_path, hold):
    lens = {"name": "a", "type": "mesh", "geometry": {"shape": "lens", "width": 8, "height": 3, "segments": 6},
            "texture": {"resolution": 16}, "timing": {"lifetime": 2},
            "transform": {"position": [1, 2, -4], "rotation": [70, 20, 10]},
            "window": {"depth": 5, "size": [3, 4], "hold": hold, "drift": [0.4, -0.2], "turn": 25},
            "animation": {"scale": [[0, 0.4], [1, [1.5, 1, 0.8]]], "spin": [[0, 0], [1, 50]], "move": [[0, [0, 0, 0]], [1, [2, 0, 1]]]}}
    corners = [[-3, 1], [4, 2], [2, -2], [-2, -1]]
    quad = lens | {"name": "b", "geometry": {"shape": "quad", "corners": corners}}
    result = small(lens, quad)
    times = [0.3, 1.6]
    out = play(result, tmp_path, times=times, camera=True)
    renderer = render.Renderer(result.build, 64, 36)
    renderer.eye = mesh.rotation(0, YAW, 0).T @ (np.array([0.0, 5, 20]) - ORIGIN)  # the camera of the harness, seen from the effect
    for time, frame in zip(times, out["frames"], strict=True):
        actual = [np.array(m["points"]) for m in frame["meshes"]]
        assert len(actual) == 2
        for verts, uvs, *_ in renderer.instances(time):
            picked = [0, len(verts) // 2, len(verts) - 1]
            place = np.array([to_world(verts[i]) for i in picked])
            points, uv = min(((a[::2], a[1::2, :2]) for a in actual), key=lambda a: np.abs(a[0] - place).max())
            np.testing.assert_allclose(points, place, atol=0.01)
            off = uv - uvs[picked]  # the picture repeats, so a whole number of copies more or less is the same
            np.testing.assert_allclose(off, np.round(off[:1]).repeat(3, 0), atol=0.01)
