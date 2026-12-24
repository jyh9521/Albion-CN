"""片头：标题在红光中出现、被水球裹住移出画面的一段，把标题换成中文。

光效叠在标题上。先在每一帧测出标题透过光效后还剩多少对比度，再按同样的比例
换上新标题，光效本身不动。
"""
import cv2
import numpy as np

from . import title

SIZE = 320, 180
FIRST, MOVE, LAST = 78, 228, 282
CLEAN = range(134, 143)  # 标题上没有光效的帧
# 画布到静止标题的变换
PLACE = np.array([[0.15866022, -0.00015633, 52.529354], [0.0000250154, 0.19388185, 29.695631], [0, 0, 1]])
# 移动段标题的左、上、下、右四点（第一行是静止时的位置），由逐帧对位的结果平滑得到
PATH = [
    (228, 60.0, 103.0, 161.0, 55.0, 161.0, 150.0, 262.0, 103.0),
    (232, 61.9, 102.9, 162.5, 55.0, 162.4, 149.8, 263.4, 103.0),
    (236, 67.1, 102.6, 165.9, 55.5, 165.8, 148.8, 265.1, 102.7),
    (240, 74.6, 102.2, 171.0, 56.1, 171.0, 147.5, 268.9, 102.6),
    (244, 84.0, 101.6, 177.9, 56.6, 178.1, 146.2, 274.9, 102.4),
    (248, 95.0, 101.1, 186.3, 57.2, 186.6, 144.8, 282.2, 102.1),
    (252, 107.4, 100.7, 196.1, 57.9, 196.3, 143.5, 290.7, 101.5),
    (256, 120.8, 100.4, 207.4, 58.5, 207.5, 142.3, 301.8, 101.0),
    (260, 135.0, 100.0, 220.6, 58.6, 220.6, 141.9, 317.0, 101.0),
    (264, 150.3, 99.6, 236.9, 58.0, 237.0, 142.3, 338.0, 101.4),
    (266, 158.7, 99.4, 246.9, 57.2, 247.2, 143.1, 352.2, 101.7),
    (268, 167.9, 99.4, 259.0, 56.0, 259.4, 144.3, 370.7, 102.0),
    (270, 178.1, 99.5, 274.0, 54.3, 274.6, 146.4, 395.5, 102.4),
    (272, 189.9, 99.8, 292.8, 51.8, 293.5, 149.5, 429.2, 103.0),
    (274, 203.5, 100.1, 316.4, 48.4, 317.4, 154.1, 474.2, 103.9),
    (276, 219.2, 100.5, 345.6, 43.9, 347.0, 160.4, 531.1, 105.4),
    (278, 237.2, 100.9, 380.6, 38.5, 382.4, 168.3, 596.8, 107.8),
    (280, 257.4, 101.3, 420.8, 32.8, 422.7, 177.2, 663.0, 111.5),
    (281, 268.3, 101.6, 442.7, 29.8, 444.7, 182.0, 695.6, 113.8),
]


def _curve(frame):
    """过 PATH 各点的平滑曲线。"""
    keys = np.array(PATH, float)
    slope = np.gradient(keys[:, 1:], keys[:, 0], axis=0)
    slope[0] = 0
    at = int(np.clip(np.searchsorted(keys[:, 0], frame, "right") - 1, 0, len(keys) - 2))
    span = keys[at + 1, 0] - keys[at, 0]
    t = (frame - keys[at, 0]) / span
    return ((1 + 2 * t) * (1 - t) ** 2 * keys[at, 1:] + t * (1 - t) ** 2 * span * slope[at]
            + t * t * (3 - 2 * t) * keys[at + 1, 1:] + t * t * (t - 1) * span * slope[at + 1])


def _move(frame):
    """静止位置到这一帧的透视变换。"""
    if frame <= MOVE:
        return np.eye(3)
    start, now = np.array(PATH[0][1:], np.float32), _curve(frame).astype(np.float32)
    return cv2.getPerspectiveTransform(start.reshape(4, 2), now.reshape(4, 2)).astype(float)


def _place(image, move):
    """把画布图像放到帧里。先按静止大小的两倍取样，再做透视。"""
    double = np.diag([2.0, 2.0, 1.0])
    large = title.shrink(image, double @ PLACE, (SIZE[0] * 2, SIZE[1] * 2)).astype(np.float32)
    if (move != np.eye(3)).any():
        return cv2.warpPerspective(cv2.GaussianBlur(large, (0, 0), 0.8), move @ np.linalg.inv(double), SIZE)
    return title.shrink(image, PLACE, SIZE).astype(np.float32)


def _blur(image, sigma=4):
    return cv2.GaussianBlur(image, (0, 0), sigma)


def _through(frame, clean, mask):
    """逐点估计标题透过光效的比例：frame 对 clean 的局部回归斜率。"""
    share = mask[..., None].astype(np.float32)
    weight = _blur(np.repeat(share, 3, 2)) + 1e-4
    a, b = _blur(clean * share) / weight, _blur(frame * share) / weight
    spread = _blur(clean * clean * share) / weight - a * a
    joint = _blur(clean * frame * share) / weight - a * b
    return np.clip(joint / (spread + 4), 0, 1)


def rebuild(video, old, new):
    frames, palettes = video.frames, video.palettes
    clean = np.mean([palettes[i][frames[i]].astype(np.float32) for i in CLEAN], 0)
    solid = (old.astype(int).sum(2) > 60).astype(np.float32)
    whole = _place(solid, np.eye(3)) > 0.5
    before, after = [_place(image, np.eye(3)) for image in (old, new)]
    # 片头的标题比片尾略亮，按静止帧校正
    gain = np.array([np.polyfit(before[whole][:, c], clean[whole][:, c], 1) for c in range(3)])
    change = (np.abs(new.astype(int) - old).sum(2) > 24).astype(np.uint8)
    change = cv2.dilate(change, np.ones((9, 9), np.uint8)).astype(np.float32)
    for i in range(FIRST, LAST):
        colors = palettes[i][frames[i]].astype(np.float32)
        move = _move(i)
        inside = _place(change, move) > 0.1
        if not inside.any():
            continue
        shown = _place(new, move) * gain[:, 0] + gain[:, 1]
        if i <= MOVE:
            hidden = clean
            through = _through(colors, clean, whole)
        else:
            hidden = _place(old, move) * gain[:, 0] + gain[:, 1]
            through = _through(colors, hidden, _place(solid, move) > 0.5)
        colors += through * (np.clip(shown, 0, 255) - np.clip(hidden, 0, 255))
        frames[i][inside] = title.nearest(np.clip(colors[inside], 0, 255), palettes[i])
