import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from snowflake_vfx import mesh, project
from snowflake_vfx.spec import Geometry

ROOT = Path(__file__).resolve().parents[1]
ADV = ROOT / "examples" / "advanced" / "effects"


def test_relay():
    effect = project.load_effect(ADV / "thunder_relay.sfx.yaml")
    assert effect.chain.slam == 1.65
    if not shutil.which("lune"):
        pytest.skip("Lune not installed")
    subprocess.run(["lune", "run", "tests/luau/cast.luau"], cwd=ROOT, check=True)


@pytest.mark.parametrize("shape,count", [("helix", 2), ("spring", 1), ("braid", 3)])
def test_paths(shape, count):
    g = Geometry(shape=shape, path=[(0, 0, 0), (0, 3, 1), (3, 5, 0)], segments=80, radius=1)
    m, _ = mesh.build(g, 7)
    assert m.triangles == 4 * count * 80
    assert np.isfinite(m.vertices).all() and m.area > 1
    assert (m.uvs.min(), m.uvs.max()) == (0, 1)
    with pytest.raises(ValueError):
        mesh.build(g.model_copy(update={"path": [(0, 0, 0)] * 2}), 7)


def test_leviathan_joints():
    from snowflake_vfx import compiler

    effect = project.load_effect(ADV / "leviathan.sfx.yaml")
    build = compiler.compile_effect(effect)
    parts = {layer["name"]: layer for layer in build.layers}
    assert parts["jaw"]["pitch"] != parts["mask"]["pitch"] != parts["neck"]["pitch"]
    assert parts["port_eye"]["scale"] != parts["mask"]["scale"]
    for item in build.meshes.values():
        assert item.mesh.area > 0
        assert np.isfinite(item.mesh.normals).all()
        assert item.mesh.faces.max() < len(item.mesh.vertices)


def test_rift_rewinds_and_tears_from_bottom():
    from snowflake_vfx import compiler, forms

    build = compiler.compile_effect(project.load_effect(ADV / "silk_rift.sfx.yaml"))
    layer = next(x for x in build.layers if "surface" in x)
    shape = build.meshes[layer["mesh"]]
    mesh = shape.mesh
    points = mesh.vertices + shape.center
    closed, uv = forms.deform(points, mesh.uvs, layer["surface"], 0)
    opened, flowing = forms.deform(points, mesh.uvs, layer["surface"], 0.81)
    assert np.allclose(opened[mesh.uvs[:, 1] == 0], closed[mesh.uvs[:, 1] == 0])
    seam = (abs(points[:, 0]) < 0.01) & (mesh.uvs[:, 1] == 1)
    assert np.ptp(opened[seam, 0]) > 4 and np.ptp(closed[seam, 0]) < 0.01
    assert not np.allclose(uv, flowing)
    assert np.array_equal(closed, forms.deform(points, mesh.uvs, layer["surface"], 0)[0])


def test_gpu_unavailable(monkeypatch):
    from snowflake_vfx import accelerator
    from snowflake_vfx.diagnostics import SnowflakeError

    def unavailable():
        raise RuntimeError("No test card")

    monkeypatch.setattr(accelerator, "_cuda", unavailable)
    assert accelerator.bake("auto", accelerator.device) == (None, "cpu", "No test card")
    with pytest.raises(SnowflakeError):
        accelerator.bake("gpu", accelerator.device)
    assert accelerator.device() is None


def test_gpu_failure_during_compile(monkeypatch):
    from snowflake_vfx import accelerator

    monkeypatch.setattr(accelerator, "_cuda", object)

    def run():
        if accelerator.device() is not None:
            accelerator.compute(lambda: 1 / 0)
        return "recovered"

    assert accelerator.bake("auto", run)[:2] == ("recovered", "cpu")
    assert accelerator.device() is None
