"""生成单文件安装器：先生成完整的中文版文件夹，再和光盘映像逐个比较，只把不同的部分装进安装包。

用法：python tools/build_installer.py --game <GOG 游戏目录> --runtime <程序文件目录> --art <重绘图片目录> --font <霞鹜文楷 GB> --version 1.0.0

需要 Visual Studio 的 C++ 生成工具、ffmpeg，以及 Python 的 numpy、opencv-python、Pillow、fonttools。
"""
import argparse
import ctypes as C
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from fontTools import subset
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import draw_installer  # noqa: E402
from albion.cdimage import CdImage  # noqa: E402
from albion.smacker import HEADER, Video  # noqa: E402

SOURCE, WORK = ROOT / "src/installer", ROOT / "build/installer"
SETTINGS = {"SETUP.INI", "Albion.cfg"}  # 玩家会改，更新时不覆盖
LIBRARIES = "user32 gdi32 gdiplus shell32 shlwapi ole32 advapi32 bcrypt cabinet msdelta".split()


# ---- 差异 ----

class _Input(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t), ("editable", C.c_int)]


class _Output(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t)]


def make_delta(old, new):
    dll = C.WinDLL("msdelta", use_last_error=True)
    dll.CreateDeltaB.argtypes = [C.c_int64] * 3 + [_Input] * 5 + [C.c_void_p, C.c_uint, C.POINTER(_Output)]
    dll.DeltaFree.argtypes = [C.c_void_p]
    a, b = [_Input(C.cast(C.c_char_p(x), C.c_void_p), len(x), 0) for x in (old, new)]
    none, out = _Input(None, 0, 0), _Output()
    if not dll.CreateDeltaB(1, 0x20000, 0, a, b, none, none, none, None, 0, C.byref(out)):
        raise C.WinError(C.get_last_error())
    data = C.string_at(out.data, out.size)
    dll.DeltaFree(out.data)
    return data


def make_video(old, new):
    """新视频的编码表，加上每帧改过的像素。没改的像素记成这一帧里没有用到的值。"""
    videos = []
    with tempfile.TemporaryDirectory() as folder:
        for i, data in enumerate((old, new)):
            path = Path(folder) / f"{i}.smk"
            path.write_bytes(data)
            videos.append(Video(path))
    a, b = videos
    if not (a.heads == b.heads and a.types == b.types and a.tail == b.tail and (a.palettes == b.palettes).all()):
        sys.exit("视频的声音或调色板也改了，安装器不支持")
    size = struct.unpack_from("<I", new, 52)[0]
    at = HEADER + 5 * b.count
    marks, frames = bytearray(), []
    for before, after in zip(a.frames, b.frames):
        changed = before != after
        free = np.setdiff1d(np.arange(256), after[changed])
        if not len(free):
            sys.exit("有一帧用满了 256 种颜色，找不到占位值")
        marks.append(int(free[0]))
        frames.append(np.where(changed, after, free[0]).astype(np.uint8).tobytes())
    return struct.pack("<3I", b.width, b.height, b.count) + new[52:72] + new[at:at + size] + bytes(marks) + b"".join(frames)


def compress(data):
    dll = C.WinDLL("cabinet", use_last_error=True)
    handle, size = C.c_void_p(), C.c_size_t()
    dll.Compress.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
    dll.CloseCompressor.argtypes = [C.c_void_p]
    if not dll.CreateCompressor(5, None, C.byref(handle)):  # LZMS
        raise C.WinError(C.get_last_error())
    block = C.c_uint(64 << 20)
    dll.SetCompressorInformation.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_size_t]
    if not dll.SetCompressorInformation(handle, 1, C.byref(block), 4):
        raise C.WinError(C.get_last_error())
    out = C.create_string_buffer(len(data) + (1 << 20))
    if not dll.Compress(handle, data, len(data), out, len(out), C.byref(size)):
        raise C.WinError(C.get_last_error())
    dll.CloseCompressor(handle)
    return out.raw[:size.value]


