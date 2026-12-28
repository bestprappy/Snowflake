import json
from xml.etree import ElementTree

import pytest
import yaml
from PIL import Image
from typer.testing import CliRunner

from snowflake_vfx import cli

runner = CliRunner()


def run(*args, code=0):
    result = runner.invoke(cli.app, [str(a) for a in args])
    assert result.exit_code == code, result.output
    return result


def run_json(*args, code=0):
    return json.loads(run(*args, "--json", code=code).stdout)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run("new", "puff", "--template", "blank")
    return tmp_path


def test_init_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "AGENTS.md").write_text("mine")
    info = run_json("init")
    assert info["kept"] == ["AGENTS.md"] and (tmp_path / "AGENTS.md").read_text() == "mine"
    assert (tmp_path / "effects/ice_combo.sfx.yaml").exists()


def test_bake_writes_everything_it_lists(project):
    info = run_json("bake", "puff")
    assert info["status"] == "success" and info["errors"] == []
    folder = project / info["output"]
    listed = json.loads((folder / "manifest.json").read_text())["files"]
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) == listed
    assert run_json("bake", "puff")["cache_hits"] > 0


def test_dry_run_writes_nothing(project):
    assert run_json("bake", "puff", "--dry-run")["output"] is None
    assert not (project / "build").exists()


def test_strict_turns_warnings_into_failure(project):
    path = project / "effects/puff.sfx.yaml"
    path.write_text(path.read_text() + "\nbudget: { package_size_mb: 0.001 }\n")
    assert run_json("bake", "puff")["warnings"][0]["code"] == "SF302"
    assert run_json("bake", "puff", "--strict", code=1)["status"] == "error"
    assert run_json("validate", "puff", "--strict", code=1)["status"] == "error"


def test_errors_are_json_too(project):
    info = run_json("bake", "missing", code=1)
    assert info["errors"][0]["code"] == "SF001" and "puff" in info["errors"][0]["hint"]
    assert json.loads(run("inspect", "missing", "--format", "json", code=1).stdout)["status"] == "error"
    assert run_json("new", "puff", code=1)["errors"][0]["code"] == "SF004"
    assert run_json("new", "bad-name", code=1)["errors"][0]["code"] == "SF003"
    assert run_json("new", "x", "--template", "../x", code=1)["errors"][0]["code"] == "SF005"


def test_texture_to_mesh(project):
    tex = run_json("texture", "generate", "flake", "--type", "snowflake", "--size", "128", "--seed", "42")
    assert Image.open(tex["path"]).size == (128, 128)
    m = run_json("mesh", "from-texture", tex["path"], "--method", "alpha-contour", "--max-triangles", "60")
    assert m["triangles"] <= 60 and m["coverage"] > 0.98 and m["area_ratio"] < 0.8
    text = (project / m["path"]).read_text()
    assert text.count("\nf ") == m["triangles"]
    (project / "bad.png").write_text("no")
    assert run_json("mesh", "from-texture", "bad.png", code=1)["errors"][0]["code"] == "SF006"


def test_mesh_generate_and_simulate(project):
    assert run_json("mesh", "generate", "a", "--shape", "arc", "--segments", "32", "--angle", "120")["triangles"] == 64
    sheet = run_json("simulate", "smoke", "s", "--duration", "0.5", "--fps", "16", "--resolution", "32")
    assert sheet["frames"] == 8 and Image.open(sheet["paths"][0]).size == (96, 96)
    assert run_json("simulate", "fire", "s", "--duration", "9", "--fps", "60", code=1)["errors"][0]["code"] == "SF005"


def test_preview_and_export(project):
    info = run_json("preview", "puff", "--key", "e", "--no-open")
    assert info["trigger"] == "E" and not info["opened"]
    assert 'Enum.KeyCode["E"]' in (project / info["place"]).read_text(encoding="utf-8")
    run_json("preview", "puff", "--key", "R", "--no-open", code=1)
    run("export", "puff")
    assert (project / "puff.rbxmx").exists()
    run("export", "puff", code=1)


def test_render(project):
    paths = run_json("render", "puff", "--fps", "3")["paths"]
    assert Image.open(paths[1]).n_frames == 3


def test_reference_commands(project):
    assert json.loads(run("schema").stdout)["title"] == "Snowflake Effect Specification"
    assert "ice_combo" in run_json("templates")["templates"]
    assert "SF301" in run_json("codes")["codes"]
    assert run_json("doctor")["status"] == "success"


@pytest.mark.parametrize("variable", ["LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"])
def test_doctor_finds_studio_in_every_windows_install_folder(tmp_path, monkeypatch, variable):
    monkeypatch.setattr(cli.platform, "system", lambda: "Windows")
    monkeypatch.setattr(cli, "_studio_from_registry", lambda: None)
    for name in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMW6432", "PROGRAMFILES(X86)"):
        monkeypatch.setenv(name, str(tmp_path / "empty"))
    monkeypatch.setenv(variable, str(tmp_path))
    assert cli.studio_path() is None
    exe = tmp_path / "Roblox/Versions/version-1/RobloxStudioBeta.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    assert cli.studio_path() == exe
    checks = {c["name"]: c["found"] for c in run_json("doctor")["checks"]}
    assert checks["Roblox Studio"] == str(exe)


