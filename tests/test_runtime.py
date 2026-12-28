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

from snowflake_vfx import curves, mesh, render
from snowflake_vfx.compiler import item_rows

LUNE = os.environ.get("LUNE") or shutil.which("lune")
pytestmark = pytest.mark.skipif(not LUNE, reason="Lune is not installed")
TIMES = [0.05, 0.2, 0.45, 0.9, 1.0, 1.4, 1.9, 2.15]
ORIGIN, YAW = [10.0, 3.0, -5.0], 0.7


def play(ice, folder, **options):
    model = folder / "effect.rbxmx"
    model.write_bytes(ice.files["ice_combo.rbxmx"])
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


def test_editable_memory_stays_far_below_the_limit(played):
    # Regression: keeping every mesh editable used up a playtest's 80 MiB, so ice_combo did not load.
    assert played["peakMiB"] < 40


def test_effect_still_plays_without_room_for_the_sweep(ice, tmp_path):
    textures = sum(t.rgba.nbytes for t in ice.build.textures.values()) / 2**20
    frames = play(ice, tmp_path, budgetMiB=textures + 10.5)["frames"]
    assert sum(len(f["meshes"]) for f in frames) > 50
