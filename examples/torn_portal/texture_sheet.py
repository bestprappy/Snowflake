"""Draws every texture that Snowflake made for the portal, with what it is used for: python texture_sheet.py [out.png]"""

import sys
from pathlib import Path

import numpy as np
from make_effect import OUT
from PIL import Image, ImageDraw, ImageFont

from snowflake_vfx import project
from snowflake_vfx.build import Result

USES = {
    "night_far": "Night, 24 studs behind the opening",
    "night_middle": "Clouds, 9 and 2.7 studs behind (shared)",
    "night_edge": "Purple haze along the opening",
    "rim": "Streaks on rim, 13 horns and spikes (shared)",
    "stitch_1": "Thread of all 9 stitches (shared)",
    "floor_light": "Purple light on the floor",
    "pit_bottom": "Bottom of the pit",
    "pit_walls": "Walls of the pit, seen past its edge",
    "pit_slab": "Bright broken edge of the floor",
    "pit_edge": "Thin bright line around the pit",
    "cracks": "Cracks in the floor, fading outward",
    "opening_flash": "Flash when it opens and closes (shared)",
    "stars": "Four-point stars and dust (shared)",
}
CELL, TEXT, PAD, COLS = 250, 46, 16, 5


def main(out="torn_portal_textures.png"):
    build = Result(project.load_effect(OUT)).build
    shown = [k for k in build.textures if k in USES]
    rows = -(-len(shown) // COLS)
    sheet = Image.new("RGB", (COLS * (CELL + PAD) + PAD, rows * (CELL + TEXT + PAD) + PAD), (17, 18, 23))
    draw, font, small = ImageDraw.Draw(sheet), ImageFont.load_default(15), ImageFont.load_default(12)
    checks = (np.indices((CELL, CELL)) // 16).sum(0) % 2 * 14 + 30
    for i, name in enumerate(shown):
        x, y = PAD + i % COLS * (CELL + PAD), PAD + i // COLS * (CELL + TEXT + PAD)
        rgba = build.textures[name].rgba
        cell = Image.fromarray(np.dstack([checks] * 3).astype(np.uint8))
        picture = Image.fromarray(rgba).resize((CELL, CELL), Image.LANCZOS)
        cell.paste(picture, (0, 0), picture)
        sheet.paste(cell, (x, y))
        draw.text((x, y + CELL + 4), f"{name}  {rgba.shape[1]}x{rgba.shape[0]}", font=font, fill=(240, 235, 250))
        draw.text((x, y + CELL + 24), USES[name], font=small, fill=(180, 170, 205))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)


if __name__ == "__main__":
    main(*sys.argv[1:2])
