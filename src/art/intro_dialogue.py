"""片头结尾的对话框：擦掉英文台词，用像素体按原字的明暗写入中文。

对话框是半透明的，框里的场景取自开框前的画面，再按框内原有的变暗程度还原。
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CLEAN, OPEN, FADE = 1585, 1592, 1693  # 开框前、开框、开始淡出
LEFT, TOP, RIGHT, BOTTOM = 49, 9, 313, 85
SIZE, PITCH, GAP, COLUMNS = 12, 13, 5, 21
NO_START = "，。、？！：；”’…）"
# 原字从上到下的颜色，另有左侧高光
SHADES = [(255, 255, 255)] * 2 + [(255, 227, 113)] * 5 + [(231, 195, 48)] * 3 + [(207, 158, 40)] * 2


def nearest(colors, palette):
    return ((colors[:, None].astype(float) - palette[None].astype(float)) ** 2).sum(2).argmin(1)


def wrap(text, count):
    lines = []
    while text:
        cut = count
        while cut < len(text) and text[cut] in NO_START:
            cut -= 1
        lines.append(text[:cut])
        text = text[cut:]
    return lines


def layout(text, font_path):
    """返回框内的文字点阵。"""
    font = ImageFont.truetype(str(font_path), SIZE)
    image = Image.new("1", (RIGHT - LEFT, BOTTOM - TOP))
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    y = 0
    rows = []
    for paragraph in filter(None, text.split("^")):
        for line in wrap(paragraph, COLUMNS):
            for i, char in enumerate(line):
                draw.text((i * SIZE, y), char, font=font, fill=1)
            rows.append(y)
            y += PITCH
        y += GAP
    if y - GAP > BOTTOM - TOP + 1:
        raise ValueError("台词放不进对话框")
    return np.asarray(image), rows


def rebuild(video, text, font_path):
    frames, palettes = video.frames, video.palettes
    box = np.s_[TOP:BOTTOM, LEFT:RIGHT]
    clean = palettes[CLEAN][frames[CLEAN]].astype(float)[box]
    shown = palettes[OPEN][frames[OPEN]].astype(float)[box]
    # 框内变暗的比例：用没有字的像素估计
    dim = shown.sum(2) / np.maximum(clean.sum(2), 1)
    ratio = np.median(dim[(clean.sum(2) > 90)])
    behind = clean * ratio
    old = np.abs(shown - behind).sum(2) > 45
    grown = old.copy()
    grown[1:] |= old[:-1]
    grown[:, 1:] |= old[:, :-1]
    grown[1:, 1:] |= old[:-1, :-1]

    ink, rows = layout(text, font_path)
    colors = behind.copy()
    shadow = np.zeros_like(ink)
    shadow[1:, 1:] = ink[:-1, :-1]
    colors[shadow] = 0
    for y in rows:
        for step, shade in enumerate(SHADES):
            if y + step < ink.shape[0]:
                colors[y + step][ink[y + step]] = shade
    edge = ink.copy()
    edge[:, 1:] &= ~ink[:, :-1]
    for y in rows:
        part = slice(y, y + 7)
        colors[part][edge[part]] = np.minimum(255, colors[part][edge[part]] + (24, 28, 102))
    touched = grown | ink | shadow
    for i in range(OPEN, len(frames)):
        frame = palettes[i][frames[i]].astype(float)[box]
        keep = ~touched
        x = shown[keep].ravel()
        gain, lift = np.linalg.lstsq(np.stack([x, np.ones_like(x)], 1), frame[keep].ravel(), rcond=None)[0]
        part = frames[i][box]
        part[touched] = nearest(np.clip(colors[touched] * gain + lift, 0, 255), palettes[i])
