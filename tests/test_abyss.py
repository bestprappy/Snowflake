"""Torn space: the textures of rifts and claws, the horn mesh and the stage that looks like an empty place in Studio."""

import numpy as np
import pytest

from snowflake_vfx import mesh, render, textures
from snowflake_vfx.build import Result
from snowflake_vfx.spec import Geometry, parse_effect

GRAY = {"shadow": "#000000", "primary": "#6b6b6b", "secondary": "#bdbdbd", "core": "#ffffff"}


@pytest.mark.parametrize("name", ["abyss_rift", "abyss", "maelstrom", "rend", "hide", "smolder", "throat", "jaws"])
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


def test_flat_openings_face_up_and_carry_their_texture():
    lens = mesh.lens(4, 2, 16)
    corners = [[-3, 1], [4, 2], [2, -2], [-2, -1]]
    turned = [[-x, z] for x, z in corners]
    for m in (lens, mesh.quad(corners, 4), mesh.quad(turned, 4)):
        a, b, c = (m.vertices[m.faces[:, i]] for i in range(3))
        up = np.cross(b - a, c - a)
        assert (up[:, 1] > 0).all() and np.allclose(up[:, [0, 2]], 0)
    quad = mesh.quad(corners, 4)
    for corner, uv in zip(corners, [[0, 1], [1, 1], [1, 0], [0, 0]], strict=True):
        i = np.abs(quad.uvs - uv).sum(1).argmin()
        np.testing.assert_allclose(quad.vertices[i, [0, 2]], corner)
    assert np.ptp(lens.vertices[:, 0]) == pytest.approx(4)


def test_a_deeper_picture_slides_more_behind_the_edge():
    def seen(depth, eye):
        layer = {"name": "a", "type": "mesh", "geometry": {"shape": "lens"}, "texture": {"resolution": 16},
                 "transform": {"rotation": [90, 0, 0]}, "window": {"depth": depth, "size": 1000}}
        r = render.Renderer(Result(parse_effect({"version": 1, "name": "w", "duration": 1, "layers": [layer]})).build, 32, 32)
        r.eye = np.array(eye, float)
        return next(iter(r.instances(0.1)))[1]

    def shift(depth):
        return np.abs(seen(depth, [1, 0, -10]) - seen(depth, [0, 0, -10])).max()

    assert shift(0) == pytest.approx(0, abs=1e-9)  # on the surface itself nothing slides
    assert 0 < shift(2) < shift(8)
