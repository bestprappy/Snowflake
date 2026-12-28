import yaml
from test_cli import project, run, run_json  # noqa: F401

from snowflake_vfx import optimize
from snowflake_vfx.build import Result
from snowflake_vfx.project import load_effect
from snowflake_vfx.spec import parse_effect

EFFECT = {"version": 1, "name": "pair", "duration": 1, "palette": {"primary": "#112233"}, "layers": [
    {"name": "a", "type": "sprite", "texture": {"generator": "glow", "resolution": 256}},
    {"name": "far", "type": "sprite", "size": 0.5, "texture": {"generator": "snowflake", "resolution": 256},
     "transform": {"position": [0, 0, -40]}},
    {"name": "b", "type": "sprite", "size": 3, "texture": {"generator": "glow", "resolution": 256}},
    {"name": "lamp", "type": "light"},
    {"name": "off", "type": "sprite", "enabled": False, "texture": {"generator": "flare", "resolution": 256}}]}


def test_optimize_keeps_the_look_and_shared_textures():
    effect = parse_effect(EFFECT)
    lighter, steps = optimize.optimize(effect, 0.02)
    sizes = {x.name: x.texture.resolution for x in lighter.layers if x.type == "sprite"}
    assert sizes["a"] == sizes["b"] < 256 and sizes["off"] == 256
    assert sizes["far"] <= 64  # a few pixels on screen
    assert all(s.difference <= 0.02 for s in steps)
    assert Result(lighter).stats["images"] == Result(effect).stats["images"]
    assert optimize.optimize(effect, 0.0)[1] == [] or all(s.difference == 0 for s in optimize.optimize(effect, 0.0)[1])


def test_optimized_file_describes_the_same_effect():
    effect = parse_effect(EFFECT)
    document = yaml.safe_load(yaml.safe_dump(optimize.to_document(effect, "copy")))
    assert parse_effect(document) == effect.model_copy(update={"name": "copy"})


def test_optimize_command(project):  # noqa: F811
    original = (project / "effects/puff.sfx.yaml").read_bytes()
    assert run_json("optimize", "puff", "--dry-run")["path"] is None
    info = run_json("optimize", "puff")
    assert info["after"]["package_bytes"] <= info["before"]["package_bytes"] and info["steps"]
    assert load_effect(project / "effects/puff_light.sfx.yaml").name == "puff_light"
    assert (project / "effects/puff.sfx.yaml").read_bytes() == original
    assert run_json("optimize", "puff", code=1)["errors"][0]["code"] == "SF004"
    assert "Texture memory" in run("optimize", "puff", "--force").stdout
