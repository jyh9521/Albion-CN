"""从自己的 GOG 版重绘带文字的图片和动画，供 tools/build.py --art 使用。需要 ffmpeg。

用法：python tools/draw_art.py --game <GOG 游戏目录> --fonts <字体目录> --out <输出目录>

字体目录里要有 MaShanZheng-Regular.ttf、LXGWWenKaiGB-Medium.ttf 和
fusion-pixel-12px-monospaced-zh_hans.ttf，来源见 README。
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion import catalog, formats, lbm  # noqa: E402
from albion.cdimage import CdImage  # noqa: E402
from albion.smacker import Video  # noqa: E402
from art import credits, intro_dialogue, intro_title, the_end, title  # noqa: E402

PICTURES, FILMS = "XLDLIBS/PICTURE0.XLD", "XLDLIBS/ENGLISH/FLICS0.XLD"
INTRO, CREDITS = "VIDEO/INTRO.SMK", "VIDEO/CREDITS.SMK"
DIALOGUE = "map/300/62"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--fonts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    def font(name):
        found = sorted(args.fonts.rglob(name))
        if not found:
            sys.exit(f"{args.fonts} 里没有 {name}")
        return str(found[0])

    brush, book, pixel = [font(name) for name in (
        "MaShanZheng-Regular.ttf", "LXGWWenKaiGB-Medium.ttf", "fusion-pixel-12px-monospaced-zh_hans.ttf")]
    manifest = json.loads((ROOT / "inputs.json").read_text("utf-8"))
    files = {}
    with CdImage(args.game / "game.gog") as cd:
        for name in (PICTURES, FILMS, INTRO, CREDITS):
            files[name] = cd.read("ALBION/" + name)
            if hashlib.sha256(files[name]).hexdigest() != manifest["ALBION/" + name]["sha256"]:
                sys.exit(f"光盘映像里的 {name} 与支持的 GOG 版不同")

    def save(name, data):
        path = args.out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"{name}：{len(files[name])} → {len(data)} 字节", flush=True)

    films = formats.read_xld(files[FILMS])
    films[the_end.SUBFILE] = the_end.rebuild(films[the_end.SUBFILE], brush)
    save(FILMS, formats.write_xld(films))

    with tempfile.TemporaryDirectory() as folder:
        videos = []
        for name in (INTRO, CREDITS):
            path = Path(folder) / Path(name).name
            path.write_bytes(files[name])
            videos.append(Video(path))
    intro, ending = videos

    pictures = formats.read_xld(files[PICTURES])
    images = {number: lbm.read(pictures[number]) for number in title.PICTURES}
    old, new = title.draw({number: palette[index] for number, (index, palette) in images.items()}, ending)
    for number, (index, palette) in images.items():
        pictures[number] = lbm.write(pictures[number], title.picture(index, palette, number, old, new))
    save(PICTURES, formats.write_xld(pictures))

    intro_title.rebuild(intro, old, new)
    intro_dialogue.rebuild(intro, catalog.load()[DIALOGUE]["target"], pixel)
    save(INTRO, intro.encode())
    credits.rebuild(ending, old, new, book)
    save(CREDITS, ending.encode())


if __name__ == "__main__":
    main()
