import json

import numpy as np
import yaml
from conftest import TEMPLATES

from snowflake_vfx import render, spec
from snowflake_vfx.build import Result
from snowflake_vfx.cache import Cache


def small(**changes) -> spec.Effect:
    data = {"version": 1, "name": "tiny", "seed": 3, "duration": 1, "layers": [
        {"name": "blade", "type": "mesh", "geometry": {"shape": "arc"}, "texture": {"resolution": 32}},
        {"name": "bits", "type": "particles", "count": 5, "geometry": "shard", "texture": {"resolution": 32}},
        {"name": "puff", "type": "flipbook", "frames": 4, "resolution": 32}]}
    return spec.parse_effect(data | changes)


def codes(result):
    return {d.code for d in result.diagnostics}


def test_same_input_gives_the_same_bytes(tmp_path):
    first = Result(small(), cache=Cache(tmp_path)).files
    assert first == Result(small(), cache=Cache(tmp_path)).files == Result(small()).files
    assert first["tiny.rbxmx"] != Result(small(seed=4)).files["tiny.rbxmx"]


def test_cache_recovers_from_damage(tmp_path):
    good = Result(small(), cache=Cache(tmp_path)).files
    for f in tmp_path.glob("*.npy"):
        f.write_bytes(b"broken")
    assert Result(small(), cache=Cache(tmp_path)).files == good


def test_ice_combo_meets_its_budget(ice):
    assert not ice.diagnostics
    assert ice.stats["images"] == 10 and ice.stats["meshes"] == 8
    assert ice.stats["triangles"] == sum(m.mesh.triangles for m in ice.build.meshes.values())
    assert ice.stats["decoded_texture_bytes"] == sum(t.rgba.nbytes for t in ice.build.textures.values())
    choices = {d["layer"]: d["choice"] for d in ice.build.decisions}
    assert choices["frost_sigil"] == "silhouette mesh"


def test_budgets_and_limits_warn():
    tight = Result(small(budget={"triangles": 5, "package_size_mb": 0.001, "active_particles": 1}))
    assert {"SF301", "SF302", "SF303"} <= codes(tight)
    big = small().model_dump()
    big["layers"] = [{"name": "a", "type": "sprite", "texture": {"resolution": 2048}},
                     {"name": "b", "type": "flipbook", "frames": 40, "resolution": 256, "timing": {"lifetime": 1.2}}]
    result = Result(spec.parse_effect(big))
    assert {"SF101", "SF201", "SF203", "SF204"} <= codes(result)
    assert max(max(t.rgba.shape) for t in result.build.textures.values()) <= 1024


def test_mobile_quality_is_cheaper(ice, tmp_path):
    mobile = Result(ice.effect, "mobile", Cache(tmp_path))
    for key in ("decoded_texture_bytes", "triangles", "peak_active_particles", "package_bytes"):
        assert mobile.stats[key] < ice.stats[key]


def test_script_sources_stay_below_the_studio_limit(ice):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(ice.files["ice_combo.preview.rbxlx"])
    sources = [n.text for n in root.iter("ProtectedString")]
    assert len(sources) > 10 and max(map(len, sources)) < 200_000
    assert not any("__EFFECT__" in s or "__TRIGGER__" in s or "__STAGE__" in s for s in sources)


def test_write_removes_only_its_own_stale_files(tmp_path):
    Result(small()).write(tmp_path)
    (tmp_path / "textures" / "mine.png").write_bytes(b"keep")
    data = small().model_dump()
    data["layers"] = data["layers"][:1]
    Result(spec.parse_effect(data)).write(tmp_path)
    left = {p.name for p in (tmp_path / "textures").iterdir()}
    assert left == {"blade.png", "mine.png"}
    # A tampered manifest must not delete anything outside the folder.
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("keep")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"files": ["../outside.txt"]}))
    Result(small()).write(tmp_path)
    assert outside.exists()


def test_every_template_builds():
    for path in TEMPLATES.glob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        result = Result(spec.parse_effect(data), "mobile")
        # The film fills the screen on purpose, and says that this is costly on phones.
        known = {"SF304"} if path.name == "last_second.sfx.yaml" else set()
        assert {d.code for d in result.diagnostics} <= known, path.name


def test_renderer_draws_the_effect(ice):
    r = render.Renderer(ice.build, 160, 90)
    empty = np.asarray(r.frame(99.0), int)
    busy = np.asarray(r.frame(1.0), int)
    assert np.abs(busy - empty).max() > 100
