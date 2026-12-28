import numpy as np
import pytest
import yaml
from PIL import Image

from snowflake_vfx import curves, mesh
from snowflake_vfx.compiler import compile_effect, item_rows
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.project import euler, load_effect, load_with_sources


def write(folder, name, layers, **fields):
    data = {"version": 1, "name": name, "duration": 2, "layers": layers} | fields
    path = folder / f"{name}.sfx.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


SPRITE = {"name": "dot", "type": "sprite", "size": 2, "texture": {"resolution": 16}, "timing": {"start": 0.25},
          "transform": {"position": [1, 0, -4]}}


def test_a_part_is_moved_turned_scaled_and_delayed(tmp_path):
    write(tmp_path, "part", [SPRITE], palette={"primary": "#FF0000"}, seed=9)
    whole = load_effect(write(tmp_path, "whole", [
        {"name": "a", "type": "effect", "effect": "part", "start": 0.5, "scale": 2,
         "transform": {"position": [0, 3, 0], "rotation": [0, 90, 0]}}]))
    layer, = whole.layers
    assert layer.name == "a__dot" and layer.size == 4 and layer.timing.start == 0.75
    np.testing.assert_allclose(layer.transform.position, mesh.rotation(0, np.pi / 2, 0) @ [2, 0, -8] + [0, 3, 0], atol=1e-4)
    assert layer.palette.primary == "#FF0000"


def test_a_part_looks_as_it_does_alone(tmp_path):
    alone = load_effect(write(tmp_path, "part", [
        {"name": "p", "type": "particles", "count": 9, "texture": {"resolution": 32}}], seed=5))
    whole = load_effect(write(tmp_path, "whole", [{"name": "a", "type": "effect", "effect": "part"}], seed=1))
    one, two = compile_effect(alone), compile_effect(whole)
    assert one.layers[0]["items"] == two.layers[0]["items"]
    assert (one.textures["p"].rgba == two.textures["a__p"].rgba).all()


def test_an_effect_cannot_contain_itself(tmp_path):
    write(tmp_path, "one", [{"name": "x", "type": "effect", "effect": "two"}])
    path = write(tmp_path, "two", [{"name": "x", "type": "effect", "effect": "one"}])
    with pytest.raises(SnowflakeError) as err:
        load_effect(path)
    assert err.value.diagnostics[0].code == "SF007"


@pytest.mark.parametrize("angles", [(10, 40, 5), (-170, 20, 95), (30, 90, 0), (0, -90, 50)])
def test_euler_inverts_rotation(angles):
    m = mesh.rotation(*np.radians(angles))
    np.testing.assert_allclose(mesh.rotation(*np.radians(euler(m))), m, atol=1e-4)


def test_materials_and_images_are_found_and_watched(tmp_path):
    (tmp_path / "materials").mkdir()
    Image.new("RGBA", (8, 8), (255, 255, 255, 128)).save(tmp_path / "materials/dot.png")
    (tmp_path / "materials/mine.mat.yaml").write_text("layers: [{ image: dot.png }]\nroughness: 0.2\nrelief: 1\n")
    path = write(tmp_path, "e", [
        {"name": "m", "type": "mesh", "texture": {"material": "mine", "resolution": 32}, "representation": "mesh"},
        {"name": "s", "type": "sprite", "texture": {"material": "mine", "resolution": 32}}])
    effect, sources = load_with_sources(path)
    assert {p.name for p in sources} == {"e.sfx.yaml", "mine.mat.yaml", "dot.png"}
    build = compile_effect(effect)
    assert build.layers[0]["maps"] == {"normal": "m_normal", "roughness": "m_roughness"}
    assert "maps" not in build.layers[1]
    assert abs(int(build.textures["m"].rgba[16, 16, 3]) - 128) < 3
    assert (build.textures["m_roughness"].rgba[..., 0] == 51).all()
    assert (build.textures["m_normal"].rgba[16, 16] == [128, 128, 255, 255]).all()  # flat


