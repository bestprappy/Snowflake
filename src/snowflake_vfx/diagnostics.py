"""Structured errors and warnings. Codes are stable so scripts and AI agents can branch on them."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

CODES: dict[str, str] = {
    "SF001": "Effect or project file not found",
    "SF002": "Effect file is not valid YAML or JSON",
    "SF003": "Effect specification does not match the schema",
    "SF004": "Refusing to overwrite an existing file",
    "SF005": "Invalid command argument",
    "SF006": "Input image could not be read or has no visible pixels",
    "SF007": "An effect that contains other effects cannot be put together",
    "SF008": "A file is outside the project folder",
    "SF009": "An optional part of Snowflake is not installed",
    "SF101": "A layer continues after the effect's duration",
    "SF102": "Layer names must be unique",
    "SF103": "In a looping effect, nothing may last longer than one round",
    "SF104": "The path of a looping trail does not end where it began",
    "SF201": "Texture is larger than Roblox's 1024x1024 EditableImage limit",
    "SF202": "Mesh exceeds Roblox's 20,000 triangle limit",
    "SF203": "Flipbook plays faster than the 30 fps ParticleEmitter limit",
    "SF204": "Flipbook was reduced to fit one texture sheet",
    "SF205": "Requested blending is not available for this Roblox representation",
    "SF206": "Contour mesh misses part of the visible texture",
    "SF207": "A simulation that does not loop is repeated",
    "SF301": "Triangle budget exceeded",
    "SF302": "Package size budget exceeded",
    "SF303": "Active particle budget exceeded",
    "SF304": "High overdraw risk",
    "SF401": "Saved and published games must enable Mesh / Image APIs",
    "SF501": "Roblox Studio's MCP server is not available",
    "SF502": "Roblox Studio reported a problem",
    "SF503": "No single open place in Studio to work in",
    "SF504": "The effect did not load in the playtest",
    "SF505": "A playtest is already running",
    "SF601": "Roblox did not accept an upload",
    "SF602": "The effect's assets are not uploaded, or the owner is unclear",
    "SF603": "snowflake.assets.json is damaged",
    "SF604": "An upload may or may not have gone through",
    "SF605": "Uploading needs a confirmation",
    "SF701": "The soundtrack is not imported into Roblox yet",
    "SF702": "The effect has no designed sounds",
    "SF703": "A sound could not be uploaded",
    "SF801": "Templates could not be fetched or are not usable",
    "SF901": "Animation file does not match the schema",
    "SF902": "The animation cannot be changed that way",
    "SF903": "The skeleton is missing or not usable",
    "SF911": "Weapon goes through the body",
    "SF912": "Body parts sink into each other",
    "SF913": "A hand is off the weapon",
    "SF914": "A joint bends or twists too far",
    "SF915": "Something is under the ground",
    "SF916": "A planted foot slides",
    "SF917": "A joint moves too suddenly",
    "SF918": "A loop does not close smoothly",
    "SF919": "A hand or foot cannot reach its place",
    "SF920": "The Impact marker is not at the fastest moment",
    "SF921": "The body is out of balance",
    "SF922": "Many joints do not move",
    "SF930": "Parts animation file does not match the schema",
    "SF931": "A bone holds a part that the model does not have",
    "SF932": "A bone or the file has no parts",
    "SF933": "A bone goes past its limit",
    "SF934": "Two keys are less than a frame apart",
    "SF935": "The loop of a clip does not close",
    "SF936": "Parts go into the ground",
    "SF937": "Nothing moves in a clip",
    "SF960": "The rig proposal found less than its type has",
    "SF961": "A bone turns around the wrong point",
    "SF962": "The size of a model or rig cannot be right",
    "SF963": "Automatic skin weights are not good enough here",
    "SF970": "Model file does not match the schema",
    "SF971": "This style is not made yet",
    "SF972": "The model has too many triangles",
    "SF973": "The mesh has a hole",
    "SF974": "More than two faces share an edge",
    "SF975": "Faces look inward",
    "SF976": "A triangle has no area",
    "SF977": "Pieces overlap on the texture, or lie outside it",
    "SF978": "A part is very thin",
    "SF979": "The size of the model cannot be right",
    "SF980": "The pivot is far from the model",
    "SF981": "This step waits for an approval",
    "SF982": "The texture does not suit the size of the model",
    "SF983": "The model cannot be built from its file",
}


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    path: str | None = None  # location inside the effect file, e.g. "layers.0.geometry"
    hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


class SnowflakeError(Exception):
    """An error with one or more diagnostics; the CLI prints it and exits with status 1."""

    def __init__(self, *diagnostics: Diagnostic):
        self.diagnostics = list(diagnostics)
        super().__init__("; ".join(d.message for d in diagnostics))

    @classmethod
    def make(cls, code: str, message: str, path: str | None = None, hint: str | None = None):
        return cls(Diagnostic(code, "error", message, path, hint))
