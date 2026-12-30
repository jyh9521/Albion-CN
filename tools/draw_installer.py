"""画安装器的背景、按钮和图标：刻着螺旋纹的石板、细线凹槽、金边红底的椭圆按钮，标题取自重绘后的“阿尔比恩”。"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from art import title, title_glyphs  # noqa: E402

SIZE = 960, 640
GOLD = [(0, (74, 40, 6)), (0.35, (168, 104, 16)), (0.6, (236, 178, 48)), (0.8, (255, 236, 140)), (1, (255, 252, 214))]


def noise(shape, cell, rng):
    h, w = shape
    small = rng.random((int(h / cell) + 3, int(w / cell) + 3)).astype(np.float32)
    big = cv2.resize(small, None, fx=cell, fy=cell, interpolation=cv2.INTER_CUBIC)
    return big[int(cell):int(cell) + h, int(cell):int(cell) + w] - 0.5


def spiral(x, y, radius, turns, start, way):
    """从外向内卷的螺旋线。"""
    t = np.linspace(0, 1, 240)
    angle = start + way * t * turns * 2 * np.pi
    r = radius * (1 - t) ** 0.85 + radius * 0.05
    return np.stack([x + r * np.cos(angle), y + r * np.sin(angle)], 1)


def tendril(a, b, bend):
    """两点之间的一条弯藤。"""
    a, b = np.array(a, float), np.array(b, float)
    side = np.array([-(b - a)[1], (b - a)[0]]) * bend
    t = np.linspace(0, 1, 120)[:, None]
    return (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * (a + (b - a) * .25 + side) + 3 * (1 - t) * t ** 2 * (a + (b - a) * .75 + side) + t ** 3 * b


def carving(width, height, rng, scale):
    """石板上凸起的藤蔓和螺旋，值是高度。"""
    out = np.zeros((height, width), np.float32)
    placed = []
    for _ in range(4000):
        r = rng.uniform(26, 62) * scale
        x, y = rng.uniform(0, width), rng.uniform(0, height)
        if all(np.hypot(x - a, y - b) > (r + c) * 1.22 for a, b, c in placed):
            placed.append((x, y, r))
    lines = []
    for x, y, r in placed:
        way, start = rng.choice([-1, 1]), rng.uniform(0, 2 * np.pi)
        lines.append((spiral(x, y, r, rng.uniform(1.6, 2.3), start, way), r * 0.13))
        near = sorted(placed, key=lambda p: np.hypot(p[0] - x, p[1] - y))[1:3]
        for a, b, c in near:
            begin = x + r * np.cos(start), y + r * np.sin(start)
            to = np.arctan2(begin[1] - b, begin[0] - a)
            lines.append((tendril(begin, (a + c * np.cos(to), b + c * np.sin(to)), rng.uniform(-.35, .35)), r * 0.1))
    for points, thick in lines:
        taper = np.linspace(1, .55, len(points) - 1)
        layer = np.zeros_like(out)
        for p, q, t in zip(points[:-1], points[1:], taper):
            cv2.line(layer, tuple(np.round(p * 8).astype(int).tolist()), tuple(np.round(q * 8).astype(int).tolist()), 1.0, max(1, round(thick * t)), cv2.LINE_AA, 3)
        out = np.maximum(out, layer)
    soft = cv2.GaussianBlur(out, (0, 0), 1.6 * scale)
    return soft


def stone(width, height, seed=5, scale=2.0, depth=1.0):
    """灰黑色石面，光从左上来。"""
    rng = np.random.default_rng(seed)
    shape = height, width
    bumps = sum(noise(shape, cell * scale, rng) * cell for cell in (2, 5, 12, 30, 70)) / 24
    ridge = 1 - np.abs(noise(shape, 46 * scale, rng) * 2 + noise(shape, 17 * scale, rng) * .8)
    crack = np.clip((ridge - .955) / .045, 0, 1) * np.clip(noise(shape, 90 * scale, rng) * 3 + .5, 0, 1)
    relief = carving(width, height, rng, scale)
    surface = (bumps * 3.4 + relief * 5.2 * depth - crack * 3) * scale
    gx, gy = cv2.Sobel(surface, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(surface, cv2.CV_32F, 0, 1, ksize=3) / 8
    lit = -(gx + gy) * .7
    tone = 62 + noise(shape, 55 * scale, rng) * 26 + noise(shape, 3 * scale, rng) * 12 + rng.normal(0, 2.2, shape)
    tone = tone + np.where(lit > 0, lit * 62, lit * 44) - crack * 20 + relief * 5
    warm = noise(shape, 80 * scale, rng)[..., None] * np.array([10, 2, -8])
    return np.clip(tone[..., None] * np.array([1.02, 1.0, .96]) + warm, 0, 255).astype(np.float32)


def silhouette(canvas):
    """标题在近黑画布上的外形。"""
    bright = (canvas.max(2) > 22).astype(np.uint8)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    outlines, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    mask = np.zeros(canvas.shape[:2], np.uint8)
    cv2.drawContours(mask, [max(outlines, key=cv2.contourArea)], -1, 255, -1)
    return cv2.erode(mask, np.ones((3, 3), np.uint8))


def emblem(canvas):
    """把标题从画布上抠出来，返回 RGBA。"""
    mask = cv2.GaussianBlur(silhouette(canvas), (0, 0), .8)
    x, y, w, h = cv2.boundingRect(mask)
    return Image.fromarray(np.dstack([canvas, mask])[y:y + h, x:x + w])


def groove(image, box, scale, light=70, dark=150):
    """游戏里那种只有一像素宽的凹槽边线：上、左暗，下、右亮。"""
    x0, y0, x1, y1 = [round(v * scale) for v in box]
    layer = Image.new("RGBA", image.size)
    pen = ImageDraw.Draw(layer)
    w = max(1, round(1.4 * scale))
    pen.line([(x0, y1), (x0, y0), (x1, y0)], (0, 0, 0, dark), w)
    pen.line([(x0, y1), (x1, y1), (x1, y0)], (214, 208, 196, light), w)
    image.alpha_composite(layer)


def backdrop(canvas, font, scale=2):
    width, height = [round(v * scale) for v in SIZE]
    rock = stone(width, height, scale=scale)
    yy, xx = np.mgrid[0:height, 0:width] / scale
    glow = np.exp(-(((xx - 480) / 420) ** 2 + ((yy - 150) / 170) ** 2))
    edge = np.clip(np.minimum.reduce([xx, yy, SIZE[0] - xx, SIZE[1] - yy]) / 60, 0, 1)
    rock *= (.62 + .38 * edge + .22 * glow)[..., None]
    x0, y0, x1, y1 = 110, 300, 850, 568
    inside = (xx > x0) & (xx < x1) & (yy > y0) & (yy < y1)
    rock[inside] *= .42
    image = Image.fromarray(np.clip(rock, 0, 255).astype(np.uint8)).convert("RGBA")

    groove(image, (x0, y0, x1, y1), scale)
    pen = ImageDraw.Draw(image)
    for inset, color in ((0, (24, 14, 4)), (1.5, (196, 138, 34)), (3, (255, 226, 128)), (4.5, (138, 84, 14)), (6, (12, 8, 4))):
        a = inset * scale
        pen.rectangle([a, a, width - 1 - a, height - 1 - a], outline=color, width=round(1.5 * scale))

    logo = emblem(canvas)
    w = round(600 * scale)
    logo = logo.resize((w, round(logo.height * w / logo.width)), Image.LANCZOS)
    at = (width - w) // 2, round(16 * scale)
    shade = Image.new("RGBA", image.size)
    shade.paste((0, 0, 0, 255), (at[0] + 5 * scale, at[1] + 8 * scale), logo.getchannel("A"))
    image.alpha_composite(shade.filter(ImageFilter.GaussianBlur(7 * scale)))
    image.alpha_composite(logo, at)

    # 和游戏里的栏目标题一样，文字两边各一条亮线
    text, face = "简体中文汉化版", ImageFont.truetype(str(font), round(24 * scale))
    pen = ImageDraw.Draw(image)
    half, y = pen.textlength(text, font=face) / 2, 279 * scale
    for shift, color in ((1.6 * scale, (0, 0, 0)), (0, (240, 236, 226))):
        pen.text((width / 2 + shift, y + shift), text, font=face, fill=color, anchor="mm")
        for a, b in ((x0 * scale, width / 2 - half - 12 * scale), (width / 2 + half + 12 * scale, x1 * scale)):
            pen.line([(a + shift, y + shift), (b + shift, y + shift)], color, round(2 * scale))
    return image.convert("RGB")


def ramp(value, stops):
    at = [s[0] for s in stops]
    return np.stack([np.interp(value, at, [s[1][i] for s in stops]) for i in range(3)], -1)


def button(width=172, height=58, scale=3, lit=False):
    """金框、深红底的椭圆按钮，框的两头各有一个小卷。"""
    w, h, s = width * scale, height * scale, scale * 2
    yy, xx = np.mgrid[0:h * 2, 0:w * 2].astype(np.float32)
    cx, cy, rx, ry = w, h, w - 12 * s, h - 9 * s
    # 到椭圆边线的距离：隐函数除以梯度长度
    f = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
    d = f * (f - 1) / np.maximum(np.hypot((xx - cx) / rx ** 2, (yy - cy) / ry ** 2), 1e-4)
    ring = np.clip(1 - (d / (3.4 * s)) ** 2, 0, 1)
    height_map = np.sqrt(ring)
    for sx, sy in ((-1, -1), (1, 1), (-1, 1), (1, -1)):
        r0 = 5.2 * s if sx == sy else 3.4 * s
        px, py = cx + sx * (rx - (8 if sx == sy else 2) * s), cy + sy * (ry * .62)
        dist = np.hypot(xx - px, yy - py)
        ball = np.clip(1 - ((dist - r0 * .62) / (r0 * .42)) ** 2, 0, 1)
        height_map = np.maximum(height_map, np.sqrt(ball))
    gx, gy = cv2.Sobel(height_map, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(height_map, cv2.CV_32F, 0, 1, ksize=3)
    shine = np.clip(.5 - (gx * .6 + gy) * 1.5 * s / 6, 0, 1)
    gold = ramp(shine, GOLD)
    rng = np.random.default_rng(3)
    fire = noise((h * 2, w * 2), 26 * s / 3, rng) + noise((h * 2, w * 2), 9 * s / 3, rng) * .6
    core = np.exp(-(((xx - cx) / (rx * .8)) ** 2 + ((yy - cy * 1.25) / (ry * .8)) ** 2))
    heat = np.clip(core * (.72 if lit else .46) + fire * .34 + .06, 0, 1)
    face = ramp(heat, [(0, (22, 4, 2)), (.35, (92, 16, 4)), (.65, (176, 58, 8)), (1, (244, 156, 40))])
    metal = np.clip(height_map * 3, 0, 1)[..., None]
    color = face * (1 - metal) + gold * metal
    alpha = np.maximum(np.clip(-d / s + .5, 0, 1), metal[..., 0])
    shadow = cv2.GaussianBlur(np.roll(alpha, (3 * s, 2 * s), (0, 1)), (0, 0), 2.2 * s) * .75
    whole = alpha + shadow * (1 - alpha)
    color = color * (alpha / np.maximum(whole, 1e-4))[..., None]
    rgba = np.dstack([color, whole * 255]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgba).resize((w, h), Image.LANCZOS)


def lift(layers, char):
    """单独取出标题里的一个字，连同白色辉光。"""
    shape = title_glyphs.mask(title.SIZE, only=char)
    drawn = title.paint(np.full_like(layers["background"], 225, dtype=np.float32), layers["forest"], shape)
    away = cv2.distanceTransform((shape <= .5).astype(np.uint8), cv2.DIST_L2, 5)
    alpha = np.maximum(shape, np.interp(away, [0, 2, 4, 7, 12], [1, .9, .6, .22, 0]))
    x, y, w, h = cv2.boundingRect((alpha > .02).astype(np.uint8))
    return Image.fromarray(np.dstack([drawn, (alpha * 255).astype(np.uint8)])[y:y + h, x:x + w])


def icon(layers):
    """标题中间那只眼睛，加一个“阿”字。"""
    size = 512
    eye = Image.fromarray(layers["background"]).crop((482, 172, 994, 526)).resize((size, size), Image.LANCZOS)
    big = Image.new("L", (size * 2, size * 2))
    ImageDraw.Draw(big).ellipse([10, 10, size * 2 - 10, size * 2 - 10], fill=255)
    out = Image.new("RGBA", (size, size))
    out.paste(eye, (0, 0), big.resize((size, size), Image.LANCZOS))
    ring = Image.new("RGBA", (size * 2, size * 2))
    for inset, color, w in ((6, (60, 62, 60), 40), (12, (168, 170, 166), 16), (34, (24, 24, 24), 12)):
        ImageDraw.Draw(ring).ellipse([inset, inset, size * 2 - inset, size * 2 - inset], outline=color, width=w)
    out.alpha_composite(ring.resize((size, size), Image.LANCZOS))
    char = lift(layers, "阿")
    h = 486
    char = char.resize((round(char.width * h / char.height), h), Image.LANCZOS)
    out.alpha_composite(char, ((size - char.width) // 2 - 6, 14))
    return out


def canvas(layers):
    return title.paint(layers["background"].astype(np.float32), layers["forest"], layers["shape"])


if __name__ == "__main__":
    parts = dict(np.load(sys.argv[1]))
    out = Path(sys.argv[3])
    backdrop(canvas(parts), sys.argv[2]).save(out / "backdrop.png")
    sheet = Image.new("RGB", (1100, 800), (60, 60, 58))
    for i, on in enumerate((False, True)):
        b = button(lit=on)
        sheet.paste(b, (10 + 530 * i, 10), b)
    e = icon(parts)
    x = 10
    for s in (512, 128, 64, 48, 32, 24, 16):
        small = e.resize((s, s), Image.LANCZOS)
        sheet.paste(small, (x, 230), small)
        x += s + 12
    sheet.save(out / "parts.png")
