"""从原版数据里取出全部可译文本，并给出稳定编号。"""
from pathlib import Path

from . import formats

TABLES = (
    ("EVNTTXT0", 0), ("EVNTTXT1", 100), ("EVNTTXT2", 200), ("EVNTTXT3", 300), ("EVNTTXT9", 900),
    ("MAPTEXT1", 100), ("MAPTEXT2", 200), ("MAPTEXT3", 300),
)
SHEETS = (
    ("INITIAL/NPCCHAR0", 1), ("INITIAL/NPCCHAR1", 100), ("INITIAL/NPCCHAR2", 200),
    ("INITIAL/PRTCHAR0", 1), ("INITIAL/PRTCHAR1", 100), ("INITIAL/PRTCHAR2", 200),
    ("MONCHAR0", 1),
)
ITEM_NAME = 20
WORD = 21
SHEET_NAMES = 0x112
SHEET_NAME = 16
ENGLISH = 1


def cut(raw):
    return formats.decode(raw.split(b"\0")[0])


def extract(libs):
    """产出 (编号, 英文原文)。编号就是数据里的位置，空字符串略过。"""
    libs = Path(libs)
    for name, first in TABLES:
        kind = "event" if name.startswith("EVNT") else "map"
        for index, item in enumerate(formats.read_xld((libs / "ENGLISH" / f"{name}.XLD").read_bytes())):
            # XLD 0 的第一项对应编号 1
            number = first + index + (1 if first == 0 else 0)
            for line, raw in enumerate(formats.read_string_table(item)):
                text = cut(raw)
                if text.strip():
                    yield f"{kind}/{number}/{line}", text
    for number, raw in sorted(formats.read_systexts((libs / "ENGLISH/SYSTEXTS").read_bytes()).items()):
        text = formats.decode(raw)
        if text.strip():
            yield f"system/{number}", text
    words = b"".join(formats.read_xld((libs / "ENGLISH/WORDLIS0.XLD").read_bytes()))
    for number, raw in enumerate(formats.read_records(words, WORD)):
        if cut(raw).strip():
            yield f"word/{number}", cut(raw)
    names = formats.read_records((libs / "ITEMNAME.DAT").read_bytes(), ITEM_NAME)
    for number in range(len(names) // 3):
        text = cut(names[number * 3 + ENGLISH])
        if text.strip():
            yield f"item/{number + 1}", text
    for name, first in SHEETS:
        kind = Path(name).name.lower()
        for index, sheet in enumerate(formats.read_xld((libs / f"{name}.XLD").read_bytes())):
            if not sheet:
                continue
            at = SHEET_NAMES + SHEET_NAME * ENGLISH
            text = cut(sheet[at:at + SHEET_NAME])
            if not text.strip():
                text = cut(sheet[SHEET_NAMES:SHEET_NAMES + SHEET_NAME])
            if text.strip():
                yield f"{kind}/{first + index}", text
