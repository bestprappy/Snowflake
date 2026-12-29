"""Render the advanced example movies and review sheets locally."""
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from snowflake_vfx import accelerator, cli, render, sounds

ROOT = Path(__file__).resolve().parent
GALLERY = ROOT / "gallery"


def preview(name):
    effect, backend, reason = accelerator.bake(
        "auto" if name == "forge" else "cpu", lambda: cli.compile_named(name, ROOT, cli.Quality.high)
    )
    print(backend, reason or "", flush=True)
    folder = ROOT / "build" / name
    effect.write(folder)
    print(name, effect.stats, [d.message for d in effect.warnings], flush=True)
    GALLERY.mkdir(exist_ok=True)
    tiles = list(effect.build.textures.items())
    cols = min(5, len(tiles))
    sheet = Image.new("RGB", (200 * cols, 218 * ((len(tiles) + cols - 1) // cols)), "#111827")
    pen = ImageDraw.Draw(sheet)
    for i, (label, tex) in enumerate(tiles):
        x, y = i % cols * 200 + 8, i // cols * 218 + 8
        tile = Image.fromarray(tex.rgba).resize((184, 184), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x, y), tile)
        pen.text((x, y + 187), label, font=ImageFont.load_default(14), fill="#91e7ff")
    sheet.save(GALLERY / f"{name}_textures.jpg", quality=94)
    sound = None
    if effect.build.score:
        sound = folder / f"{name}.wav"
        sound.write_bytes(sounds.wav(sounds.soundtrack(effect.build.score, effect.cache)))
    movie = folder / f"{name}.mp4"
    render.video(effect.build, movie, fps=20, width=640, height=360, jobs=4, sound=sound)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(movie), "-vf",
                    f"fps=9/{effect.effect.seconds},scale=352:-2,tile=3x3", "-frames:v", "1", "-q:v", "2",
                    str(GALLERY / f"{name}.jpg")], check=True)


if __name__ == "__main__":
    for example in sys.argv[1:]:
        preview(example)
