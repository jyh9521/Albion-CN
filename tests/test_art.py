"""检查重绘后的图片和动画：格式能读回，没有文字的部分不变，视频能被程序自带的解码代码正确解码。

用法：python tests/test_art.py --cd original/cd --art <重绘图片目录> --player <play_video.exe>
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion import flic, formats, lbm  # noqa: E402
from albion.smacker import Video  # noqa: E402
from art import credits, intro_dialogue, intro_title, the_end, title  # noqa: E402


def digest(row):
    """与 play_video.c 相同的逐字节校验和，按帧并行计算。"""
    data = row.reshape(len(row), -1).astype(np.uint64)
    out = np.full(len(row), 2166136261, np.uint64)
    for column in data.T:
        out = (out ^ column) * np.uint64(16777619) & np.uint64(0xFFFFFFFF)
    return out


def play(player, path):
    with tempfile.TemporaryDirectory() as folder:
        result = Path(folder) / "out.txt"
        run = subprocess.run([str(player), str(path), str(result)], capture_output=True, timeout=100)
        assert run.returncode == 0, (path, run.returncode, run.stderr)
        rows = [line.split() for line in result.read_text().splitlines()]
    return (np.array([int(row[0], 16) for row in rows], np.uint64), np.array([int(row[1], 16) for row in rows], np.uint64),
            int(rows[-1][2]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cd", type=Path, required=True)
    parser.add_argument("--art", type=Path, required=True)
    parser.add_argument("--player", type=Path, required=True)
    args = parser.parse_args()

    for name, still in (("INTRO", [range(intro_title.FIRST), range(intro_title.LAST, intro_dialogue.OPEN)]), ("CREDITS", [])):
        before, after = [Video(folder / f"VIDEO/{name}.SMK") for folder in (args.cd, args.art)]
        assert before.heads == after.heads and before.data[4:52] == after.data[4:52]
        assert (before.palettes == after.palettes).all()
        for span in still:
            assert (before.frames[span] == after.frames[span]).all()
        images, palettes, audio = play(args.player, args.art / f"VIDEO/{name}.SMK")
        _, old_palettes, old_audio = play(args.player, args.cd / f"VIDEO/{name}.SMK")
        assert (images == digest(after.frames)).all() and (palettes == old_palettes).all() and audio == old_audio
        print(f"{name}：{after.count} 帧解码一致，声音 {audio} 字节不变，最大一帧 {max(after.sizes)} 字节（原 {max(before.sizes)}）")

    before, after = [formats.read_xld((folder / "XLDLIBS/PICTURE0.XLD").read_bytes()) for folder in (args.cd, args.art)]
    for number, (a, b) in enumerate(zip(before, after, strict=True)):
        if number in title.PICTURES:
            (old, palette), (new, same) = lbm.read(a), lbm.read(b)
            assert old.shape == new.shape and (palette == same).all() and np.isin(new, old).all() and (old != new).any()
        else:
            assert a == b, number
    before, after = [formats.read_xld((folder / "XLDLIBS/ENGLISH/FLICS0.XLD").read_bytes()) for folder in (args.cd, args.art)]
    assert [n for n, (a, b) in enumerate(zip(before, after, strict=True)) if a != b] == [the_end.SUBFILE]
    old, new = flic.read(before[the_end.SUBFILE]), flic.read(after[the_end.SUBFILE])
    assert len(old) == len(new) and flic.largest_frame(after[the_end.SUBFILE]) <= flic.largest_frame(before[the_end.SUBFILE])
    print(f"{len(title.PICTURES)} 张菜单背景和结局动画读回正确，其余图片不变；职务 {len(credits.ROLES)} 条")


if __name__ == "__main__":
    main()
