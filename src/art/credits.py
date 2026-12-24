"""片尾动画：背景标题换成中文，石牌上的职务改为中文，人名保留原文。

每块石牌占 56 帧：前 25 帧放大淡入，停到第 35 帧，到第 50 帧淡出。停住的那一帧是完整的石牌，
淡入淡出按原来的位置、大小和透明度用新图重新合成。
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import title

ROLES = ["制作人", "项目主管", "程序", "美术", "编辑器、剧本", "音乐与音效", "3D引擎", "战斗特效", "附加美术",
         "片头", "怪物", "怪物", "插画、附加美术", "手册、得力助手", "附加文本", "安装程序", "安装程序"]
SMALL = {5, 6, 8, 9, 12, 16}  # 没有照片的石牌
HOLD, STILL, FADE, GONE = 25, 28, 35, 50
LEFT, RIGHT = 71, 250
SIZE = 14


def _box(number):
    """石牌（连同照片）的上下边，以及石牌本身的上边。"""
    return (76, 123, 76) if number in SMALL else (17, 183, 136)


def _lettering(text, font_path, middle, line):
    """返回整屏大小的文字遮罩和阴影遮罩。"""
    scale = 8
    font = ImageFont.truetype(str(font_path), SIZE * scale)
    image = Image.new("L", (320 * scale, 200 * scale))
    # 字距略放宽，与原来的安色尔体相近
    widths = [font.getlength(char) + scale for char in text]
    x = middle * scale - (sum(widths) - scale) / 2
    draw = ImageDraw.Draw(image)
    for char, width in zip(text, widths):
        draw.text((x, line * scale), char, font=font, fill=255, anchor="lm")
        x += width
    mask = np.asarray(image.resize((320, 200), Image.BOX), np.float32) / 255
    return np.clip(mask * 1.15, 0, 1), cv2.GaussianBlur(np.roll(mask, (1, 1), (0, 1)), (0, 0), 0.7)


def _plates(video, font_path):
    """每块石牌停住时的画面：原画和换好职务的画面。"""
    old = [video.palettes[i][video.frames[i]].astype(np.float32)
           for i in (n * title.CYCLE + STILL for n in range(len(ROLES)))]
    # 十七块石牌底纹相同、文字不同，逐点取较暗的中位值就是没有字的石面
    stone = np.stack([old[n][_box(n)[2]:_box(n)[2] + 47, LEFT:RIGHT] for n in range(len(ROLES))])
    order = np.argsort(stone.sum(3), 0)[:7]
    stone = np.median(np.take_along_axis(stone, order[..., None], 0), 0)
    new = []
    for number, (image, role) in enumerate(zip(old, ROLES)):
        top = _box(number)[2]
        image = image.copy()
        area = np.s_[top + 24:top + 43, LEFT + 3:RIGHT - 3]
        rows = np.zeros((200, 320), bool)
        rows[area] = True
        clean = np.zeros_like(image)
        clean[top:top + 47, LEFT:RIGHT] = stone
        letters = rows & (np.abs(image - clean).sum(2) > 24)
        # 人名下伸的笔画不能擦掉：只清除不与人名相连的部分
        count, labels = cv2.connectedComponents(((image - clean).sum(2) > 110).astype(np.uint8) * _near(top), connectivity=8)
        names = np.unique(labels[top + 8:top + 20][labels[top + 8:top + 20] > 0])
        keep = np.isin(labels, names) & (np.indices(labels.shape)[0] < top + 26)
        letters &= ~(cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
        image[letters] = clean[letters]
        mask, shade = _lettering(role, font_path, (LEFT + RIGHT) / 2, top + 33.5)
        image *= (1 - 0.6 * shade)[..., None]
        image = image * (1 - mask[..., None]) + mask[..., None] * np.array([238, 240, 236])
        new.append(image)
    return old, new


def _near(top):
    mask = np.zeros((200, 320), np.uint8)
    mask[top + 4:top + 43, LEFT + 3:RIGHT - 3] = 1
    return mask


def _state(step):
    """石牌在这一帧的大小和不透明度。"""
    if step < HOLD:
        return (step + 3) / 28, min(1, step / 15)
    return 1, float(np.clip((GONE - step) / (GONE - FADE), 0, 1))


def rebuild(video, old, new, font_path):
    """old、new 是原标题和中文标题的高清画布。"""
    before, after = _plates(video, font_path)
    difference = np.abs(new.astype(int) - old).sum(2) > 24
    difference = cv2.dilate(difference.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
    frames = video.frames
    for i in range(video.count):
        transform = title.view(i)
        number, step = divmod(i, title.CYCLE)
        background = title.shrink(new, transform).astype(np.float32)
        changed = cv2.warpAffine(difference, transform[:2], (320, 200), flags=cv2.INTER_AREA) > 0.05
        changed[:10] = changed[190:] = False
        colors = background
        size, alpha = _state(step) if number < len(ROLES) else (1, 0)
        if alpha > 0:
            top, bottom, _ = _box(number)
            x, y = (LEFT + RIGHT) / 2, (top + bottom) / 2
            move = np.array([[size, 0, x * (1 - size)], [0, size, y * (1 - size)]])
            plate = after[number]
            if size < 1:
                plate = cv2.GaussianBlur(plate, (0, 0), 0.35 / size)
            plate = cv2.warpAffine(plate, move, (320, 200), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            inside = np.zeros((200, 320), bool)
            inside[round(y + (top - y) * size):round(y + (bottom - y) * size),
                   round(x + (LEFT - x) * size):round(x + (RIGHT - x) * size)] = True
            colors = background.copy()
            colors[inside] = background[inside] * (1 - alpha) + plate[inside] * alpha
            if alpha < 1 or size < 1:
                changed |= inside
            else:
                changed = changed & ~inside | inside & (np.abs(after[number] - before[number]).sum(2) > 6)
        frames[i][changed] = title.nearest(colors[changed], video.palettes[i])
