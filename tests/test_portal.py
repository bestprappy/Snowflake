"""The torn portal: windows into a depth, meshes along strands, holes, and its place in the game."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_runtime import ORIGIN, YAW, play, small, to_world

from snowflake_vfx import mesh, project, render, textures
from snowflake_vfx.build import Result
from snowflake_vfx.cache import Cache
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.spec import Geometry, parse_effect

needs_lune = pytest.mark.skipif(not (os.environ.get("LUNE") or shutil.which("lune")), reason="Lune is not installed")
GRAY = {"shadow": "#000000", "primary": "#6b6b6b", "secondary": "#bdbdbd", "core": "#ffffff"}
L_SHAPE = [[-2, -2], [2, -2], [2, 0], [0, 0], [0, 2], [-2, 2]]


@pytest.fixture(scope="module")
def portal(tmp_path_factory):
    return Result(project.load_effect(project.TEMPLATES / "torn_portal.sfx.yaml"), cache=Cache(tmp_path_factory.mktemp("cache")))


def window(depth=4, **more):
    return {"name": "w", "type": "mesh", "geometry": {"shape": "polygon", "outline": L_SHAPE}, "timing": {"lifetime": 2},
            "texture": {"generator": "starfield", "resolution": 16, "mask": "none"}, "animation": {"opacity": [[0, 1]]},
            "transform": {"position": [1, 2, -3], "rotation": [90, 0, 0]}, "window": {"depth": depth, **more}}


@pytest.mark.parametrize("name", ["fibers", "starfield", "cloudbank", "shaft"])
def test_textures_are_repeatable_and_mostly_dark(name):
    first, again = (textures.generate(name, 96, 7, GRAY) for _ in range(2))
    np.testing.assert_array_equal(first, again)
    light = first[..., 0][first[..., 3] > 128] / 255
    assert np.median(light) < 0.45 and light.max() > 0.6


@pytest.mark.parametrize("name", ["starfield", "cloudbank"])
def test_the_night_has_no_seam(name):
    picture = textures.generate(name, 128, 3, GRAY)[..., 0].astype(float)
    inside = np.abs(np.diff(picture, axis=1)).mean()
    assert np.abs(picture[:, 0] - picture[:, -1]).mean() < 3 * inside + 2


def test_a_tube_is_thick_faces_outward_and_ends_in_a_point():
    strand = {"path": [[0, 0, 0], [0, 2, 0], [0, 4, 1]], "radius": [1, 1, 0], "sides": 8, "rough": 0}
    m, _ = mesh.build(Geometry(shape="tube", strands=[strand]), 0)
    assert np.ptp(m.vertices[:, 0]) == pytest.approx(2, abs=0.01) and m.triangles == 8 * 3
    low = m.faces[m.vertices[m.faces][..., 1].max(1) < 2.5]
    a, b, c = (m.vertices[low[:, i]] for i in range(3))
    assert (np.sum(np.cross(b - a, c - a) * ((a + b + c) / 3 * [1, 0, 1]), 1) > 0).all()


def test_triangles_inside_another_tube_are_left_out():
    outer = {"path": [[0, 0, 0], [0, 9, 0]], "radius": 1, "sides": 12, "rough": 0}
    inner = {"path": [[0, 1, 0], [0, 4, 0], [0, 8, 0], [0, 12, 0]], "radius": 0.2, "sides": 4, "rough": 0}
    both = mesh.build(Geometry(shape="tube", strands=[outer, inner]), 0)[0]
    assert both.triangles == 24 + 8  # only the piece that comes out of the end is left


@pytest.mark.parametrize("outline", [L_SHAPE, L_SHAPE[::-1]])
def test_polygons_and_bands_face_up(outline):
    whole = mesh.build(Geometry(shape="polygon", outline=outline), 0)[0]
    band = mesh.build(Geometry(shape="polygon", outline=outline, width=0.2), 0)[0]
    assert whole.area == pytest.approx(12) and 0.15 * whole.area < band.area < 0.35 * whole.area
    assert (whole.normals[:, 1] > 0.99).all() and (band.normals[:, 1] > 0.99).all()
    assert np.abs(band.vertices[:, [0, 2]]).max() <= 2.0001


def test_strips_face_up():
    m = mesh.build(Geometry(shape="strip", strands=[{"path": [[0, 0, 0], [3, 0, 1], [3, 0, 5]], "radius": [0.2, 0.1, 0]}]), 0)[0]
    assert (m.normals[:, 1] > 0.99).all() and m.triangles == 3


def test_a_hole_is_open_where_its_outline_is():
    layer = window(hold="shape", size=8)
    layer["texture"]["mask"], layer["texture"]["resolution"] = "outside", 64
    alpha = next(iter(small(layer).build.textures.values())).rgba[..., 3]
    assert alpha[2, 2] == 255 and alpha[24, 24] == 0 and alpha[40, 40] == 255  # the last one is the missing corner of the L
    del layer["window"]
    with pytest.raises(SnowflakeError, match="outside"):
        parse_effect({"version": 1, "name": "x", "duration": 2, "layers": [layer]})


@pytest.mark.parametrize("options", [{"drift": [0.3, -0.2], "turn": 20}, {"hold": "opening"}, {"hold": "shape", "size": [5, 7]}])
@needs_lune
def test_windows_match_the_renderer(tmp_path, options):
    """The picture has to shift against the edge in the same way in the game and in `render`."""
    layer = window(**options)
    layer["animation"] |= {"scale": [[0, [0.2, 1, 1]], [1, [1, 1, 0.5]]], "spin": [[0, 0], [1, 60]], "move": [[0, [0, 0, 0]], [1, [1, 0, 0.5]]]}
    result = small(layer)
    out = play(result, tmp_path, times=[0.5, 1.5], camera=True)
    r = render.Renderer(result.build, 64, 36)
    r.eye = mesh.rotation(0, YAW, 0).T @ (np.array([0, 5, 20.0]) - ORIGIN)  # the harness puts its camera there
    for time, frame in zip([0.5, 1.5], out["frames"], strict=True):
        verts, uvs = next(iter(r.instances(time)))[:2]
        points = frame["meshes"][0]["points"]
        n = len(verts)
        for k, i in enumerate((0, n // 2, n - 1)):
            np.testing.assert_allclose(points[2 * k], to_world(verts[i]), atol=0.01)
            shown = np.array(points[2 * k + 1][:2]) - points[1][:2]
            np.testing.assert_allclose(shown, uvs[i] - uvs[0], atol=2e-3)
    assert out["leftovers"] == 0 and out["unfreed"] == 0


def test_a_window_shifts_with_the_camera():
    r = render.Renderer(small(window(6)).build, 64, 36)
    seen = []
    for eye in ([0, 2, 12.0], [5, 2, 12.0]):
        r.eye = np.array(eye)
        seen.append(next(iter(r.instances(0.5)))[1])
    # Moving 5 to the right, 15 from the opening, moves what lies 6 behind it by 2 studs of a picture 4 studs wide.
    np.testing.assert_allclose((seen[0] - seen[1])[:, 0] % 1, 0.5, atol=1e-6)


def test_the_portal_stays_light(portal):
    assert not portal.warnings and not portal.errors
    assert portal.stats["triangles"] < 5000 and portal.stats["decoded_texture_bytes"] < 2.5 * 2**20
    windows = [ir["name"] for ir in portal.build.layers if "window" in ir]
    assert windows == ["night_far", "night_middle", "night_near", "pit_bottom", "pit_walls", "pit_slab"]
    assert sum(ir["name"].startswith("horn_") for ir in portal.build.layers) == 13
    phone = Result(portal.effect, "mobile", portal.cache)
    assert phone.stats["decoded_texture_bytes"] < 0.35 * portal.stats["decoded_texture_bytes"]


def test_scaling_a_portal_scales_its_shapes(portal):
    rim, night = (next(x for x in portal.effect.layers if x.name == n) for n in ("rim", "night_far"))
    big = project.scaled(rim, 2).geometry.strands[0]
    np.testing.assert_allclose(big.path, np.multiply(rim.geometry.strands[0].path, 2))
    assert project.scaled(night, 2).window.depth == 2 * night.window.depth


@needs_lune
def test_the_portal_plays_and_cleans_up(portal, tmp_path):
    out = play(portal, tmp_path, times=[0.2, 1.5, 3.0, 5.6, 7.3], camera=True, interrupt=3.0)
    names = [{m["name"] for m in f["meshes"]} for f in out["frames"]]
    assert "spikes_1" in names[2] and "spikes_1" not in names[3] and "stitch_9" in names[3]
    assert out["leftovers"] == 0 and out["unfreed"] == 0 and out["peakMiB"] < 40


def test_the_template_is_what_its_script_writes(tmp_path):
    """If this fails, run `python examples/torn_portal/make_effect.py`."""
    script = Path(__file__).parents[1] / "examples/torn_portal/make_effect.py"
    code = "import json, make_effect as m; print(json.dumps(m.EFFECT))"
    import sys

    made = json.loads(subprocess.run([sys.executable, "-c", code], cwd=script.parent, capture_output=True, text=True, check=True).stdout)
    assert parse_effect(made) == parse_effect(project.read(project.TEMPLATES / "torn_portal.sfx.yaml"))


def test_window_uses_actual_lens_dimensions_and_distinct_rifts():
    layer = window()
    layer["geometry"] = {"shape": "lens", "width": 9, "height": 2}
    info = small(layer).build.layers[0]["window"]
    assert info["size"] == info["extent"]
    assert info["size"][0] > info["size"][1]
    assert textures.GENERATORS["rift"] is not textures.GENERATORS["abyss_rift"]
