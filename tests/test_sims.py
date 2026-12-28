"""The simulations themselves, and how a recording gets from Python into the game."""

import json

import numpy as np
import pytest
from test_cli import project, run  # noqa: F401
from test_runtime import LUNE, play, to_world

from snowflake_vfx import cli, compiler, render, sims, spec
from snowflake_vfx import project as files
from snowflake_vfx.build import Result
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.sims.base import matrices, quaternions

# Small versions, so that every solver runs in moments.
SMALL = {"seconds": 0.5, "fps": 8, "segments": 5, "detail": 0.45, "count": 8, "pieces": 6, "links": 5, "frames": 6,
         "resolution": 32, "amount": 0.3}


def small(name, **more):
    sim = sims.find(name)
    return {k: v for k, v in SMALL.items() if k in sim.settings} | more


def effect_of(name, **settings):
    return spec.parse_effect(cli.simulation_effect(sims.find(name), name, small(name, **settings), None, 0))


@pytest.mark.parametrize("name", sims.SIMULATIONS)
def test_every_simulation_runs_and_repeats_itself(name):
    sim = sims.find(name)
    settings = sim.check(small(name))
    assert sim.about and sim.name in sims.base.USAGE
    if sim.kind == "flipbook":
        (i, a), (again, _) = sim.run(**settings), sim.run(**settings)
        assert i.shape == a.shape == (6, 32, 32) and np.array_equal(i, again)
        assert 0 <= min(i.min(), a.min()) and max(i.max(), a.max()) <= 1
        assert a.max() > 0.5 and np.abs(a[1:] - a[:-1]).max() > 0.02, "something is seen, and it moves"
        return
    take = sim.run(**settings)
    copy = sims.Take.unpack(take.pack())
    assert copy.frames == take.frames >= 2 and copy.loop == take.loop
    if sim.kind == "mesh":
        assert len(take.meshes) == take.frames and take.tracks is None
        assert all(np.isfinite(m.vertices).all() and len(m.faces) and np.abs(m.vertices).max() < 100 for m in take.meshes)
        assert np.array_equal(sim.run(**settings).meshes[-1].vertices, take.meshes[-1].vertices)
    else:
        assert np.isfinite(take.tracks).all() and np.abs(take.tracks[..., :3]).max() < 200
        assert np.array_equal(sim.run(**settings).tracks, take.tracks)
        assert bool(take.meshes) == (sim.kind == "pieces")


@pytest.mark.parametrize("name", [n for n, s in sims.SIMULATIONS.items() if s.kind != "flipbook" and "loop" in s.settings])
def test_loops_close(name):
    take = sims.find(name).run(**small(name, loop=True, seconds=1.0, fps=20))
    assert take.loop
    if take.tracks is None:
        if len({len(m.vertices) for m in take.meshes}) > 1:
            return
        x, shown = np.array([m.vertices for m in take.meshes]), slice(None)
    else:
        x, shown = take.tracks[..., :3], (take.tracks[[0, -1], :, 7] > 0).all(0)
    steps = np.linalg.norm(np.diff(x, axis=0), axis=-1)
    seam = np.linalg.norm(x[0] - x[-1], axis=-1)[shown]
    assert np.median(seam) <= max(3 * np.median(steps), 0.02)


@pytest.mark.parametrize("settings, message", [
    ({"bricks": 3}, "no setting 'bricks'"), ({"pieces": 900}, "use 2 to 80"), ({"pieces": 2.5}, "whole number"),
    ({"force": "big"}, "use a number"), ({"hit": [1, 2]}, "use 3 numbers")])
def test_wrong_settings_are_named(settings, message):
    with pytest.raises(SnowflakeError, match=message):
        sims.find("shatter").check(settings)


def test_unknown_simulations_and_wrong_layers():
    layer = {"name": "a", "type": "simulation", "simulation": "volcano"}
    with pytest.raises(SnowflakeError, match="No simulation named 'volcano'"):
        compiler.compile_effect(spec.parse_effect({"version": 1, "name": "a", "duration": 1, "layers": [layer]}))
    layer = {"name": "a", "type": "flipbook", "simulation": "splash"}
    with pytest.raises(SnowflakeError, match="not flat"):
        compiler.compile_effect(spec.parse_effect({"version": 1, "name": "a", "duration": 1, "layers": [layer]}))


