"""读取 locales/zh-CN 下的译文与关键词，并把译文还原成游戏标记。"""
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCALE = ROOT / "locales/zh-CN"
WORD_TAG = re.compile(r"\{WORD[^}]*\}")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load():
    """返回 {编号: 条目}。同一句原文的多个位置共用一个条目。"""
    data = json.loads((LOCALE / "strings.json").read_text("utf-8"))
    out = {}
    for entry in data["strings"]:
        for key in entry["ids"]:
            if key in out:
                raise ValueError(f"编号重复：{key}")
            out[key] = entry
    return out


def table(name):
    with open(LOCALE / name, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))


def keywords():
    return {row["en"]: row["zh"] for row in table("keywords.tsv")}


def characters():
    """译文、名词表和关键词表用到的全部非 ASCII 字符。"""
    used = set()
    for path in LOCALE.rglob("*"):
        if path.suffix in (".tsv", ".json", ".txt"):
            used |= {char for char in path.read_text("utf-8") if ord(char) > 0x7F}
    return used


def fill_words(source, target, words):
    """按原文里关键词标记的顺序，填写译文里的 {WORD}。words 的键是小写英文。"""
    tags = [tag[5:-1] for tag in WORD_TAG.findall(source)]
    if len(tags) != target.count("{WORD}"):
        raise ValueError("关键词标记数量不同")
    parts = target.split("{WORD}")
    out = parts[0]
    for tag, part in zip(tags, parts[1:]):
        out += "{WORD" + words[tag.strip().lower()] + "}" + part
    return out
