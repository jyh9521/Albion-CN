"""结局动画：把淡入的毛笔字“The End”换成同样风格的“剧终”。

原动画是背景图渐暗、白字渐亮的叠化。这里先从原帧测出每一帧的背景系数和文字亮度，
再用干净的第一帧重新合成，字以外的像素保持原样。
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from albion import flic

SUBFILE = 18
CLEAN, FULL = 0, 41  # 没有文字的帧、文字完全显示的帧
SCALE = 8


def lettering(font_path, size):
    """返回 0 到 1 的文字遮罩。字形加粗、右倾，末笔向左下拖长，接近原字的宽笔书写感。"""
    width, height = size
    canvas = Image.new("L", (width * SCALE, height * SCALE))
    draw = ImageDraw.Draw(canvas)
    for char, x, y, points in (("剧", 82, 66, 92), ("终", 170, 76, 104)):
        font = ImageFont.truetype(font_path, points * SCALE)
        draw.text((x * SCALE, y * SCALE), char, font=font, fill=255, stroke_width=round(0.6 * SCALE), stroke_fill=255)
    shear = 0.14
    middle = 125 * SCALE
    canvas = canvas.transform(canvas.size, Image.AFFINE, (1, shear, -shear * middle, 0, 1, 0), Image.BICUBIC)
    canvas = canvas.filter(ImageFilter.GaussianBlur(SCALE * 0.5)).point(lambda v: min(255, max(0, (v - 96) * 4)))
    return np.asarray(canvas.resize(size, Image.BOX), float) / 255


def fit(background, frame, region):
    """frame = 背景系数 * background + 亮度"""
    x = background[region].ravel()
    matrix = np.stack([x, np.ones_like(x)], 1)
    return np.linalg.lstsq(matrix, frame[region].ravel(), rcond=None)[0]


def rebuild(data, font_path):
    frames = flic.read(data)
    colors = [palette[image].astype(float) for image, palette in frames]
    clean, full = colors[CLEAN], colors[FULL]
    old = full.sum(2) / full.sum(2).max()
    solid = old > 0.95
    empty = old < 0.02
    height, width = old.shape
    new = lettering(font_path, (width, height))
    touched = (old >= 0.02) | (new > 0)
    out = []
    for (image, palette), frame in zip(frames, colors):
        if (frame[solid] == clean[solid]).all():
            out.append((image, palette))
            continue
        dim, lift = fit(clean, frame, empty)
        rest, light = fit(clean, frame, solid)
        behind = clean * dim + lift
        text = clean * rest + light
        mixed = behind + (text - behind) * new[..., None]
        image = image.copy()
        want = np.clip(mixed[touched], 0, 255)
        distance = ((want[:, None] - palette[None].astype(float)) ** 2).sum(2)
        image[touched] = distance.argmin(1)
        out.append((image, palette))
    result = flic.write(data, out)
    if flic.largest_frame(result) > flic.largest_frame(data):
        raise ValueError("单帧大小超过原动画，可能放不进游戏的缓冲区")
    return result
