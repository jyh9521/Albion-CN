"""检查译文目录：与原文逐条对应、标记一致、长度不超限、标点符合体例。

用法：python tools/check_catalog.py [--libs original/cd/XLDLIBS]

不带 --libs 时只检查目录自身，带上后会与本机提取的原文逐条比对。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion import catalog, encoding, texts  # noqa: E402

TOKEN = re.compile(r"\{[^}]*\}|%\d*l?[sdu%]")
LIMITS = {"item": texts.ITEM_NAME - 1}
NAME_LIMIT = texts.SHEET_NAME - 1
DISPOSITIONS = {"translated", "keep_source"}
ROLES = {"story", "dialogue", "other"}
# 原文写错的标记，译文按正确的写
SOURCE_TAG_FIXES = {"event/312/8": ("{NAME}", "{NORS}")}
REVIEWS = {"draft", "needs_review", "reviewed", "in_game_verified"}


def tokens(text):
    return ["{WORD}" if token.startswith("{WORD") else token for token in TOKEN.findall(text)]


def check_entry(entry, slots):
    text, plain = entry["target"], TOKEN.sub("", entry["target"])
    kinds = {key.split("/")[0] for key in entry["ids"]}
    if entry["disposition"] not in DISPOSITIONS or entry["text_role"] not in ROLES or entry["review"] not in REVIEWS:
        yield "字段取值错误"
    if not text.strip():
        yield "译文为空"
    if entry["disposition"] == "keep_source" and not entry["reason"]:
        yield "保留原文但没有写原因"
    try:
        size = len(encoding.encode(text, slots))
    except ValueError as error:
        yield str(error)
        return
    for kind in kinds:
        limit = LIMITS.get(kind, NAME_LIMIT if "char" in kind else None)
        if limit and size > limit:
            yield f"{size} 字节，超过 {limit}"
    if "—" in plain:
        yield "用了破折号"
    if plain.count("“") != plain.count("”"):
        yield "引号不成对"
    if entry["text_role"] == "other":
        for sentence in re.findall(r"[^。！？]*[。！？]?", plain):
            if sentence.endswith("。") and not re.search("[，、]", sentence):
                yield f"句末多了句号：{sentence}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--libs", type=Path)
    args = parser.parse_args()
    entries = catalog.load()
    slots = encoding.table(catalog.characters())
    problems = []
    unique = {id(entry): entry for entry in entries.values()}.values()
    for entry in unique:
        problems += [f"{entry['ids'][0]} {text}" for text in check_entry(entry, slots)]
    if args.libs:
        words = {en.lower(): zh for en, zh in catalog.keywords().items()}
        seen = set()
        for key, source in texts.extract(args.libs):
            if key.startswith("word/"):
                continue
            seen.add(key)
            entry = entries.get(key)
            if entry is None:
                problems.append(f"{key} 缺译文")
            elif entry["source_sha256"] != catalog.digest(source):
                problems.append(f"{key} 原文指纹不符")
            else:
                fixed = source.replace(*SOURCE_TAG_FIXES[key]) if key in SOURCE_TAG_FIXES else source
                if tokens(fixed) != tokens(entry["target"]):
                    problems.append(f"{key} 标记与原文不同")
                try:
                    catalog.fill_words(source, entry["target"], words)
                except (ValueError, KeyError) as error:
                    problems.append(f"{key} 关键词标记：{error}")
        problems += [f"{key} 在原文里不存在" for key in entries.keys() - seen]
    for problem in problems[:200]:
        print(problem)
    print(f"译文 {len(unique)} 条，覆盖 {len(entries)} 处，问题 {len(problems)} 个")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
