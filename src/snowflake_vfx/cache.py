"""Content-addressed cache for generated arrays.

Keys include a hash of the generator source code, so changing Snowflake itself invalidates old entries.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np


@lru_cache
def _code_version() -> str:
    h = hashlib.sha256()
    for name in ("noise.py", "textures.py", "symbols.py", "torn.py", "abyss.py", "mesh.py", "simulation.py"):
        h.update((Path(__file__).parent / name).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def recipe(params: Any) -> str:
    """Names a generated texture by its inputs. Pixels can differ in the last bit between computers; this does not."""
    return digest([_code_version(), params])[:32]


def digest(params: Any) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()


class Cache:
    def __init__(self, folder: Path | None):
        self.folder = folder
        self.hits = 0
        self.misses = 0

    def get(self, params: dict[str, Any], make: Callable[[], np.ndarray]) -> np.ndarray:
        if self.folder is None:
            self.misses += 1
            return make()
        path = self.folder / f"{recipe(params)}.npy"
        if path.is_file():
            try:
                value = np.load(path, allow_pickle=False)
                self.hits += 1
                return value
            except (ValueError, OSError, EOFError):
                pass  # damaged entry: rebuild it below
        self.misses += 1
        value = make()
        self.folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            np.save(f, value, allow_pickle=False)
        os.replace(tmp, path)
        return value
