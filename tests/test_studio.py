import json
import shlex
import sys
from pathlib import Path

import pytest
from test_cli import project, run, run_json  # noqa: F401

from snowflake_vfx import studio


@pytest.fixture
def fake(project, monkeypatch):  # noqa: F811
    log = project / "calls.jsonl"

    def configure(mode="Edit", count=1, status="ready"):
        command = [sys.executable, str(Path(__file__).with_name("fake_studio.py")), str(log), mode, str(count), status]
        monkeypatch.setenv("SNOWFLAKE_STUDIO_MCP", shlex.join(command))
        return log

    monkeypatch.setattr(studio.time, "sleep", lambda _: None)
    monkeypatch.setattr(studio.start, "__defaults__", (60, lambda _: None))
    return configure


def calls(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def test_live_preview_sends_the_exact_sources(fake, project, monkeypatch):  # noqa: F811
    log = fake()
    monkeypatch.setattr(studio, "PIECE", 999)  # many pieces, cut at awkward places
    info = run_json("preview", "puff", "--live", "--shots", "2")
    assert info["place"] == "Game 0 (placeId: 0)" and len(info["screenshots"]) == 2
    assert Path(info["screenshots"][0]).read_bytes() == b"pixels"
    run("bake", "puff")
    sent = json.loads((project / "sources.json").read_text(encoding="utf-8"))
    built = project / "build/puff/luau"
    for name, file in (("main", "init"), ("Runtime", "Runtime"), ("Data", "Data")):
        assert sent[name] == (built / f"{file}.luau").read_text(encoding="utf-8")
    assert "Texture_glow_1" in sent
    tools = [c[0] for c in calls(log)]
    assert tools.index("start_stop_play") > max(
        i for i, c in enumerate(calls(log)) if "snowflake: commit" in str(c[1].get("code")))


def test_live_preview_never_guesses_the_place(fake):
    fake(count=2)
    assert run_json("preview", "puff", "--live", code=1)["errors"][0]["code"] == "SF503"
    assert run_json("preview", "puff", "--live", "--studio", "nope", code=1)["errors"][0]["code"] == "SF503"
    assert run_json("preview", "puff", "--live", "--studio", "game 0", "--shots", "0")["status"] == "success"
    fake(count=0)
    assert run_json("preview", "puff", "--live", code=1)["errors"][0]["code"] == "SF503"


def test_live_preview_leaves_a_running_playtest_alone(fake):
    log = fake(mode="Play")
    assert run_json("preview", "puff", "--live", code=1)["errors"][0]["code"] == "SF505"
    assert [c[0] for c in calls(log)] == ["list_roblox_studios"]
    assert run_json("preview", "puff", "--live", "--restart", "--shots", "0")["status"] == "success"


def test_load_failure_in_studio_is_reported(fake):
    log = fake(status="EditableMesh is not accessible.")
    error = run_json("preview", "puff", "--live", code=1)["errors"][0]
    assert error["code"] == "SF504" and "not accessible" in error["message"]
    assert "Allow Mesh / Image APIs" in error["hint"]
    assert calls(log)[-1] == ["start_stop_play", {"is_start": False, "studio_id": "id-0"}]  # leaves no playtest behind


def test_remove(fake):
    log = fake()
    assert run_json("preview", "puff", "--live", "--remove")["removed"]
    assert len(calls(log)) == 2


def test_missing_server(project, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SNOWFLAKE_STUDIO_MCP", "definitely-not-a-program")
    assert run_json("preview", "puff", "--live", code=1)["errors"][0]["code"] == "SF501"


@pytest.mark.parametrize("text", ["a", "]====]", "x]====", "]", "\nline", "]]=]"])
def test_lua_string_round_trip(text):
    literal = studio.lua_string(text)
    level = literal[1 : literal.index("[", 1)]
    body = literal[len(level) + 3 :]
    assert body.index(f"]{level}]") == len(text) and body[: len(text)] == text
