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

from snowflake_vfx import assets, curves, mesh, render
from snowflake_vfx.build import Result
from snowflake_vfx.compiler import item_rows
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
    assert played["peakMiB"] < 40


def test_effect_still_plays_without_room_for_the_sweep(ice, tmp_path):
    textures = sum(t.rgba.nbytes for t in ice.build.textures.values()) / 2**20
    frames = play(ice, tmp_path, budgetMiB=textures + 10.5)["frames"]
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
