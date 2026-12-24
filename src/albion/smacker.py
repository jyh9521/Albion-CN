"""读写 Smacker 2 视频。画面用 ffmpeg 解码，写回时无损重编码，调色板和音频数据原样保留。"""
import heapq
import struct
import subprocess

import numpy as np

HEADER = 104
RUNS = list(range(1, 60)) + [128, 256, 512, 1024, 2048]
MONO, FULL, SKIP, SOLID = range(4)
MMAP, MCLR, PIXEL, TYPE = range(4)


class Video:
    def __init__(self, path):
        self.data = data = open(path, "rb").read()
        if data[:4] != b"SMK2":
            raise ValueError("不是 Smacker 2 视频")
        self.width, self.height, self.count = struct.unpack_from("<3I", data, 4)
        trees = struct.unpack_from("<I", data, 52)[0]
        self.sizes = struct.unpack_from(f"<{self.count}I", data, HEADER)
        self.types = data[HEADER + 4 * self.count:HEADER + 5 * self.count]
        at = HEADER + 5 * self.count + trees
        self.heads = []
        for size, kind in zip(self.sizes, self.types):
            size &= ~3
            self.heads.append(data[at:at + self._head(at, kind)])
            at += size
        self.tail = data[at:]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-fps_mode", "passthrough",
                              "-f", "rawvideo", "-pix_fmt", "pal8", "-"], capture_output=True, check=True).stdout
        step = self.width * self.height + 1024
        if len(raw) != step * self.count:
            raise ValueError(f"解码得到 {len(raw) / step} 帧，应为 {self.count} 帧")
        raw = np.frombuffer(raw, np.uint8).reshape(self.count, step)
        self.frames = raw[:, :-1024].reshape(self.count, self.height, self.width).copy()
        self.palettes = raw[:, -1024:].reshape(self.count, 256, 4)[:, :, 2::-1].copy()

    def _head(self, at, kind):
        start = at
        if kind & 1:
            at += self.data[at] * 4
        for track in range(7):
            if kind >> (track + 1) & 1:
                at += struct.unpack_from("<I", self.data, at)[0]
        return at - start

    def encode(self):
        streams = [_symbols(self.frames[i], self.frames[i - 1] if i else np.zeros_like(self.frames[0]))
                   for i in range(self.count)]
        books, trees, sizes = [], _Bits(), []
        for tree in range(4):
            used = [symbols[which == tree] for which, symbols in streams]
            counts = np.bincount(np.concatenate(used), minlength=65536)
            codes, lengths, size = _write_tree(trees, counts)
            books.append((codes, lengths))
            sizes.append(size)
        codes = np.stack([book[0] for book in books])
        lengths = np.stack([book[1] for book in books])
        packed = trees.bytes()
        packed += b"\0" * (-len(packed) % 4)
        bodies, table = [], []
        for (which, symbols), head, old in zip(streams, self.heads, self.sizes):
            body = head + _pack(codes[which, symbols], lengths[which, symbols])
            body += b"\0" * (-len(body) % 4)
            bodies.append(body)
            table.append(len(body) | old & 3)
        header = bytearray(self.data[:HEADER])
        struct.pack_into("<5I", header, 52, len(packed), *sizes)
        return b"".join([bytes(header), struct.pack(f"<{self.count}I", *table), self.types, packed, *bodies, self.tail])