def make_package(game, folder, version):
    with CdImage(game / "game.gog") as cd:
        original = {name: cd.read(name) for name in cd.files if name.startswith("ALBION/")}
    same = {}
    for name, data in original.items():
        same.setdefault(hashlib.sha256(data).hexdigest(), name)
    lines, data, stored, counts = [version], bytearray(), {}, {}
    # 按扩展名排列，相似的内容挨在一起，压缩得更小
    for path in sorted((p for p in folder.rglob("*") if p.is_file()), key=lambda p: (p.suffix.lower(), str(p))):
        target, new = str(path.relative_to(folder)), path.read_bytes()
        digest = hashlib.sha256(new).hexdigest()
        source, own = "", b""
        name = path.relative_to(folder).as_posix()
        near = "ALBION/" + name.removeprefix("ALBIONCD/")
        if digest in same:
            kind, source = "c", same[digest]
        elif near in original:
            kind, source = ("v" if path.suffix == ".SMK" else "d"), near
        else:
            kind = "k" if target in SETTINGS else "n"
        if kind != "c":
            if digest not in stored:
                own = {"v": lambda: make_video(original[source], new), "d": lambda: make_delta(original[source], new)}.get(kind, lambda: new)()
                stored[digest] = len(data), len(own)
                data += own
            at, length = stored[digest]
        else:
            at, length = 0, 0
        counts[kind] = counts.get(kind, 0) + 1
        lines.append("\t".join(map(str, (kind, len(new), digest, at, length, target, source))).rstrip("\t"))
    print("文件：", counts, f"压缩前 {len(data)} 字节")
    return "\n".join(lines) + "\n", compress(bytes(data))


# ---- 界面素材 ----

def make_font(path, out):
    """只留界面用到的字。原字体名是保留名称，裁剪后的字体要改名。"""
    text = (SOURCE / "main.cpp").read_text("utf-8")
    options = subset.Options(name_IDs=["*"], name_languages=["*"], hinting=False, notdef_outline=True)
    font = subset.load_font(str(path), options)
    worker = subset.Subsetter(options)
    worker.populate(text="".join({c for c in text if ord(c) > 126} | set(map(chr, range(32, 127)))))
    worker.subset(font)
    names = font["name"]
    names.names = [n for n in names.names if n.nameID in (0, 13, 14)]
    for number, value in ((1, "Albion CN Menu"), (2, "Regular"), (3, "Albion CN Menu 1"), (4, "Albion CN Menu"), (6, "AlbionCNMenu")):
        names.setName(value, number, 3, 1, 0x409)
    subset.save_font(font, str(out), options)


def icon_curves(path):
    """单路径 SVG 的轮廓，转成三次曲线：（是否起笔，是否收笔，八个坐标）。"""
    svg = path.read_text("utf-8")
    if 'viewBox="0 0 512 512"' not in svg or svg.count("<path") != 1:
        sys.exit(f"{path.name} 应为 512×512、只有一条路径的 SVG")
    pen = RecordingPen()
    parse_path(re.search(r' d="([^"]+)"', svg).group(1), pen)
    out, figure = [], []
    for name, points in pen.value:
        if name == "moveTo":
            start = here = points[0]
        elif name in ("closePath", "endPath"):
            if here != start:
                figure.append((here, here, start, start))
            out += [(i == 0, i == len(figure) - 1, sum(map(tuple, c), ())) for i, c in enumerate(figure)]
            figure = []
        else:
            if name == "lineTo":
                curve = here, here, points[0], points[0]
            elif name == "curveTo" and len(points) == 3:
                curve = here, *points
            else:
                sys.exit(f"{path.name}：不支持 {name}")
            figure.append(curve)
            here = curve[3]
    return out


def write_icons(out):
    lines = ["#pragma once", "const float ICON_BOX = 512;", "struct Curve {", "    bool first, last;", "    float p[8];", "};"]
    for path in sorted((SOURCE / "icons").glob("*.svg")):
        lines.append(f"const Curve ICON_{path.stem.upper()}[] = {{")
        lines += [f"    {{{int(a)}, {int(b)}, {{" + ", ".join(f"{v:.3f}f" for v in p) + "}}," for a, b, p in icon_curves(path)]
        lines.append("};")
    out.write_text("\n".join(lines) + "\n")


