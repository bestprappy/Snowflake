"""Assemble contact sheets from Snowflake bakes and video reviews. No source media is required."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "gallery"
BUILD = ROOT / "build"


def textures(name):
    paths = sorted((BUILD / name / "textures").glob("*.png"))
    if not paths:
        raise SystemExit(f"Bake {name} first")
    columns = min(6, len(paths))
    rows = (len(paths) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * 196, 54 + rows * 208), "#10111b")
    draw = ImageDraw.Draw(sheet)
    draw.text((14, 13), f"{name.upper()}   /   {len(paths)} TEXTURES", "#ffcc83", font=ImageFont.load_default(20))
    for i, path in enumerate(paths):
        x, y = 196 * (i % columns) + 10, 208 * (i // columns) + 52
        with Image.open(path) as texture:
            tile = texture.convert("RGBA").resize((176, 176), Image.Resampling.LANCZOS)
        draw.rectangle((x, y, x + 176, y + 176), "#202334")
        sheet.paste(tile, (x, y), tile)
        draw.text((x, y + 180), path.stem, "#f7f6ef", font=ImageFont.load_default(13))
    sheet.save(OUT / f"{name}_textures.jpg", quality=94, subsampling=0)


def reviews():
    for num, name in enumerate(("singularity", "singularity_r1"), 1):
        folder = BUILD / name / "reviews" / "round_01"
        sheet = Image.new("RGB", (1920, 854), "#0c0e18")
        draw = ImageDraw.Draw(sheet)
        for x, side in enumerate(("before", "after")):
            with Image.open(folder / side / "frames.png") as frames:
                sheet.paste(frames, (960 * x, 54))
            draw.text((960 * x + 10, 12), f"PASS 0{num}   /   {side.upper()}", "#ffcc83", font=ImageFont.load_default(23))
        sheet.save(OUT / f"pass_{num}.jpg", quality=93, subsampling=0)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for effect in ("eventide", "singularity", "singularity_r1", "last_second_v2", "sky_seam"):
        textures(effect)
    reviews()
