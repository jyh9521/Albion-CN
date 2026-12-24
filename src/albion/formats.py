"""《阿尔比恩》的容器与文本格式。所有函数都要求无改动时逐字节往返一致。"""
import re
import struct

ENCODING = "cp850"


def decode(raw):
    return raw.decode(ENCODING)


def read_xld(data):
    if data[:6] != b"XLD0I\0":
        raise ValueError("不是 XLD 文件")
    count = struct.unpack_from("<H", data, 6)[0]
    sizes = struct.unpack_from(f"<{count}I", data, 8)
    pos = 8 + 4 * count
    items = []
    for size in sizes:
        items.append(data[pos:pos + size])
        pos += size
    if pos != len(data):
        raise ValueError(f"XLD 末尾多出 {len(data) - pos} 字节")
    return items


def write_xld(items):
    head = b"XLD0I\0" + struct.pack("<H", len(items))
    return head + struct.pack(f"<{len(items)}I", *map(len, items)) + b"".join(items)


def read_string_table(data):
    """事件文本、地图文本：u16 条数，u16 长度表，随后是含结尾零的字符串。"""
    if not data:
        return []
    count = struct.unpack_from("<H", data)[0]
    sizes = struct.unpack_from(f"<{count}H", data, 2)
    pos = 2 + 2 * count
    out = []
    for size in sizes:
        out.append(data[pos:pos + size])
        pos += size
    if pos != len(data):
        raise ValueError(f"字符串表末尾多出 {len(data) - pos} 字节")
    return out


def write_string_table(items):
    if not items:
        return b""
    return (struct.pack("<H", len(items)) + struct.pack(f"<{len(items)}H", *map(len, items))
            + b"".join(items))


def read_records(data, size):
    if len(data) % size:
        raise ValueError(f"长度 {len(data)} 不是 {size} 的整数倍")
    return [data[i:i + size] for i in range(0, len(data), size)]


SYSTEXT = re.compile(rb"\[(\d+):([^\r\n]*)\]")


def read_systexts(data):
    """758 号在原版里写了两次，第二次是空的，取有内容的一次。"""
    out = {}
    for m in SYSTEXT.finditer(data):
        out[int(m[1])] = m[2] if m[2].strip() else out.get(int(m[1]), m[2])
    return out
