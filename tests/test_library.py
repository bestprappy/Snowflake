"""Browsing templates, and installing them from folders and Git."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image
from test_cli import run, run_json

from snowflake_vfx import library, project
from snowflake_vfx.build import Result
from snowflake_vfx.cache import digest

EFFECT = """version: 1
name: glint
description: A <b>small</b> glint
tags: [light]
duration: 1
layers:
  - {name: flare, type: sprite, texture: {resolution: 32, material: shiny}, timing: {lifetime: 0.5}}
  - {name: more, type: effect, effect: glint_part}
"""
PART = """version: 1
name: glint_part
duration: 1
layers:
  - {name: ring, type: sprite, texture: {resolution: 32}, timing: {lifetime: 0.4}}
"""


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "someones_effects"
    (folder / "effects").mkdir(parents=True)
    (folder / "materials").mkdir()
    (folder / "effects/glint.sfx.yaml").write_text(EFFECT)
    (folder / "effects/glint_part.sfx.yaml").write_text(PART)
    (folder / "materials/shiny.mat.yaml").write_text("layers:\n  - {image: star.png}\n")
    Image.new("L", (16, 16), 255).save(folder / "materials/star.png")
    (folder / "effects/evil.py").write_text("raise SystemExit")
    return folder


@pytest.fixture
def mine(tmp_path):
    folder = tmp_path / "mine"
    folder.mkdir()
    return folder


def test_own_templates_are_described():
    """If this fails, run `python -m snowflake_vfx.library`."""
    known = library.index(project.TEMPLATES)
    assert sorted(known) == project.names(project.TEMPLATES)
    for name, item in known.items():
        path = project.TEMPLATES / f"{name}.sfx.yaml"
        assert item["recipe"] == digest(path.read_text(encoding="utf-8"))[:16], name
        assert item["description"] and item["tags"] and (project.TEMPLATES / f"pictures/{name}.jpg").is_file()
    path = project.TEMPLATES / "slash.sfx.yaml"
    assert library.entry(path, Result(project.load_effect(path))) == known["slash"]


def test_install_brings_everything_along(source, mine):
    installed = run_json("templates", "install", source, "glint", "-C", mine, "--json")["installed"][0]
    names = {f.replace("\\", "/") for f in installed["files"]}
    assert names == {"templates/glint.sfx.yaml", "templates/glint_part.sfx.yaml", "materials/shiny.mat.yaml",
                     "materials/star.png"}
    assert not list(mine.rglob("*.py"))
    items = run_json("templates", "--tag", "light", "-C", mine, "--json")["templates"]
    assert list(items) == ["glint"] and items["glint"]["from"] == "project" and items["glint"]["picture"]
    run("new", "shine", "--template", "glint", "-C", mine)
    assert run_json("validate", "shine", "-C", mine, "--json")["status"] == "success"
    page = run_json("templates", "gallery", "-C", mine, "--json")["path"]
    text = Path(page).read_text(encoding="utf-8")
    assert "&lt;b&gt;small" in text and "<b>small" not in text and "ice_combo" in text and "<script" not in text


def test_install_does_not_overwrite_changes(source, mine):
    run("templates", "install", source, "glint", "-C", mine)
    run("templates", "install", source, "glint", "-C", mine)  # the same again is fine
    (mine / "materials/shiny.mat.yaml").write_text("mine")
    assert run_json("templates", "install", source, "glint", "-C", mine, "--json", code=1)["errors"][0]["code"] == "SF004"
    assert (mine / "materials/shiny.mat.yaml").read_text() == "mine"
    run("templates", "install", source, "glint", "-C", mine, "--force")


def test_install_explains_what_is_wrong(source, mine):
    def code(*args):
        error = run_json("templates", "install", *args, "-C", mine, "--json", code=1)["errors"][0]
        return error["code"], error.get("hint") or ""

    assert code(source)[0] == "SF005" and "glint_part" in code(source)[1]
    assert code(source, "nope")[0] == "SF005"
    assert code(source / "materials")[0] == "SF801"
    assert code(source / "missing")[0] == "SF001"
    assert code("ext::sh -c whoami")[0] == "SF001"
    (source / "effects/glint_part.sfx.yaml").write_text(PART.replace("duration: 1", "duration: -1"))
    assert code(source, "glint")[0] == "SF003"
    (source / "effects/glint_part.sfx.yaml").write_text(PART.replace("resolution: 32", "material: ../../../secret"))
    shutil.copy(project.TEMPLATES / "materials/molten.mat.yaml", source.parent / "secret.mat.yaml")
    assert code(source, "glint")[0] == "SF008"
    assert not (mine / "templates").exists()


@pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")
def test_install_from_git(source, mine):
    def git(*args):
        subprocess.run(["git", "-C", str(source), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                       capture_output=True)

    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "effects")
    git("tag", "v1")
    done = run_json("templates", "install", source.as_uri(), "glint", "--ref", "v1", "-C", mine, "--json")["installed"][0]
    assert len(done["version"]) == 40 and done["source"] == source.as_uri()
    assert json.loads((mine / "templates/library.json").read_text())["glint"]["version"] == done["version"]
    wrong = run_json("templates", "install", source.as_uri(), "--ref", "nope", "-C", mine, "--json", code=1)
    assert wrong["errors"][0]["code"] == "SF801"
