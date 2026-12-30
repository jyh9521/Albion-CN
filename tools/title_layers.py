"""从玩家自己的 GOG 版取出标题素材，存成分层文件，供安装器界面和发布图使用。约一分钟。

用法：python tools/title_layers.py --game <GOG 游戏目录> --out <文件.npz>
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion import formats, lbm  # noqa: E402
from albion.cdimage import CdImage  # noqa: E402
from albion.smacker import Video  # noqa: E402
from art import title  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with CdImage(args.game / "game.gog") as cd, tempfile.TemporaryDirectory() as folder:
        pictures = formats.read_xld(cd.read("ALBION/XLDLIBS/PICTURE0.XLD"))
        video = Path(folder) / "CREDITS.SMK"
        video.write_bytes(cd.read("ALBION/VIDEO/CREDITS.SMK"))
        credits = Video(video)
    images = {number: lbm.read(pictures[number]) for number in title.PICTURES}
    old, background, forest, shape = title.layers({n: palette[index] for n, (index, palette) in images.items()}, credits)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.out, old=old, background=background, forest=forest, shape=shape)


if __name__ == "__main__":
    main()
