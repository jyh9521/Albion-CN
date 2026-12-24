"""读取 GOG 版 game.gog（MODE2/2352 光盘镜像）里的文件。"""
import struct
from pathlib import Path

SECTOR = 2352
DATA_OFFSET = 24
DATA_SIZE = 2048


class CdImage:
    def __init__(self, path):
        self.file = open(path, "rb")
        pvd = self._sector(16)
        if pvd[:6] != b"\x01CD001":
            raise ValueError(f"{path} 不是 ISO 9660 光盘镜像")
        root = pvd[156:190]
        self.files = {}
        self._walk(*self._extent(root), "")

    def close(self):
        self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _sector(self, number):
        self.file.seek(number * SECTOR + DATA_OFFSET)
        return self.file.read(DATA_SIZE)

    @staticmethod
    def _extent(record):
        return struct.unpack_from("<I", record, 2)[0], struct.unpack_from("<I", record, 10)[0]

    def _read(self, start, size):
        count = (size + DATA_SIZE - 1) // DATA_SIZE
        return b"".join(self._sector(start + i) for i in range(count))[:size]

    def _walk(self, start, size, prefix):
        data = self._read(start, size)
        pos = 0
        while pos < len(data):
            length = data[pos]
            if length == 0:
                pos = (pos // DATA_SIZE + 1) * DATA_SIZE
                continue
            record = data[pos:pos + length]
            pos += length
            name = record[33:33 + record[32]]
            if name in (b"\0", b"\1"):
                continue
            path = prefix + name.decode("latin1").split(";")[0].rstrip(".")
            if record[25] & 2:
                self._walk(*self._extent(record), path + "/")
            else:
                self.files[path] = self._extent(record)

    def read(self, path):
        return self._read(*self.files[path])

    def extract(self, prefix, target):
        target = Path(target)
        for path in self.files:
            if path.startswith(prefix):
                out = target / path[len(prefix):]
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(self.read(path))
                yield path, out
