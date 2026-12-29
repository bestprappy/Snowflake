import json

import pytest

from snowflake_vfx import critic, spec
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.scene import plan


def test_review_preserves_negatives_and_duration():
    doc = json.loads(json.dumps(plan("test", "silent black hole, no dust", draft=True)))
    notes = dict.fromkeys(critic.AXES, "The edges are dim at 1.4s.")
    notes["actions"] = ["lift_shadows", "separate_horizon"]
    assert "horizon" in critic.revise(doc, notes)
    spec.parse_effect(doc)
    layers = {x["name"]: x for x in doc["layers"]}
    assert layers["horizon"]["transform"]["position"][1] == 7.05
    assert layers["release"]["transform"] == layers["horizon"]["transform"]
    assert layers["atmosphere"]["amount"][1][1] < 0.9
    assert not {"infall", "draw"} & layers.keys()
    notes["actions"] = ["arbitrary"]
    with pytest.raises(SnowflakeError):
        critic.revise(doc, notes)


def test_review_requires_all_six_axes():
    with pytest.raises(SnowflakeError):
        critic.revise({}, {"character": "too dark", "actions": []})


def test_unrelated_layers_with_similar_names_stay_intact():
    doc = {"layers": [{"type": "sound", "name": n} for n in ("release", "orbit", "accretion_1", "rim")]}
    assert not critic.apply_actions(doc, critic.ACTIONS)


def test_local_review_rechecks_revision(tmp_path, monkeypatch):
    import io
    import shutil

    import yaml
    from PIL import Image

    from snowflake_vfx import cli

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    (tmp_path / "effects").mkdir()
    scene = tmp_path / "effects" / "test.sfx.yaml"
    scene.write_text(yaml.safe_dump(plan("test", "silent black hole", draft=True)))
    calls = []

    def answer(request, timeout):
        payload = json.loads(request.data)
        assert request.full_url == "http://127.0.0.1:11434/api/generate"
        assert len(payload["images"]) == 1
        calls.append(payload["images"][0])
        notes = dict.fromkeys(critic.AXES, "Check at 1.0 s.")
        notes["actions"] = ["frame_orbit"] if len(calls) == 1 else []
        return io.BytesIO(json.dumps({"response": json.dumps(notes)}).encode())

    monkeypatch.setattr(critic.urllib.request, "urlopen", answer)
    out = critic.run("test", tmp_path, lambda n: cli.compile_named(n, tmp_path, cli.Quality.high),
                     None, "test-vision", 2, 1)
    report = json.loads((out / "report.json").read_text())
    assert len(calls) == 2 and calls[0] != calls[1]
    assert len(report["after"]) == len(report["before"]) == 12
    assert report["changed"] == ["orbit"] and report["recheck"]["actions"] == []
    assert Image.open(out / "after" / "frames.png").size == (960, 800)
    assert yaml.safe_load(scene.read_text()) == plan("test", "silent black hole", draft=True)