def _symbols(frame, last):
    """把一帧变成（用哪棵树，符号）序列，顺序与解码时读取的顺序相同。"""
    def blocks(image):
        h, w = image.shape
        return image.reshape(h // 4, 4, w // 4, 4).transpose(0, 2, 1, 3).reshape(-1, 16)

    now, old = blocks(frame), blocks(last)
    high, low = now.max(1), now.min(1)
    two = ((now == high[:, None]) | (now == low[:, None])).all(1)
    kind = np.where(two, MONO, FULL)
    kind[high == low] = SOLID
    kind[(now == old).all(1)] = SKIP
    key = kind | np.where(kind == SOLID, high.astype(int) << 8, 0)
    count = len(key)
    which = np.full((count, 9), -1)
    value = np.zeros((count, 9), np.int64)
    starts = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    for start, end in zip(starts, np.r_[starts[1:], count]):
        while start < end:
            index = 59 + min(4, (int(end - start) // 128).bit_length() - 1) if end - start >= 128 else min(58, end - start - 1)
            which[start, 0] = TYPE
            value[start, 0] = key[start] | index << 2
            start += RUNS[index]
    mono, full = kind == MONO, kind == FULL
    which[mono, 1], which[mono, 2] = MCLR, MMAP
    value[mono, 1] = high[mono].astype(int) << 8 | low[mono]
    value[mono, 2] = ((now[mono] == high[mono, None]) << np.arange(16)).sum(1)
    which[full, 1:] = PIXEL
    pixels = now[full].astype(int).reshape(-1, 4, 4)
    value[full, 1::2] = pixels[:, :, 2] | pixels[:, :, 3] << 8
    value[full, 2::2] = pixels[:, :, 0] | pixels[:, :, 1] << 8
    keep = which >= 0
    return which[keep].astype(np.int8), value[keep].astype(np.uint16)


def _huffman(counts):
    """返回以嵌套元组表示的树，叶子是整数。"""
    heap = [(int(counts[s]), int(s), int(s)) for s in np.flatnonzero(counts)]
    heapq.heapify(heap)
    order = 1 << 20
    while len(heap) > 1:
        a, b = heapq.heappop(heap), heapq.heappop(heap)
        heapq.heappush(heap, (a[0] + b[0], order, (a[2], b[2])))
        order += 1
    return heap[0][2]


def _walk(tree):
    """先序遍历，给出（节点，编码，长度）。编码的最低位最先写出。"""
    stack = [(tree, 0, 0)]
    while stack:
        node, code, length = stack.pop()
        yield node, code, length
        if isinstance(node, tuple):
            stack.append((node[1], code | 1 << length, length + 1))
            stack.append((node[0], code, length + 1))


class _Bits:
    def __init__(self):
        self.codes, self.lengths = [], []

    def put(self, code, length):
        self.codes.append(code)
        self.lengths.append(length)

    def bytes(self):
        return _pack(np.array(self.codes, np.uint64), np.array(self.lengths))


def _pack(codes, lengths):
    lengths = lengths.astype(np.int64)
    ends = np.cumsum(lengths)
    if not len(ends):
        return b""
    place = np.arange(ends[-1]) - np.repeat(ends - lengths, lengths)
    bits = np.repeat(codes.astype(np.uint64), lengths) >> place.astype(np.uint64) & np.uint64(1)
    return np.packbits(bits.astype(np.uint8), bitorder="little").tobytes()


def _write_tree(out, counts):
    codes, lengths = np.zeros(65536, np.uint64), np.zeros(65536, np.uint8)
    if not counts.any():
        out.put(0, 1)
        return codes, lengths, 0
    out.put(1, 1)
    symbols = np.flatnonzero(counts)
    halves = []
    for shift in (0, 8):
        tree = _huffman(np.bincount(symbols >> shift & 255, minlength=256))
        book = {}
        out.put(1, 1)
        for node, code, length in _walk(tree):
            if isinstance(node, tuple):
                out.put(1, 1)
            else:
                out.put(node << 1, 9)
                book[node] = code, length
        out.put(0, 1)
        halves.append(book)
    # 三个“最近用过”的特殊值取没有出现的符号，等于不使用这项功能
    for spare in np.flatnonzero(counts == 0)[:3]:
        out.put(int(spare), 16)
    nodes = 0
    for node, code, length in _walk(_huffman(counts)):
        nodes += 1
        if isinstance(node, tuple):
            out.put(1, 1)
        else:
            out.put(0, 1)
            out.put(*halves[0][node & 255])
            out.put(*halves[1][node >> 8])
            codes[node], lengths[node] = code, length
    out.put(0, 1)
    return codes, lengths, (nodes + 4) * 4
