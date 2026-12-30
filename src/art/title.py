"""把标题“ALBION”重绘成“阿尔比恩”。

片尾动画第一帧有完整标题，主菜单背景里有八张同一标题的高清特写。这里先把它们拼成一张
高清画布，擦掉英文字母并还原背后的眼睛和树影，再用原字母里的森林纹理画中文字。
"""
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from . import title_glyphs
from .complete import complete

SIZE = WIDTH, HEIGHT = 1360, 760
# PICTURE0.XLD 里八张特写的左上角在画布上的位置
PICTURES = {19: (376, 151), 20: (475, 379), 21: (155, 236), 22: (809, 113),
            23: (780, 317), 24: (961, 195), 25: (520, 230), 26: (782, 317)}
# 片尾第一帧坐标到画布坐标
FRAME = np.array([[4.14596510, -0.00167900219, 14.4556265], [0.000155770409, 3.88557863, -22.5660553], [0, 0, 1]])
CENTRE, SPEED = (180.17, 94.2), 0.000848  # 片尾动画推近的中心和速度
CYCLE = 56  # 每块职务石牌占的帧数


def view(frame):
    """画布到片尾某一帧的变换。"""
    zoom = 1 / (1 - frame * SPEED)
    x, y = CENTRE
    return np.array([[zoom, 0, x * (1 - zoom)], [0, zoom, y * (1 - zoom)], [0, 0, 1]]) @ np.linalg.inv(FRAME)


def shrink(image, transform, size=(320, 200)):
    """按变换取画面，缩小时先做相应的模糊。"""
    scale = transform[0, 0]
    if scale < 1:
        image = cv2.GaussianBlur(image, (0, 0), max(0.1, 0.42 / scale))
    return cv2.warpAffine(image, transform[:2], size, flags=cv2.INTER_LINEAR if scale < 1 else cv2.INTER_CUBIC)


