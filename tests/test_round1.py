from pathlib import Path

import numpy as np

from snowflake_vfx import cli, project, sounds, textures

ROOT = Path(__file__).resolve().parents[1] / "examples" / "round1"


def test_clock_sync_and_fracture():
    doc = project.read(ROOT / "effects" / "last_second_v2.sfx.yaml")
    layers = {layer["name"]: layer for layer in doc["layers"]}
    hand = layers["second_hand"]
    keys = hand["animation"]["spin"]
    assert keys == layers["second_hand_heat"]["animation"]["spin"]
    hits = sorted(l["start"] + t for l in (layers["second_ticks"], layers["second_tocks"]) for t in l["times"])
    locks = [hand["timing"]["start"] + k[0] * hand["timing"]["lifetime"] for k in keys[2:29:2]]
    assert np.allclose(hits, locks, atol=0.0001)
    assert np.all(np.diff(np.diff(hits)) < 0)
    assert len({l["geometry"]["angle"] for n, l in layers.items() if n.startswith("zenith_")}) >= 8
    for name in ("ember_sky", "rim_metal"):
        pixels = textures.generate(name, 128, 650, doc["palette"])
        assert np.ptp(pixels[..., 3]) == 255
        assert pixels[..., 0].max() > 100
        assert np.array_equal(pixels, textures.generate(name, 128, 650, doc["palette"]))


def test_clock_mobile_mix():
    _, build = cli._only_sounds("last_second_v2", ROOT)
    track = sounds.soundtrack(build.score)
    metrics = sounds.measure(track)
    assert -14.5 <= metrics["loudness_lufs"] <= -13.5
    assert metrics["true_peak_db"] <= -0.95
    assert metrics["clipped_samples"] == 0
    assert metrics["loudest_times_the_rest"] >= 5
    assert 11.36 <= metrics["loudest_at"] <= 11.75
    assert not np.any(track[round(10.49 * sounds.RATE):round(11.19 * sounds.RATE)])
    freq = np.fft.rfftfreq(len(track), 1 / sounds.RATE)
    energy = np.abs(np.fft.rfft(track, axis=0)) ** 2
    assert energy[freq < 80].sum() < 0.24 * energy.sum()
    assert energy[(freq >= 500) & (freq <= 3500)].sum() > 0.16 * energy.sum()