def test_dissolve_removes_its_share(tmp_path):
    def visible(dissolve):
        layer = {"generator": "noise"}
        path = write(tmp_path, "d", [{"name": "m", "type": "sprite", "texture": {
            "resolution": 128, "mask": "none", "material": {"layers": [layer], "solid": True, "dissolve": dissolve}}}])
        return (compile_effect(load_effect(path)).textures["m"].rgba[..., 3] > 127).mean()
    assert visible(0) == 1 and abs(visible(0.4) - 0.6) < 0.04


def test_particles_leave_a_trace_along_a_path(tmp_path):
    path = write(tmp_path, "t", [{"name": "p", "type": "particles", "count": 40, "emit_duration": 1, "spawn_radius": 0,
                                  "animation": {"move": [[0, [0, 0, 0]], [1, [0, 0, -20]]]}}])
    rows = item_rows(compile_effect(load_effect(path)).layers[0])
    np.testing.assert_allclose(rows[:, 4], -20 * rows[:, 0], atol=0.02)


def test_presets_become_keyframes(tmp_path):
    track = {"preset": "flicker", "low": 0.5, "high": 1, "count": 4, "seed": 2}
    path = write(tmp_path, "f", [{**SPRITE, "animation": {"opacity": track}}])
    samples = compile_effect(load_effect(path)).layers[0]["opacity"]
    assert samples == [v for _, v in curves.preset("flicker", 0.5, 1, 4, 2)]
    assert samples[0] == samples[-1] and 0.5 <= min(samples) < max(samples) <= 1


def test_a_loop_fills_a_longer_loop_without_a_gap(tmp_path):
    write(tmp_path, "part", [
        {"name": "disc", "type": "mesh", "timing": {"lifetime": 2}, "animation": {"spin": [[0, 0], [1, 90]], "opacity": [[0, 1], [1, 1]]}},
        {"name": "dust", "type": "particles", "count": 10},
        {"name": "flash", "type": "sprite", "timing": {"start": 0.5, "lifetime": 0.2}}], loop=True)
    whole = load_effect(write(tmp_path, "whole", [{"name": "a", "type": "effect", "effect": "part"}], loop=True, duration=4))
    disc, dust, flash, again = whole.layers
    assert disc.timing.lifetime == 4 and [key[:2] for key in disc.animation.spin] == [(0, 0), (0.5, 90), (1, 180)]
    assert dust.count == 20 and (flash.timing.start, again.timing.start) == (0.5, 2.5)


def test_recolor_uses_the_palette_of_the_file(tmp_path):
    write(tmp_path, "part", [SPRITE], palette={"primary": "#FF0000"})
    layers = [{"name": n, "type": "effect", "effect": "part", "recolor": r} for n, r in (("a", False), ("b", True), ("c", "dark"))]
    whole = load_effect(write(tmp_path, "whole", layers, palette={"primary": "#0000FF"}))
    own, same, dark = (layer.palette.primary for layer in whole.layers)
    assert (own, same) == ("#FF0000", "#0000FF") and dark == "#000047"


@pytest.mark.parametrize("shape", ["shell", "bolt", "lash"])
def test_copies_of_a_mesh_share_one_mesh(tmp_path, shape):
    path = write(tmp_path, "whole", [{"name": "a", "type": "mesh", "copies": 5, "timing": {"lifetime": 0.5},
                                      "geometry": {"shape": shape, "radius": 2, "height": 5, "twist": 90}}], loop=True)
    build = compile_effect(load_effect(path))
    layer, = build.layers
    assert len(build.meshes) == 1 and len(item_rows(layer)) == 5
    points = build.meshes[layer["mesh"]].mesh.vertices + build.meshes[layer["mesh"]].center
    assert np.ptp(points[:, 1]) > 4 and np.hypot(points[:, 0], points[:, 2]).max() < 4.5
