"""读写 PBM 格式的 LBM 图片。只替换画面，调色板和其他区块原样保留。"""
import struct

import numpy as np


def _chunks(data):
    at = 12
    while at + 8 <= len(data):
        size = struct.unpack_from(">I", data, at + 4)[0]
        yield data[at:at + 4], data[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)


def read(data):
    """返回（索引图，调色板）。"""
    if data[:4] != b"FORM" or data[8:12] != b"PBM ":
        raise ValueError("不是 PBM 图片")
    parts = dict(_chunks(data))
    width, height = struct.unpack_from(">2H", parts[b"BMHD"])
    body, out, at = parts[b"BODY"], bytearray(), 0
    size = (width + 1 & ~1) * height
    while len(out) < size:
        code = body[at]
        if code < 128:
            out += body[at + 1:at + 2 + code]
            at += 2 + code
        else:
            out += body[at + 1:at + 2] * (257 - code)
            at += 2
    image = np.frombuffer(bytes(out[:size]), np.uint8).reshape(height, -1)[:, :width]
    return image.copy(), np.frombuffer(parts[b"CMAP"], np.uint8).reshape(-1, 3).copy()


def _pack(row):
    out, at = bytearray(), 0
    while at < len(row):
        run = 1
        while run < 128 and at + run < len(row) and row[at + run] == row[at]:
            run += 1
        if run > 2:
            out += bytes((257 - run, row[at]))
            at += run
            continue
        end = at
        while end < len(row) and end - at < 128 and not row[end:end + 3] == row[end:end + 1] * 3:
            end += 1
        out.append(end - at - 1)
        out += row[at:end]
        at = end
    return bytes(out)


def write(original, image):
    if image.shape != read(original)[0].shape:
        raise ValueError("图片尺寸变了")
    if image.shape[1] & 1:
        image = np.pad(image, ((0, 0), (0, 1)))
    out = b""
    for name, body in _chunks(original):
        if name == b"BODY":
            body = b"".join(_pack(row.tobytes()) for row in image)
        out += name + struct.pack(">I", len(body)) + body + b"\0" * (len(body) & 1)
    return b"FORM" + struct.pack(">I", len(out) + 4) + b"PBM " + out
