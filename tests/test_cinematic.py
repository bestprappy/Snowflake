"""Cameras, stops and the drained world, and the clockwork that a cinematic is made of."""

import shutil

import numpy as np
import pytest
from test_runtime import LUNE, play, to_world

from snowflake_vfx import curves, mesh, render
from snowflake_vfx.build import Result
from snowflake_vfx.spec import Geometry, parse_effect

BASE = {"version": 1, "name": "film", "duration": 3}
LAYERS = [
    {"name": "shot", "type": "camera", "timing": {"lifetime": 1.5}, "path": [[0, [0, 2, 10]], [1, [6, 2, 10]]],
     "look_at": [[0, [0, 1, 0]]], "view": [[0, 40], [1, 60]]},
    {"name": "above", "type": "camera", "timing": {"start": 1.5, "lifetime": 1}, "path": [[0, [0, 30, 0]]]},
    {"name": "dark", "type": "world", "timing": {"start": 0.5, "lifetime": 2}, "amount": [[0, 0], [0.1, 1], [0.9, 1], [1, 0]]},
    {"name": "wheel", "type": "mesh", "geometry": {"shape": "gear", "teeth": 12, "hole": 0.2}, "solid": True,
     "texture": {"generator": "brass", "resolution": 32}, "timing": {"lifetime": 3},
     "animation": {"spin": [[0, 0], [1, 180]], "opacity": [[0, 1]]}}]


@pytest.fixture(scope="module")
def film():
    return Result(parse_effect(BASE | {"stops": [{"at": 1, "seconds": 0.5}], "layers": LAYERS}))


def test_a_stop_holds_the_moment(film):
    effect = film.effect
    assert effect.seconds == 3.5
    assert [effect.story(t) for t in (0.4, 1, 1.3, 1.5, 2)] == pytest.approx([0.4, 1, 1, 1, 1.5])
    picture = render.Renderer(film.build, 64, 36)
    held, still, later = (np.asarray(picture.frame(t), int) for t in (1.05, 1.45, 1.8))
    assert np.array_equal(held, still) and np.abs(held - later).max() > 20


def test_a_drained_world_keeps_the_light_of_effects(film):
    picture = render.Renderer(film.build, 64, 36)
    before, after = np.asarray(picture.frame(0.3), int), np.asarray(picture.frame(1.0), int)
    assert after[:4].mean() < before[:4].mean() + 1  # the sky
    assert after.max() > 80  # the wheel


@pytest.mark.parametrize("shape", [
    {"shape": "gear", "teeth": 20, "hole": 0.2, "spokes": 5}, {"shape": "gear", "hole": 0.7}, {"shape": "gear"},
    {"shape": "horn", "radius": 1, "height": 6, "angle": 150}, {"shape": "horn", "radius": 1, "height": 6, "rough": 0},
    {"shape": "hand", "radius": 9}, *({"shape": "numeral", "number": n} for n in (4, 9, 12))])
def test_clockwork_is_closed_and_faces_outward(shape):
    m, _ = mesh.build(Geometry(**shape), 0)
    a, b, c = (m.vertices[m.faces[:, i]] for i in range(3))
    faces = np.cross(b - a, c - a)
    np.testing.assert_allclose(faces.sum(0), 0, atol=1e-6)  # nothing is open
    assert (a * np.cross(b, c)).sum() > 0
    assert 0 <= m.uvs.min() and m.uvs.max() <= 1


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
def test_the_game_films_it_the_same_way(film, tmp_path):
    times = [0.3, 1.2, 2.5, 3.2]
    out = play(film, tmp_path, times=times, camera=True)
    picture = render.Renderer(film.build, 64, 36)
    for time, frame in zip(times[:3], out["frames"]):
        picture.frame(time)
        seen = frame["camera"]
        assert seen["kind"] == "Scriptable"
        np.testing.assert_allclose(seen["at"], to_world(picture.eye), atol=0.01)
        np.testing.assert_allclose(seen["look"], to_world(picture.view[2]) - to_world([0, 0, 0]), atol=0.01)
        assert np.tan(np.radians(seen["view"] / 2)) == pytest.approx(18 / picture.focal, abs=1e-3)
    assert out["frames"][3]["camera"]["kind"] == "Custom" and out["frames"][3]["camera"]["view"] == 70
    assert [f["light"] for f in out["frames"]] == pytest.approx([3, 0, 0, 3], abs=0.01)
    assert out["restored"] == {"light": 3, "air": False}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_video(film, tmp_path):
    render.video(film.build, tmp_path / "film.mp4", fps=2, width=64, height=36, jobs=2)
    assert (tmp_path / "film.mp4").stat().st_size > 500


def test_long_layers_get_more_samples():
    keys = [(0, 0.0), (0.41, 0.0), (0.42, 1.0), (1, 1.0)]
    assert len(curves.sample(keys)) == len(curves.sample(keys, 2)) == 33
    long = curves.sample(keys, 12)
    assert len(long) == 257 and curves.lookup(long, 0.405) == 0 and curves.lookup(long, 0.424) == 1
    assert len(curves.sample([(0, 0.0), (1, 5.0)], 12)) == 33  # a straight line needs no more
    assert len(curves.sample_vec([(0, (0, 0, 0)), (0.5, (1, 2, 3), "smooth"), (1, 0.0)], 5)) % 3 == 0
