import pytest

from snowflake_vfx import cli, project
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.scene import plan
from snowflake_vfx.spec import parse_effect


@pytest.mark.parametrize("brief", ["หลุมดำสีม่วง", "a fast fire blast", "slow ice", "a sword slash"])
def test_scene(brief):
    data = plan("test", brief)
    parse_effect(data)
    assert {"camera", "light", "world", "mesh", "sound"} <= {x["type"] for x in data["layers"]}
    assert data == plan("test", brief)


def test_scene_file(tmp_path):
    res = cli.answer(cli.scene, "well", "golden black hole, silent, no dust", project=tmp_path)
    assert res["status"] == "success"
    effect = project.load_effect(project.find_effect("well", tmp_path))
    assert not any(x.type in {"particles", "sound"} for x in effect.layers)
    assert any(x.name == "horizon" for x in effect.layers)
    assert cli.answer(cli.scene, "well", "fire", project=tmp_path)["status"] == "error"
    with pytest.raises(SnowflakeError):
        plan("x", "nice")


def test_sky_cut_uses_different_depths_and_seeds():
    doc = plan("test", "ฟันท้องฟ้าขาด ไม่มีเสียง")
    parse_effect(doc)
    cuts = [layer for layer in doc["layers"] if layer["name"].startswith("rift_")]
    assert len({cut["texture"]["seed"] for cut in cuts}) == 3
    assert len({cut["transform"]["position"][2] for cut in cuts}) == 3
    assert all(layer["type"] != "sound" for layer in doc["layers"])
