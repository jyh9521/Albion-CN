"""把写好的数据重新读出来，与译文目录逐条比对，并确认没有译文的字节原样不变。

用法：python tests/test_build.py --libs original/cd/XLDLIBS
"""
import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion import catalog, formats, texts  # noqa: E402
from albion.build import Writer  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libs", type=Path, required=True)
    args = parser.parse_args()
    writer = Writer()
    changed = writer.build(lambda path: (args.libs / path).read_bytes())
    char_of = {slot: char for char, slot in writer.slots.items()}

    def decode(raw):
        out, at = "", 0
        while at < len(raw):
            if raw[at] < 0x80:
                out += chr(raw[at])
                at += 1
            else:
                out += char_of[(raw[at] - 0xA1) * 94 + raw[at + 1] - 0xA1]
                at += 2
        return out

    source = dict(texts.extract(args.libs))
    with tempfile.TemporaryDirectory() as folder:
        for path, data in changed.items():
            target = Path(folder) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        original, formats.decode = formats.decode, decode
        try:
            result = dict(texts.extract(folder))
        finally:
            formats.decode = original
    assert result.keys() == source.keys()
    ids = {zh: en for en, zh in writer.words.items()}
    longest = 0
    for key, text in result.items():
        if key.startswith("word/"):
            assert ids[text] == source[key], key
            continue
        longest = max(longest, len(writer.encode(text)))
        assert catalog.WORD_TAG.sub("{WORD}", text) == writer.entries[key]["target"], key
        tags = [tag[5:-1] for tag in catalog.WORD_TAG.findall(text)]
        want = [tag[5:-1].strip().lower() for tag in catalog.WORD_TAG.findall(source[key])]
        assert [ids[tag].lower() for tag in tags] == want or all(
            writer.lower[w] == t for w, t in zip(want, tags)), key
    for name, _ in texts.SHEETS:
        before = formats.read_xld((args.libs / f"{name}.XLD").read_bytes())
        after = formats.read_xld(changed[f"{name}.XLD"])
        for a, b in zip(before, after):
            at = texts.SHEET_NAMES + texts.SHEET_NAME * texts.ENGLISH
            assert a[:at] == b[:at] and a[at + 16:] == b[at + 16:]
    print(f"{len(result)} 处文本写入后读回一致，最长 {longest} 字节")


if __name__ == "__main__":
    main()
