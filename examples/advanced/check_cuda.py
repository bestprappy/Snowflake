"""Compare actual uncached CPU and CUDA bakes. Requires a CUDA device and the gpu extra."""
from pathlib import Path

import numpy as np

from snowflake_vfx import accelerator, cli, textures

ROOT = Path(__file__).resolve().parent


def compare(label, cpu, gpu):
    delta = np.abs(cpu.astype(float) - gpu)
    print(f"{label:16} mean {delta.mean():.6f}   maximum {delta.max():g}")
    if cpu.shape != gpu.shape or delta.mean() > 0.1 or not gpu.std():
        raise ValueError(f"Check {label} texture data")


def direct():
    colors = {"primary": "#881122", "secondary": "#FF2244", "core": "#FFFF22"}
    for kind in sorted(accelerator.TEXTURES):
        args = kind, 128, 52, colors
        compare(kind, textures.generate(*args), textures.generate(*args, cuda=True))


def forge():
    result = cli.compile_named("forge", ROOT, cli.Quality.high, no_cache=True)
    if result.errors:
        raise ValueError(result.errors)
    return result.build


if __name__ == "__main__":
    accelerator.bake("gpu", direct)
    cpu, _, _ = accelerator.bake("cpu", forge)
    gpu, _, _ = accelerator.bake("gpu", forge)
    decisions = {(d["choice"], d["reason"]) for d in gpu.decisions}
    expected = {("CUDA fluid", "smoke"), ("CUDA fluid", "fire"),
                ("CUDA texture", "glow"), ("CUDA texture", "spark")}
    if not expected <= decisions or cpu.textures.keys() != gpu.textures.keys():
        raise ValueError(f"Unexpected CUDA coverage {decisions}")
    for name, tex in cpu.textures.items():
        compare(name, tex.rgba, gpu.textures[name].rgba)
