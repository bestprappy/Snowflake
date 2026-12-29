"""Runs the compiler and writes its results to disk."""

from __future__ import annotations

import io
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image

from . import __version__, roblox
from .cache import Cache
from .compiler import Build, check_budget, compile_effect, statistics
from .diagnostics import Diagnostic, SnowflakeError
from .emitters import with_emitters
from .spec import Effect


def png_bytes(rgba) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, "PNG")
    return buf.getvalue()


class Result:
    """A compiled effect with every output file held in memory."""

    def __init__(self, effect: Effect, quality: str = "high", cache: Cache | None = None,
                 find_assets: Callable[[Build], dict[tuple[str, str], int]] | None = None,
                 find_sound: Callable[[Build], int | None] | None = None):
        started = time.perf_counter()
        cache = cache or Cache(None)
        self.effect = effect
        self.build: Build = compile_effect(effect, quality, cache)
        assets = find_assets(self.build) if find_assets else None
        self.sound = find_sound(self.build) if find_sound else None
        self.data, self.pixels = roblox.effect_data(self.build, cache, assets, self.sound)
        module, sources = roblox.effect_module(effect.name, self.data, self.pixels, cache)
        self.published = bool(assets)
        self.module = module
        name = effect.name
        files: dict[str, bytes] = {}
        for tid, tex in self.build.textures.items():
            files[f"textures/{tid}.png"] = png_bytes(tex.rgba)
        for mid, m in self.build.meshes.items():
            files[f"meshes/{mid}.obj"] = m.mesh.to_obj(mid).encode()
        asset_bytes = sum(len(f) for f in files.values())
        for path, text in sources.items():
            files[f"luau/{path}"] = text.encode()
        files[f"{name}.rbxmx"] = roblox.model_file(module).encode()
        files[f"{name}.preview.rbxlx"] = roblox.preview_place(self.build, module).encode()
        self.files = files
        self.stats: dict[str, Any] = statistics(self.build)
        self.stats |= {"bytes": asset_bytes, "package_bytes": len(files[f"{name}.rbxmx"])}
        self.diagnostics = [*self.build.diagnostics, *check_budget(self.build, self.stats)]
        self.notes = []
        if assets:
            for name, why in with_emitters(self.build)[1].items():
                self.build.decisions.append({"layer": name, "choice": "billboard", "reason": f"Not a ParticleEmitter: {why}"})
            if any("sweep" in ir or "window" in ir for ir in self.build.layers):
                self.notes.append(Diagnostic("SF401", "info", "Arcs sweep and windows show depth in games that turn on Allow Mesh / Image "
                                             "APIs in Experience Settings > Security. Without it arcs turn instead, and windows look flat."))
        else:
            self.notes.append(Diagnostic(
                "SF401", "info", "Turn on Allow Mesh / Image APIs in Experience Settings > Security of every saved or "
                "published game that uses this effect, or upload its assets with `snowflake publish`."))
        if self.build.score and not self.sound:
            heard = "plays stock sounds instead" if any(ir.get("stand_in") for ir in self.build.layers) else "is silent"
            self.notes.append(Diagnostic(
                "SF701", "info", f"The soundtrack is not in Roblox yet, so the game {heard}",
                hint=f"Run `snowflake sound render {effect.name}`, import the WAV in Studio's Asset Manager, then "
                f"`snowflake sound link {effect.name} <asset id>`"))
        files["manifest.json"] = (json.dumps(self.manifest(), indent=2) + "\n").encode()
        self.seconds = time.perf_counter() - started
        self.cache = cache

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]

    def manifest(self) -> dict[str, Any]:
        """Describes the build. Holds no times or paths, so equal inputs give equal bytes."""
        return {
            "snowflake": __version__, "effect": self.effect.name, "target": self.effect.target,
            "quality": self.build.quality, "published": self.published, "seed": self.effect.seed, "duration": self.effect.duration,
            "stats": self.stats, "decisions": self.build.decisions,
            "textures": {k: {"width": t.rgba.shape[1], "height": t.rgba.shape[0], "frames": t.frames,
                             "grid": [t.cols, t.rows]} for k, t in self.build.textures.items()},
            "meshes": {k: {"triangles": m.mesh.triangles, "vertices": len(m.mesh.vertices)}
                       for k, m in self.build.meshes.items()},
            "warnings": [d.to_dict() for d in self.warnings], "errors": [d.to_dict() for d in self.errors],
            "files": sorted([*self.files, "manifest.json"]),
        }

    def write(self, folder: Path) -> None:
        if self.errors:
            raise SnowflakeError(*self.errors)
        old = folder / "manifest.json"
        if old.is_file():
            # Remove files that the previous build made and this one does not.
            try:
                stale = set(json.loads(old.read_text(encoding="utf-8"))["files"]) - set(self.files)
            except (ValueError, KeyError, TypeError):
                stale = set()
            for rel in stale:
                target = (folder / str(rel)).resolve()
                if target.is_file() and folder.resolve() in target.parents:
                    target.unlink()
        for rel, content in self.files.items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
