"""Materials: several generated or loaded images combined into one texture, plus the maps that make it look solid.

Images are brightness and alpha, each 0..1. The palette is applied afterwards, as for a single generator.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .noise import grid, smoothstep
from .textures import GENERATORS, mask

# Part of every cache key and recipe, so that changing this file makes new textures.
CODE = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
BEND = 0.12  # how far "distort" moves things, as a share of the texture


def load_image(path: str, size: int) -> np.ndarray:
    """Brightness and alpha of a picture, as (2, size, size)."""
    with Image.open(path) as image:
        rgba = np.asarray(image.convert("RGBA").resize((size, size), Image.LANCZOS), np.float32) / 255
    return np.stack([rgba[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32), rgba[..., 3]])


def digest_of(pixels: np.ndarray) -> str:
    return hashlib.sha256(pixels.tobytes()).hexdigest()[:32]


def _bend(image: np.ndarray, by: np.ndarray) -> np.ndarray:
    """Moves every pixel along the slope of `by`."""
    size = image.shape[0]
    dy, dx = np.gradient(by)
    scale = max(float(np.abs(dx).max()), float(np.abs(dy).max()), 1e-6)
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    x = np.clip(xs + dx / scale * BEND * size, 0, size - 1.001)
    y = np.clip(ys + dy / scale * BEND * size, 0, size - 1.001)
    xi, yi = x.astype(int), y.astype(int)
    fx, fy = x - xi, y - yi
    return ((image[yi, xi] * (1 - fx) + image[yi, xi + 1] * fx) * (1 - fy)
            + (image[yi + 1, xi] * (1 - fx) + image[yi + 1, xi + 1] * fx) * fy)


def combine(size: int, layers: list[dict[str, Any]], mask_kind: str, intensity: float, solid: bool, contrast: float,
            steps: int | None, dissolve: float, edge: float, outline=None) -> tuple[np.ndarray, np.ndarray]:
    u, v = grid(size, size)
    base = alpha = None
    for layer in layers:
        if "pixels" in layer:
            i, a = layer["pixels"]
        else:
            i, a = GENERATORS[layer["generator"]](u, v, np.random.default_rng([layer["seed"], 1]), layer["scale"])
        i, a = np.broadcast_to(i, (size, size)), np.broadcast_to(a, (size, size))
        if layer["invert"]:
            i = 1 - i
        if base is None:
            base, alpha = np.array(i, np.float32), (np.ones((size, size), np.float32) if solid else np.array(a, np.float32)) * layer["amount"]
            continue
        k, how = layer["amount"], layer["blend"]
        # Outside its own shape a layer changes nothing.
        lit = i * a
        if how == "distort":
            by = _soft(i)
            base, alpha = base + (_bend(base, by) - base) * k, alpha + (_bend(alpha, by) - alpha) * k
        elif how == "mask":
            alpha = alpha * (1 - k + k * lit)
        elif how == "over":
            base = base + (i - base) * a * k
            alpha = alpha + a * k * (1 - alpha)
        else:
            mixed = {"add": base + lit, "subtract": base - lit, "multiply": base * (1 - a + lit),
                     "screen": 1 - (1 - base) * (1 - lit), "max": np.maximum(base, lit),
                     "min": np.minimum(base, 1 - a + lit)}[how]
            base = base + (mixed - base) * k
        base = np.clip(base, 0, 1)
    alpha = alpha * mask(mask_kind, u, v, np.random.default_rng([layers[0].get("seed", 0), 2]), outline)
    if contrast != 1:
        base = np.clip((base - 0.5) * contrast + 0.5, 0, 1)
    if dissolve:
        # Rank the pixels, so that dissolve 0.4 always removes 40% of them.
        seen = alpha > 0.02
        order = np.sort(base[seen]) if seen.any() else np.array([0.0, 1.0])
        rank = np.interp(base, order, np.linspace(0, 1, len(order)))
        alpha = alpha * smoothstep(dissolve, min(dissolve + 0.04, 1.001), rank)
        if edge:
            base = np.maximum(base, 1 - smoothstep(dissolve, dissolve + edge * (1 - dissolve) + 1e-3, rank))
    if steps:
        base = np.floor(np.clip(base, 0, 0.9999) * steps) / (steps - 1)
        alpha = smoothstep(0.35, 0.45, alpha)
    if intensity != 1:
        base, alpha = np.clip(base * intensity, 0, 1), np.clip(alpha * intensity, 0, 1)
    return np.asarray(base, np.float32), np.asarray(alpha, np.float32)


def _soft(a: np.ndarray, size: int = 32) -> np.ndarray:
    """A strongly blurred copy, so that bending follows large shapes instead of single pixels."""
    small = Image.fromarray(np.asarray(a, np.float32)).resize((size, size), Image.BOX)
    return np.asarray(small.resize(a.shape[::-1], Image.BICUBIC), np.float32)


def normal_map(height: np.ndarray, strength: float) -> np.ndarray:
    """Tangent-space normals in the OpenGL convention, which Roblox uses."""
    dy, dx = np.gradient(np.asarray(height, np.float32) * height.shape[0] / 24 * strength)
    n = np.stack([-dx, dy, np.ones_like(dx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return _opaque(n * 0.5 + 0.5)


def gray(values: np.ndarray) -> np.ndarray:
    return _opaque(np.repeat(np.asarray(values, np.float32)[..., None], 3, -1))


def _opaque(rgb: np.ndarray) -> np.ndarray:
    out = np.full((*rgb.shape[:2], 4), 255, np.uint8)
    out[..., :3] = np.clip(rgb * 255 + 0.5, 0, 255)
    return out


def sphere(maps: dict[str, np.ndarray], size: int = 384) -> np.ndarray:
    """The material on a ball in front of a dark background, lit from the upper left."""
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32) / size * 2.2 - 1.1
    inside = xs**2 + ys**2 < 1
    z = np.sqrt(np.clip(1 - xs**2 - ys**2, 0, 1))
    u, v = np.arctan2(xs, np.maximum(z, 1e-4)) / np.pi + 0.5, np.arcsin(np.clip(ys, -1, 1)) / np.pi + 0.5

    def look(kind: str, default: float) -> np.ndarray:
        if kind not in maps:
            return np.full((size, size, 4), default, np.float32)
        m = maps[kind]
        return m[(v * (m.shape[0] - 1)).astype(int), (u * (m.shape[1] - 1)).astype(int)].astype(np.float32) / 255

    color, bump = look("color", 1), look("normal", 0.5)
    n = np.stack([xs, -ys, z], -1)
    if "normal" in maps:
        n[..., :2] += (bump[..., :2] * 2 - 1) * 1.2
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
    light = np.array([-0.5, 0.65, 0.57], np.float32)
    half = (light + [0, 0, 1]) / np.linalg.norm(light + [0, 0, 1])
    rough, metal = look("roughness", 0.8)[..., 0], look("metalness", 0.0)[..., 0]
    shine = np.clip(n @ half, 0, 1) ** (4 + 120 * (1 - rough) ** 2) * (1 - rough)
    lit = color[..., :3] * (0.45 + 0.75 * np.clip(n @ light, 0, 1))[..., None]
    lit = lit + shine[..., None] * (1 + metal[..., None] * (color[..., :3] - 1))
    back = np.array([0.05, 0.065, 0.1], np.float32)
    share = (color[..., 3] * inside)[..., None]
    return _opaque(np.clip(back + (lit - back) * share, 0, 1))
