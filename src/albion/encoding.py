"""游戏内文字编码：GB2312 双字节，GB2312 没有的字放进空闲区位。"""

SLOTS = 94 * 94
# GB2312 没有使用的区：10 到 15、88 到 94
FREE_ROWS = [*range(9, 15), *range(87, 94)]


def table(extra=""):
    """返回 {字符: 槽位}。槽位 = 区 * 94 + 位，从 0 开始。"""
    slots = {}
    for slot in range(SLOTS):
        raw = bytes([0xA1 + slot // 94, 0xA1 + slot % 94])
        try:
            slots[raw.decode("gb2312")] = slot
        except UnicodeDecodeError:
            pass
    # 间隔号和破折号采用中文排版常用的码位
    slots["·"] = slots.pop("・", slots.get("·"))
    slots["—"] = slots.pop("―", slots.get("—"))
    free = iter(row * 94 + col for row in FREE_ROWS for col in range(94))
    for char in sorted(set(extra)):
        if ord(char) > 0x7F and char not in slots:
            slots[char] = next(free)
    return slots


def encode(text, slots):
    out = bytearray()
    for char in text:
        if ord(char) < 0x80:
            out.append(ord(char))
        elif char in slots:
            row, col = divmod(slots[char], 94)
            out += bytes([0xA1 + row, 0xA1 + col])
        else:
            raise ValueError(f"编码表里没有这个字：{char}")
    return bytes(out)
