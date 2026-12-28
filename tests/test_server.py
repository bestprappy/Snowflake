"""The MCP server, through a real client that starts it as an agent would: a process that talks over stdio."""

import asyncio
import base64
import io
import json
import os
import subprocess
import sys

import pytest
from PIL import Image

pytest.importorskip("mcp", reason="The mcp package needs Python 3.11")

from mcp import Client, StdioServerParameters

from snowflake_vfx import cli, spec
from snowflake_vfx.project import TEMPLATES

EFFECT = """version: 1
name: spark
duration: 1
layers:
  - {name: flare, type: sprite, texture: {resolution: 32}, timing: {start: 0.2, lifetime: 0.5}}
  - {name: hit, type: sound, design: light_impact, start: 0.2}
"""


def session(folder, work):
    """Runs `work(call)` against a server for `folder`. `call` returns whether it failed, and the answer."""

    async def main():
        server = StdioServerParameters(command=sys.executable, args=["-m", "snowflake_vfx", "mcp", "--project", str(folder)],
                                       env=dict(os.environ), cwd=str(folder.parent))
        async with Client(server, read_timeout_seconds=120) as client:
            async def call(tool, **arguments):
                got = await client.call_tool(tool, arguments)
                return got.is_error, got.content

            return await work(client, call)

    return asyncio.run(main())


def data(answer):
    failed, content = answer
    assert not failed, content[0].text
    return json.loads(content[0].text)


def problem(answer):
    failed, content = answer
    assert failed
    text = content[0].text
    return json.loads(text[text.index("{") :])["errors"][0] if "{" in text else text


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "game"
    root.mkdir()
    (tmp_path / "secret.sfx.yaml").write_text(EFFECT.replace("spark", "secret"))
    Image.new("RGB", (8, 8), "white").save(tmp_path / "secret.png")
    (tmp_path / "secret.mat.yaml").write_text((TEMPLATES / "materials/molten.mat.yaml").read_text(encoding="utf-8"))
    (root / "materials").mkdir()
    return root


def test_an_agent_makes_an_effect(folder):
    async def work(client, call):
        assert "render" in client.instructions
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert all(t.description and t.annotations for t in tools.values())
        assert tools["check"].annotations.destructive_hint is False
        assert tools["read_effect"].annotations.read_only_hint and not tools["edit_effect"].annotations.read_only_hint
        assert tools["preview_in_studio"].annotations.open_world_hint
        assert not {"publish", "upload"} & set(tools)

        assert "Coordinates" in (await call("guide"))[1][0].text
        assert "spin" in json.dumps(data(await call("schema", layer="mesh")))
        assert "slash" in data(await call("list_items", kind="templates"))["templates"]
        assert (await call("look_at_template", name="slash"))[1][1].mime_type == "image/jpeg"
        assert problem(await call("look_at_template", name="nope"))["code"] == "SF005"

        assert data(await call("create_effect", name="spark", content=EFFECT))["layers"] == ["flare", "hit"]
        assert data(await call("list_items", kind="effects"))["effects"] == ["spark"]
        assert problem(await call("create_effect", name="spark", content=EFFECT))["code"] == "SF004"
        data(await call("edit_effect", name="spark", old_text="lifetime: 0.5", new_text="lifetime: 0.6"))
        before = (await call("read_effect", name="spark"))[1][0].text
        assert "0.6" in before
        wrong = problem(await call("edit_effect", name="spark", old_text="duration: 1", new_text="duration: -1"))
        assert wrong["code"] == "SF003" and wrong["path"] == "duration"
        assert (await call("read_effect", name="spark"))[1][0].text == before

        assert data(await call("check", name="spark"))["stats"]["images"] == 1
        failed, (text, picture) = await call("render", name="spark", at=0.4)
        assert not failed and json.loads(text.text)["paths"] and picture.mime_type == "image/png"
        assert Image.open(io.BytesIO(base64.b64decode(picture.data))).size == (960, 540)
        assert len((await call("render", name="spark"))[1]) == 2
        assert data(await call("check_sound", name="spark"))["hits"][0]["visual_offset"] == 0
        assert data(await call("render_sound", name="glass"))["path"].endswith("glass.wav")
        data(await call("bake", name="spark"))
        assert (folder / "build/spark/spark.rbxmx").exists()

        data(await call("create_simulation", name="wet", simulation="ripples", settings={}))
        data(await call("create_aura", name="glowing", parts=["embers"], color="#30FF60"))
        assert problem(await call("create_simulation", name="x", simulation="nope"))["code"] == "SF005"

    session(folder, work)


def test_it_stays_in_its_folder(folder):
    material = "texture: {material: {layers: [{image: %s}]}}"

    async def work(client, call):
        for name in ("../secret", str(folder.parent / "secret"), "..", "secret"):
            assert (await call("read_effect", name=name))[0]
            assert (await call("create_effect", name="../" + name, content=EFFECT))[0]
        outside = str(folder.parent / "secret.png").replace("\\", "/")
        for i, line in enumerate((material % "../../secret.png", material % f'"{outside}"', "texture: {material: ../../secret}")):
            text = EFFECT.replace("texture: {resolution: 32}", line)
            data(await call("create_effect", name=f"leak{i}", content=text))
            assert problem(await call("render", name=f"leak{i}", at=0.4))["code"] == "SF008", line
        text = EFFECT.split("layers:")[0] + "layers:\n  - {name: a, type: effect, effect: ../../secret}\n"
        data(await call("create_effect", name="nested", content=text))
        assert problem(await call("check", name="nested"))["code"] == "SF008"

    session(folder, work)
    assert sorted(p.name for p in folder.parent.iterdir()) == ["game", "secret.mat.yaml", "secret.png", "secret.sfx.yaml"]


def test_every_layer_type_has_a_schema():
    from snowflake_vfx.server import LayerType, layer_schema

    kinds = set(spec.Effect.model_json_schema()["properties"]["layers"]["items"]["discriminator"]["mapping"])
    assert set(LayerType.__args__) == kinds
    assert "$defs" in layer_schema("effect")


def test_missing_package_is_explained(monkeypatch, capsys):
    monkeypatch.delitem(sys.modules, "snowflake_vfx.server", raising=False)
    monkeypatch.delattr("snowflake_vfx.server", raising=False)
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    with pytest.raises(cli.typer.Exit):
        cli.mcp_command()
    assert "SF009" in capsys.readouterr().err


def test_nothing_but_the_protocol_is_printed(folder):
    run = subprocess.run([sys.executable, "-m", "snowflake_vfx", "mcp", "-C", str(folder)], input="", capture_output=True,
                         text=True, timeout=60, check=False)
    assert run.stdout == ""
