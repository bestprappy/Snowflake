"""How a new effect uses each simulation: where it goes, how long it lasts and what is left at the end."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Usage:
    at: tuple[float, float, float] = (0, -3, -8)  # studs from the character's root; its feet are at y = -3
    hold: float = 0.0  # seconds that the last frame stays
    way: str = "take"  # flat ones: "billboard" faces the camera, "ground" lies down, "wall" stands up
    seconds: float = 1.0  # flat ones: how long one playback takes
    size: float = 10.0  # flat ones: width in studs
    loop: bool = False  # flat ones: the last picture leads to the first
    attach: str = "root"


USAGE = {
    "flag": Usage((2, 3, -5)), "cape": Usage((0, 1, 0.55), attach="torso"), "curtain": Usage((0, 2.5, -6)),
    "chain": Usage((0, 6, -5)), "shatter": Usage(hold=0.5), "explode": Usage((0, -3, -10)), "ground_break": Usage(hold=1.0),
    "collapse": Usage(hold=1.0), "splash": Usage(), "flood": Usage((0, -3, -6)), "fountain": Usage(), "goo": Usage(hold=1.0),
    "lava": Usage(hold=1.0), "jelly": Usage(hold=0.5), "sand": Usage(hold=1.0), "ocean": Usage((0, -2.4, 0)),
    "ripples": Usage((0, -2.4, 0)), "tidal_wave": Usage((0, -3, -3)), "whirlpool": Usage((0, -0.8, -10)),
    "tornado": Usage((0, -3, -10)), "swarm": Usage((0, 2, -5)), "galaxy": Usage((0, -1, 0)), "leaves": Usage((0, -3, 0)),
    "fireworks": Usage((0, -3, -14)), "absorb": Usage((0, 0.5, 0)), "vortex_ring": Usage((0, 0, -2)),
    "magnet": Usage((0, -2.6, -6)), "vines": Usage((0, -3, 0), hold=2.0), "lightning_tree": Usage(),
    "crystal_growth": Usage(hold=2.0),
    "smoke": Usage((0, 0, -8), way="billboard", size=8), "fire": Usage((0, 0, -8), way="billboard", size=8),
    "explosion": Usage((0, 2, -12), way="billboard", seconds=1.2, size=16),
    "energy": Usage((0, 1, -7), way="billboard", seconds=1.0, size=6, loop=True),
    "ink": Usage((0, 1, -8), way="billboard", seconds=1.7),
    "portal": Usage((0, 1.5, -8), way="wall", seconds=1.6, size=9, loop=True),
    "burn": Usage((0, 1, -7), way="wall", seconds=1.3, size=7),
    "frost": Usage((0, -2.9, -6), way="ground", seconds=1.2, size=12, hold=1.5),
    "crack": Usage((0, -2.9, -6), way="ground", seconds=0.5, size=14, hold=1.5),
    "pattern": Usage((0, -2.9, -6), way="ground", seconds=1.6, size=12, hold=1.0),
    "shockwave": Usage((0, -2.8, -6), way="ground", seconds=0.6, size=22),
    "caustics": Usage((0, -2.9, -4), way="ground", seconds=2.0, size=16, loop=True),
}
