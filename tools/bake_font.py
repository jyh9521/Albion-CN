"""把开源字体烘焙成游戏使用的 cnfont.dat。

用法：python tools/bake_font.py --body 霞鹜文楷.ttf --tech 缝合像素.ttf --out cnfont.dat

正文体用霞鹜文楷，终端体用缝合像素 12px 等宽。大字号只收 GB2312 一级字、符号和译文用到的字。
终端体的西文和数字也用缝合像素，横向加宽，配合原版 8 点的字距。
"""
import argparse
import json
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from albion import catalog, encoding  # noqa: E402

SCALE = 4
# 原版字体把这两个字符画成性别符号，用在人物简介里
SYMBOLS = {"$": "♂", "@": "♀"}
MAGIC = 0x314E4341


def pack(image):
    w, h = image.size
    data = image.tobytes()
    out = bytearray([w, h])
    for y in range(h):
        row = [(v * 15 + 127) // 255 for v in data[y * w:(y + 1) * w]] + [0]
        out += bytes(row[x] << 4 | row[x + 1] for x in range(0, w, 2))
    return bytes(out) if any(out[2:]) else None


def cjk(font, char, size, pixel):
    image = Image.new("L", (size, size))
    draw = ImageDraw.Draw(image)
    if pixel:
        draw.fontmode = "1"
    ascent, descent = font.getmetrics()
    draw.text(((size - font.size) // 2, (size - ascent - descent) // 2), char, font=font, fill=255)
    if char in "“‘·":  # 字体按比例宽度设计，这里放进全角格：前引号靠右，间隔号居中
        box = image.getbbox()
        width = box[2] - box[0]
        x = (size - width) // 2 if char == "·" else size - box[0] - width
        moved = Image.new("L", (size, size))
        moved.paste(image.crop(box), (x, box[1]))
        return moved
    return image


def latin(font, char, width, wide, tall):
    """按原版字宽和 7 点字高缩放西文字母。"""
    big = Image.new("L", (400, 400))
    ImageDraw.Draw(big).text((100, 260), char, font=font, fill=255, anchor="ls")
    cap = -font.getbbox("H", anchor="ls")[1]
    fy = 7 * SCALE * tall / cap
    box = big.getbbox()
    target = width * SCALE
    natural = (box[2] - box[0]) * 7 * SCALE * wide / cap
    ink = min(natural, target)
    top, bottom = 7 * SCALE * tall + (box[1] - 260) * fy, 7 * SCALE * tall + (box[3] - 260) * fy
    x, y = round((target - ink) / 2), max(0, round(top))
    glyph = big.crop(box).resize((max(1, round(ink)), max(1, round(bottom - top))), Image.LANCZOS)
    image = Image.new("L", ((8 * wide + 2) * SCALE, (8 * tall + 2) * SCALE))
    image.paste(glyph, (x, y))
    return image


def tech_latin(font, char):
    """终端体的西文：和汉字同一基线，横向放宽到 4/3，在 8 点字距里居中。"""
    ascent, descent = font.getmetrics()
    image = Image.new("L", (10 * SCALE, 10 * SCALE))
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    draw.text((0, (36 - ascent - descent) // 2), char, font=font, fill=255)
    box = image.getbbox()
    if box is None:
        return image
    glyph = image.crop((box[0], 0, box[2], image.height))
    glyph = glyph.resize((glyph.width * 4 // 3, image.height), Image.NEAREST)
    image = Image.new("L", image.size)
    image.paste(glyph, ((8 * SCALE - glyph.width) // 2, 0))
    return image


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--body", required=True)
    ap.add_argument("--tech", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    used = catalog.characters()
    from fontTools.ttLib import TTFont
    covered = set(TTFont(args.body).getBestCmap())
    missing = sorted(c for c in used if ord(c) not in covered)
    if missing:
        print("字体缺字：", "".join(missing))
    slots = encoding.table(used)

    offsets = [[[0] * encoding.SLOTS for _ in range(2)] for _ in range(2)]
    west = [[[0] * 256 for _ in range(3)] for _ in range(2)]
    unicode_of = [0] * encoding.SLOTS
    header = 4 + 4 * 4 * encoding.SLOTS + 2 * 3 * 256 * 4 + 2 * encoding.SLOTS
    header += -header % 4
    blobs, position = [], header

    def add(image):
        nonlocal position
        data = pack(image)
        if data is None:
            return 0
        blobs.append(data)
        position += len(data)
        return position - len(data)

    tech_map = set(TTFont(args.tech).getBestCmap())
    faces = [(args.body, 36, 64), (args.tech, 36, 60)]
    for style, (path, small, large) in enumerate(faces):
        for big, (size, points) in enumerate(((36, small), (64, large))):
            font = ImageFont.truetype(path, points)
            for char, slot in slots.items():
                if ord(char) > 0xFFFF:
                    continue
                unicode_of[slot] = ord(char)
                if style and ord(char) not in tech_map:
                    continue
                if big and slot >= 55 * 94 and char not in used:
                    continue
                offsets[style][big][slot] = add(cjk(font, char, size, style))

    widths = json.loads((ROOT / "src/engine/latin_widths.json").read_text("utf8"))
    font = ImageFont.truetype(args.body, 200)
    for size, (wide, tall) in enumerate(((1, 1), (1, 2), (2, 2))):
        for char, width in widths.items():
            west[0][size][ord(char)] = add(latin(font, SYMBOLS.get(char, char), width * wide, wide, tall))

    font = ImageFont.truetype(args.tech, 36)
    for code in range(0x21, 0x7f):
        west[1][0][code] = add(tech_latin(font, SYMBOLS.get(chr(code), chr(code))))

    out = bytearray(struct.pack("<I", MAGIC))
    for style in offsets:
        for table in style:
            out += struct.pack(f"<{len(table)}I", *table)
    for style in west:
        for table in style:
            out += struct.pack("<256I", *table)
    out += struct.pack(f"<{encoding.SLOTS}H", *unicode_of)
    out += bytes(header - len(out))
    Path(args.out).write_bytes(bytes(out) + b"".join(blobs))
    print(f"{args.out}：{position} 字节，{len(slots)} 个双字节字符，译文用到 {len(used)} 个")


if __name__ == "__main__":
    main()