def test_quaternions_invert_matrices():
    q = np.random.default_rng(1).normal(size=(50, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    np.testing.assert_allclose(matrices(quaternions(matrices(q))), matrices(q), atol=1e-9)


def test_pieces_fill_the_block_they_come_from():
    take = sims.find("shatter").run(width=4.0, height=3.0, depth=1.0, pieces=9)
    volume = 0.0
    for m in take.meshes:
        a, b, c = (m.vertices[m.faces[:, i]] for i in range(3))
        volume += abs((a * np.cross(b, c)).sum() / 6)
    assert volume == pytest.approx(12, rel=0.02)


def test_a_loop_of_a_simulation_fills_a_longer_loop(tmp_path):
    (tmp_path / "swarm.sfx.yaml").write_text(json.dumps(cli.simulation_effect(
        sims.find("swarm"), "swarm", small("swarm"), None, 0)))
    (tmp_path / "all.sfx.yaml").write_text(json.dumps({"version": 1, "name": "all", "duration": 7, "loop": True, "layers": [
        {"name": "s", "type": "effect", "effect": "swarm", "scale": 2}]}))
    layer, = files.load_effect(tmp_path / "all.sfx.yaml").layers
    assert layer.lifetime * layer.repeats == pytest.approx(7) and layer.scale == 2


def test_the_last_frame_stays_for_the_hold():
    effect = effect_of("crystal_growth")
    build = compiler.compile_effect(effect)
    ir, = build.layers
    picture = render.Renderer(build, 64, 36)
    first, last = (next(iter(picture.instances(t))) for t in (ir["life"] * ir["played"], ir["life"] * 0.99))
    assert ir["life"] == pytest.approx(0.5 + 2.0) and len(first[0]) == len(last[0])
    np.testing.assert_allclose(first[0], last[0])


def test_commands(project):  # noqa: F811
    listed = json.loads(run("simulations", "--json").stdout)["simulations"]
    assert set(listed) == set(sims.SIMULATIONS)
    assert json.loads(run("simulations", "chain", "--json").stdout)["settings"]["links"]["range"] == [2, 40]
    assert "Example: snowflake simulate chain" in run("simulations", "chain").stdout
    made = json.loads(run("simulate", "collapse", "wall", "--set", "rows=3", "-s", "shape=tower", "--json").stdout)
    assert made["effect"] == "wall"
    layer, = files.load_effect(project / made["path"]).layers
    assert layer.settings == {"rows": 3, "shape": "tower"} and layer.hold
    assert json.loads(run("bake", "wall", "--json").stdout)["status"] == "success"
    assert run("simulate", "collapse", "wall2", "--set", "rows=99", code=1)
    assert run("simulate", "collapse", "wall3", "--output", "flipbook", code=1)
    sheet = json.loads(run("simulate", "energy", "orb", "--output", "flipbook", "--resolution", "32", "--json").stdout)
    assert sheet["frames"] == 16 and (project / sheet["paths"][0]).is_file()


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
@pytest.mark.parametrize("name", ["flag", "shatter", "chain", "swarm", "leaves", "crack", "goo"])
def test_the_game_plays_what_the_renderer_draws(name, tmp_path):
    result = Result(effect_of(name))
    times = [result.effect.duration * x for x in (0.02, 0.21, 0.48, 0.77)]
    out = play(result, tmp_path, times=times)
    assert out["unfreed"] == out["leftovers"] == 0
    seen = 0
    for time, frame in zip(times, out["frames"], strict=True):
        meshes, boards = [], []
        for verts, uvs, _, _, _, opacity, _, normals in render.Renderer(result.build, 64, 36).instances(time):
            if normals is None:
                boards.append([*to_world(np.mean(verts, 0)), np.linalg.norm(verts[1] - verts[0]), 1 - opacity])
                continue
            n = len(verts)
            rows = [x for i in (0, n // 2, n - 1) for x in (to_world(verts[i]), [*uvs[i], 0])]
            hidden = 0 if "solid" in result.build.layers[0] and opacity >= 0.999 else max(0.02, 1 - opacity)
            meshes.append(np.append(np.array(rows).ravel(), hidden))
        actual = [np.append(np.array(m["points"]).ravel(), m["transparency"]) for m in frame["meshes"]]
        assert len(actual) == len(meshes)
        for e in meshes:
            best = min(range(len(actual)), key=lambda k: np.abs(actual[k] - e).max())
            np.testing.assert_allclose(actual.pop(best), e, atol=0.03)
        shown = [[*b["position"], b["size"][0], b["transparency"]] for b in frame["boards"]]
        np.testing.assert_allclose(shown, boards, atol=0.03) if boards else None
        assert len(shown) == len(boards)
        seen += len(meshes) + len(boards)
    assert seen >= 4
