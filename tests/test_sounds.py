"""Sounds made from numbers: the generators, the mix, and their way into videos and the game."""

import io
import json
import re
import shutil
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest
from pydantic import ValidationError
from test_cli import run, run_json
from test_runtime import LUNE, play

from snowflake_vfx import opencloud, sounds
from snowflake_vfx.assets import AssetStore, sound_key
from snowflake_vfx.build import Result
from snowflake_vfx.compiler import compile_effect
from snowflake_vfx.diagnostics import SnowflakeError
from snowflake_vfx.spec import parse_effect

TICK = [{"generator": "tick"}]
HIT = {"name": "hit", "type": "sound", "design": "heavy_impact", "start": 1.0}


def effect(*layers, **fields):
    return parse_effect({"version": 1, "name": "noise", "duration": 2, "layers": list(layers)} | fields)


def mix(*layers, **fields):
    return sounds.soundtrack(compile_effect(effect(*layers, **fields)).score)


def energy(x, a, b):
    return float((x[round(a * sounds.RATE) : round(b * sounds.RATE)] ** 2).mean())


@pytest.mark.parametrize("name", sounds.GENERATORS)
def test_generators_are_clean_and_repeatable(name):
    x, hit = sounds.play(name, seed=3)
    assert np.isfinite(x).all() and x.shape[1] == 2 and np.abs(x).max() == pytest.approx(1)
    assert 0 <= hit <= len(x) / sounds.RATE + 1e-6
    assert np.abs(x.mean(0)).max() < 0.01
    assert np.array_equal(x, sounds.play(name, seed=3)[0])
    short, _ = sounds.play(name, seconds=0.05, pitch=200)  # extreme settings stay healthy
    assert np.isfinite(short).all()


@pytest.mark.parametrize("name", sounds.DESIGNS)
def test_designs_are_loud_enough_and_do_not_clip(name):
    numbers = sounds.measure(sounds.sample(name))
    assert numbers["clipped_samples"] == 0 and numbers["true_peak_db"] < 0 and numbers["loudness_lufs"] > -32


def test_generators_follow_their_settings():
    def centre(**changes):
        x = sounds.play("whoosh", **changes)[0].mean(1)
        power = np.abs(np.fft.rfft(x)) ** 2
        return (power * np.fft.rfftfreq(len(x), 1 / sounds.RATE)).sum() / power.sum()

    assert centre(pitch=1800) > 1.4 * centre(pitch=700)
    assert centre(brightness=1.0) > centre(brightness=0.0)


@pytest.mark.parametrize("start", [0.8, 1.37])
def test_the_hit_is_exactly_at_start(start):
    x = mix(HIT | {"start": start})
    assert sounds.onset(x, start) == pytest.approx(start, abs=0.006)
    assert energy(x, start, start + 0.1) > 20 * energy(x, start - 0.1, start - 0.01)


def test_a_stop_is_silent_and_delays_what_follows():
    layers = ({"name": "bed", "type": "sound", "recipe": [{"generator": "rumble", "seconds": 2.5}], "start": 0.1}, HIT)
    x = mix(*layers, stops=[{"at": 0.9, "seconds": 0.5}])
    assert len(x) == round(2.5 * sounds.RATE)
    assert np.abs(x[round(0.96 * sounds.RATE) : round(1.39 * sounds.RATE)]).max() == 0
    assert sounds.onset(x, 1.5) == pytest.approx(1.5, abs=0.006)
    ringing = mix(*layers, stops=[{"at": 0.9, "seconds": 0.5}], mix={"stops": "ring"})
    assert energy(ringing, 1.0, 1.3) > 0


def test_hush_and_duck_make_room():
    bed = {"name": "bed", "type": "sound", "recipe": [{"generator": "rumble", "seconds": 2}], "start": 0.1, "volume": 0.3}
    x = mix(bed, HIT | {"hush": 0.3})
    assert np.abs(x[round(0.79 * sounds.RATE) : round(0.99 * sounds.RATE)]).max() == 0
    quiet = {"name": "q", "type": "sound", "recipe": TICK, "start": 1.0, "volume": 0.0001}
    assert energy(mix(bed, quiet | {"duck": 1}), 1.05, 1.4) < 0.2 * energy(mix(bed, quiet), 1.05, 1.4)


def test_a_loop_has_no_seam():
    x = mix({"name": "wind", "type": "sound", "recipe": [{"generator": "wind", "seconds": 3}], "start": 1.6, "room": 0.3},
            {"name": "hit", "type": "sound", "design": "light_impact", "start": 0.05, "hush": 0.2}, loop=True)
    assert len(x) == 2 * sounds.RATE
    step = np.abs(np.diff(x, axis=0)).max(1)
    assert np.abs(x[0] - x[-1]).max() <= np.percentile(step, 99.9)
    assert np.abs(x[round(1.95 * sounds.RATE) :]).max() == 0  # the hush reaches back over the edge


def test_repeats_differ_only_when_they_should():
    ticks = {"name": "t", "type": "sound", "recipe": TICK, "start": 0.2, "repeats": 3, "every": 0.5}
    a, b = (mix(ticks | {"variation": v}) for v in (0, 1))
    n = round(0.2 * sounds.RATE)
    cut = lambda x, t: x[round(t * sounds.RATE) - 40 : round(t * sounds.RATE) + n]
    assert np.allclose(cut(a, 0.2), cut(a, 0.7), atol=1e-6)
    assert not np.allclose(cut(b, 0.2), cut(b, 0.7), atol=1e-3)


