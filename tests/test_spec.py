import pytest
import yaml
from conftest import TEMPLATES

from snowflake_vfx import curves
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.project import load_effect
from snowflake_vfx.spec import parse_effect


def minimal(**layer):
    return {"version": 1, "name": "x", "duration": 1, "layers": [{"name": "a", "type": "mesh", **layer}]}


def problems(data):
    with pytest.raises(SnowflakeError) as err:
        parse_effect(data)
    return err.value.diagnostics


@pytest.mark.parametrize("path", sorted(TEMPLATES.glob("*.yaml")), ids=lambda p: p.name)
def test_templates_are_valid(path):
    assert load_effect(path).name == path.name.split(".")[0]


def test_errors_point_at_the_field():
    d = problems(minimal(geometry={"shape": "arc", "segments": 1}))[0]
    assert (d.code, d.path) == ("SF003", "layers.0.geometry.segments")
    assert problems(minimal(shine=3))[0].hint


@pytest.mark.parametrize("data", [
    minimal(animation={"opacity": [[0.5, 1], [0.2, 0]]}),
    minimal(animation={"opacity": [[0, 1], [1, 0, "bouncy"]]}),
    minimal(color="blue"),
    minimal() | {"name": "../evil"},
    minimal() | {"duration": 0},
    minimal() | {"duration": float("nan")},
    minimal() | {"preview": {"trigger": "R"}},
    minimal() | {"layers": []},
    minimal(type="particles", velocity=[5, 1]),
    ["not", "an", "effect"],
    None,
])
def test_invalid_effects_are_rejected(data):
    assert all(d.code == "SF003" for d in problems(data))


def test_duplicate_names_have_their_own_code():
    data = minimal()
    data["layers"] *= 2
    assert problems(data)[0].code == "SF102"


def test_broken_yaml(tmp_path):
    f = tmp_path / "a.sfx.yaml"
    f.write_text("layers: [")
    with pytest.raises(SnowflakeError) as err:
        load_effect(f)
    assert err.value.diagnostics[0].code == "SF002"


def test_tracks_hit_their_keys_and_mix_scalars_with_vectors():
    s = curves.sample([(0, 0), (0.5, 1, "out_cubic"), (1, 0.25)])
    assert (s[0], s[16], s[-1]) == (0, 1, 0.25)
    assert curves.lookup(s, 2) == 0.25
    v = curves.sample_vec([(0, 1.0), (1, (1, 3, 1))])
    assert v[:3] == [1, 1, 1] and v[-3:] == [1, 3, 1]


def test_yaml_and_python_agree():
    path = TEMPLATES / "slash.sfx.yaml"
    assert parse_effect(yaml.safe_load(path.read_text())) == load_effect(path)
