"""Torn space: the textures of rifts and claws, the horn mesh and the stage that looks like an empty place in Studio."""

import numpy as np
import pytest

from snowflake_vfx import mesh, render, textures
from snowflake_vfx.build import Result
from snowflake_vfx.spec import Geometry, parse_effect

GRAY = {"shadow": "#000000", "primary": "#6b6b6b", "secondary": "#bdbdbd", "core": "#ffffff"}


@pytest.mark.parametrize("name", ["rift", "abyss", "maelstrom", "rend", "hide"])
def test_textures_are_clean_repeatable_and_have_contrast(name):
    first, again = (textures.generate(name, 96, 7, GRAY) for _ in range(2))
    np.testing.assert_array_equal(first, again)
    light, alpha = first[..., 0] / 255, first[..., 3] / 255
    assert alpha.max() > 0.95
    light = light[alpha > 0.5]
    assert np.median(light) < 0.35 and light.max() > 0.6  # mostly dark, with something that burns


def test_a_horn_curls_to_its_side_and_can_be_smooth():
    straight, curled = (
        mesh.build(Geometry(shape="horn", radius=1, height=8, angle=a, rough=0), 0)[0] for a in (1, 170)
    )
    assert straight.vertices[:, 1].max() == pytest.approx(8, abs=0.05)
    assert curled.vertices[:, 1].max() < 7 and curled.vertices[:, 0].max() > straight.vertices[:, 0].max() + 1
    smooth, rough = (
        mesh.build(Geometry(shape="horn", radius=1, height=8, angle=1, rough=r), 0)[0] for r in (0, 1)
    )
    assert np.abs(smooth.vertices[:, 2]).max() <= 1.001 < np.abs(rough.vertices[:, 2]).max()


def test_the_baseplate_stage_has_a_blue_sky_and_a_gray_floor():
    dot = {"name": "dot", "type": "sprite", "texture": {"generator": "glow", "resolution": 16}, "size": 0.1}
    effect = parse_effect(
        {"version": 1, "name": "plate", "duration": 1, "preview": {"stage": "baseplate", "camera": "front"}, "layers": [dot]}
    )
    picture = np.asarray(render.Renderer(Result(effect).build, 64, 36).frame(0.2), int)
    sky, floor = picture[1].mean(0), picture[-2].mean(0)
    assert sky[2] > sky[0] + 40
    assert np.ptp(floor) < 50 and np.ptp(floor) < np.ptp(sky)