# ---- 编译 ----

def visual_studio():
    where = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    found = subprocess.run([where, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                            "-property", "installationPath"], capture_output=True, text=True, check=True).stdout.strip()
    if not found:
        sys.exit("没有找到 Visual Studio 的 C++ 生成工具")
    return Path(found) / "VC"


def run(*command):
    subprocess.run([str(c) for c in command], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--art", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--keep-package", action="store_true", help="沿用上次的安装包，只重新编译界面")
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        sys.exit("版本号要写成 1.0.0 这样")
    WORK.mkdir(parents=True, exist_ok=True)
    vc = visual_studio()

    layers = WORK / "title.npz"
    if not layers.exists():
        run(sys.executable, ROOT / "tools/title_layers.py", "--game", args.game, "--out", layers)
    layers = dict(np.load(layers))
    draw_installer.backdrop(draw_installer.canvas(layers), args.font).save(WORK / "backdrop.jpg", quality=92)
    draw_installer.button().save(WORK / "button.png")
    draw_installer.button(lit=True).save(WORK / "button_lit.png")
    draw_installer.icon(layers).save(WORK / "installer.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    make_font(args.font, WORK / "menu.ttf")
    write_icons(WORK / "icons.h")
    for path in SOURCE.iterdir():
        if path.is_file():
            shutil.copyfile(path, WORK / path.name)
    (WORK / "version.h").write_text(f'#pragma once\n#define VERSION L"{args.version}"\n#define VERSION_TEXT "{args.version}"\n'
                                    f'#define VERSION_NUMBERS {args.version.replace(".", ",")},0\n')

    if not args.keep_package:
        folder = WORK / "game"
        if folder.exists():
            shutil.rmtree(folder)
        run(sys.executable, ROOT / "tools/build.py", "--game", args.game, "--runtime", args.runtime, "--out", folder, "--art", args.art)
        # SR-Main.exe 需要 x86 的 VC++ 运行库，放在旁边就不用玩家另外安装
        found = sorted((vc / "Redist/MSVC").glob("*/x86/Microsoft.VC*.CRT/vcruntime140.dll"))
        if not found:
            sys.exit("Visual Studio 里没有 x86 的 vcruntime140.dll")
        shutil.copyfile(found[-1], folder / "vcruntime140.dll")
        shutil.copyfile(WORK / "installer.ico", folder / "albion-cn.ico")
        shutil.copytree(SOURCE / "licenses", folder / "licenses")
        index, data = make_package(args.game, folder, args.version)
        (WORK / "index.txt").write_text(index, "utf-8", newline="\n")
        (WORK / "data.bin").write_bytes(data)

    script = WORK / "compile.cmd"
    script.write_text("\r\n".join([
        "@echo off", f'call "{vc / "Auxiliary/Build/vcvars64.bat"}" >nul || exit /b 1', "rc /nologo installer.rc || exit /b 1",
        "cl /nologo /std:c++17 /utf-8 /W4 /O2 /MT /EHsc /GS /guard:cf /DUNICODE /D_UNICODE /DNOMINMAX /D_WIN32_WINNT=0x0A00 "
        "main.cpp core.cpp smacker.cpp installer.res /Fe:installer.exe /link /SUBSYSTEM:WINDOWS /MANIFEST:NO /guard:cf /DEPENDENTLOADFLAG:0x800 "
        + " ".join(f"{n}.lib" for n in LIBRARIES) + " || exit /b 1", ""]), encoding="utf-8")
    subprocess.run(["cmd", "/c", str(script)], cwd=WORK, check=True)
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"Albion-CN-Setup-{args.version}.exe"
    shutil.copyfile(WORK / "installer.exe", out)
    print(f"{out}  {out.stat().st_size} 字节  SHA-256 {hashlib.sha256(out.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
