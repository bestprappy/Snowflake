"""Remembers which textures and meshes were uploaded to Roblox, so nothing is uploaded twice.

Uploads are permanent, so `snowflake.assets.json` belongs in version control. Entries are keyed by the
content itself: changing one texture uploads only that texture again. Two computers can round a pixel differently, so
images are also recognized by the inputs they were generated from.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .cache import digest
from .compiler import Build
from .diagnostics import SnowflakeError

FILE = "snowflake.assets.json"
WHITE = np.full((8, 8, 4), 255, np.uint8)  # the emissive mask that every mesh layer shares


def image_key(rgba: np.ndarray) -> str:
    return hashlib.sha256(repr(rgba.shape).encode() + rgba.tobytes()).hexdigest()[:32]


def mesh_key(m) -> str:
    """Hashes what is sent to Roblox, not the full floating-point values, which differ between machines."""
    h = hashlib.sha256()
    for values, digits in ((m.vertices, 4), (m.normals, 3), (m.uvs, 5)):
        h.update((np.round(np.asarray(values, float), digits) + 0.0).tobytes())
    h.update(np.asarray(m.faces, np.int64).tobytes())
    return h.hexdigest()[:32]


@dataclass
class Asset:
    kind: str  # "image" | "mesh"
    name: str
    key: str
    local: str  # texture or mesh id inside the effect; "" for the shared white image
    recipe: str = ""


class AssetStore:
    """The uploaded assets of one project, separated by the user or group that owns them."""

    def __init__(self, root: Path):
        self.path = root / FILE
        self.data: dict[str, Any] = {"version": 1, "owners": {}}
        if self.path.is_file():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
                assert self.data["version"] == 1 and isinstance(self.data["owners"], dict)
            except (ValueError, KeyError, TypeError, AssertionError):
                raise SnowflakeError.make("SF603", f"{self.path} is damaged", hint="Restore it from version control; "
                                          "deleting it makes the next publish upload everything again") from None

    @property
    def owners(self) -> list[str]:
        return sorted(self.data["owners"])

    def find(self, owner: str, asset: Asset) -> int | None:
        entries = self.data["owners"].get(owner, {}).get(asset.kind, {})
        entry = entries.get(asset.key)
        if entry is None and asset.recipe:
            entry = next((e for e in entries.values() if e.get("recipe") == asset.recipe), None)
        return entry["id"] if entry else None

    def add_recipes(self, owner: str, wanted: list[Asset]) -> None:
        """Complete entries written before recipes existed."""
        for a in wanted:
            entry = self.data["owners"].get(owner, {}).get(a.kind, {}).get(a.key)
            if entry and a.recipe and "recipe" not in entry:
                self.add(owner, a, entry["id"])

    def find_sound(self, build: Build) -> int | None:
        entry = self.data.get("sounds", {}).get(sound_key(build)) if build.score else None
        return entry["id"] if entry else None

    def add_sound(self, build: Build, asset_id: int) -> None:
        """Roblox lets nobody but a person import sounds, so the id comes from them."""
        self.data.setdefault("sounds", {})[sound_key(build)] = {"id": asset_id, "name": f"{build.effect.name}_soundtrack"}
        self.save()

    def add(self, owner: str, asset: Asset, asset_id: int) -> None:
        """Record one upload at once, so that a later failure cannot lose it."""
        kinds = self.data["owners"].setdefault(owner, {})
        entry = {"id": asset_id, "name": asset.name}
        if asset.recipe:
            entry["recipe"] = asset.recipe
        kinds.setdefault(asset.kind, {})[asset.key] = entry
        self.save()

    def save(self) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        os.replace(temporary, self.path)


def sound_key(build: Build) -> str:
    """Names a soundtrack by what it is made from, so that a changed one is noticed."""
    return digest({k: v for k, v in build.score.items()})[:32]


def needed(build: Build) -> list[Asset]:
    """Every asset of a build, each distinct content once."""
    name = build.effect.name
    out = [Asset("image", f"{name}_{k}", image_key(t.rgba), k, t.recipe) for k, t in build.textures.items()]
    if any("mesh" in ir for ir in build.layers):
        out.append(Asset("image", "snowflake_white", image_key(WHITE), ""))
    out += [Asset("mesh", f"{name}_{k}", mesh_key(m.mesh), k) for k, m in build.meshes.items()]
    return out


def resolve(build: Build, store: AssetStore, owner: str | None = None) -> dict[tuple[str, str], int]:
    """Asset ids by (kind, local name). Fails unless every asset of the build is uploaded."""
    if owner is None:
        if len(store.owners) > 1:
            raise SnowflakeError.make("SF602", "This project has uploads for several owners: "
                                      + ", ".join(store.owners), hint="Pick one with --owner")
        owner = store.owners[0] if store.owners else ""
    found = {(a.kind, a.local): store.find(owner, a) for a in needed(build)}
    missing = [k[1] or "snowflake_white" for k, v in found.items() if v is None]
    if missing:
        raise SnowflakeError.make("SF602", f"Not uploaded yet: {', '.join(missing)}",
                                  hint=f"Run `snowflake publish {build.effect.name}` first")
    return found
