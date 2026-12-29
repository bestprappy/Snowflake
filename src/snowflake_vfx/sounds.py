"""Sound made from numbers: noise, resonances and pitch curves, without a single recording.

A generator makes one plain sound. A design combines a few of them around one moment, the hit. `soundtrack` mixes every
designed sound of an effect into one stereo file, because Roblox takes sounds only as files that a person imports.
"""

from __future__ import annotations

import inspect
import io
import math
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

RATE = 48_000
CODE = 1  # raise when a generator or the mixer sounds different, so that old imports are noticed
PHONE_CODE = 4  # opt-in phone master, keep existing soundtrack recipes intact
CEILING = 10 ** (-1 / 20)


# --- Building blocks ------------------------------------------------------------------------------


def clock(seconds: float) -> np.ndarray:
    return np.arange(max(round(seconds * RATE), 64)) / RATE


def sweep(hertz: np.ndarray) -> np.ndarray:
    return np.sin(2 * np.pi * np.cumsum(hertz) / RATE)


def drive(x: np.ndarray, amount: float) -> np.ndarray:
    """Soft saturation. It adds overtones, so that deep sounds are also heard on small speakers."""
    return x if amount <= 0 else np.tanh(x * (1 + amount * 6)) / math.tanh(1 + amount * 6)


def _response(kind: str, hertz: float, n: int, q: float = 0.7071) -> np.ndarray:
    w = 2 * np.pi * min(max(hertz, 5), RATE * 0.49) / RATE
    alpha, c = math.sin(w) / (2 * q), math.cos(w)
    b = {"low": [(1 - c) / 2, 1 - c, (1 - c) / 2], "high": [(1 + c) / 2, -(1 + c), (1 + c) / 2],
         "band": [alpha, 0, -alpha]}[kind]
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(n))
    return (b[0] + b[1] * z + b[2] * z**2) / ((1 + alpha) - 2 * c * z + (1 - alpha) * z**2)


def _size(n: int) -> int:
    return 2 ** math.ceil(math.log2(max(n, 2)))


