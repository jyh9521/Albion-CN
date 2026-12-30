"""画汉化发布图：石刻背景上放高清重绘的标题，下面一行“简体中文汉化版”。

用法：python tools/draw_cover.py --title <title_layers.py 生成的文件> --font <思源黑体可变字体> --out <目录>
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import draw_installer  # noqa: E402
from art import title, title_glyphs  # noqa: E402

TEXT = "简体中文汉化版"


def enlarge(image, zoom):
    """原图只有 256 色，有抖动点。先抹平抖动再放大，最后把边缘收紧。"""
    smooth = cv2.fastNlMeansDenoisingColored(image, None, 5, 9, 3, 11)
    smooth = cv2.addWeighted(smooth, .8, image, .2, 0)
    size = round(image.shape[1] * zoom), round(image.shape[0] * zoom)
    big = cv2.resize(smooth, size, interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
    for sigma, amount in ((1.1 * zoom, .55), (.5 * zoom, .7)):
        big = np.clip(big + amount * (big - cv2.GaussianBlur(big, (0, 0), sigma)), 0, 255)
    return big


def emblem(layers, zoom):
    """字形是矢量笔画，直接按放大后的尺寸重画，不是把小图拉大。"""
    shape = title_glyphs.mask(title.SIZE, zoom)
    drawn = title.paint(enlarge(layers["background"], zoom), enlarge(layers["forest"], zoom), shape, zoom)
    small = draw_installer.canvas(layers)
    mask = draw_installer.silhouette(small)
    big = cv2.GaussianBlur(cv2.resize(mask, shape.shape[::-1], interpolation=cv2.INTER_CUBIC), (0, 0), zoom * .9).astype(np.float32)
    big = np.clip((big - 128) * 1.6 + 118, 0, 255).astype(np.uint8)
    x, y, w, h = cv2.boundingRect((big > 8).astype(np.uint8))
    return Image.fromarray(np.dstack([drawn, big])[y:y + h, x:x + w])


def subtitle(image, font, middle, size, step):
    """金属字：上亮下暗的金色，黑色描边和投影。"""
    face = ImageFont.truetype(str(font), size)
    face.set_variation_by_axes([900])
    width, height = image.size
    left = width / 2 - step * (len(TEXT) - 1) / 2
    letters, edge = Image.new("L", image.size), Image.new("L", image.size)
    for i, char in enumerate(TEXT):
        at = left + step * i, middle
        ImageDraw.Draw(letters).text(at, char, font=face, fill=255, anchor="mm")
        ImageDraw.Draw(edge).text(at, char, font=face, fill=255, anchor="mm", stroke_width=round(size * .05), stroke_fill=255)
    image.paste((0, 0, 0), (0, round(size * .05)), edge.filter(ImageFilter.GaussianBlur(size * .09)))
    image.paste((18, 10, 3), (0, 0), edge)
    solid = np.asarray(letters)
    depth = cv2.GaussianBlur(np.minimum(cv2.distanceTransform((solid > 127).astype(np.uint8), cv2.DIST_L2, 5), size * .045), (0, 0), size * .008)
    slope = -(cv2.Sobel(depth, cv2.CV_32F, 1, 0) * .5 + cv2.Sobel(depth, cv2.CV_32F, 0, 1)) / 8
    fall = np.clip((np.arange(height) - (middle - size * .46)) / (size * .92), 0, 1)[:, None]
    tone = np.clip(.86 - .3 * fall - slope * .55 * -1, 0, 1)
    gold = draw_installer.ramp(tone, draw_installer.GOLD).clip(0, 255).astype(np.uint8)
    image.paste(Image.fromarray(gold), (0, 0), letters)


def cover(logo, font, size, wide, top, text_at, text_size, step):
    width, height = size
    rock = draw_installer.stone(width, height, seed=11, scale=4.4, depth=1.1)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    far = np.hypot((xx - width / 2) / (width * .62), (yy - height * .42) / (height * .72))
    rock *= np.clip(1.28 - far * .95, .16, 1.2)[..., None]
    halo = np.exp(-(((xx - width / 2) / (width * .36)) ** 2 + ((yy - height * .4) / (height * .3)) ** 2))[..., None]
    rock = rock * (1 - .12 * halo) + halo * np.array([26, 50, 54]) * .55
    image = Image.fromarray(rock.clip(0, 255).astype(np.uint8)).convert("RGBA")
    logo = logo.resize((wide, round(logo.height * wide / logo.width)), Image.LANCZOS)
    at = (width - wide) // 2, top
    shade = Image.new("RGBA", image.size)
    shade.paste((0, 0, 0, 255), (at[0] + 22, at[1] + 40), logo.getchannel("A"))
    image.alpha_composite(shade.filter(ImageFilter.GaussianBlur(34)))
    image.alpha_composite(logo, at)
    image = image.convert("RGB")
    subtitle(image, font, text_at, text_size, step)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--title", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    logo = emblem(dict(np.load(args.title)), 2.6)
    for name, *layout in (("16比9", (3840, 2160), 3380, 150, 1830, 280, 385), ("4比3", (2880, 2160), 2680, 330, 1720, 250, 335)):
        cover(logo, args.font, *layout).save(args.out / f"阿尔比恩-汉化发布图-{name}.jpg", quality=95, subsampling=0)


if __name__ == "__main__":
    main()
