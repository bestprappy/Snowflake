import base64
import json
import shlex
import shutil
import sys
from pathlib import Path

import pytest
import zstandard
from PIL import Image
from test_cli import project, run, run_json  # noqa: F401

from snowflake_vfx import cli, studio, textures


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


def unpacked(parts):
    return json.loads(zstandard.ZstdDecompressor().decompress(base64.b64decode("".join(parts))))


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


def test_live_watch_sends_only_what_changed(fake, project, monkeypatch):  # noqa: F811
    log = fake()
    path = project / "effects/puff.sfx.yaml"
    path.write_text(path.read_text() + "  - {name: second, type: sprite, texture: {generator: flare, resolution: 32}}\n")

    def edits(name, root, rebuild):
        path.write_text(path.read_text().replace("resolution: 32", "resolution: 64"))
        rebuild()
        path.write_text(path.read_text().replace("size: 6", "size: 7"))
        rebuild()

    monkeypatch.setattr(cli, "watch_loop", edits)
    out = run("preview", "puff", "--live", "--watch", "--shots", "0").stdout
    assert "(1 of 2 textures sent)" in out and "(0 of 2 textures sent)" in out
    first, second = (json.loads((project / f"update{i}.json").read_text()) for i in (1, 2))
    assert "Texture_second_1" in first and "Texture_glow_1" not in first
    data = unpacked([second[k] for k in sorted(second) if k.startswith("Data_")])
    assert data["layers"][0]["items"][8] == 7 and not any(k.startswith("Texture") for k in second)
    # The place itself was kept up to date too, without sending unchanged parts again.
    sent = json.loads((project / "sources.json").read_text(encoding="utf-8"))
    run("bake", "puff")
    assert sent["Data"] == (project / "build/puff/luau/Data.luau").read_text(encoding="utf-8")
    assert "Texture_glow_1" in sent and "Texture_second_1" in sent
    assert sum("snowflake: module" in str(c[1].get("code")) for c in calls(log)) == 4 + 2 + 1


def test_profile_reports_cost_per_copy(fake):
    log = fake()
    info = run_json("profile", "puff")
    assert info["per_copy"] == {"script_ms": 0.2, "script_worst_ms": 0.5, "cpu_ms": 0.4, "gpu_ms": 0, "draw_calls": 10}
    assert calls(log)[-1][1]["is_start"] is False
    assert "Per copy" in run("profile", "puff").stdout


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


# --- Publishing ---


def uploads(folder):
    path = folder / "uploads.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_publish_uploads_each_asset_once(fake, project):  # noqa: F811
    log = fake()
    plan = run_json("publish", "puff", "--dry-run")
    assert plan["dry_run"] and plan["to_upload"] and not uploads(project)
    assert run_json("publish", "puff", code=1)["errors"][0]["code"] == "SF605"
    assert not uploads(project)
    done = run_json("publish", "puff", "--yes")
    assert [{"kind": k, "name": n} for k, n, _ in uploads(project)] == plan["to_upload"]
    assert set(done["assets"].values()) == set(range(9000, 9000 + len(plan["to_upload"])))
    assert "rbxassetid://9000" in Path(done["path"]).read_text(encoding="utf-8")
    assert run_json("publish", "puff", "--yes")["uploaded"] == []
    assert len(uploads(project)) == len(plan["to_upload"])
    assert not [c for c in calls(log) if "commit" in str(c[1].get("code"))]  # the place itself stays as it was


def test_another_computer_recognizes_the_uploads(fake, project, monkeypatch):  # noqa: F811
    """Its pixels may differ in the last bit, but they come from the same inputs."""
    fake()
    run_json("publish", "puff", "--yes")
    count = len(uploads(project))
    generate = textures.generate
    monkeypatch.setattr(textures, "generate", lambda **k: generate(**k) ^ 1)
    shutil.rmtree(project / ".snowflake")
    assert run_json("publish", "puff", "--yes")["uploaded"] == [] and len(uploads(project)) == count
    path = project / "effects/puff.sfx.yaml"
    path.write_text(path.read_text().replace("#65CFFF", "#65CF00"))
    assert run_json("publish", "puff", "--dry-run")["to_upload"]


def test_uploaded_pixels_are_the_built_ones(fake, project):  # noqa: F811
    fake()
    run_json("publish", "puff", "--yes")
    run_json("bake", "puff")
    kind, name, sources = uploads(project)[0]
    assert (kind, name) == ("image", "puff_glow")
    raw = "".join(s.split('"')[1] for s in sources)
    pixels = zstandard.ZstdDecompressor().decompress(base64.b64decode(raw))
    with Image.open(project / "build/puff/textures/glow.png") as im:
        assert im.tobytes() == pixels


def test_interrupted_publish_keeps_what_it_uploaded(fake, project):  # noqa: F811
    (project / "effects/combo.sfx.yaml").write_text(
        (project / "effects/puff.sfx.yaml").read_text().replace("name: puff", "name: combo", 1)
        + "  - {name: ring, type: mesh, geometry: {shape: ring}, texture: {resolution: 32, generator: shockwave}}\n")
    fake()
    total = len(run_json("publish", "combo", "--dry-run")["to_upload"])
    assert total == 4
    fake(status='fail {"code": "UploadFailed", "message": "timed out", "retryable": false}')
    error = run_json("publish", "combo", "--yes", code=1)["errors"][0]
    assert error["code"] == "SF604" and "dashboard" in error["hint"] and len(uploads(project)) == 2
    fake()
    assert len(run_json("publish", "combo", "--yes")["uploaded"]) == total - 2


def test_refused_upload_names_the_permission(fake, project):  # noqa: F811
    (project / "uploads.jsonl").write_text("[]\n[]\n")
    fake(status='fail {"code": "NotAllowed", "message": "asset:write", "reason": "Declined"}')
    error = run_json("publish", "puff", "--yes", code=1)["errors"][0]
    assert error["code"] == "SF601" and "MCP Permissions" in error["hint"]


def test_publish_needs_a_saved_place(fake):
    fake(status="unsaved")
    assert run_json("publish", "puff", "--dry-run", code=1)["errors"][0]["code"] == "SF601"


def test_published_builds(fake, project):  # noqa: F811
    fake()
    assert run_json("bake", "puff", "--published", code=1)["errors"][0]["code"] == "SF602"
    run_json("publish", "puff", "--yes")
    assert run_json("bake", "puff", "--published")["stats"]["package_bytes"] < run_json("bake", "puff")["stats"]["package_bytes"]
    run_json("preview", "puff", "--live", "--published", "--shots", "0")
    sent = json.loads((project / "sources.json").read_text(encoding="utf-8"))
    assert not any("Surface" in k for k in sent)
    assert "rbxassetid://9000" in sent["Data"] and not any(k.startswith("Texture_") for k in sent if k != "main")
    store = project / "snowflake.assets.json"
    store.write_text("{")
    assert run_json("bake", "puff", "--published", code=1)["errors"][0]["code"] == "SF603"
