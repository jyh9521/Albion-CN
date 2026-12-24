"""把译文写回游戏数据。输入输出都是 {相对 XLDLIBS 的路径: 字节}。"""
import re

from . import catalog, encoding, formats, texts


class Writer:
    def __init__(self):
        self.entries = catalog.load()
        self.words = catalog.keywords()
        self.lower = {en.lower(): zh for en, zh in self.words.items()}
        self.slots = encoding.table(catalog.characters())
        self.used = set()

    def encode(self, text):
        return encoding.encode(text, self.slots)

    def translate(self, key, source):
        entry = self.entries[key]
        if entry["source_sha256"] != catalog.digest(source):
            raise ValueError(f"{key} 的原文与译文目录不符")
        self.used.add(key)
        return self.encode(catalog.fill_words(source, entry["target"], self.lower))

    def field(self, text, size, key):
        if len(text) >= size:
            raise ValueError(f"{key} 超过 {size - 1} 字节")
        return text.ljust(size, b"\0")

    def string_tables(self, name, first, data):
        kind = "event" if name.startswith("EVNT") else "map"
        items = formats.read_xld(data)
        for index, item in enumerate(items):
            number = first + index + (1 if first == 0 else 0)
            lines = formats.read_string_table(item)
            for line, raw in enumerate(lines):
                source = texts.cut(raw)
                if source.strip():
                    lines[line] = self.translate(f"{kind}/{number}/{line}", source) + b"\0"
            items[index] = formats.write_string_table(lines) if lines else item
        return formats.write_xld(items)

    def systexts(self, data):
        def change(match):
            source = formats.decode(match[2])
            if not source.strip():
                return match[0]
            text = self.translate(f"system/{int(match[1])}", source)
            if b"]" in text:
                raise ValueError(f"system/{int(match[1])} 不能含有 ]")
            return b"[" + match[1] + b":" + text + b"]"
        return formats.SYSTEXT.sub(change, data)

    def word_list(self, data):
        items = formats.read_xld(data)
        for index, item in enumerate(items):
            records = formats.read_records(item, texts.WORD)
            for n, raw in enumerate(records):
                source = texts.cut(raw)
                if source.strip():
                    records[n] = self.field(self.encode(self.words[source]), texts.WORD, source)
            items[index] = b"".join(records)
        return formats.write_xld(items)

    def item_names(self, data):
        records = formats.read_records(data, texts.ITEM_NAME)
        for number in range(len(records) // 3):
            at = number * 3 + texts.ENGLISH
            source = texts.cut(records[at])
            if source.strip():
                key = f"item/{number + 1}"
                records[at] = self.field(self.translate(key, source), texts.ITEM_NAME, key)
        return b"".join(records)

    def sheets(self, name, first, data):
        kind = name.split("/")[-1].lower()
        items = formats.read_xld(data)
        for index, sheet in enumerate(items):
            if not sheet:
                continue
            at = texts.SHEET_NAMES + texts.SHEET_NAME * texts.ENGLISH
            source = texts.cut(sheet[at:at + texts.SHEET_NAME])
            if not source.strip():
                source = texts.cut(sheet[texts.SHEET_NAMES:texts.SHEET_NAMES + texts.SHEET_NAME])
            if source.strip():
                key = f"{kind}/{first + index}"
                name_field = self.field(self.translate(key, source), texts.SHEET_NAME, key)
                items[index] = sheet[:at] + name_field + sheet[at + texts.SHEET_NAME:]
        return formats.write_xld(items)

    def build(self, read):
        """read(相对路径) 返回原版字节。"""
        out = {}
        for name, first in texts.TABLES:
            path = f"ENGLISH/{name}.XLD"
            out[path] = self.string_tables(name, first, read(path))
        out["ENGLISH/SYSTEXTS"] = self.systexts(read("ENGLISH/SYSTEXTS"))
        out["ENGLISH/WORDLIS0.XLD"] = self.word_list(read("ENGLISH/WORDLIS0.XLD"))
        out["ITEMNAME.DAT"] = self.item_names(read("ITEMNAME.DAT"))
        for name, first in texts.SHEETS:
            path = f"{name}.XLD"
            out[path] = self.sheets(name, first, read(path))
        unused = self.entries.keys() - self.used
        if unused:
            raise ValueError(f"有 {len(unused)} 处译文没有写入，例如 {min(unused)}")
        return out

    def aliases(self):
        """英文关键词到中文关键词的对照，供手动输入英文时使用。"""
        return b"".join(en.encode("ascii") + b"\t" + self.encode(zh) + b"\n"
                        for en, zh in sorted(self.words.items()) if re.search("[A-Za-z]", en) and en != zh)
