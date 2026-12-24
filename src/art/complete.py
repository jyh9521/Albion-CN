"""用画面里已有的纹理补全被擦掉的区域。

由粗到细反复做两件事：给缺口里的每个小块在完好区域找最像的小块，再用找到的小块投票出颜色。
"""
import cv2
import numpy as np

HALF = 3


def _gather(image, y, x):
    size = 2 * HALF + 1
    step = np.arange(size)
    return image[(y[:, None, None] + step[None, :, None] - HALF), (x[:, None, None] + step[None, None, :] - HALF)]


def _solve(image, hole, source, drift, rounds, rng, field):
    height, width = hole.shape
    grown = cv2.dilate(hole.astype(np.uint8), np.ones((2 * HALF + 1,) * 2, np.uint8)) > 0
    for area in (grown, source):
        area[:HALF] = area[-HALF:] = False
        area[:, :HALF] = area[:, -HALF:] = False
    ty, tx = np.nonzero(grown)
    sy, sx = np.nonzero(source)
    index = np.full(hole.shape, -1)
    index[ty, tx] = np.arange(len(ty))
    rows = [np.flatnonzero(sy == y) for y in range(height)]
    usable = np.array([len(row) > 0 for row in rows])
    lines = np.flatnonzero(usable)

    def random(y):
        """在允许的上下偏移内随机取一个完好位置。"""
        if drift is None:
            pick = rng.integers(0, len(sy), len(y))
            return sy[pick], sx[pick]
        want = np.clip(y + rng.integers(-drift, drift + 1, len(y)), 0, height - 1)
        near = lines[np.clip(np.searchsorted(lines, want), 0, len(lines) - 1)]
        out = np.empty(len(y), int)
        for line in np.unique(near):
            mask = near == line
            out[mask] = rng.choice(rows[line], mask.sum())
        return sy[out], sx[out]

    if field is None:
        my, mx = random(ty)
    else:
        my, mx = np.clip(field[0][ty, tx], 0, height - 1), np.clip(field[1][ty, tx], 0, width - 1)
        bad = ~source[my, mx]
        ry, rx = random(ty)
        my, mx = np.where(bad, ry, my), np.where(bad, rx, mx)

    for step in range(rounds):
        target = _gather(image, ty, tx)

        def cost(y, x):
            return ((_gather(image, y, x) - target) ** 2).sum((1, 2, 3))

        best = cost(my, mx)

        def offer(y, x):
            nonlocal best, my, mx
            ok = (y >= 0) & (y < height) & (x >= 0) & (x < width)
            ok[ok] = source[y[ok], x[ok]]
            if drift is not None:
                ok &= np.abs(y - ty) <= drift * 2
            y, x = np.where(ok, y, my), np.where(ok, x, mx)
            value = cost(y, x)
            better = value < best
            my, mx, best = np.where(better, y, my), np.where(better, x, mx), np.where(better, value, best)

        for sweep in range(3):
            for jump in (4, 1):
                for dy, dx in ((0, jump), (jump, 0), (0, -jump), (-jump, 0)):
                    ny, nx = np.clip(ty + dy, 0, height - 1), np.clip(tx + dx, 0, width - 1)
                    other = index[ny, nx]
                    ok = other >= 0
                    offer(np.where(ok, my[other] - dy, my), np.where(ok, mx[other] - dx, mx))
            radius = 32 >> sweep
            offer(my + rng.integers(-radius, radius + 1, len(my)), mx + rng.integers(-radius, radius + 1, len(mx)))
            offer(*random(ty))
        weight = np.exp(-best / (np.percentile(best, 75) * 2 + 1e-6)) + 1e-6
        total = np.zeros((height, width, 3))
        norm = np.zeros((height, width))
        patches = _gather(image, my, mx)
        span = 1 if step == rounds - 1 else HALF  # 最后一轮只用中心附近的像素投票，保持清晰
        for dy in range(-span, span + 1):
            for dx in range(-span, span + 1):
                np.add.at(total, (ty + dy, tx + dx), patches[:, dy + HALF, dx + HALF] * weight[:, None])
                np.add.at(norm, (ty + dy, tx + dx), weight)
        mask = hole & (norm > 0)
        image[mask] = total[mask] / norm[mask][:, None]
    fy, fx = np.zeros(hole.shape, int), np.zeros(hole.shape, int)
    fy[ty, tx], fx[ty, tx] = my, mx
    return image, (fy, fx)


def complete(image, hole, source, drift=None, levels=4, rounds=5, seed=1995):
    """hole 是要补的区域，source 是可以取样的区域，drift 限制取样位置的上下偏移。"""
    rng = np.random.default_rng(seed)
    image = image.astype(np.float32)
    source = source & ~(cv2.dilate(hole.astype(np.uint8), np.ones((2 * HALF + 1,) * 2, np.uint8)) > 0)
    current, field = None, None
    for level in range(levels - 1, -1, -1):
        scale = 1 << level
        size = image.shape[1] // scale, image.shape[0] // scale
        known = cv2.resize((~hole).astype(np.float32), size, interpolation=cv2.INTER_AREA)
        small = cv2.resize(image * (~hole)[..., None], size, interpolation=cv2.INTER_AREA)
        small /= np.maximum(known, 1e-3)[..., None]
        gap = known < 0.5
        fine = cv2.resize(source.astype(np.float32), size, interpolation=cv2.INTER_AREA) > 0.99
        if current is None:
            current = cv2.inpaint(small.clip(0, 255).astype(np.uint8), gap.astype(np.uint8), 3, cv2.INPAINT_TELEA).astype(np.float32)
        else:
            current = cv2.resize(current, size, interpolation=cv2.INTER_LINEAR)
            field = [cv2.resize(part.astype(np.float32), size, interpolation=cv2.INTER_NEAREST) for part in field]
            field = [part.astype(int) * 2 + np.indices(gap.shape)[axis] % 2 for axis, part in enumerate(field)]
        current[~gap] = small[~gap]
        current, field = _solve(current, gap, fine, None if drift is None else max(2, drift // scale),
                                rounds + level * 2, rng, field)
    current[~hole] = image[~hole]
    return current.clip(0, 255).astype(np.uint8)
