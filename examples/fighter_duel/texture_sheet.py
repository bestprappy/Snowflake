"""Draws one picture per act with every texture Snowflake made for it: python texture_sheet.py [folder with stills]

Run `snowflake bake fighter_duel` first. Textures that several layers share are shown once, with the layers that use them.
Stills named <act>_<second>.png in the given folder are placed on top, so textures and result can be compared.
"""
import json
import re
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
BUILD = HERE / "build" / "fighter_duel"
STILLS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ACTS = {
    "fd_stage": "ฉาก: พื้นและขอบฟ้า (ทั้งเรื่อง)",
    "fd_combo": "ช่วง 1: ต่อย ร่างเงา และทุ่มลงพื้น (1.0-3.5 วิ)",
    "fd_pillar": "ช่วง 2: หมุนตัว เสาแสง และระเบิดจากพื้น (3.6-6.8 วิ)",
    "fd_storm": "ช่วง 3: พุ่งโจมตีรอบทิศ และลูกพลัง (6.8-9.1 วิ)",
    "fd_beam": "ช่วง 4: ลำแสงและรอยไหม้ (9.1-12 วิ)",
}
COLS, CELL, TEXT, PAD = 6, 230, 66, 14
FONT = "C:/Windows/Fonts/LeelawUI.ttf"
big, mid, small = (ImageFont.truetype(FONT, s) for s in (34, 20, 15))


def kind(layer):
    if "simulation" in layer:
        return layer["simulation"]
    if "flipbook" in layer:
        return layer["flipbook"]["simulation"] + " (ภาพเคลื่อนไหว)"
    tex = layer.get("texture", {})
    made = tex.get("generator") or "+".join(m["generator"] for m in tex.get("material", {}).get("layers", []))
    return made or "?"


manifest = json.loads((BUILD / "manifest.json").read_text("utf-8"))
same = {d["layer"]: re.search(r"'(.+)'", d["reason"])[1] for d in manifest["decisions"] if d["choice"] == "shared texture"}
names = {}
for act, title in ACTS.items():
    layers = yaml.safe_load((HERE / "effects" / f"{act}.sfx.yaml").read_text("utf-8"))["layers"]
    used = {}
    for layer in layers:
        key = f"{act}__{layer['name']}"
        while key in same:
            key = same[key]
        if (BUILD / "textures" / f"{key}.png").exists():
            used.setdefault(key, []).append(layer)
    stills = sorted(STILLS.glob(f"{act}_*.png"), key=lambda p: float(p.stem.rsplit("_", 1)[1])) if STILLS else []
    wide = COLS * (CELL + PAD) + PAD
    shot = (wide - PAD) // max(1, len(stills)) - PAD
    pictures = [Image.open(s).convert("RGB") for s in stills]
    tall = max((round(p.height * shot / p.width) for p in pictures), default=0)
    top = 70 + (tall + PAD if tall else 0)
    rows = -(-len(used) // COLS)
    sheet = Image.new("RGB", (wide, top + rows * (CELL + TEXT + PAD) + PAD), (24, 24, 30))
    draw = ImageDraw.Draw(sheet)
    draw.text((PAD, 14), f"{title}   {len(used)} texture", font=big, fill="white")
    for i, picture in enumerate(pictures):
        sheet.paste(picture.resize((shot, round(picture.height * shot / picture.width))), (PAD + i * (shot + PAD), 70))
    for i, (key, users) in enumerate(used.items()):
        x, y = PAD + i % COLS * (CELL + PAD), top + i // COLS * (CELL + TEXT + PAD)
        image = Image.open(BUILD / "textures" / f"{key}.png").convert("RGBA").resize((CELL, CELL))
        draw.rectangle((x, y, x + CELL, y + CELL), fill=(52, 54, 64))
        sheet.paste(image, (x, y), image)
        draw.text((x, y + CELL + 3), kind(users[0])[:26], font=mid, fill=(255, 232, 150))
        found = sorted({re.sub(r"\d+[ab]?(_|$)", r"\1", u["name"]).strip("_") for u in users})
        line = ", ".join(found)
        while draw.textlength(line, small) > CELL * 1.9:
            line = line[:-4].rstrip(", ") + "…"
        cut = len(line)
        while draw.textlength(line[:cut], small) > CELL:
            cut -= 1
        draw.text((x, y + CELL + 28), line[:cut] + "\n" + line[cut:], font=small, fill=(190, 192, 205))
    out = HERE / "build" / f"textures_{act}.png"
    sheet.save(out)
    names[act] = len(used)
print(names)