def mosaic(pictures, credits):
    """拼出高清原标题。特写没有覆盖的地方由片尾多帧叠加得到。"""
    canvas = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    known = np.zeros((HEIGHT, WIDTH), np.uint8)
    for number in (25, 19, 21, 23, 22, 24, 20):
        x, y = PICTURES[number]
        canvas[y:y + 190, x:x + 358] = pictures[number][:190, :358]
        known[y:y + 190, x:x + 358] = 1
    total, weight = np.zeros((HEIGHT, WIDTH, 3)), np.zeros((HEIGHT, WIDTH, 1))
    inside = np.zeros((200, 320), np.float32)
    inside[11:189, 2:318] = 1
    for frame in range(700):
        if 2 < frame % CYCLE < 50:  # 有石牌
            continue
        transform = view(frame)
        image = credits.palettes[frame][credits.frames[frame]].astype(np.float32)
        flags = cv2.WARP_INVERSE_MAP
        part = cv2.warpAffine(image, transform[:2], SIZE, flags=cv2.INTER_CUBIC | flags)
        mask = cv2.warpAffine(inside, transform[:2], SIZE, flags=cv2.INTER_LINEAR | flags) > 0.999
        share = mask[..., None] * (transform[0, 0] * FRAME[0, 0]) ** 8
        total += part * share
        weight += share
    stacked = np.clip(total / np.maximum(weight, 1e-9), 0, 255)
    stacked = np.clip(stacked + 0.6 * (stacked - cv2.GaussianBlur(stacked, (0, 0), 2)), 0, 255)
    first = cv2.warpAffine(credits.palettes[0][credits.frames[0]], FRAME[:2], SIZE, flags=cv2.INTER_CUBIC)
    stacked = np.where(weight > 0, stacked, first)
    blend = cv2.GaussianBlur(cv2.erode(known, np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 1.5) * known
    return (canvas * blend[..., None] + stacked * (1 - blend[..., None])).clip(0, 255).astype(np.uint8)


def _polygon(*points):
    mask = np.zeros((HEIGHT, WIDTH), np.uint8)
    cv2.fillPoly(mask, [np.array(points, np.int32)], 1)
    return mask > 0


def _large(mask, count):
    total, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return np.isin(labels, [i for i in range(1, total) if stats[i, 4] > count])


# 字母之间露出来的树影和瞳孔，保留原画
KEPT = [
    [(566, 260), (612, 260), (618, 271), (645, 271), (649, 310), (649, 375), (630, 383), (600, 390), (594, 423), (566, 425)],
    [(692, 320), (715, 345), (730, 375), (736, 400), (730, 422), (692, 422)],
    [(754, 315), (786, 285), (787, 410), (782, 422), (778, 380), (770, 350), (750, 325)],
    [(822, 285), (838, 300), (838, 401), (823, 401)],
    [(878, 280), (905, 305), (926, 360), (925, 395), (905, 425), (890, 423), (880, 395)],
    [(680, 258), (705, 265), (723, 280), (722, 300), (700, 306), (688, 300)],
]


def letters(image):
    """原标题字母所在的像素。中间那圈藤蔓不算字母。"""
    r, g, b = np.moveaxis(image.astype(int), 2, 0)
    y, x = np.indices(r.shape)
    low, total = np.minimum(np.minimum(r, g), b), r + g + b
    iris = ((x - 737) / 246) ** 2 + ((y - 349) / 166) ** 2 < 1
    grey = (low > 125) & (np.maximum(r, b) - np.minimum(g, r) < 45) & (y > 255)
    inner = iris & (y > 232) & (y < 462) & (
        ((g > b + 8) & (r > 60)) | ((g > b + 25) & (r > 40)) | ((r > b) & (total < 330) & (r > 22)) | grey)
    a = _polygon((195, 640), (290, 600), (320, 470), (470, 480), (505, 440), (478, 330), (492, 262), (520, 232),
                 (380, 225), (270, 290), (270, 330), (200, 500))
    n = _polygon((1046, 250), (1046, 445), (1146, 446), (1146, 300), (1262, 296), (1262, 232), (1046, 222))
    outer = (a | n) & ((g > r + 2) | (low > 190) | (total < 190))
    inner = _large(inner, 60)
    for points in KEPT:
        inner &= ~_polygon(*points)
    return inner | _large(outer, 60)


def _forest(image, mask):
    """字母内部可以取作纹理的部分，去掉白边、高光和混进来的背景。"""
    r, g, b = np.moveaxis(image.astype(int), 2, 0)
    whole = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    inside = cv2.erode(whole, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))) > 0
    inside[440:] = False
    wrong = ((b > g + 4) & (b > r + 4)) | (np.minimum(np.minimum(r, g), b) > 140) | ((r > g + 18) & (r > 84))
    wrong = cv2.morphologyEx(wrong.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return inside & ~(cv2.dilate(wrong, np.ones((5, 5), np.uint8)) > 0)


def _run(job):
    box, arguments, options = job
    return box, complete(*arguments, **options)


def _jobs(image, mask, shape):
    y, x = np.indices(mask.shape)
    hole = cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))) > 0
    iris = ((x - 737) / 256) ** 2 + ((y - 349) / 176) ** 2 < 1
    behind, texture = [], []
    for box, area, source, drift in (
            (np.s_[165:535, 470:1005], iris, iris, 40),
            (np.s_[140:650, 30:560], ~iris, ~iris & (x < 520), 30),
            (np.s_[150:470, 1020:1330], ~iris, (x > 1040) & (y > 165), 24)):
        behind.append(((box, (hole & area)[box]), (image[box], (hole & area)[box], (source & ~hole)[box]), {"drift": drift}))
    forest = _forest(image, mask)
    need = cv2.dilate((shape > 0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    for left, right in ((190, 520), (520, 760), (760, 1000), (1000, 1262)):
        first, last = max(190, left - 170), min(1262, right + 170)
        part = np.zeros_like(need)
        part[:, left:right] = need[:, left:right]
        near = cv2.dilate(part.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
        box = np.s_[215:460, first:last]
        texture.append(((left, right, first), (image[box], (near & ~forest)[box], forest[box]),
                        {"drift": 16, "levels": 3, "rounds": 3}))
    return behind, texture


def _leg(texture, shape):
    """“阿”的长脚超出了取样范围，用左竖上段的纹理按笔宽接下去。"""
    for y in range(440, 656):
        found = np.flatnonzero(shape[y, :360] > 0)
        if not len(found):
            continue
        step = (y - 440) % 120
        row = 439 - step if step < 60 else 320 + step
        middle, half = np.interp(y, [440, 480, 560, 610], [294, 282, 256, 242]), np.interp(y, [440, 480, 560, 620], [17, 18, 23, 30])
        source = np.interp(row, [380, 400, 440], [309, 306, 294])
        x = np.arange(found[0] - 2, found[-1] + 3)
        column = np.clip(source + (x - middle) / half * 15.5, source - 15, source + 15).astype(np.float32)[None]
        texture[y, x] = cv2.remap(texture[row:row + 1], column, np.zeros_like(column), cv2.INTER_LINEAR)[0]


def paint(background, texture, shape, zoom=1):
    """给字上纹理、立体明暗和白色辉光，并补上眼睛左缘原来被字母挡住的亮边。三张图都已放大 zoom 倍。"""
    solid = (shape > 0.5).astype(np.uint8)
    depth = cv2.distanceTransform(solid, cv2.DIST_L2, 5) / zoom
    away = cv2.distanceTransform(1 - solid, cv2.DIST_L2, 5) / zoom
    y, x = np.indices(shape.shape).astype(np.float32) / zoom
    rim = (np.sqrt(((x - 737) / 258) ** 2 + ((y - 349) / 178) ** 2) - 1) * 215
    shine = (np.exp(-(rim / 3.5) ** 2) * 0.85 + np.where(rim < 0, np.exp(-np.abs(rim) / 9) * 0.35, 0)
             + np.where(rim > 0, np.exp(-np.abs(rim) / 5) * 0.4, 0)).clip(0, 1)
    shine = np.where((x < 560) & (y > 225) & (y < 455), shine, 0).astype(np.float32)
    shine = cv2.GaussianBlur(shine, (0, 0), 1.2 * zoom)[..., None]
    out = background * (1 - shine) + shine * np.array([225, 235, 245])
    glow = np.interp(away, [0, 1, 2, 3, 4, 5, 6, 8, 10, 13], [1, 0.95, 0.85, 0.7, 0.55, 0.4, 0.29, 0.15, 0.06, 0])[..., None]
    out = out * (1 - glow) + glow * np.array([240, 242, 240])

    slope = cv2.GaussianBlur(depth, (0, 0), 2.5 * zoom) * zoom
    dx, dy = cv2.Sobel(slope, cv2.CV_32F, 1, 0), cv2.Sobel(slope, cv2.CV_32F, 0, 1)
    light = (dx * 0.92 + dy * 0.38) / (np.sqrt(dx ** 2 + dy ** 2) + 1e-3)  # 光从左上来
    reach = round(12 * zoom) * 2 + 1
    width = np.clip(cv2.dilate(depth, np.ones((reach, reach))) / 14, 0.55, 1)
    face = texture.astype(np.float32)
    face *= (1 - np.clip(-light, 0, 1) * np.interp(depth, [0, 3, 7, 12], [0.82, 0.6, 0.25, 0]))[..., None]
    face *= np.interp(depth, [0, 1.5, 3], [0.7, 0.9, 1])[..., None]
    sheen = (np.clip(light, 0, 1) ** 1.5 * np.exp(-((depth - 4.5 * width) / (2 * width)) ** 2))[..., None] * 0.55
    face = face * (1 - sheen) + sheen * np.array([225, 225, 215])
    return (out * (1 - shape[..., None]) + face * shape[..., None]).clip(0, 255).astype(np.uint8)


def layers(pictures, credits):
    """返回（原标题画布，擦掉字母的画布，字里的森林纹理，中文字形）。pictures 是 {编号: RGB 图}，credits 是片尾视频。"""
    old = mosaic(pictures, credits)
    shape = title_glyphs.mask(SIZE)
    behind, texture = _jobs(old, letters(old), shape)
    background, forest = old.copy(), np.zeros_like(old)
    with ProcessPoolExecutor(7) as pool:
        filled, grown = pool.map(_run, behind), pool.map(_run, texture)
        for (box, area), image in filled:
            background[box][area] = image[area]
        for (left, right, first), image in grown:
            forest[215:460, left:right] = image[:, left - first:right - first]
    _leg(forest, shape)
    return old, background, forest, shape


def draw(pictures, credits):
    """返回（原标题画布，中文标题画布）。"""
    old, background, forest, shape = layers(pictures, credits)
    return old, paint(background.astype(np.float32), forest, shape)


def nearest(colors, palette, allowed=None):
    """每个颜色在调色板里最接近的编号。allowed 限定可用的编号。"""
    allowed = np.arange(len(palette)) if allowed is None else allowed
    table = palette[allowed].astype(np.float32)
    colors = colors.reshape(-1, 3).astype(np.float32)
    distance = (colors ** 2).sum(1)[:, None] - 2 * colors @ table.T + (table ** 2).sum(1)[None]
    return allowed[distance.argmin(1)].astype(np.uint8)


def picture(index, palette, number, old, new):
    """重绘一张菜单背景特写，只改与原标题不同的像素，颜色限于原图用过的编号。"""
    x, y = PICTURES[number]
    box = np.s_[y:y + index.shape[0], x:x + index.shape[1]]
    changed = np.abs(new[box].astype(int) - old[box]).sum(2) > 24
    out = index.copy()
    out[changed] = nearest(new[box][changed], palette, np.unique(index))
    return out
