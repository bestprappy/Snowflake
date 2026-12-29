"""Draws every texture Snowflake made for the world cut, with what it is used for: python texture_sheet.py [out.png]"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from snowflake_vfx.cli import Quality, compile_named

FONT = "C:/Windows/Fonts/LeelawUI.ttf"
# The first name that a layer starts with tells its use. An empty text leaves the texture out.
USES = [
    ("rift_", "_line", "เส้นขาวก่อนรอยแยกจะเปิด"),
    ("rift_", "_thread", "เส้นที่ถูกดูดเข้าฝักดาบ"),
    ("rift_", "_swallowed", "ประกายที่ปากฝัก"),
    ("rift_", "", "รอยแยก 5 รอยบนฟ้า"),
    ("draw_spark", "", "ประกายตอนชักดาบ"),
    ("slash_away", "", "คลื่นดาบที่พุ่งไปไกล"),
    ("slash", "", "คลื่นดาบใหญ่ตอนฟัน และเศษคลื่น"),
    ("away_piece", "", "เศษคลื่นดาบ"),
    ("line_", "", "เส้นขาวก่อนโลกจะถูกผ่า"),
    ("cut_wall", "", "ผนังด้านในรอยผ่ากลางฟ้า"),
    ("cut_ground", "", "ด้านในรอยผ่าบนพื้น"),
    ("cut_edge", "", "ขอบรอยผ่าที่เรืองแสง"),
    ("ground_edge", "", "ขอบรอยผ่าบนพื้น"),
    ("cut_heat", "", "ความร้อนตามขอบตอนเปิดและปิด"),
    ("cut_sparks", "", "สะเก็ดไฟที่พื้น"),
    ("splinters", "", "ผลึกแหลมในรอยผ่า"),
    ("maelstrom_back", "", "วังวนไฟชั้นหลัง"),
    ("maelstrom", "", "วังวนไฟชั้นหน้า"),
    ("heart", "", "แสงกลางวังวน"),
    ("", "_burns", "ฐานเขาที่ไหม้ตอนหลุด"),
    ("horn_", "", "เขาแดงด้านบน"),
    ("spike_", "", "หนามด้านล่างและกรงเล็บ"),
    ("arm_", "", "แขนและกรงเล็บ"),
    ("hot_smoke", "", "ควันแดงดำ"),
    ("last_smoke", "", "ควันตอนรอยผ่าปิด"),
    ("smoke", "", "ควันดำรอบเขา"),
    ("embers", "", "เถ้าไฟตอนจบ"),
    ("blade", "", "ใบดาบ"),
    ("handle", "", "ด้ามดาบ"),
    ("guard", "", "โกร่งดาบ"),
    ("scabbard", "", "ฝักดาบ"),
]
COLS, CELL, TEXT, PAD = 6, 236, 74, 14
big, mid, small = (ImageFont.truetype(FONT, s) for s in (32, 18, 14))


def use(name: str) -> str:
    return next((text for start, end, text in USES if name.startswith(start) and name.endswith(end)), name)


def fold(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> list[str]:
    lines = [""]
    for letter in text:
        if draw.textlength(lines[-1] + letter, font=font) > CELL:
            lines.append("")
        lines[-1] += letter
    return lines[:2]


def write(
    draw: ImageDraw.ImageDraw, at: tuple[float, float], text: str, font: ImageFont.FreeTypeFont, fill
) -> None:
    """Draws Thai with its tone marks above the vowels; Pillow alone would put both in the same place."""
    x, y = at
    for i, letter in enumerate(text):
        stacked = (
            "\u0e48" <= letter <= "\u0e4c" and i and text[i - 1] in "\u0e31\u0e34\u0e35\u0e36\u0e37\u0e4d"
        )
        before = draw.textlength(text[:i], font=font)
        draw.text((x + before, y - (font.size * 0.2 if stacked else 0)), letter, font=font, fill=fill)


def main() -> None:
    cells = []
    for effect in ("world_cut", "katana"):
        build = compile_named(effect, HERE, Quality.high).build
        users: dict[str, list[str]] = {}
        for layer in build.layers:
            if "texture" in layer:
                users.setdefault(layer["texture"], []).append(layer["name"])
        for key, names in users.items():
            cells.append((build.textures[key], list(dict.fromkeys(use(n) for n in names)), len(names)))
    rows = -(-len(cells) // COLS)
    sheet = Image.new("RGB", (COLS * (CELL + PAD) + PAD, 70 + rows * (CELL + TEXT + PAD)), (24, 24, 30))
    draw = ImageDraw.Draw(sheet)
    write(draw, (PAD, 14), f"World Cut: texture ทั้งหมด {len(cells)} ภาพที่ Snowflake สร้าง", big, "white")
    for i, (texture, texts, count) in enumerate(cells):
        x, y = PAD + i % COLS * (CELL + PAD), 70 + i // COLS * (CELL + TEXT + PAD)
        picture = Image.fromarray(texture.rgba).convert("RGBA")
        picture.thumbnail((CELL, CELL))
        draw.rectangle((x, y, x + CELL, y + CELL), fill=(96, 150, 176))
        sheet.paste(picture, (x + (CELL - picture.width) // 2, y + (CELL - picture.height) // 2), picture)
        for n, line in enumerate(fold(draw, ", ".join(texts), mid)):
            write(draw, (x, y + CELL + 5 + n * 22), line, mid, (255, 232, 150))
        write(draw, (x, y + CELL + 51), f"ใช้ใน {count} เลเยอร์", small, (170, 176, 190))
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "textures.png"
    sheet.save(out)
    print(out, len(cells))


if __name__ == "__main__":
    main()
