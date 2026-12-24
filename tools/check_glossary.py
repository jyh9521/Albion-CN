"""检查名词表与关键词表：一一对应、字节长度、两表一致，以及对原文的覆盖。

用法：python tools/check_glossary.py [--libs original/cd/XLDLIBS]
"""
import argparse
import csv
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
LIMITS = {"人物": 15, "怪物": 13, "物品": 19}
KEYWORD_LIMIT = 20


def rows(name):
    with open(ROOT / "locales/zh-CN" / name, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))


def fold(text):
    """与游戏相同的逐字节大小写折叠。"""
    return bytes(b - 32 if 97 <= b <= 122 else b for b in text.encode("gbk"))


def check_tables(terms, words):
    problems, by_zh, by_en = [], {}, {}
    for row in words:
        en, zh = row["en"], row["zh"]
        if len(zh.encode("gbk")) > KEYWORD_LIMIT:
            problems.append(f"关键词过长：{en} → {zh}")
        if en in by_en:
            problems.append(f"关键词重复：{en}")
        if by_zh.setdefault(fold(zh), en) != en:
            problems.append(f"两个关键词共用译名：{by_zh[fold(zh)]} / {en} → {zh}")
        by_en[en] = zh
    for row in terms:
        kind, en, zh = row["type"], row["en"], row["zh"]
        # 带备注的人名只见于正文，不写入 16 字节的姓名字段。
        in_name_field = not row["note"] and en != "Cingetorix"
        if kind in LIMITS and in_name_field and len(zh.encode("gbk")) > LIMITS[kind]:
            problems.append(f"{kind}名过长：{en} → {zh}")
        if en in by_en and by_en[en] != zh and kind != "概念":
            problems.append(f"两表不一致：{en} → {zh} / {by_en[en]}")
    return problems


def check_coverage(libs, terms, words):
    from albion import texts

    known = {row["en"] for row in words}
    names = {row["en"] for row in terms}
    problems = []
    for key, text in texts.extract(libs):
        kind = key.split("/")[0]
        if not text.strip():
            continue
        if kind == "word" and text not in known:
            problems.append(f"关键词缺译：{key} {text}")
        if kind == "item" or "char" in kind:
            name = re.sub(r" \d$", "", text) if kind == "monchar0" else text
            if name not in names:
                problems.append(f"名称缺译：{key} {text}")
        for tag in re.findall(r"\{WORD([^}]*)\}", text):
            if tag.lower() not in {word.lower() for word in known}:
                problems.append(f"标记不在关键词表：{key} {tag}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libs", type=pathlib.Path)
    args = parser.parse_args()
    terms, words = rows("glossary.tsv"), rows("keywords.tsv")
    problems = check_tables(terms, words)
    if args.libs:
        problems += check_coverage(args.libs, terms, words)
    for problem in problems:
        print(problem)
    print(f"名词 {len(terms)} 条，关键词 {len(words)} 条，问题 {len(problems)} 个")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
