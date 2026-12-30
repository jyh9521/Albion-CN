"""生成离线文字检查的输入并把结果转成 PNG。

用法：python tests/render_text.py <render_text.exe> <cnfont.dat 所在目录> <输出前缀>
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from albion import encoding, formats  # noqa: E402

LIBS = ROOT / "original/cd/XLDLIBS"
BLACK = 192
SAMPLES = [
    # x, y, 宽, 高, 字体组, 样式, 对齐, 墨色, 文字
    (12, 8, 336, 80, 0, 0, 0, 1,
     "汤姆：“又是那个古怪的梦……这已经是第十次了。它到底是什么意思？”^我不记得以前做过彩色的梦……算了，先出去走走，清醒一下。希望他们快点通知我，什么时候驾驶穿梭机去进行勘察飞行。"),
    (12, 92, 160, 70, 0, 0, 0, 6, "“伊斯凯人住在{INK 002}纳基里达尼{INK 006}。”德拉说，“你想了解‘塑形师’，还是开悟者（吉法德）？”"),
    (190, 92, 160, 30, 0, 2, 2, 1, "阿尔比恩"),
    (190, 120, 160, 20, 0, 1, 2, 1, "赖纳·霍夫施特 HP 24/30"),
    (190, 134, 160, 24, 0, 0, 3, 2, "Tom Driscoll carries 12 daggers and a torch."),
    (12, 140, 160, 16, 0, 0, 0, 1, "真的要开始新游戏吗？"),
    (190, 146, 160, 14, 1, 0, 0, 1, "由于反对，第14次引入"),
    (12, 170, 336, 60, 1, 0, 0, 1, "多伦多号 NED 终端：航行状态正常。预计 72 小时后进入轨道，所有人员请返回岗位。"),
    (12, 206, 336, 24, 1, 2, 0, 1, "访问受限"),
]


def main():
    exe, fontdir, prefix = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    texts = "".join(s[-1] for s in SAMPLES)
    slots = encoding.table("".join(p.read_text("utf8") for p in (ROOT / "locales/zh-CN").glob("*") if p.is_file()) + texts)
    pal = bytearray(formats.read_xld((LIBS / "PALETTE0.XLD").read_bytes())[0].ljust(768, b"\0"))
    pal[576:768] = (LIBS / "PALETTE.000").read_bytes()
    back = bytes((208 + (x // 40 + y // 40) % 2) if y > 164 else 200 for y in range(240) for x in range(360))
    # 黑底一块：文字阴影也是黑色，旧文字最容易在这里误判
    back = bytes(BLACK if 128 <= i // 360 < 162 and i % 360 >= 185 else v for i, v in enumerate(back))
    fonts = b"".join(f[:7104] for f in formats.read_xld((LIBS / "FONTS0.XLD").read_bytes()))
    data = bytearray(back + pal + fonts)
    for x, y, w, h, group, style, align, ink, text in SAMPLES:
        raw = encoding.encode(text, slots)
        data += struct.pack("<4h4BH", x, y, w, h, group, style, align, ink, len(raw)) + raw
    prefix.with_suffix(".in").write_bytes(data)
    source, output = prefix.with_suffix(".in"), prefix.with_suffix(".raw")

    def draw(*mode):
        run = subprocess.run([str(exe), str(source), str(output), *mode], cwd=fontdir, capture_output=True, timeout=60)
        report = run.stdout.decode("utf8", "replace")
        if run.returncode:
            raise SystemExit(f"{report}{run.stderr.decode('utf8', 'replace')}退出码 {run.returncode}")
        return report, output.read_bytes()

    report, expected = draw("fresh")
    print(report)
    if "文字层：1，还原后与背景不同的像素：0\n" not in report.replace("\r", ""):
        raise SystemExit("有文字没有换成清晰字形")
    if "盖住后残字：0，放回后文字层：1，不同的像素：0\n" not in report.replace("\r", ""):
        raise SystemExit("盖住的文字冒出残字，或放回后没有恢复")
    if "黑底重写后文字层：1，混进旧背景的像素：0、0\n" not in report.replace("\r", ""):
        raise SystemExit("黑底上重写的文字混进了旧背景")
    _, raw = draw()
    changed = sum(raw[i:i + 3] != expected[i:i + 3] for i in range(0, 1440 * 960 * 3, 3))
    print(f"旧文字擦掉后残留 {changed} 个高分辨率像素")
    Image.frombytes("RGB", (1440, 960), raw[:1440 * 960 * 3]).save(prefix.with_suffix(".png"))
    low = Image.frombytes("P", (360, 240), raw[1440 * 960 * 3:])
    low.putpalette(bytes(pal))
    low.convert("RGB").resize((1440, 960), 0).save(prefix.with_name(prefix.name + "_low.png"))
    if changed:
        raise SystemExit("旧文字留下了残影")


if __name__ == "__main__":
    main()
