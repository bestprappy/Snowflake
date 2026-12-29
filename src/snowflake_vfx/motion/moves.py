"""Ready-made movements for rigs. Lengths are in heights of the thing, so one movement fits a mouse and a giant.

A movement names every bone it could use; bones that a rig does not have are left out.
`weight` (0.3 to 3) makes it slower, lower and squashier; `speed` plays it faster; `energy` makes it larger.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from ..diagnostics import SnowflakeError

Tracks = dict[str, dict[str, list]]
ONE = [1, 1, 1]


def _keys(seconds: float, *rows) -> list:
    return [[round(r[0] * seconds, 4), [round(float(x), 4) for x in r[1]], *r[2:]] for r in rows]


def _swing(seconds: float, axis: int, amount: float, phase: float = 0, rounds: int = 1, steps: int = 8) -> list:
    """A sine wave that closes."""
    out = []
    for i in range(steps + 1):
        v = [0.0, 0, 0]
        v[axis] = amount * math.sin(2 * math.pi * (rounds * i / steps + phase))
        out.append((i / steps, v))
    return _keys(seconds, *out)


def _both(tracks: Tracks, name: str, channel: str, keys: list) -> None:
    """The same on the right and, mirrored, on the left."""
    sign = {"move": (-1, 1, 1), "turn": (1, -1, -1), "scale": (1, 1, 1)}[channel]
    tracks.setdefault(f"{name}_r", {})[channel] = keys
    tracks.setdefault(f"{name}_l", {})[channel] = [[k[0], [a * b for a, b in zip(k[1], sign)], *k[2:]] for k in keys]


def _pop(d: float, e: float, down: float = 0.1) -> list:
    """Squash, stretch, settle."""
    return _keys(d, (0, ONE), (0.2, [1 + down * e, 1 - down * e, 1 + down * e], "out_cubic"), (0.55, [1 - 0.4 * down * e, 1 + 0.4 * down * e, 1 - 0.4 * down * e], "smooth"), (1, ONE, "smooth"))


def creature_idle(w, e):
    d = 1.8 * w**0.3
    s = 0.03 * e
    t: Tracks = {"body": {"scale": _keys(d, (0, ONE), (0.5, [1 + s, 1 - s, 1 + s], "smooth"), (1, ONE, "smooth"))},
                 "head": {"turn": _keys(d, (0, [0, 0, 0]), (0.3, [0, 7 * e, 3 * e], "smooth"), (0.7, [0, -7 * e, -3 * e], "smooth"), (1, [0, 0, 0], "smooth"))},
                 "tail": {"turn": _swing(d, 1, 16 * e, rounds=2, steps=16)}, "crown": {"turn": _swing(d, 2, 2.5 * e)}}
    _both(t, "ear", "turn", _keys(d, (0, [0, 0, 0]), (0.12, [0, 0, -9 * e], "out_quad"), (0.24, [0, 0, 0], "smooth"), (1, [0, 0, 0])))
    _both(t, "wing", "turn", _swing(d, 2, 10 * e))
    _both(t, "arm", "turn", _swing(d, 0, 6 * e))
    return d, True, t, []


def creature_walk(w, e):
    d = 0.46 * w**0.35
    h, s = 0.15 * e / w**0.5, 0.09 * e * w**0.3
    t: Tracks = {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.45, [0, h, 0], "out_sine"), (0.88, [0, 0, 0], "in_sine"), (1, [0, 0, 0])),
                          "scale": _keys(d, (0, [1 + s, 1 - s, 1 + s]), (0.25, [1 - s / 2, 1 + s / 2, 1 - s / 2], "smooth"), (0.8, [1 - s / 3, 1 + s / 3, 1 - s / 3]), (1, [1 + s, 1 - s, 1 + s], "smooth")),
                          "turn": _keys(d, (0, [0, 0, 0]), (0.3, [7 * e, 0, 0], "smooth"), (0.8, [-5 * e, 0, 0], "smooth"), (1, [0, 0, 0], "smooth"))},
                 "head": {"turn": _keys(d, (0, [6 * e, 0, 0]), (0.5, [-5 * e, 0, 0], "smooth"), (1, [6 * e, 0, 0], "smooth"))},
                 "tail": {"turn": _keys(d, (0, [16 * e, 0, 0]), (0.5, [-16 * e, 0, 0], "smooth"), (1, [16 * e, 0, 0], "smooth"))},
                 "crown": {"turn": _swing(d, 0, 4 * e)}}
    for leg, phase in (("leg_fl", 0), ("leg_br", 0.08), ("leg_fr", 0.5), ("leg_bl", 0.58), ("leg_l", 0), ("leg_r", 0.5)):
        t[leg] = {"turn": _swing(d, 0, 38 * e, phase)}
    t["arm_l"], t["arm_r"] = {"turn": _swing(d, 0, 26 * e, 0.5)}, {"turn": _swing(d, 0, 26 * e)}
    _both(t, "ear", "turn", _keys(d, (0, [0, 0, 14 * e]), (0.45, [0, 0, -16 * e], "smooth"), (1, [0, 0, 14 * e], "smooth")))
    _both(t, "wing", "turn", _keys(d, (0, [0, 0, 26 * e]), (0.4, [0, 0, -20 * e], "out_quad"), (1, [0, 0, 26 * e], "smooth")))
    return d, True, t, [("Step", 0.9)]


def creature_attack(w, e):
    d = 0.55 * w**0.3
    t: Tracks = {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.35, [0, 0, 0.12 * e], "smooth"), (0.5, [0, 0.06 * e, -0.3 * e], "in_quad"), (1, [0, 0, 0], "smooth")),
                          "scale": _keys(d, (0, ONE), (0.35, [1.06, 0.88, 1.06], "smooth"), (0.5, [0.92, 1.05, 1.12], "in_quad"), (0.7, [1.05, 0.95, 1.0], "smooth"), (1, ONE, "smooth")),
                          "turn": _keys(d, (0, [0, 0, 0]), (0.35, [10 * e, 0, 0], "smooth"), (0.5, [-14 * e, 0, 0], "in_quad"), (1, [0, 0, 0], "smooth"))},
                 "head": {"turn": _keys(d, (0, [0, 0, 0]), (0.35, [12 * e, 0, 0], "smooth"), (0.5, [-16 * e, 0, 0], "in_quad"), (1, [0, 0, 0], "smooth"))}}
    _both(t, "arm", "turn", _keys(d, (0, [0, 0, 0]), (0.35, [-40 * e, 0, 14 * e], "smooth"), (0.5, [85 * e, 0, 0], "in_quad"), (0.62, [80 * e, 0, 0]), (1, [0, 0, 0], "smooth")))
    _both(t, "wing", "turn", _keys(d, (0, [0, 0, 0]), (0.35, [0, 0, 40 * e], "smooth"), (0.5, [0, 0, -30 * e], "in_quad"), (1, [0, 0, 0], "smooth")))
    return d, False, t, [("Hit", 0.5)]


def creature_hit(w, e):
    d = 0.26 * w**0.2
    t: Tracks = {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.2, [0, 0.03 * e, 0.07 * e / w], "out_cubic"), (1, [0, 0, 0], "smooth")), "scale": _pop(d, e / w**0.5),
                          "turn": _keys(d, (0, [0, 0, 0]), (0.2, [7 * e / w, 0, 0], "out_cubic"), (1, [0, 0, 0], "smooth"))},
                 "head": {"turn": _keys(d, (0, [0, 0, 0]), (0.3, [9 * e, 0, 0], "out_cubic"), (1, [0, 0, 0], "smooth"))},
                 "crown": {"move": _keys(d, (0, [0, 0, 0]), (0.35, [0, 0.03 * e, 0], "out_quad"), (1, [0, 0, 0], "in_quad"))}}
    for bone in ("ear", "arm", "wing"):
        _both(t, bone, "turn", _keys(d, (0, [0, 0, 0]), (0.35, [0, 0, 12 * e], "out_cubic"), (1, [0, 0, 0], "smooth")))
    return d, False, t, [("Hit", 0.2)]


def creature_pop(w, e):
    """The end: a short swell, then gone. The game removes the model at the marker."""
    d = 0.3 * w**0.3
    return d, False, {"body": {"scale": _keys(d, (0, ONE), (0.35, [1.25, 0.8, 1.25], "out_cubic"), (0.6, [1.12, 1.2, 1.12], "smooth"), (1, [0.05, 0.05, 0.05], "in_quad")),
                               "turn": _keys(d, (0, [0, 0, 0]), (1, [0, 60 * e, 0], "in_quad"))}}, [("Pop", 0.6)]


def creature_spawn(w, e):
    d = 0.55 * w**0.3
    t: Tracks = {"body": {"scale": _keys(d, (0, [0.05, 0.05, 0.05]), (0.4, [0.9, 1.25, 0.9], "out_cubic"), (0.6, [1.14, 0.86, 1.14], "smooth"), (0.8, [0.97, 1.04, 0.97], "smooth"), (1, ONE, "smooth")),
                          "move": _keys(d, (0, [0, 0, 0]), (0.35, [0, 0.22 * e, 0], "out_quad"), (0.6, [0, 0, 0], "in_quad"), (1, [0, 0, 0]))}}
    return d, False, t, [("Land", 0.6)]


def creature_celebrate(w, e):
    d = 1.2 * w**0.3
    h = 0.4 * e / w**0.4
    t: Tracks = {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.1, [0, 0, 0]), (0.27, [0, h * 0.6, 0], "out_quad"), (0.44, [0, 0, 0], "in_quad"), (0.52, [0, 0, 0]), (0.72, [0, h, 0], "out_quad"), (0.92, [0, 0, 0], "in_quad"), (1, [0, 0, 0])),
                          "scale": _keys(d, (0, ONE), (0.1, [1.1, 0.86, 1.1], "smooth"), (0.27, [0.94, 1.08, 0.94], "smooth"), (0.46, [1.12, 0.84, 1.12], "smooth"), (0.72, [0.94, 1.08, 0.94], "smooth"), (0.94, [1.08, 0.9, 1.08], "smooth"), (1, ONE, "smooth")),
                          "turn": _keys(d, (0, [0, 0, 0]), (0.52, [0, 0, 0]), (0.92, [0, 360, 0], "smooth"), (1, [0, 360, 0]))}}
    _both(t, "arm", "turn", _keys(d, (0, [0, 0, 0]), (0.27, [0, 0, 120], "out_quad"), (0.46, [0, 0, 60], "smooth"), (0.72, [0, 0, 140], "out_quad"), (1, [0, 0, 0], "smooth")))
    _both(t, "wing", "turn", _keys(d, *((i / 10, [0, 0, (30 if i % 2 else -25) * e * (0 < i < 10)], "smooth") for i in range(11))))
    _both(t, "ear", "turn", _keys(d, (0, [0, 0, 0]), (0.27, [0, 0, -20], "smooth"), (0.46, [0, 0, 16], "smooth"), (0.72, [0, 0, -22], "smooth"), (1, [0, 0, 0], "smooth")))
    return d, False, t, [("Land", 0.44), ("Land2", 0.92)]


def boss_intro(w, e):
    """Falls from above, squashes, and shows itself."""
    d = 1.5 * w**0.2
    t: Tracks = {"body": {"move": _keys(d, (0, [0, 1.3, 0]), (0.27, [0, 0, 0], "in_quad"), (0.42, [0, 0.08 * e, 0], "out_quad"), (0.54, [0, 0, 0], "in_quad"), (1, [0, 0, 0])),
                          "scale": _keys(d, (0, [0.88, 1.18, 0.88]), (0.26, [0.86, 1.2, 0.86]), (0.31, [1.26, 0.7, 1.26], "out_cubic"), (0.43, [0.95, 1.08, 0.95], "smooth"), (0.56, ONE, "smooth"), (0.72, [1.07, 1.05, 1.07], "smooth"), (1, ONE, "smooth")),
                          "turn": _keys(d, (0, [0, 0, 0]), (0.56, [0, 0, 0]), (0.72, [9 * e, 0, 0], "smooth"), (0.86, [9 * e, 0, 0]), (1, [0, 0, 0], "smooth"))}}
    _both(t, "arm", "turn", _keys(d, (0, [0, 0, 70]), (0.27, [0, 0, 20], "in_quad"), (0.56, [0, 0, 0], "smooth"), (0.72, [-20, 0, 55 * e], "out_back"), (0.86, [-20, 0, 55 * e]), (1, [0, 0, 0], "smooth")))
    t["crown"] = {"move": _keys(d, (0, [0, 0.1, 0]), (0.27, [0, 0.1, 0]), (0.4, [0, 0, 0], "in_quad"), (1, [0, 0, 0]))}
    return d, False, t, [("Land", 0.27), ("Roar", 0.72)]


def boss_defeat(w, e):
    """Shakes harder and harder, swells and bursts. The game removes the model at Pop."""
    d = 1.3 * w**0.2
    shake = [(i / 16, [0, 0, (1 if i % 2 else -1) * 9 * e * i / 12 if 0 < i < 12 else 0]) for i in range(13)]
    t: Tracks = {"body": {"turn": _keys(d, *shake, (1, [0, 0, 0])), "scale": _keys(d, (0, ONE), (0.6, [1.12, 0.92, 1.12], "in_quad"), (0.8, [1.35, 1.3, 1.35], "out_cubic"), (1, [0.05, 0.05, 0.05], "in_quad"))}}
    _both(t, "arm", "turn", _keys(d, (0, [0, 0, 0]), (0.6, [0, 0, 60], "smooth"), (0.8, [0, 0, 100], "out_cubic"), (1, [0, 0, 100])))
    return d, False, t, [("Pop", 0.8)]


def gun_idle(w, e):
    d = 2.4
    return d, True, {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.5, [0, 0.012 * e, 0], "smooth"), (1, [0, 0, 0], "smooth"))}, "slide": {"turn": _swing(d, 2, 2 * e)}}, []


def _fire(d, e, back, up):
    return d, False, {"body": {"move": _keys(d, (0, [0, 0, 0]), (0.18, [0, 0, back * e], "out_cubic"), (1, [0, 0, 0], "smooth")),
                               "turn": _keys(d, (0, [0, 0, 0]), (0.25, [up * e, 0, 0], "out_cubic"), (1, [0, 0, 0], "smooth"))},
                      "barrel": {"move": _keys(d, (0, [0, 0, 0]), (0.18, [0, 0, 1.4 * back * e], "out_cubic"), (0.8, [0, 0, 0], "smooth"), (1, [0, 0, 0]))},
                      "slide": {"move": _keys(d, (0, [0, 0, 0]), (0.25, [0, 0.02 * e, 1.2 * back * e], "out_cubic"), (1, [0, 0, 0], "smooth"))},
                      "magazine": {"turn": _keys(d, (0, [0, 0, 0]), (0.3, [-1.6 * up * e, 0, 0], "out_cubic"), (1, [0, 0, 0], "smooth"))},
                      "trigger": {"turn": _keys(d, (0, [0, 0, 0]), (0.18, [-20, 0, 0], "out_quad"), (1, [0, 0, 0], "smooth"))}}, [("Fire", 0)]


def gun_fire(w, e):
    return _fire(0.13 * w**0.3, e, 0.05, 4)


def gun_heavy(w, e):
    return _fire(0.42 * w**0.3, e, 0.13, 15)


def gun_reload(w, e):
    d = 0.9 * w**0.3
    return d, False, {"body": {"turn": _keys(d, (0, [0, 0, 0]), (0.2, [18, 0, 24], "smooth"), (0.75, [18, 0, 24]), (1, [0, 0, 0], "out_back"))},
                      "magazine": {"move": _keys(d, (0, [0, 0, 0]), (0.2, [0, 0, 0]), (0.4, [0, -0.5, 0], "in_quad"), (0.45, [0, -0.5, 0]), (0.65, [0, 0, 0], "out_cubic"), (1, [0, 0, 0])),
                                   "scale": _keys(d, (0, ONE), (0.36, ONE), (0.4, [0.05, 0.05, 0.05]), (0.45, [0.05, 0.05, 0.05]), (0.5, ONE), (1, ONE))},
                      "slide": {"move": _keys(d, (0, [0, 0, 0]), (0.7, [0, 0, 0]), (0.78, [0, 0, 0.1], "out_quad"), (0.86, [0, 0, 0], "in_quad"), (1, [0, 0, 0]))}}, [("Out", 0.3), ("In", 0.65)]


def gun_spin(w, e):
    d = 0.9 * w**0.3
    return d, False, {"barrel": {"turn": _keys(d, (0, [0, 0, 0]), (1, [0, 0, 1080], "in_quad"))}, "body": {"move": _swing(d, 1, 0.006 * e)}}, [("Ready", 1)]


def gun_spin_loop(w, e):
    d = 0.4 * w**0.3
    return d, True, {"barrel": {"turn": _keys(d, (0, [0, 0, 0]), (1, [0, 0, 360]))}}, []


def gun_equip(w, e):
    d = 0.36 * w**0.3
    return d, False, {"body": {"move": _keys(d, (0, [0, -0.35, 0.1]), (1, [0, 0, 0], "out_back")), "turn": _keys(d, (0, [-50, 0, 25]), (1, [0, 0, 0], "out_back"))}}, [("Ready", 0.8)]


def box_shake(w, e):
    d = 0.6 * w**0.3
    rows = [(i / 12, [0, 0, (1 if i % 2 else -1) * 6 * e * (0 < i < 12)]) for i in range(13)]
    return d, True, {"body": {"turn": _keys(d, *rows), "scale": _keys(d, (0, ONE), (0.5, [1.04, 0.95, 1.04], "smooth"), (1, ONE, "smooth"))},
                     "lid": {"move": _keys(d, (0, [0, 0, 0]), *((i / 6, [0, 0.03 * e if i % 2 else 0, 0], "smooth") for i in range(1, 7)))}}, []


def box_open(w, e):
    d = 0.95 * w**0.3
    return d, False, {"body": {"scale": _keys(d, (0, ONE), (0.22, [1.14, 0.8, 1.14], "smooth"), (0.36, [0.92, 1.16, 0.92], "out_cubic"), (0.6, [1.03, 0.97, 1.03], "smooth"), (1, ONE, "smooth"))},
                      "lid": {"turn": _keys(d, (0, [0, 0, 0]), (0.24, [0, 0, 0]), (0.5, [128 * e, 0, 0], "out_cubic"), (0.7, [104 * e, 0, 0], "smooth"), (0.85, [114 * e, 0, 0], "smooth"), (1, [110 * e, 0, 0], "smooth"))}}, [("Open", 0.28)]


def box_opened(w, e):
    d = 1.6
    return d, True, {"lid": {"turn": _keys(d, (0, [110 * e, 0, 0]), (0.5, [106 * e, 0, 0], "smooth"), (1, [110 * e, 0, 0], "smooth"))}}, []


def wheel_spin(w, e):
    d = 1.2 * w**0.3
    return d, True, {"wheel": {"turn": _keys(d, (0, [0, 0, 0]), (1, [0, 0, 360]))}}, []


Move = Callable[[float, float], tuple[float, bool, Tracks, list[tuple[str, float]]]]
CREATURE: dict[str, Move] = {"idle": creature_idle, "walk": creature_walk, "attack": creature_attack, "hit": creature_hit, "pop": creature_pop,
                             "spawn": creature_spawn, "celebrate": creature_celebrate}
MOVES: dict[str, dict[str, Move]] = {
    "blob": {k: CREATURE[k] for k in ("idle", "walk", "hit", "pop", "spawn", "celebrate")},
    "biped": CREATURE, "quadruped": CREATURE, "flying": CREATURE, "r6": {k: v for k, v in CREATURE.items() if k not in ("pop", "spawn")},
    "boss": {**{k: v for k, v in CREATURE.items() if k not in ("spawn", "pop")}, "intro": boss_intro, "defeat": boss_defeat},
    "gun": {"idle": gun_idle, "fire": gun_fire, "heavy_fire": gun_heavy, "reload": gun_reload, "spin_up": gun_spin, "spin": gun_spin_loop, "equip": gun_equip},
    "box": {"idle": creature_idle, "hit": creature_hit, "shake": box_shake, "open": box_open, "opened": box_opened, "spawn": creature_spawn},
    "wheel": {"spin": wheel_spin, "hit": creature_hit},
}
SEQUENCES = {"boss": {"arrive": [{"clip": "intro"}, {"clip": "idle"}]}, "box": {"unbox": [{"clip": "shake", "times": 2}, {"clip": "open"}, {"clip": "opened"}]}}


def make(kind: str, weight: float = 1, speed: float = 1, energy: float = 1, size: float = 1, only: list[str] | None = None,
         bones: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Clips for a type of rig. `size` is its height in studs; `bones` leaves out what the rig does not have."""
    if kind not in MOVES:
        raise SnowflakeError.make("SF005", f"There are no movements for '{kind}'", hint=f"Types: {', '.join(MOVES)}")
    unknown = [n for n in only or [] if n not in MOVES[kind]]
    if unknown:
        raise SnowflakeError.make("SF005", f"'{kind}' has no movement '{unknown[0]}'", hint=f"There are {', '.join(MOVES[kind])}")
    out = {}
    for name in only or MOVES[kind]:
        seconds, loop, tracks, markers = MOVES[kind][name](weight, energy)
        rate = 1 / speed
        shown = {}
        for bone, track in tracks.items():
            if bones is None or bone in bones:
                shown[bone] = {c: [[round(k[0] * rate, 4), [round(x * (size if c == "move" else 1), 4) + 0.0 for x in k[1]], *k[2:]] for k in keys] for c, keys in track.items()}
        out[name] = {"duration": round(seconds * rate, 4), "loop": loop, "fade": 0.12 if loop else 0.08, "tracks": shown,
                     "markers": [{"name": n, "time": round(min(f * seconds, seconds) * rate, 4)} for n, f in markers]}
        for track in shown.values():
            for keys in track.values():
                keys[-1][0] = min(keys[-1][0], out[name]["duration"])
    return out
