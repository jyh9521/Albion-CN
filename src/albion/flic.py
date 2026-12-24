"""读写游戏的 FLC 动画。读出每帧的调色板索引图和调色板，写回时只存变化。"""
import struct

import numpy as np

HEADER = 128
FLC, FRAME = 0xAF12, 0xF1FA
COLOR256, SS2, COLOR64, LC, BLACK, BRUN, COPY = 4, 7, 11, 12, 13, 15, 16


def _palette(data, palette, shift):
    packets, at, index = struct.unpack_from("<H", data)[0], 2, 0
    for _ in range(packets):
        index += data[at]
        count = data[at + 1] or 256
        values = np.frombuffer(data, np.uint8, count * 3, at + 2).reshape(count, 3)
        palette[index:index + count] = values << shift
        index += count
        at += 2 + count * 3


def _brun(data, image):
    at = 0
    for row in image:
        at += 1
        x = 0
        while x < len(row):
            n = data[at]
            if n < 128:
                row[x:x + n] = data[at + 1]
                at += 2
            else:
                n = 256 - n
                row[x:x + n] = np.frombuffer(data, np.uint8, n, at + 1)
                at += 1 + n
            x += n


def _lc(data, image):
    y, lines = struct.unpack_from("<HH", data)
    at = 4
    for row in image[y:y + lines]:
        packets = data[at]
        at += 1
        x = 0
        for _ in range(packets):
            x += data[at]
            n = data[at + 1]
            if n < 128:
                row[x:x + n] = np.frombuffer(data, np.uint8, n, at + 2)
                at += 2 + n
            else:
                n = 256 - n
                row[x:x + n] = data[at + 2]
                at += 3
            x += n


def _ss2(data, image):
    lines = struct.unpack_from("<H", data)[0]
    at, y = 2, 0
    for _ in range(lines):
        while True:
            word = struct.unpack_from("<H", data, at)[0]
            at += 2
            if word >= 0xC000:
                y += 0x10000 - word
            elif word >= 0x8000:
                image[y, -1] = word & 0xFF
            else:
                break
        x = 0
        for _ in range(word):
            x += data[at]
            n = data[at + 1]
            if n < 128:
                image[y, x:x + n * 2] = np.frombuffer(data, np.uint8, n * 2, at + 2)
                at += 2 + n * 2
            else:
                n = 256 - n
                image[y, x:x + n * 2:2] = data[at + 2]
                image[y, x + 1:x + n * 2:2] = data[at + 3]
                at += 4
            x += n * 2
        y += 1


def read(data):
    """返回 [(索引图, 调色板)]，末尾的循环帧也在内。"""
    size, magic, _, width, height = struct.unpack_from("<IHHHH", data)
    if magic != FLC or size != len(data):
        raise ValueError("不是 FLC 动画")
    image = np.zeros((height, width), np.uint8)
    palette = np.zeros((256, 3), np.uint8)
    at, frames = HEADER, []
    while at < len(data):
        length, magic, chunks = struct.unpack_from("<IHH", data, at)
        if magic == FRAME:
            sub = at + 16
            for _ in range(chunks):
                n, kind = struct.unpack_from("<IH", data, sub)
                body = data[sub + 6:sub + n]
                if kind in (COLOR256, COLOR64):
                    _palette(body, palette, 2 if kind == COLOR64 else 0)
                elif kind == BLACK:
                    image[:] = 0
                elif kind == COPY:
                    image[:] = np.frombuffer(body, np.uint8, width * height).reshape(height, width)
                elif kind in (BRUN, LC, SS2):
                    {BRUN: _brun, LC: _lc, SS2: _ss2}[kind](body, image)
                sub += n
            frames.append((image.copy(), palette.copy()))
        at += length
    return frames


def _pack_brun(image):
    out = bytearray()
    for row in image:
        row, packets, x = bytes(row), bytearray(), 0
        while x < len(row):
            n = 1
            while x + n < len(row) and n < 127 and row[x + n] == row[x]:
                n += 1
            if n >= 3:
                packets += bytes([n, row[x]])
            else:
                n = 1
                while x + n < len(row) and n < 127 and row[x + n:x + n + 3] != row[x + n:x + n + 1] * 3:
                    n += 1
                packets += bytes([256 - n]) + row[x:x + n]
            x += n
        out += b"\0" + packets
    return bytes(out)


def _chunk(kind, body):
    body += b"\0" * (len(body) & 1)
    return struct.pack("<IH", 6 + len(body), kind) + body


def _pack_ss2(image, last):
    """只写与上一帧不同的行，行内按双字节分段。"""
    out, lines, skip = bytearray(), 0, 0
    for row, old in zip(image, last):
        if (row == old).all():
            skip += 1
            continue
        if skip:
            out += struct.pack("<H", 0x10000 - skip)
            skip = 0
        words = [bytes(row[i:i + 2]) for i in range(0, len(row), 2)]
        same = [words[i] == bytes(old[i * 2:i * 2 + 2]) for i in range(len(words))]
        packets, count, x, gap = bytearray(), 0, 0, 0
        while x < len(words):
            if same[x]:
                gap += 1
                x += 1
                continue
            while gap > 127:
                packets += bytes([254, 0])
                count += 1
                gap -= 127
            n = 1
            while x + n < len(words) and n < 127 and words[x + n] == words[x]:
                n += 1
            if n >= 3:
                packets += bytes([gap * 2, 256 - n]) + words[x]
            else:
                n = 1
                while (x + n < len(words) and n < 127 and not all(same[x + n:x + n + 2])
                       and words[x + n:x + n + 3] != [words[x + n]] * 3):
                    n += 1
                packets += bytes([gap * 2, n]) + b"".join(words[x:x + n])
            count += 1
            gap = 0
            x += n
        out += struct.pack("<H", count) + packets
        lines += 1
    return struct.pack("<H", lines) + bytes(out)


def write(original, frames):
    """沿用原文件头写回。frames 的数量必须与原文件相同。"""
    out, last = bytearray(original[:HEADER]), None
    starts = []
    for image, palette in frames:
        chunks = []
        if last is None or (palette != last[1]).any():
            chunks.append(_chunk(COLOR256, struct.pack("<HBB", 1, 0, 0) + palette.tobytes()))
        if last is None:
            chunks.append(_chunk(BRUN, _pack_brun(image)))
        elif (image != last[0]).any():
            chunks.append(_chunk(SS2, _pack_ss2(image, last[0])))
        body = b"".join(chunks)
        starts.append(len(out))
        out += struct.pack("<IHH8x", 16 + len(body), FRAME, len(chunks)) + body
        last = image, palette
    struct.pack_into("<I", out, 0, len(out))
    struct.pack_into("<II", out, 80, starts[0], starts[1])
    return bytes(out)


def largest_frame(data):
    at, largest = HEADER, 0
    while at < len(data):
        size = struct.unpack_from("<I", data, at)[0]
        largest = max(largest, size)
        at += size
    return largest
