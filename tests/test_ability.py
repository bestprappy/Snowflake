from xml.etree import ElementTree as ET

from snowflake_vfx import cli


def test_install_and_uninstall(tmp_path):
    cli.answer(cli.new, "slash", project=tmp_path)
    src = tmp_path / "map.rbxlx"
    original = '<roblox version="4"><Item class="Workspace" referent="SF1"><Properties/></Item></roblox>'
    src.write_text(original)
    out = tmp_path / "copy.rbxlx"
    args = {"project": tmp_path, "place": src, "out": out, "key": "Q", "cooldown": 4}
    assert cli.answer(cli.install, "slash", **args)["status"] == "success"
    assert src.read_text() == original
    root = ET.parse(out)
    refs = [x.get("referent") for x in root.iter("Item")]
    assert len(refs) == len(set(refs))
    assert len(root.findall(".//Item[@class='RemoteEvent']")) == 1
    assert "cooldown = 4" in out.read_text()
    assert cli.answer(cli.install, "slash", **args)["status"] == "error"
    assert cli.answer(cli.install, "slash", place=out, out=tmp_path / "dup.rbxlx")["status"] == "error"
    clean = tmp_path / "clean.rbxlx"
    assert cli.answer(cli.uninstall, "slash", out, clean)["status"] == "success"
    assert "Snowflake_slash" not in clean.read_text()
    assert "SF1" in clean.read_text()
    assert cli.answer(cli.uninstall, "slash", src, clean)["status"] == "error"


def test_slots_and_selective_removal(tmp_path):
    for name in ("one", "two"):
        cli.answer(cli.new, name, project=tmp_path)
    first, both, clean = [tmp_path / f"{n}.rbxlx" for n in ("first", "both", "clean")]
    assert cli.answer(cli.install, "one", project=tmp_path, out=first)["status"] == "success"
    options = {"project": tmp_path, "place": first, "out": both}
    assert cli.answer(cli.install, "two", key="f", **options)["status"] == "error"
    assert not both.exists()
    assert cli.answer(cli.install, "two", key="Q", **options)["status"] == "success"
    slots = [i.findtext("Properties/string[@name='Value']") for i in ET.parse(both).iter("Item")
             if i.findtext("Properties/string[@name='Name']") == "Slot"]
    assert slots == ["1", "2"]
    assert cli.answer(cli.uninstall, "one", both, clean)["status"] == "success"
    assert "Snowflake_one" not in clean.read_text()
    assert "Snowflake_two" in clean.read_text()
    assert len(ET.parse(clean).findall(".//Item[@class='RemoteEvent']")) == 1
