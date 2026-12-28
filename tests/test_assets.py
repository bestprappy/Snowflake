import numpy as np
import pytest

from snowflake_vfx import mesh, simulation, textures
from snowflake_vfx.spec import Geometry, Palette

PALETTE = Palette().model_dump()


@pytest.mark.parametrize("kind", sorted(textures.GENERATORS))
def test_textures_are_seeded_and_visible(kind):
    a = textures.generate(kind, 64, 5, PALETTE)
    assert a.shape == (64, 64, 4) and a.dtype == np.uint8
    assert a[..., 3].max() > 150
    np.testing.assert_array_equal(a, textures.generate(kind, 64, 5, PALETTE))


@pytest.mark.parametrize("kind", ["ice_crack", "voronoi", "noise"])
def test_tileable_textures_have_no_seam(kind):
    a = textures.generate(kind, 128, 5, PALETTE).astype(int)
    seam = np.abs(a[:, 0] - a[:, -1]).mean()
    inside = np.abs(np.diff(a, axis=1)).mean(axis=(0, 2)).max()
    assert seam <= inside * 1.5


def test_slash_is_clear_at_both_ends():
    # The sweep parks hidden geometry on the first and last columns.
    a = textures.generate("ice_crack", 128, 1, PALETTE, mask_kind="slash")[..., 3]
    assert a[:, 0].max() < 8 and a[:, -1].max() < 8


@pytest.mark.parametrize("shape,triangles", [
    ("arc", 64), ("ring", 64), ("cone", 64), ("cylinder", 64), ("plane", 2), ("crystal", 25), ("shard", 6),
    ("spikes", 225)])
def test_shapes(shape, triangles):
    m, _ = mesh.build(Geometry(shape=shape), 1)
    assert m.triangles == triangles
    assert m.faces.max() < len(m.vertices)
    assert np.isfinite(m.vertices).all()
    assert m.uvs.min() >= 0 and m.uvs.max() <= 1
    np.testing.assert_allclose(np.linalg.norm(m.normals, axis=1), 1, atol=1e-6)
    if shape in ("arc", "ring", "plane"):
        assert (m.normals[:, 1] > 0).all()  # faces up


def test_shard_faces_point_outward():
    m = mesh.shard(1.0)
    tri = m.vertices[m.faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    assert ((tri.mean(1) * n).sum(1) > 0).all()


def disc(size=200, hole=0.0):
    y, x = np.mgrid[-1 : 1 : size * 1j, -1 : 1 : size * 1j]
    r = np.hypot(x, y)
    return ((r < 0.7) & (r >= hole)).astype(float)


@pytest.mark.parametrize("limit", [8, 40, 200])
def test_contour_respects_the_limit_and_covers_the_shape(limit):
    m, report = mesh.contour(disc(), 4.0, max_triangles=limit)
    assert m.triangles <= limit
    assert report.coverage > (0.9 if limit < 20 else 0.99)
    assert (m.normals[:, 1] > 0).all()
    np.testing.assert_allclose(m.vertices[:, [0, 2]], (m.uvs - 0.5) * 4)


def test_contour_cuts_holes_and_keeps_islands():
    solid = mesh.contour(disc(), max_triangles=400)[1].area_ratio
    ring = mesh.contour(disc(hole=0.4), max_triangles=400)[1]
    assert ring.area_ratio < solid * 0.8 and ring.coverage > 0.99
    two = np.zeros((100, 200))
    two[20:80, 10:60] = two[30:70, 120:190] = 1
    _, report = mesh.contour(two, 4.0)
    assert report.coverage == 1 and 0.27 < report.area_ratio < 0.33


def test_contour_of_awkward_images():
    corner = np.zeros((50, 50))
    corner[10:20, 10:20] = corner[20:30, 20:30] = 1  # touch at one corner
    assert mesh.contour(corner)[1].coverage == 1
    assert mesh.contour(np.ones((30, 70)))[1].area_ratio == pytest.approx(1)
    noisy = (np.random.default_rng(0).random((128, 128)) > 0.6).astype(float)
    assert mesh.contour(noisy, max_triangles=10)[0].triangles <= 10
    with pytest.raises(ValueError):
        mesh.contour(np.zeros((10, 10)))


@pytest.mark.parametrize("kind", ["smoke", "fire"])
def test_simulation_moves_and_fades_out(kind):
    i, a = simulation.simulate(kind, 8, 64, 3)
    assert i.shape == a.shape == (8, 64, 64)
    assert np.isfinite(i).all() and 0 <= a.min() and a.max() <= 1
    assert a[2].max() > 0.5 and a[-1].max() < 0.01
    assert np.abs(a[3] - a[1]).mean() > 0.002
    border = np.concatenate([a[:, 0], a[:, -1], a[:, :, 0], a[:, :, -1]], axis=None)
    assert border.max() < 0.02  # frames must not bleed into their neighbors on the sheet
    np.testing.assert_array_equal(a, simulation.simulate(kind, 8, 64, 3)[1])


def test_projection_removes_divergence():
    rng = np.random.default_rng(0)
    vx, vy = simulation._project(*rng.normal(size=(2, 32, 32)).astype(np.float32))
    kx, ky = np.meshgrid(np.fft.rfftfreq(32), np.fft.fftfreq(32))
    div = kx * np.fft.rfft2(vx) + ky * np.fft.rfft2(vy)
    div[16], div[:, 16] = 0, 0  # the Nyquist row and column cannot hold a real-valued projection
    assert np.abs(div).max() < 1e-3


def test_sheet_layout_fits():
    for frames in range(2, 65):
        cols, rows, size = simulation.sheet_layout(frames, 512)
        assert cols * rows >= frames and cols * size <= 1024 and rows * size <= 1024