@pytest.mark.parametrize("change", [
    {"design": "nope"}, {"recipe": TICK}, {"sound": "boom"}, {"fallback": {"sound": "nope"}},
    {"recipe": [{"generator": "nope"}], "design": None}, {"times": [0, 1], "repeats": 2}])
def test_mistakes_are_explained(change):
    with pytest.raises((SnowflakeError, ValidationError)):
        effect(HIT | change)


def test_plain_sounds_do_not_take_designed_fields():
    with pytest.raises((SnowflakeError, ValidationError), match="only for a sound with a design"):
        effect({"name": "s", "type": "sound", "sound": "boom", "room": 0.5})
    assert compile_effect(effect({"name": "s", "type": "sound", "sound": "boom"})).score is None


def test_stand_ins_play_until_the_soundtrack_is_linked():
    layer = HIT | {"fallback": {"sound": "boom", "volume": 2}, "times": [0, 0.4]}
    waiting = Result(effect(layer))
    assert [ir["start"] for ir in waiting.data["layers"]] == [1.0, 1.4] and "soundtrack" not in waiting.data
    assert "SF701" in {d.code for d in waiting.notes}
    linked = Result(effect(layer), find_sound=lambda _: 77)
    assert linked.data["layers"] == [] and linked.data["soundtrack"] == "rbxassetid://77"
    assert sound_key(waiting.build) != sound_key(compile_effect(effect(layer | {"volume": 0.7})))


@pytest.mark.skipif(not LUNE, reason="Lune is not installed")
def test_the_game_keeps_the_soundtrack_in_step(tmp_path):
    result = Result(effect(HIT, loop=True), find_sound=lambda _: 77)
    out = play(result, tmp_path, times=[0.5, 1.0, 1.9, 2.6, 4.7], trackSeconds=2)
    assert out["played"][0]["id"] == "rbxassetid://77"
    for t in out["tracks"][:5]:
        off = abs(t["at"] - t["time"] % 2)
        assert min(off, 2 - off) < 0.11 and t["speed"] == 1 and t["volume"] == 1
    assert out["leftovers"] == 0


@pytest.fixture
def project(tmp_path):
    (tmp_path / "effects").mkdir()
    file = {"version": 1, "name": "noise", "duration": 1.5, "layers": [
        HIT | {"start": 0.6}, {"name": "flash", "type": "sprite", "timing": {"start": 0.6, "lifetime": 0.5},
                               "texture": {"resolution": 32}}]}
    (tmp_path / "effects" / "noise.sfx.yaml").write_text(json.dumps(file))
    return tmp_path


def test_commands(project):
    assert {"whoosh", "glass"} <= set(run_json("sound", "list", "--json")["generators"])
    path = run_json("sound", "render", "noise", "-C", project, "--json")["path"]
    with wave.open(path) as f:
        assert (f.getframerate(), f.getnchannels(), f.getnframes()) == (48000, 2, 72000)
    checked = run_json("sound", "check", "noise", "-C", project, "--json")
    assert checked["hits"][0]["heard"] == pytest.approx(0.6, abs=0.01) and checked["hits"][0]["visual_offset"] == 0
    assert not checked["problems"]
    run("sound", "render", "bell", "-C", project)
    assert (project / "build/sounds/bell.wav").exists()
    run("sound", "link", "noise", "rbxassetid://123", "-C", project)
    assert [s["id"] for s in AssetStore(project).data["sounds"].values()] == [123]
    assert run_json("bake", "noise", "-C", project, "--json")["status"] in ("success", "warning")
    assert "rbxassetid://123" in (project / "build/noise/noise.rbxmx").read_text(encoding="utf-8")
    run("sound", "link", "noise", "nonsense", "-C", project, code=1)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_video_has_the_sound(project):
    run("render", "noise", "-C", project, "--video", "--fps", "10", "--jobs", "1")
    film = next(project.rglob("*.mp4"))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(film), "-f", "wav", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw[raw.index(b"data") + 8 :], "<i2").reshape(-1, 2) / 32768
    assert np.abs(x).max() > 0.3
    assert sounds.onset(x, 0.6) == pytest.approx(0.6, abs=0.03)


def test_wav_keeps_silence_silent():
    with wave.open(io.BytesIO(sounds.wav(np.zeros((100, 2))))) as f:
        assert not any(f.readframes(100))


@pytest.fixture
def cloud(monkeypatch):
    """A stand-in for Roblox's Open Cloud on this computer."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self, code, value):
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.headers["x-api-key"], body))
            if b"refuse" in body:
                return self.answer(403, {"message": f"key {self.headers['x-api-key']} may not do that"})
            self.answer(200, {"path": "operations/abc", "done": False})

        def do_GET(self):
            seen.append((self.path, b""))
            self.answer(200, {"path": "operations/abc", "done": True, "response": {"assetId": "4321"}})

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(opencloud, "URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv(opencloud.KEY, "test-key")
    yield seen
    server.shutdown()


def test_open_cloud(cloud):
    assert opencloud.upload_sound("boom", b"RIFFdata", "group:55", wait=0) == 4321
    key, body = cloud[0]
    about = json.loads(re.search(rb"\{.*\}", body)[0])
    assert key == "test-key" and b"RIFFdata" in body
    assert about["assetType"] == "Audio" and about["creationContext"] == {"creator": {"groupId": "55"}}
    assert cloud[1][0] == "/operations/abc"
    with pytest.raises(SnowflakeError) as err:
        opencloud.upload_sound("refuse", b"x", "user:1", wait=0)
    assert "403" in str(err.value) and "test-key" not in str(err.value)
