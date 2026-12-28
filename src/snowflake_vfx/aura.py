"""Read-only design plans for looping auras."""

from pathlib import Path
from statistics import mean

from . import project, spec
from .diagnostics import SnowflakeError

# Design targets per aura. The compiler and Studio report actual results later.
QUALITY_TARGETS = {
    "lightweight": (5, 2, 300, 4, 2, 1, 0),
    "standard": (12, 6, 1000, 10, 6, 2, 1),
    "premium": (20, 12, 3000, 16, 12, 4, 2),
}
TARGET_FIELDS = ("unique_textures", "unique_meshes", "unique_triangles", "particle_emitters", "beams", "flipbooks",
                 "dynamic_lights")
TERTIARY_PARTS = {"embers", "motes", "sparks"}


def from_effect(effect: spec.Effect, root: Path) -> dict:
    """Describe the same authored layers that `aura new` would write."""
    layers = []
    for layer in effect.layers:
        if not layer.enabled:
            continue
        row = {"name": layer.name, "type": layer.type}
        if isinstance(layer, spec.EffectLayer):
            part = project.load_effect(project.find_part(layer.effect, root / "effects"))
            row.update(part=layer.effect, purpose=part.description or part.name,
                       layer_types=sorted({item.type for item in part.layers if item.enabled}))
        layers.append(row)
    if not layers:
        raise SnowflakeError.make("SF003", "Every layer is turned off", "layers")
    primary = next((row for row in layers if row.get("part") not in TERTIARY_PARTS), layers[0])
    for row in layers:
        row["priority"] = "primary" if row is primary else (
            "tertiary" if row.get("part") in TERTIARY_PARTS else "secondary"
        )
    return {
        "target": effect.target,
        "description": effect.description,
        "palette": effect.palette.model_dump(exclude_none=True),
        "layers": layers,
        "preview": effect.preview.model_dump(),
    }


def abyssal_cosmic() -> dict:
    plan = project.read(project.TEMPLATES / "aura_breakdowns" / "abyssal_cosmic.yaml")
    particles = plan["particles"]
    ambient = sum(p["rate_per_second"] * mean(p["lifetime_seconds"])
                  for p in particles.values() if "rate_per_second" in p)
    plan["estimates"] = {
        "unique_textures": len(plan["textures"]),
        "unique_meshes": len(plan["meshes"]),
        "unique_triangles": sum(mesh["triangles"] for mesh in plan["meshes"]),
        "instanced_mesh_triangles": sum(mesh["triangles"] * mesh.get("instances", 1) for mesh in plan["meshes"]),
        "particle_emitters": len(particles),
        "beams": sum(layer.get("beams", 0) for layer in plan["layers"]),
        "flipbooks": sum("grid" in texture for texture in plan["textures"]),
        "dynamic_lights": sum(layer.get("dynamic_lights", 0) for layer in plan["layers"]),
        "average_continuous_particles": round(ambient, 2),
    }
    plan["estimate_notes"] = [
        "Mesh totals use the proposed geometry. The instanced total multiplies each mesh by its planned copies.",
        "The particle average uses continuous rates and mean lifetimes. Measure burst peaks during preview.",
    ]
    return plan


def breakdown(name: str, quality: str, plan: dict) -> dict:
    targets = dict(zip(TARGET_FIELDS, QUALITY_TARGETS[quality]))
    if quality == "standard":
        targets["peak_active_particles"] = 100
    estimates = plan.get("estimates")
    over_budget = None if estimates is None else [
        {"metric": metric, "estimate": estimates[metric], "target": target}
        for metric, target in targets.items()
        if metric in estimates and estimates[metric] > target
    ]
    return {
        "version": 1,
        "stage": "design",
        "name": name,
        "quality": quality,
        **plan,
        "budget_targets": targets,
        "over_budget": over_budget,
        "review_checks": {
            "composition": "Check the focal shape and the avatar silhouette from front, side and back.",
            "identity": "Check that shape and direction of motion convey the theme at preview distance.",
            "sparks": "Check size, cadence, direction and lifetime variation wherever sparks are present.",
            "motion": "Check the loop seam and the separation between ambient motion and hero beats.",
            "assets": "Validate the build and check alpha edges, mask reuse and the asset counts against the targets.",
            "performance": "Profile several worn copies on target devices and inspect transparency overlap.",
            "cleanup": "Equip, unequip and respawn. Check for leftover objects and callbacks.",
        },
    }