def test_abyssal_breakdown_is_read_only_and_reports_design_estimates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("Breakdown must run before compilation")

    monkeypatch.setattr(cli.compiler, "compile_effect", forbidden)
    plan = run_json("aura", "breakdown", "void_resonance")
    assert plan["stage"] == "design" and plan["theme"] == "abyssal_cosmic"
    assert plan["estimates"]["unique_triangles"] == 576
    assert plan["estimates"]["instanced_mesh_triangles"] == 800
    assert plan["estimates"]["average_continuous_particles"] == pytest.approx(48.85)
    assert "rate_per_second" not in plan["particles"]["hero_sparks"]
    assert plan["budget_targets"]["peak_active_particles"] == 100
    assert plan["over_budget"] == []

    light = yaml.safe_load(run("aura", "breakdown", "another_void", "--style", "abyssal_cosmic",
                               "--quality", "lightweight").stdout)
    assert light["name"] == "another_void"
    assert {"metric": "unique_textures", "estimate": 12, "target": 5} in light["over_budget"]
    assert not list(tmp_path.iterdir())


def test_aura_breakdown_matches_the_reusable_style_and_parts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    options = ("--style", "flame", "--without", "smoke", "--with", "bolts")
    plan = run_json("aura", "breakdown", "torch", *options)
    assert not list(tmp_path.iterdir())
    run("aura", "new", "torch", *options)
    effect = yaml.safe_load((tmp_path / "effects/torch.sfx.yaml").read_text(encoding="utf-8"))
    assert [layer["name"] for layer in plan["layers"]] == [layer["name"] for layer in effect["layers"]]
    assert sum(layer["priority"] == "primary" for layer in plan["layers"]) == 1
    assert plan["over_budget"] is None
    parts = run_json("aura", "breakdown", "custom", "--with", "motes,sparks")
    assert [layer["part"] for layer in parts["layers"]] == ["motes", "sparks"]
    assert run_json("aura", "breakdown", "torch", "--with", "unknown", code=1)["errors"][0]["code"] == "SF005"


@pytest.mark.parametrize("style", cli.files.names(cli.AURAS))
def test_aura_styles_loop_without_warnings(tmp_path, monkeypatch, style):
    monkeypatch.chdir(tmp_path)
    run("aura", "new", "mine", "--style", style, "--color", "#30ff60")
    text = (tmp_path / "effects/mine.sfx.yaml").read_text()
    assert '  primary: "#30FF60"' in text and "name: mine" in text
    info = run_json("validate", "mine")
    assert info["warnings"] == []


def test_an_aura_has_only_the_parts_that_were_asked_for(project):
    def parts(name):
        return [layer["name"] for layer in yaml.safe_load((project / f"effects/{name}.sfx.yaml").read_text())["layers"]]

    run("aura", "new", "torch", "--with", "flames,embers")
    assert parts("torch") == ["flames", "embers"]
    run("aura", "new", "storm", "--style", "flame", "--without", "smoke,swirl", "--with", "bolts")
    assert "bolts" in parts("storm") and not {"smoke", "swirl"} & {*parts("storm")}
    assert run_json("validate", "storm")["warnings"] == []
    assert run_json("aura", "new", "x", "--with", "nope", code=1)["errors"][0]["code"] == "SF005"
    assert run_json("aura", "new", "x", "--without", "nope", code=1)["errors"][0]["code"] == "SF005"


@pytest.mark.parametrize("part", cli.files.names(cli.AURA_PARTS))
def test_aura_parts_are_valid(part):
    effect = cli.files.load_effect(cli.AURA_PARTS / f"{part}.sfx.yaml")
    assert effect.loop and effect.duration == 2 and effect.description


def test_aura_export(project):
    run("aura", "new", "blaze")
    info = run_json("aura", "export", "blaze", "-o", "worn.rbxmx")
    assert info["auras"] == ["blaze"]
    root = ElementTree.parse(project / "worn.rbxmx").getroot()
    names = [n.text for n in root.findall("./Item/Item/Properties/string[@name='Name']")]
    assert names == ["Wear", "blaze"]
    assert run_json("aura", "export", "puff", code=1)["errors"][0]["path"] == "loop"
    assert run_json("aura", "export", "blaze", "blaze", "--force", code=1)["errors"][0]["code"] == "SF005"


# --- Materials, curves and composed effects ---


def test_material_renders_its_maps(project):
    assert "frozen" in run_json("material", "list")["materials"]
    run("material", "new", "ice", "--from", "frozen")
    paths = run_json("material", "render", "ice", "--size", 64)["paths"]
    assert set(paths) == {"color", "normal", "roughness", "metalness", "preview"}
    normal = Image.open(paths["normal"])
    assert normal.size == (64, 64) and 200 < normal.convert("RGB").getpixel((3, 3))[2]
    assert run_json("material", "render", "nope", code=1)["errors"][0]["code"] == "SF001"


def test_animate_prints_a_curve():
    info = run_json("animate", "pulse", "--low", 0.5, "--count", 2)
    assert info["yaml"] == "{ preset: pulse, low: 0.5, high: 1, count: 2 }"
    assert [info["keyframes"][i][1] for i in (0, 8, -1)] == [0.5, 1, 0.5]
    assert run_json("animate", "nope", code=1)["errors"][0]["code"] == "SF005"


def test_compose_joins_effects(project):
    info = run_json("compose", "both", "puff@0.5:0,0,-6*2", "slash", "puff")
    assert info["duration"] >= 1
    layers = run_json("inspect", "both")
    assert layers["status"] == "success"
    assert run_json("compose", "bad", "puff@x", code=1)["errors"][0]["code"] == "SF005"
    assert run_json("compose", "worse", "missing", code=1)["errors"][0]["code"] == "SF001"
    assert not (project / "effects/worse.sfx.yaml").exists()
