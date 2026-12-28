"""The template library: what each template looks like and costs, and installing new ones from a folder or from Git."""

from __future__ import annotations

import base64
import html
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import project as files
from . import render
from .build import Result
from .cache import Cache, digest
from .diagnostics import SnowflakeError

INDEX = "library.json"
GIT = re.compile(r"(https://|ssh://|file://|git@[\w.-]+:)\S+")
LIMITS = {".yaml": 1_000_000, ".yml": 1_000_000, ".json": 1_000_000, ".png": 10_000_000}


def folders(root: Path) -> list[Path]:
    """The project's own templates come first."""
    return [root / "templates", files.TEMPLATES]


def find(name: str, root: Path) -> Path:
    known: list[str] = []
    for folder in folders(root):
        if name in files.names(folder):
            return files.inside(folder / f"{name}.sfx.yaml")
        known += files.names(folder)
    raise SnowflakeError.make("SF005", f"No template named '{name}'", hint=f"Use {', '.join(sorted({*known}))}")


def index(folder: Path) -> dict[str, Any]:
    path = folder / INDEX
    return files.read(path) if path.is_file() else {}


def entry(path: Path, result: Result) -> dict[str, Any]:
    """What a person wants to know before choosing a template."""
    effect, stats = result.effect, result.stats
    return {"description": effect.description or "", "tags": effect.tags, "seconds": effect.duration, "loop": effect.loop,
            "layers": len(effect.layers), "types": sorted({layer.type for layer in effect.layers}),
            "cost": {"triangles": stats["triangles"], "images": stats["images"], "peak_particles": stats["peak_active_particles"],
                     "texture_mib": round(stats["decoded_texture_bytes"] / 2**20, 1), "overdraw_risk": stats["overdraw_risk"]},
            "recipe": digest(path.read_text(encoding="utf-8"))[:16]}


def add_to_index(folder: Path, path: Path, result: Result, **extra) -> dict[str, Any]:
    """Draws the picture and writes down what the template costs, so that listing them all is quick."""
    name = path.name.split(".sfx.")[0]
    picture = folder / "pictures" / f"{name}.jpg"
    picture.parent.mkdir(parents=True, exist_ok=True)
    image = render.contact_sheet(result.build).convert("RGB")
    image.thumbnail((1200, 1200))
    image.save(picture, quality=82)
    data = index(folder)
    data[name] = entry(path, result) | extra
    (folder / INDEX).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return data[name]


def everything(root: Path) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for folder in reversed(folders(root)):
        known = index(folder)
        for name in files.names(folder):
            picture = folder / "pictures" / f"{name}.jpg"
            found[name] = {**known.get(name, {}), "from": "Snowflake" if folder == files.TEMPLATES else "project",
                           "picture": str(picture) if picture.is_file() else None}
    return dict(sorted(found.items()))


def gallery(items: dict[str, dict[str, Any]]) -> str:
    """One web page with every template. It needs no internet and runs no script."""
    cards = []
    for name, item in items.items():
        picture = ""
        if item["picture"]:
            data = base64.b64encode(Path(item["picture"]).read_bytes()).decode()
            picture = f'<img alt="{html.escape(name)}" src="data:image/jpeg;base64,{data}">'
        cost = item.get("cost", {})
        numbers = f"{item['seconds']:g} s{', loops' if item['loop'] else ''} · {item['layers']} layers · " \
                  f"{cost['triangles']:,} triangles · {cost['texture_mib']} MiB of textures" if cost else ""
        tags = "".join(f"<span>{html.escape(t)}</span>" for t in item.get("tags", []))
        cards.append(f"<article><h2>{html.escape(name)}</h2><p>{html.escape(item.get('description', ''))}</p>{picture}"
                     f"<p class=cost>{numbers}</p><p class=tags>{tags}</p>"
                     f"<code>snowflake new my_effect --template {html.escape(name)}</code></article>")
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            "<title>Snowflake templates</title><style>body{font:16px/1.5 system-ui;margin:2rem auto;max-width:1100px;padding:0 1rem;"
            "background:#10131a;color:#e8ecf4}article{margin:0 0 3rem}img{width:100%;border-radius:8px}h2{margin:0}"
            ".cost{color:#9fb0c8}.tags span{background:#24304a;border-radius:9px;padding:2px 9px;margin-right:6px}"
            "code{background:#1b2130;padding:4px 8px;border-radius:6px}</style><h1>Snowflake templates</h1>" + "".join(cards))


# --- Installing -----------------------------------------------------------------------------------