def filtered(x: np.ndarray, kind: str, hertz: float, q: float = 0.7071, steep: int = 1) -> np.ndarray:
    """A causal filter, so that a sharp attack stays sharp."""
    n = _size(len(x) + RATE // 4)
    h = _response(kind, hertz, n, q) ** steep
    return np.fft.irfft(np.fft.rfft(x, n, axis=0) * (h if x.ndim == 1 else h[:, None]), n, axis=0)[: len(x)]


def colored(rng, t: np.ndarray, centre: np.ndarray, octaves: np.ndarray | float, tilt: float = 0.0) -> np.ndarray:
    """Noise around a frequency that may move over time."""
    size, hop = 1024, 256
    n = len(t)
    noise = rng.standard_normal(n + 2 * size)
    starts = np.arange(0, n + size, hop)
    window = np.sin(np.pi * (np.arange(size) + 0.5) / size)
    frames = np.fft.rfft(noise[starts[:, None] + np.arange(size)] * window, axis=1)
    at = np.clip(starts - size // 2, 0, n - 1)
    f = np.maximum(np.fft.rfftfreq(size, 1 / RATE), 20)
    mid = np.broadcast_to(centre, n)[at][:, None]
    wide = np.broadcast_to(octaves, n)[at][:, None]
    frames *= np.exp(-0.5 * (np.log2(f / mid) / wide) ** 2) * (f / mid) ** tilt
    pieces = np.fft.irfft(frames, size, axis=1) * window
    out = np.zeros(n + 2 * size)
    np.add.at(out, starts[:, None] + np.arange(size), pieces)
    return out[size // 2 + size // 2 : size + n] / 2


def modes(t: np.ndarray, hertz, gains, fades, rng, strike: float = 0.0004) -> np.ndarray:
    """A struck body: every resonance rings at its own pitch and dies at its own speed."""
    out = np.zeros(len(t))
    for f, g, tau in zip(hertz, gains, fades):
        if f < RATE * 0.45:
            end = min(len(t), int(tau * 7 * RATE) + 1)
            out[:end] += g * np.sin(2 * np.pi * f * t[:end] + rng.uniform(0, 0.6)) * np.exp(-t[:end] / tau)
    return out * (1 - np.exp(-t / strike))


def wander(rng, t: np.ndarray, speed: float, low: float, high: float) -> np.ndarray:
    """A value that drifts smoothly between two limits."""
    points = max(int(t[-1] * speed) + 4, 4)
    y = rng.uniform(low, high, points)
    x = np.linspace(0, points - 3, len(t))
    i = x.astype(int)
    k = x - i
    k = k * k * (3 - 2 * k)
    return y[i] * (1 - k) + y[i + 1] * k


def scatter(rng, t: np.ndarray, times: np.ndarray, grain: Callable[[int], np.ndarray], spread: float = 0.9) -> np.ndarray:
    """Many small sounds, each at its own moment and place between left and right."""
    out = np.zeros((len(t), 2))
    for k, time in enumerate(times):
        i = int(time * RATE)
        if i >= len(t):
            continue
        g = grain(k)[: len(t) - i]
        side = rng.uniform(-spread, spread) * np.pi / 4 + np.pi / 4
        out[i : i + len(g)] += g[:, None] * [math.cos(side), math.sin(side)]
    return out


def both(rng, make: Callable[[Any], np.ndarray], share: float = 0.6) -> np.ndarray:
    """Left and right that share a part of the sound, so that it is wide but has a middle."""
    middle, left, right = make(rng), make(rng), make(rng)
    return np.stack([share * middle + (1 - share) * left, share * middle + (1 - share) * right], 1)


def ends(x: np.ndarray, fade_in: float, fade_out: float) -> np.ndarray:
    out = x.copy()
    for seconds, part in ((fade_in, 1), (fade_out, -1)):
        n = min(int(seconds * RATE), len(x))
        if n > 1:
            ramp = np.sin(np.linspace(0, np.pi / 2, n)) ** 2
            view = out[::part]
            view[:n] *= ramp if x.ndim == 1 else ramp[:, None]
    return out


# --- Generators -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Generator:
    name: str
    make: Callable[..., tuple[np.ndarray, float]]  # the sound, and the second at which it hits
    summary: str
    seconds: float
    pitch: float


GENERATORS: dict[str, Generator] = {}


def generator(seconds: float, pitch: float):
    def add(fn):
        GENERATORS[fn.__name__] = Generator(fn.__name__, fn, inspect.getdoc(fn) or "", seconds, pitch)
        return fn
    return add


# Every generator gets: a random source, the length, its main pitch in Hz, and brightness and weight from 0 to 1.


@generator(0.6, 900)
def whoosh(rng, seconds, pitch, brightness, weight):
    """Something fast passes by. The hit is when it is closest"""
    t = clock(seconds)
    x, top = t / seconds, 0.56
    near = np.where(x < top, (x / top) ** 2.4, np.clip((1 - x) / (1 - top), 0, 1) ** 1.7)
    centre = pitch * (0.35 + 1.6 * near) * (1 - 0.35 * np.clip((x - top) / (1 - top), 0, 1))
    air = both(rng, lambda r: colored(r, t, centre, 0.55 - 0.15 * weight))
    hiss = both(rng, lambda r: colored(r, t, centre * 4.2, 0.7)) * (0.12 + 0.5 * brightness)
    body = colored(rng, t, centre * 0.3, 0.5)[:, None] * weight * 0.9
    side = 0.5 + 0.38 * np.tanh((x - top) * 5)
    pan = np.stack([np.cos(side * np.pi / 2), np.sin(side * np.pi / 2)], 1)
    flutter = (1 + 0.18 * wander(rng, t, 26, -1, 1))[:, None]
    return (air + hiss + body) * near[:, None] * pan * flutter, top * seconds


@generator(0.25, 2600)
def crack(rng, seconds, pitch, brightness, weight):
    """The sharp first instant of a blow"""
    t = clock(seconds)
    out = np.zeros((len(t), 2))
    for delay, gain in ((0, 1), (rng.uniform(0.0015, 0.003), 0.6), (rng.uniform(0.005, 0.009), 0.45)):
        u = np.clip(t - delay, 0, None)
        burst = both(rng, lambda r: colored(r, t, np.full(len(t), pitch), 1.1 + 0.6 * brightness, 0.2), 0.8)
        out += gain * (burst * (np.exp(-u / (0.004 + 0.008 * weight)) * (t >= delay))[:, None])
    snap = filtered(rng.standard_normal(len(t)) * np.exp(-t / 0.0012), "high", 1500 + 3000 * brightness)
    return drive(out / np.abs(out).max() + 0.8 * snap[:, None] / np.abs(snap).max(), 0.4), 0.001


@generator(0.5, 62)
def body(rng, seconds, pitch, brightness, weight):
    """The thud of a blow: a falling tone with a short burst of dull noise"""
    t = clock(seconds)
    fall = pitch * (1 + (2.2 + weight) * np.exp(-t / 0.022))
    tone = sweep(fall) * np.exp(-t / (0.07 + 0.13 * weight))
    knock = colored(rng, t, np.full(len(t), 260 + 500 * brightness), 0.8) * np.exp(-t / (0.02 + 0.03 * weight))
    x = tone + 0.8 * knock / np.abs(knock).max()
    return drive(x, 0.35 + 0.3 * weight), 0.004


@generator(1.6, 36)
def sub(rng, seconds, pitch, brightness, weight):
    """A drop into deep bass, felt more than heard"""
    t = clock(seconds)
    x = sweep(pitch * (1 + 1.9 * np.exp(-t / (0.06 + 0.1 * weight)))) * np.exp(-t / (seconds * (0.2 + 0.12 * weight)))
    return ends(drive(x, 0.12 + 0.5 * brightness), 0.004, seconds * 0.2), 0.01


@generator(1.5, 220)
def riser(rng, seconds, pitch, brightness, weight):
    """Tension that climbs. The hit is its end"""
    t = clock(seconds)
    x = t / seconds
    air = both(rng, lambda r: colored(r, t, pitch * 2 * (10 + 20 * brightness) ** x, 0.6))
    climb = pitch * 2 ** (2 * x**1.4)
    tones = np.zeros((len(t), 2))
    for i, cents in enumerate((-11, -4, 5, 12)):
        for overtone in range(1, 6):
            tones[:, i % 2] += sweep(climb * overtone * 2 ** (cents / 1200)) / overtone**1.3
    beat = 1 - 0.55 * x * (0.5 + 0.5 * np.sin(2 * np.pi * np.cumsum(4 + 18 * x**2) / RATE))
    out = air / np.abs(air).max() + (0.25 + 0.35 * weight) * tones / np.abs(tones).max()
    return ends(out * (x**2.6 * beat)[:, None], 0.02, 0.006), seconds


@generator(0.16, 1900)
def tick(rng, seconds, pitch, brightness, weight):
    """One dry tick of a clockwork"""
    t = clock(seconds)
    ratio = np.array([1, 1.52, 2.27, 3.41, 4.9]) * rng.uniform(0.985, 1.015, 5)
    x = modes(t, pitch * ratio, [1, 0.7, 0.55 * (0.4 + brightness), 0.4 * brightness, 0.3 * brightness],
              [0.016, 0.012, 0.009, 0.006, 0.004], rng, 0.0001)
    click = filtered(rng.standard_normal(len(t)) * np.exp(-t / 0.0009), "high", 2000)
    clunk = modes(t, [pitch * 0.17, pitch * 0.29], [1, 0.6], [0.03, 0.02], rng, 0.0006)
    return x + 0.5 * click / np.abs(click).max() + 1.6 * weight * clunk, 0.001


def _pane(rng, hertz: float, fade: float) -> np.ndarray:
    u = clock(fade * 6)
    count = 6
    ratio = np.cumsum(np.concatenate([[1], rng.uniform(0.35, 0.95, count - 1)]))
    return modes(u, hertz * ratio, rng.uniform(0.3, 1, count) / ratio**0.5, fade / ratio**0.6, rng, 0.0001)


@generator(1.6, 2700)
def glass(rng, seconds, pitch, brightness, weight):
    """A pane bursts, and its pieces ring as they fall"""
    t = clock(seconds)
    times = np.sort(np.concatenate([rng.exponential(0.016, 26), rng.exponential(seconds * 0.2, 80)]))
    sizes = rng.uniform(0, 1, len(times))

    def piece(k: int) -> np.ndarray:
        hertz = pitch * 2 ** (rng.uniform(-0.7, 1.5) + 0.3 * brightness)
        return _pane(rng, hertz, 0.02 + 0.11 * sizes[k] ** 2) * (0.2 + 0.8 * sizes[k]) * math.exp(-times[k] / (seconds * 0.35))

    pieces = scatter(rng, t, times, piece)
    burst = both(rng, lambda r: colored(r, t, np.full(len(t), pitch * 1.6), 0.9)) * np.exp(-t / 0.03)[:, None]
    low = colored(rng, t, np.full(len(t), 420.0), 0.7) * np.exp(-t / 0.035)
    return (pieces / np.abs(pieces).max() + 0.7 * burst / np.abs(burst).max()
            + weight * 0.8 * (low / np.abs(low).max())[:, None]), 0.003


@generator(3.0, 220)
def bell(rng, seconds, pitch, brightness, weight):
    """A bell with a clear pitch and slow beats"""
    t = clock(seconds)
    ratio = np.array([0.5, 1, 1.183, 1.506, 2, 2.514, 2.662, 3.011, 4.166, 5.433, 6.796, 8.215])
    gain = np.array([0.5 + weight, 1, 0.8, 0.45, 0.9, 0.4, 0.35, 0.45, 0.35, 0.25, 0.18, 0.12])
    gain = gain * np.clip(ratio, 1, None) ** (0.5 * brightness - 0.35)
    fade = seconds * 0.32 / np.clip(ratio, 0.6, None) ** 0.75
    sides = [modes(t, pitch * ratio * (1 + s * 0.0012), gain, fade, rng, 0.0008)
             + 0.5 * modes(t, pitch * ratio * (1 - s * 0.0016), gain, fade, rng, 0.0008) for s in (1, -1)]
    return ends(np.stack(sides, 1), 0, seconds * 0.15), 0.002


@generator(0.9, 170)
def metal(rng, seconds, pitch, brightness, weight):
    """A heavy piece of metal lands or locks in"""
    t = clock(seconds)
    ratio = np.sort(np.concatenate([[1, 1.41, 2.09, 2.56], rng.uniform(2.8, 17, 16)]))
    gain = rng.uniform(0.4, 1, 20) * ratio ** (-0.75 + 0.55 * brightness)
    fade = seconds * rng.uniform(0.12, 0.3, 20) / ratio**0.45
    sides = [modes(t, pitch * ratio * (1 + s * rng.uniform(0, 0.002, 20)), gain, fade, rng, 0.0003) for s in (1, -1)]
    scrape = colored(rng, t, np.full(len(t), pitch * 9), 0.9) * np.exp(-t / 0.012)
    thud = sweep(pitch * 0.45 * (1 + np.exp(-t / 0.015))) * np.exp(-t / 0.07)
    out = np.stack(sides, 1)
    return out / np.abs(out).max() + (0.4 * scrape / np.abs(scrape).max() + 1.1 * weight * thud)[:, None], 0.002


@generator(2.0, 420)
def fire(rng, seconds, pitch, brightness, weight):
    """A flame: a soft roar with crackles"""
    t = clock(seconds)
    roar = both(rng, lambda r: colored(r, t, pitch * wander(r, t, 5, 0.6, 1.5), 1.1) * wander(r, t, 9, 0.35, 1))
    low = colored(rng, t, np.full(len(t), 90.0), 0.7) * wander(rng, t, 7, 0.2, 1)
    count = max(int(seconds * (14 + 26 * brightness)), 3)

    def spark(k: int) -> np.ndarray:
        u = clock(0.012)
        return rng.uniform(0.15, 1) ** 2 * np.exp(-u / rng.uniform(0.0006, 0.003)) * rng.standard_normal(len(u))

    crackle = filtered(scatter(rng, t, rng.uniform(0, seconds, count), spark), "high", 900)
    out = roar / np.abs(roar).max() + (0.3 + weight) * 0.7 * (low / np.abs(low).max())[:, None]
    return ends(out + 0.55 * crackle / np.abs(crackle).max(), 0.05, seconds * 0.25), 0.05


@generator(0.8, 110)
def electricity(rng, seconds, pitch, brightness, weight):
    """Arcs that buzz and snap"""
    t = clock(seconds)
    tone = pitch * wander(rng, t, 18, 0.9, 1.12)
    buzz = np.sign(sweep(tone)) * 0.5 + np.sign(sweep(tone * 2.01)) * 0.3
    gate = (wander(rng, t, 45, 0, 1) > 0.45) * wander(rng, t, 30, 0.3, 1)
    gate = filtered(gate, "low", 700)
    buzz = filtered(buzz * gate, "high", 500 - 300 * weight)

    def arc(k: int) -> np.ndarray:
        u = clock(rng.uniform(0.01, 0.05))
        return rng.uniform(0.3, 1) * colored(rng, u, np.linspace(6500, 1800, len(u)), 0.8) * np.exp(-u * 9 / u[-1] / 3)

    arcs = scatter(rng, t, np.sort(rng.uniform(0, seconds * 0.9, max(int(seconds * 28), 4))), arc)
    return ends((0.6 * buzz / np.abs(buzz).max())[:, None] + (0.5 + brightness) * arcs / np.abs(arcs).max(), 0.002,
                seconds * 0.3), 0.01


@generator(3.0, 110)
def hum(rng, seconds, pitch, brightness, weight):
    """A steady magic tone that breathes"""
    t = clock(seconds)
    out = np.zeros((len(t), 2))
    for ratio, gain in ((0.5, 0.6 * weight), (1, 1), (1.5, 0.45), (2, 0.5), (3, 0.3), (4, 0.25), (6, 0.3 * brightness),
                        (8, 0.25 * brightness)):
        for side in (0, 1):
            for cents in (-7, 6):
                f = pitch * ratio * 2 ** ((cents + rng.uniform(-3, 3)) / 1200)
                out[:, side] += gain * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * wander(rng, t, 1.3, 0.35, 1)
    return ends(out, seconds * 0.2, seconds * 0.3), seconds * 0.2


@generator(1.8, 1046)
def shimmer(rng, seconds, pitch, brightness, weight):
    """Small bright notes, like sparkling dust"""
    t = clock(seconds)
    notes = np.array([0, 2, 4, 7, 9, 12, 14, 16, 19, 24])

    def note(k: int) -> np.ndarray:
        u = clock(0.5)
        f = pitch * 2 ** (rng.choice(notes) / 12)
        return rng.uniform(0.25, 1) * modes(u, [f, f * 2.76, f * 5.4], [1, 0.3 * brightness, 0.15 * brightness],
                                            [0.11, 0.06, 0.03], rng, 0.002)

    times = np.sort(rng.beta(1.2, 2.2, max(int(seconds * 24), 6)) * seconds)
    out = scatter(rng, t, times, note)
    return ends(out, 0.005, seconds * 0.35), 0.01


@generator(2.5, 48)
def rumble(rng, seconds, pitch, brightness, weight):
    """The ground shakes"""
    t = clock(seconds)
    x = both(rng, lambda r: colored(r, t, np.full(len(t), pitch * 1.3), 0.6) * wander(r, t, 8, 0.25, 1), 0.75)
    x = drive(x / np.abs(x).max(), 0.3 + 0.4 * weight)
    grit = both(rng, lambda r: colored(r, t, np.full(len(t), pitch * 6), 0.8) * wander(r, t, 14, 0, 1))
    return ends(x + 0.35 * brightness * grit / np.abs(grit).max(), 0.06, seconds * 0.6), 0.06


@generator(1.6, 480)
def debris(rng, seconds, pitch, brightness, weight):
    """Stones and splinters fall and roll"""
    t = clock(seconds)
    times = np.sort(rng.exponential(seconds * 0.24, 70))

    def stone(k: int) -> np.ndarray:
        size = rng.uniform(0, 1) ** 2
        u = clock(0.09)
        f = pitch * 2 ** (rng.uniform(-0.4, 2.2) - 1.5 * size * weight)
        ring = modes(u, f * np.array([1, 1.63, 2.41]), [1, 0.6, 0.4], np.array([0.016, 0.01, 0.007]) * (0.6 + size), rng, 0.0004)
        grit = rng.standard_normal(len(u)) * np.exp(-u / 0.004) * (0.15 + 0.35 * brightness)
        return (ring + grit) * (0.12 + 0.88 * size) * math.exp(-times[k] / (seconds * 0.5))

    return scatter(rng, t, times, stone), 0.01


@generator(3.0, 480)
def wind(rng, seconds, pitch, brightness, weight):
    """Moving air"""
    t = clock(seconds)
    x = both(rng, lambda r: colored(r, t, pitch * wander(r, t, 1.4, 0.5, 1.7), 0.45) * wander(r, t, 2, 0.4, 1), 0.4)
    whistle = both(rng, lambda r: colored(r, t, pitch * 4 * wander(r, t, 1.1, 0.7, 1.4), 0.12) * wander(r, t, 1.5, 0, 1), 0.3)
    low = colored(rng, t, np.full(len(t), 110.0), 0.7) * wander(rng, t, 2, 0.3, 1)
    out = x / np.abs(x).max() + 0.3 * brightness * whistle / np.abs(whistle).max()
    return ends(out + 0.6 * weight * (low / np.abs(low).max())[:, None], seconds * 0.25, seconds * 0.35), seconds * 0.3


@generator(1.2, 620)
def water(rng, seconds, pitch, brightness, weight):
    """A splash, with bubbles after it"""
    t = clock(seconds)
    splash = both(rng, lambda r: colored(r, t, 700 + 2600 * np.exp(-t / 0.12), 0.9 + 0.3 * brightness))
    splash = splash / np.abs(splash).max() * (np.exp(-t / (seconds * 0.16)) * (1 - np.exp(-t / 0.006)))[:, None]

    def bubble(k: int) -> np.ndarray:
        u = clock(rng.uniform(0.02, 0.07))
        f = pitch * 2 ** rng.uniform(-0.8, 1.3)
        return rng.uniform(0.2, 1) * sweep(f * (1 + 0.5 * u / u[-1])) * np.sin(np.pi * u / u[-1]) ** 2

    drops = scatter(rng, t, np.sort(0.04 + rng.exponential(seconds * 0.25, 34)), bubble)
    plunge = sweep(95 * (1 + 0.8 * np.exp(-t / 0.05))) * np.exp(-t / 0.12)
    return splash + 0.4 * drops / np.abs(drops).max() + 0.8 * weight * plunge[:, None], 0.012


# --- Designs --------------------------------------------------------------------------------------
# Ready combinations. `at` is counted from the hit, `gain` is in decibels.

DESIGNS: dict[str, tuple[str, list[dict[str, Any]]]] = {
    "heavy_impact": ("A blow with a build-up, a sharp hit, deep bass and a long tail", [
        {"generator": "riser", "at": 0, "seconds": 0.7, "gain": -13},
        {"generator": "crack", "gain": -4, "weight": 0.7},
        {"generator": "body", "gain": 0, "weight": 0.9},
        {"generator": "sub", "gain": -2, "seconds": 1.8, "weight": 0.8},
        {"generator": "rumble", "at": 0.03, "gain": -11, "seconds": 2.2},
        {"generator": "debris", "at": 0.12, "gain": -16, "seconds": 1.6}]),
    "light_impact": ("A quick, dry hit", [
        {"generator": "crack", "gain": -5, "weight": 0.3}, {"generator": "body", "gain": -2, "pitch": 95, "weight": 0.35, "seconds": 0.3}]),
    "explosion": ("A blast that rolls away", [
        {"generator": "crack", "gain": -5, "weight": 1}, {"generator": "body", "gain": 0, "weight": 1, "seconds": 0.7},
        {"generator": "sub", "gain": -1, "seconds": 2.4, "weight": 1}, {"generator": "fire", "at": 0.02, "gain": -7, "seconds": 2.2, "weight": 0.9},
        {"generator": "rumble", "at": 0.05, "gain": -8, "seconds": 3}, {"generator": "debris", "at": 0.25, "gain": -15, "seconds": 2}]),
    "sword_swing": ("A blade cuts the air", [
        {"generator": "whoosh", "gain": 0, "seconds": 0.38, "pitch": 1500, "brightness": 0.8, "weight": 0.2},
        {"generator": "metal", "at": -0.03, "gain": -23, "seconds": 0.5, "pitch": 1150, "weight": 0, "brightness": 0.9}]),
    "heavy_swing": ("A big weapon sweeps past", [
        {"generator": "whoosh", "gain": 0, "seconds": 0.75, "pitch": 480, "weight": 1, "brightness": 0.35},
        {"generator": "whoosh", "at": 0.03, "gain": -9, "seconds": 0.5, "pitch": 1300}]),
    "charge": ("Power gathers until the hit", [
        {"generator": "riser", "gain": -3, "seconds": 1.6}, {"generator": "hum", "at": -1.28, "gain": -9, "seconds": 1.6},
        {"generator": "shimmer", "at": -1.2, "gain": -14, "seconds": 1.3}]),
    "cast": ("A spell leaves the hand", [
        {"generator": "whoosh", "gain": -3, "seconds": 0.5, "pitch": 800}, {"generator": "shimmer", "gain": -9, "seconds": 1.2},
        {"generator": "sub", "gain": -9, "seconds": 0.7, "pitch": 55}]),
    "glass_break": ("Cold glass bursts", [
        {"generator": "crack", "gain": -8, "brightness": 0.9}, {"generator": "glass", "gain": 0, "seconds": 1.8},
        {"generator": "glass", "at": 0.09, "gain": -9, "seconds": 1.4, "pitch": 4200}]),
    "ice_hit": ("Ice cracks and rings", [
        {"generator": "crack", "gain": -3, "pitch": 3400}, {"generator": "body", "gain": -4, "pitch": 80, "weight": 0.5},
        {"generator": "glass", "at": 0.01, "gain": -6, "seconds": 1.1, "pitch": 3300}, {"generator": "shimmer", "at": 0.08, "gain": -17, "seconds": 1.3}]),
    "thunder": ("Lightning strikes close by", [
        {"generator": "electricity", "gain": -9, "seconds": 0.5}, {"generator": "crack", "gain": 0, "weight": 1, "brightness": 0.9},
        {"generator": "body", "gain": -3, "weight": 1}, {"generator": "rumble", "at": 0.06, "gain": -5, "seconds": 3.2, "weight": 0.9}]),
    "ground_slam": ("The floor breaks", [
        {"generator": "body", "gain": 0, "weight": 1, "pitch": 48}, {"generator": "sub", "gain": -3, "seconds": 1.4},
        {"generator": "debris", "at": 0.03, "gain": -8, "seconds": 2, "weight": 0.9}, {"generator": "rumble", "gain": -9, "seconds": 1.8}]),
    "bell_toll": ("A great bell", [
        {"generator": "bell", "gain": 0, "seconds": 4.5, "pitch": 110, "weight": 0.8}, {"generator": "metal", "gain": -13, "seconds": 0.6}]),
    "gear_lock": ("A bronze part locks into a machine", [
        {"generator": "metal", "gain": 0, "seconds": 0.8, "pitch": 150, "weight": 0.9, "brightness": 0.3},
        {"generator": "tick", "at": 0.045, "gain": -9, "pitch": 1200, "weight": 0.8}]),
    "heal": ("Something good happens", [
        {"generator": "shimmer", "gain": -3, "seconds": 2}, {"generator": "hum", "at": 0.1, "gain": -9, "seconds": 2, "pitch": 262}]),
    "splash": ("Something falls into water", [{"generator": "water", "gain": 0, "weight": 0.7}]),
}


# --- One sound ------------------------------------------------------------------------------------


def play(name: str, seed: int = 0, seconds: float | None = None, pitch: float | None = None, brightness: float = 0.5,
         weight: float = 0.5) -> tuple[np.ndarray, float]:
    """One generator as stereo with a peak of 1, and the second at which it hits."""
    g = GENERATORS[name]
    x, hit = g.make(np.random.default_rng(seed), seconds or g.seconds, pitch or g.pitch, brightness, weight)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    x = filtered(ends(x, 0.0002, 0.01), "high", 18)  # nothing useful is below, and it would push the speaker
    return x / max(np.abs(x).max(), 1e-9), hit


def room(seconds: float, seed: int) -> np.ndarray:
    """What a hall answers to a single click: a few walls first, then many, and the high tones die sooner."""
    rng = np.random.default_rng(seed)
    t = clock(seconds * 1.2)
    out = np.zeros((len(t), 2))
    for hertz, share in ((160, 1.1), (400, 1.0), (1000, 0.85), (2500, 0.6), (6000, 0.35)):
        band = np.stack([filtered(rng.standard_normal(len(t)), "band", hertz, 0.9) for _ in "lr"], 1)
        out += band * 10 ** (-3 * t / (seconds * share))[:, None]
    out *= (1 - np.exp(-t / 0.02))[:, None]
    for _ in range(9):
        i = int(rng.uniform(0.008, 0.06) * RATE)
        out[i, rng.integers(2)] += rng.uniform(1, 3) * rng.choice([-1, 1])
    return filtered(out / math.sqrt(float((out**2).sum(0).mean())), "high", 140)


def convolve(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    n = _size(len(x) + len(h))
    return np.fft.irfft(np.fft.rfft(x, n, axis=0) * np.fft.rfft(h, n, axis=0), n, axis=0)[: len(x) + len(h)]


def sample(name: str, seed: int = 0) -> np.ndarray:
    """A generator or a design by itself, with a little air around it."""
    parts = DESIGNS[name][1] if name in DESIGNS else [{"generator": name}]
    full = [{"at": 0.0, "gain": 0.0, "seconds": None, "pitch": None, "brightness": 0.5, "weight": 0.5, "seed": None,
             "fade_in": 0, "fade_out": 0, "low_cut": None, "high_cut": None, "drive": 0, "pan": 0, "reverse": False} | p
            for p in parts]
    before, after = 0.0, 0.0
    for p in full:
        x, hit = play(p["generator"], 0, p["seconds"], p["pitch"], p["brightness"], p["weight"])
        before, after = max(before, hit - p["at"]), max(after, len(x) / RATE - hit + p["at"])
    layer = {"name": name, "seed": seed, "parts": full, "hits": [before + 0.1], "volume": 1, "pitch": 1, "variation": 0, "room": 0.0, "room_seconds": 1, "width": 1, "duck": 0, "duck_seconds": 1, "hush": 0}
    return soundtrack({"seconds": before + after + 0.3, "loop": False, "stops": [], "loudness": -18, "silent_stops": True,
                       "layers": [layer]})


# --- The mix --------------------------------------------------------------------------------------


def real_time(stops: list[dict[str, float]], time: float) -> float:
    """The second at which a moment of the story is seen."""
    return time + sum(s["seconds"] for s in stops if s["at"] < time)


def _part(part: dict[str, Any], seed: int, layer: dict[str, Any], change: float, cache) -> tuple[np.ndarray, float]:
    g = GENERATORS[part["generator"]]
    pitch = (part["pitch"] or g.pitch) * layer["pitch"] * 2 ** (change / 12)
    key = {"sound": part["generator"], "code": CODE, "seed": seed, "seconds": part["seconds"] or g.seconds,
           "pitch": round(pitch, 3), "brightness": part["brightness"], "weight": part["weight"]}

    def make() -> np.ndarray:
        x, hit = play(key["sound"], seed, key["seconds"], key["pitch"], key["brightness"], key["weight"])
        return np.concatenate([[[hit, 0]], x]).astype(np.float32)

    got = cache.get(key, make).astype(float) if cache else make().astype(float)
    x, hit = got[1:], float(got[0, 0])
    if part["reverse"]:
        x, hit = x[::-1], len(x) / RATE - hit
    x = drive(x, part["drive"])
    if part["low_cut"]:
        x = filtered(x, "high", part["low_cut"], steep=2)
    if part["high_cut"]:
        x = filtered(x, "low", part["high_cut"], steep=2)
    x = ends(x, part["fade_in"], part["fade_out"])
    angle = (part["pan"] + 1) * np.pi / 4
    return x * [math.cos(angle) * math.sqrt(2), math.sin(angle) * math.sqrt(2)] * 10 ** (part["gain"] / 20), hit


def _gate(n: int, start: float, end: float, close: float, floor: float = 0.0, opening: float = 0.0015,
          loop: bool = False) -> np.ndarray:
    """1 outside, `floor` between start and end. It closes softly and is open again exactly at the end."""
    if loop:  # what reaches over an edge continues at the other one
        long = _gate(3 * n, start + n / RATE, end + n / RATE, close, floor, opening)
        return long[:n] * long[n : 2 * n] * long[2 * n :]
    t = np.arange(n) / RATE
    shut = np.interp(t, [start, start + max(close, 1e-4), max(end - opening, start + close), end], [1, floor, floor, 1])
    return np.where((t < start) | (t >= end), 1, shut)


def dense(x: np.ndarray) -> np.ndarray:
    """Four times as many samples, because a wave can rise higher between two samples than at them."""
    n = _size(len(x))
    return np.fft.irfft(np.fft.rfft(x, n, axis=0), 4 * n, axis=0)[: 4 * len(x)] * 4


def limited(x: np.ndarray, ceiling: float = CEILING) -> np.ndarray:
    """Turns down only the instants that are too loud, a little before they come."""
    block = RATE // 1000
    n = -(-len(x) // block)
    loud = np.abs(dense(x)).max(1).reshape(-1, 4).max(1)
    peaks = np.pad(loud, (0, n * block - len(x))).reshape(n, block).max(1)
    need = np.minimum(1, ceiling / np.maximum(peaks, 1e-9))
    if need.min() >= 1:
        return x
    before, after = 5, 60
    held = np.lib.stride_tricks.sliding_window_view(np.pad(need, (after, before), constant_values=1), after + before + 1).min(1)
    smooth = np.convolve(np.pad(held, 2, mode="edge"), np.ones(5) / 5, "valid")
    smooth = np.minimum(smooth, np.minimum(need, np.minimum(np.append(need[1:], 1), np.insert(need[:-1], 0, 1))))
    gain = np.interp(np.arange(len(x)), (np.arange(n) + 0.5) * block, smooth)
    return np.clip(x * gain[:, None], -ceiling, ceiling)


def soundtrack(score: dict[str, Any], cache=None) -> np.ndarray:
    """Mixes the designed sounds of an effect: stereo, exactly as long as the effect takes to watch."""
    stops, loop = score["stops"], score["loop"]
    length = round(score["seconds"] * RATE)
    buses, quiet = [], np.ones(length)
    for layer in score["layers"]:
        bus = np.zeros((length, 2))
        rng = np.random.default_rng(layer["seed"])
        hits = []
        for turn, moment in enumerate(layer["hits"]):
            when = real_time(stops, moment)
            vary = layer["variation"]
            tone, level = rng.uniform(-1.5, 1.5) * vary, 10 ** (rng.uniform(-3, 0) * vary / 20)
            if turn == 0:
                tone, level = 0.0, 1.0
            hits.append(when)
            for i, part in enumerate(layer["parts"]):
                seed = (part["seed"] if part["seed"] is not None else layer["seed"] + 7919 * i) + (turn if vary else 0)
                x, hit = _part(part, seed, layer, tone, cache)
                first = round((when + part["at"] - hit) * RATE)
                if first < 0 and not loop:
                    x, first = x[-first:], 0
                where = np.arange(first, first + len(x))
                if loop:
                    np.add.at(bus, where % length, x * level)
                else:
                    last = min(len(bus), first + len(x))
                    if last > first:
                        bus[first:last] += x[: last - first] * level
        middle = bus.mean(1, keepdims=True)
        bus = middle + (bus - middle) * layer["width"]
        if layer["room"]:
            wet = convolve(bus, room(layer["room_seconds"], layer["seed"]))
            if loop:
                for i in range(0, len(wet), length):
                    piece = wet[i : i + length]
                    bus[: len(piece)] += layer["room"] * piece
            else:
                bus += layer["room"] * wet[: len(bus)]
        buses.append((layer, bus * layer["volume"], hits))
        for when in hits if layer["hush"] else ():
            quiet *= _gate(len(quiet), when - layer["hush"], when, min(0.08, layer["hush"] / 2), loop=loop)
    out = np.zeros((length, 2))
    for layer, bus, _ in buses:
        for other, _, hits in buses:
            if other is not layer and other["duck"]:
                for when in hits:
                    bus = bus * _gate(len(bus), when, when + other["duck_seconds"], 0.012, 1 - other["duck"],
                                      other["duck_seconds"] * 0.8, loop)[:, None]
        out += bus
    if score["silent_stops"]:
        for s in stops:
            begin = real_time(stops, s["at"])
            if score.get("phone"):
                # Keep both fades outside the hold so even reverb is silent throughout it.
                quiet *= _gate(len(quiet), begin - 0.005, begin + s["seconds"] + 0.005,
                               0.005, opening=0.005, loop=loop)
            else:
                quiet *= _gate(len(quiet), begin, begin + s["seconds"], min(0.05, s["seconds"] / 3), loop=loop)
    if score.get("phone"):
        # Boost mid-band attack before silence gates. A single stereo gain preserves panning.
        if loop:
            out = np.tile(out, (3, 1))
        out = filtered(out, "high", 79)
        out += 0.82 * filtered(out, "band", 1450, q=0.62)
        if loop:
            out = out[length : 2 * length]
    out = out * quiet[:, None]
    if not len(score["layers"]) or not np.abs(out).max():
        return out
    if score.get("phone"):
        target = score["loudness"]
        gain = 10 ** ((target - loudness(out)) / 20)
        # Round only the peaks before lookahead limiting. Otherwise a single sharp crack
        # pushes down the whole impact for the full limiter release.
        for _ in range(6):
            result = 0.84 * np.tanh(out * gain / 0.84)
            error = target - loudness(result)
            if abs(error) <= 0.13:
                break
            gain *= 10 ** (min(error * 1.9, 6) / 20)
        if loop:
            return limited(np.tile(result, (3, 1)))[length : 2 * length]
        return ends(limited(result), 0, min(0.25, score["seconds"] / 8))
    # Bring it to the wanted loudness, but let the limiter take away three decibels at most.
    gain = 10 ** ((score["loudness"] - loudness(out)) / 20)
    out = out * min(gain, CEILING * 10 ** (3 / 20) / np.abs(out).max())
    if loop:
        return limited(np.concatenate([out, out, out]))[length : 2 * length]
    out = limited(out)
    return ends(out, 0, min(0.25, score["seconds"] / 8))


# --- Measuring ------------------------------------------------------------------------------------


def _weighted(x: np.ndarray) -> np.ndarray:
    """The ear's sensitivity, as in ITU-R BS.1770, at 48 kHz."""
    n = _size(len(x) + 4096)
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(n))
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z**2) / (
        1 - 1.69065929318241 * z + 0.73248077421585 * z**2)
    low = (1 - 2 * z + z**2) / (1 - 1.99004745483398 * z + 0.99007225036621 * z**2)
    return np.fft.irfft(np.fft.rfft(x, n, axis=0) * (shelf * low)[:, None], n, axis=0)[: len(x)]


def momentary(x: np.ndarray, seconds: float = 0.4, step: float = 0.1) -> np.ndarray:
    """Energy of every window, as the ear weighs it."""
    power = np.concatenate([[0], np.cumsum((_weighted(x) ** 2).sum(1))])
    size = min(int(seconds * RATE), len(x))
    at = np.arange(0, len(x) - size + 1, max(int(step * RATE), 1))
    return (power[at + size] - power[at]) / size


def loudness(x: np.ndarray) -> float:
    """Integrated loudness in LUFS, without the silent parts."""
    e = momentary(x)
    db = -0.691 + 10 * np.log10(np.maximum(e, 1e-12))
    loud = e[db > -70]
    if not len(loud):
        return -70.0
    loud = loud[-0.691 + 10 * np.log10(loud) > -0.691 + 10 * math.log10(loud.mean()) - 10]
    return float(-0.691 + 10 * math.log10(loud.mean()))


def onset(x: np.ndarray, near: float, reach: float = 0.08) -> float | None:
    """Where something new starts around a moment, heard as a sudden change across all pitches."""
    size, hop = 256, RATE // 1000
    padded = np.pad(x.mean(1), (RATE, RATE))
    starts = np.arange(round((near - reach + 1) * RATE), round((near + reach + 1) * RATE), hop) - size
    starts = starts[(starts >= 0) & (starts + size <= len(padded))]
    if len(starts) < 12:
        return None
    level = np.abs(np.fft.rfft(padded[starts[:, None] + np.arange(size)] * np.hanning(size), axis=1))
    if not level.any():
        return None
    level = np.log1p(level * 200 / level.max())
    rise = np.maximum(level[4:] - level[:-4], 0).sum(1)
    return float((starts[int(np.argmax(rise)) + 2] + size * 0.75) / RATE - 1)


def measure(x: np.ndarray) -> dict[str, Any]:
    """The numbers that tell a healthy file from a broken one."""
    e = momentary(x, 0.4, 0.05)
    top = int(np.argmax(e))
    rest = np.concatenate([e[: max(top - 14, 0)], e[top + 20 :]])
    db = lambda v: round(20 * math.log10(max(float(v), 1e-6)), 2)
    return {
        "seconds": round(len(x) / RATE, 3), "peak_db": db(np.abs(x).max()), "true_peak_db": db(np.abs(dense(x)).max()),
        "loudness_lufs": round(loudness(x), 2), "clipped_samples": int((np.abs(x) >= 0.999).sum()),
        "dc_offset": round(float(np.abs(x.mean(0)).max()), 6), "loudest_at": round(top * 0.05 + 0.2, 2),
        "loudest_lufs": round(-0.691 + 10 * math.log10(max(float(e[top]), 1e-12)), 2),
        "loudest_times_the_rest": round(float(e[top] / max(rest.max(), 1e-12)), 1) if len(rest) else None,
    }


def wav(x: np.ndarray) -> bytes:
    """16-bit WAV. A trace of noise hides the rounding, and digital silence stays silent."""
    rng = np.random.default_rng(0)
    noise = (rng.random(x.shape) - rng.random(x.shape)) * (np.abs(x).max(1, keepdims=True) > 0)
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(np.clip(np.round(x * 32767 + noise), -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()
