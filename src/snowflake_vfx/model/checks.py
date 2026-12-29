"""What can be wrong with a model, measured."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from ..diagnostics import Diagnostic
from .builder import Model, _cover

LIMIT = 20_000  # triangles that Roblox takes in one mesh
USUAL = {"food": (0.3, 40), "weapon": (0.5, 15), "prop": (0.2, 80), "creature": (0.5, 80), "vehicle": (2, 120), "building": (4, 600),
         "accessory": (0.1, 8)}  # studs


def measure(m: Model) -> dict:
    n = m.normals()
    area = np.linalg.norm(n, axis=1) / 2
    edges = defaultdict(list)
    for t, f in enumerate(m.tris):
        for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            edges[min(a, b), max(a, b)].append((t, a < b))
    inward = []
    for s in np.unique(m.shell):
        t = m.tris[m.shell == s]
        middle = m.v[np.unique(t)].mean(0)
        a, b, c = (m.v[t[:, i]] - middle for i in range(3))
        if np.einsum("ij,ij->i", a, np.cross(b, c)).sum() < 0:
            inward.append(int(s))
    twisted = [k for k, u in edges.items() if len(u) == 2 and u[0][1] == u[1][1]]
    meshes = m.meshes()
    out = {
        "triangles": m.triangles,
        "vertices": sum(len(x.vertices) for x, _ in meshes.values()),
        "mesh_parts": len(meshes),
        "materials": 1,
        "colors": len(m.colors),
        "texture": None if m.texture is None else m.texture.shape[0],
        "size": [round(float(x), 3) for x in np.ptp(m.v, axis=0)],
        "pivot_from_middle": [round(float(x), 3) for x in -(m.v.min(0) + m.v.max(0)) / 2],
        "open_edges": sum(len(u) == 1 for u in edges.values()),
        "crowded_edges": sum(len(u) > 2 for u in edges.values()),
        "inward_pieces": len(inward),
        "twisted_edges": len(twisted),
        "empty_triangles": int((area < 1e-8).sum()),
        "thinnest": thinnest(m),
        "pieces": int(m.shell.max()) + 1,
    }
    if m.chart is not None:
        out["uv_outside"] = sum(not (-1e-6 <= x <= 1 + 1e-6) for uv in m.uv.values() for x in uv)
        if m.spec.texture == "baked":
            out["uv_charts"] = len(np.unique(m.chart))
            out["uv_overlap"], out["uv_used"] = overlap(m)
            out["pixels_per_stud"] = round(m.density, 1)
    return out


def overlap(m: Model, size: int = 512) -> tuple[float, float]:
    """Shares of the texture that two pieces both use, and that any piece uses."""
    owner = np.full((size, size), -1)
    twice = np.zeros((size, size), bool)
    for t, f in enumerate(m.tris):
        # A little smaller, because neighbours share the pixels on their edge.
        uv = np.array([m.uv[int(p), int(m.chart[t])] for p in f]) * size
        hit, _ = _cover(uv.mean(0) + (uv - uv.mean(0)) * 0.98, size, -0.02)
        if hit is not None:
            twice[hit] |= owner[hit] >= 0
            owner[hit] = t
    return round(float(twice.mean()), 5), round(float((owner >= 0).mean()), 3)


def thinnest(m: Model) -> float:
    """The shortest way through a piece, from the middle of its larger faces."""
    best = np.inf
    for s in np.unique(m.shell):
        t = m.tris[m.shell == s]
        a, b, c = (m.v[t[:, i]] for i in range(3))
        n = np.cross(b - a, c - a)
        size = np.linalg.norm(n, axis=1)
        if size.max() < 1e-9:
            continue
        for i in np.argsort(-size)[:24]:
            way = -n[i] / size[i]
            start = (a[i] + b[i] + c[i]) / 3
            e1, e2 = b - a, c - a
            h = np.cross(way, e2)
            det = np.einsum("ij,ij->i", e1, h)
            ok = np.abs(det) > 1e-12
            inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
            q = start - a
            u = np.einsum("ij,ij->i", q, h) * inv
            r = np.cross(q, e1)
            w = (r @ way) * inv
            d = np.einsum("ij,ij->i", e2, r) * inv
            hit = ok & (u >= -1e-9) & (w >= -1e-9) & (u + w <= 1 + 1e-9) & (d > 1e-6)
            if hit.any():
                best = min(best, float(d[hit].min()))
    return round(best, 4) if np.isfinite(best) else 0.0


def check(m: Model, facts: dict | None = None) -> list[Diagnostic]:
    f, spec, out = facts or measure(m), m.spec, []

    def add(code, severity, message, hint=None):
        out.append(Diagnostic(code, severity, message, None, hint))

    most = Counter()
    for i, c in enumerate(spec.components):
        most[c.name] += int((m.component == i).sum())
    if m.triangles > spec.budget.max_triangles:
        name, many = most.most_common(1)[0]
        add("SF972", "error", f"{m.triangles} triangles, and the budget is {spec.budget.max_triangles}",
            f"'{name}' has {many}: give it fewer sides, or run `snowflake model optimize {spec.name}`")
    for group, (mesh, _) in m.meshes().items():
        if mesh.triangles > LIMIT:
            add("SF972", "error", f"'{group}' has {mesh.triangles} triangles; Roblox takes {LIMIT} in one mesh")
    if f["open_edges"]:
        add("SF973", "error", f"{f['open_edges']} edges belong to only one face", "Close the outline or the profile")
    if f["crowded_edges"]:
        add("SF974", "error", f"{f['crowded_edges']} edges belong to more than two faces")
    if f["inward_pieces"] or f["twisted_edges"]:
        add("SF975", "error", f"{f['inward_pieces']} pieces are inside out and {f['twisted_edges']} edges join faces that look opposite ways",
            "A lathe profile goes from the bottom to the top along the outside")
    if f["empty_triangles"]:
        add("SF976", "warning", f"{f['empty_triangles']} triangles have no area")
    if f.get("uv_overlap", 0) > 0.002 or f.get("uv_outside"):
        add("SF977", "error", f"{f.get('uv_overlap', 0):.1%} of the texture is used twice; {f.get('uv_outside', 0)} coordinates are outside it")
    if f["thinnest"] < 0.02:
        add("SF978", "warning", f"The thinnest part is {f['thinnest']} studs; it can flicker or vanish from far away")
    low, high = USUAL[spec.type]
    longest = max(f["size"])
    if longest > 2048 or min(f["size"]) <= 0.001:
        add("SF979", "error", f"The model is {f['size']} studs")
    elif not low <= longest <= high:
        add("SF979", "warning", f"The longest side is {longest:g} studs; a {spec.type} usually has {low:g} to {high:g}", "Set `size` in the file")
    if spec.pivot == "origin" and any(abs(x) > s for x, s in zip(f["pivot_from_middle"], f["size"])):
        add("SF980", "warning", "The pivot is outside the model", "Use pivot: bottom or center")
    texture = spec.budget.texture
    # Roblox's advice: 256 pixels for 5 studs, 512 for 10.
    wanted = 256 if longest <= 5 else 512 if longest <= 10 else 1024
    if spec.texture == "baked" and texture > wanted:
        add("SF982", "warning", f"{texture} pixels are more than a model of {longest:g} studs needs ({wanted})")
    return out