def _clone(address: str, ref: str | None, into: Path) -> str:
    """Only fetches files: no submodules, no hooks, no questions, and links arrive as plain text."""
    if not shutil.which("git"):
        raise SnowflakeError.make("SF009", "Installing from Git needs git", hint="Install it from git-scm.com")
    command = ["git", "-c", "core.symlinks=false", "-c", "protocol.ext.allow=never", "-c", "core.hooksPath=/dev/null",
               "-c", "credential.interactive=false", "clone", "--quiet", "--depth", "1", "--no-recurse-submodules",
               "--single-branch", *(["--branch", ref] if ref else []), "--", address, str(into)]
    import os

    try:
        run = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False, stdin=subprocess.DEVNULL,
                             env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"})
    except subprocess.TimeoutExpired:
        raise SnowflakeError.make("SF801", f"{address} did not answer in time") from None
    if run.returncode:
        raise SnowflakeError.make("SF801", f"Git could not fetch {address}: {run.stderr.strip()[-400:]}",
                                  hint="Check the address, and --ref if you used it")
    return subprocess.run(["git", "-C", str(into), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def _offered(source: Path) -> dict[str, Path]:
    for place in (source, source / "templates", source / "effects"):
        if found := files.names(place):
            return {n: place / f"{n}.sfx.yaml" for n in found}
    raise SnowflakeError.make("SF801", "There are no templates there", hint="Templates are files that end in .sfx.yaml, in the "
                              "folder itself or in its templates/ or effects/")


def _destination(path: Path, source: Path, root: Path) -> Path | None:
    """Materials and their pictures are shared by the project; effects stay together. Snowflake's own files are not copied."""
    path = path.resolve()
    if not path.is_relative_to(source):
        return None
    if path.name.endswith(".mat.yaml"):
        return root / "materials" / path.name
    if path.suffix.lower() == ".png":
        for parent in path.parents:
            if parent.name == "materials":
                return root / "materials" / path.relative_to(parent)
        return root / "templates" / path.name
    return root / "templates" / path.name


def install(address: str, names: Iterable[str], root: Path, ref: str | None = None, force: bool = False) -> list[dict[str, Any]]:
    """Copies templates with the materials, pictures and effects that they use, after all of them were built once."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        if GIT.fullmatch(address):
            source = Path(temporary).resolve() / "source"
            version: str | None = _clone(address, ref, source)
        else:
            source, version = Path(address).resolve(), None
            if ref:
                raise SnowflakeError.make("SF005", "--ref only works with a Git address")
            if not source.is_dir():
                raise SnowflakeError.make("SF001", f"No folder at {address}",
                                          hint="Give a folder, or a Git address that starts with https://")
        offered = _offered(source)
        wanted = list(names) or (list(offered) if len(offered) == 1 else [])
        if not wanted or set(wanted) - set(offered):
            what = f"No template named {', '.join(sorted(set(wanted) - set(offered)))}" if wanted else "Choose what to install"
            raise SnowflakeError.make("SF005", what, hint=f"There are: {', '.join(offered)}")
        ready, copies = [], {}
        with files.files_root(source):
            for name in wanted:
                effect, sources = files.load_with_sources(files.inside(offered[name]))
                result = Result(effect, "high", Cache(None))
                if result.errors:
                    raise SnowflakeError(*result.errors)
                ready.append((name, result))
                for path in {p.resolve() for p in sources}:
                    target = _destination(path, source, root)
                    if not target:
                        continue
                    if path.stat().st_size > LIMITS.get(path.suffix.lower(), 0):
                        raise SnowflakeError.make("SF801", f"{path.name} is too large or not a kind of file that belongs here")
                    if copies.get(target, path) != path:
                        raise SnowflakeError.make("SF801", f"Two different files are called {target.name}")
                    copies[target] = path
        taken = [t for t, p in copies.items() if t.exists() and t.read_bytes() != p.read_bytes()]
        if taken and not force:
            raise SnowflakeError.make("SF004", f"Already there, but different: {', '.join(t.name for t in taken)}",
                                      hint="Pass --force to replace them")
        for target, path in copies.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
        out = []
        for name, result in ready:
            path = root / "templates" / f"{name}.sfx.yaml"
            files.load_effect(path)  # everything it needs has arrived
            out.append({"name": name, **add_to_index(root / "templates", path, result, source=address, version=version),
                        "files": sorted(str(t.relative_to(root)) for t in copies)})
        return out


def refresh() -> None:
    """After a change to Snowflake's own templates or to what they compile to: `python -m snowflake_vfx.library`."""
    for name in files.names(files.TEMPLATES):
        path = files.TEMPLATES / f"{name}.sfx.yaml"
        add_to_index(files.TEMPLATES, path, Result(files.load_effect(path)))
        print(name)


if __name__ == "__main__":
    refresh()
