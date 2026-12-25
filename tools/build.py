"""从自己的 GOG 版生成一个可以直接运行的中文版文件夹，不改动 GOG 原目录。

用法：python tools/build.py --game <GOG 游戏目录> --runtime <程序文件目录> --out <输出目录> [--art <重绘图片目录>]

程序文件目录放 SR-Main.exe、Albion.cfg、cnfont.dat 和运行库。输出目录里的存档不会被覆盖。
重绘图片目录由 tools/draw_art.py 生成，不给就保留英文图片和动画。
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion.build import Writer  # noqa: E402
from albion.cdimage import CdImage  # noqa: E402

CD = "ALBIONCD"
SETTINGS = {"Display_ScaledWidth": "1280", "Display_ScaledHeight": "960",
            # 游戏自己画指针，窗口里不再叠一个系统指针
            "Display_MouseCursor": "none"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--art", type=Path)
    args = parser.parse_args()
    manifest = json.loads((ROOT / "inputs.json").read_text("utf-8"))
    out = args.out
    if out.resolve() == args.game.resolve() or args.game.resolve() in out.resolve().parents:
        sys.exit("输出目录不能放在 GOG 游戏目录里")
    if out.exists() and any(out.iterdir()) and not (out / CD).is_dir():
        sys.exit(f"{out} 已有其他文件，请换一个空目录")

    files = {}
    with CdImage(args.game / "game.gog") as cd:
        for name in cd.files:
            if not name.startswith("ALBION/"):
                continue
            data = cd.read(name)
            if manifest.get(name, {}).get("sha256") != hashlib.sha256(data).hexdigest():
                sys.exit(f"光盘映像里的 {name} 与支持的 GOG 版不同")
            files[name[len("ALBION/"):]] = data
    missing = {n for n in manifest if n.startswith("ALBION/")} - {"ALBION/" + n for n in files}
    if missing:
        sys.exit(f"光盘映像缺少 {min(missing)}")

    writer = Writer()
    changed = writer.build(lambda path: files["XLDLIBS/" + path])
    payload = {f"{CD}/{name}": data for name, data in files.items()}
    payload.update({f"{CD}/XLDLIBS/{name}": data for name, data in changed.items()})
    drawn = sorted(path for path in args.art.rglob("*") if path.is_file()) if args.art else []
    for path in drawn:
        name = path.relative_to(args.art).as_posix()
        if name not in files:
            sys.exit(f"{path} 不是光盘里的文件")
        payload[f"{CD}/{name}"] = path.read_bytes()
        if name.startswith("XLDLIBS/"):
            changed[name[len("XLDLIBS/"):]] = path.read_bytes()
    local = args.game / "XLDLIBS"
    for path in local.rglob("*"):
        if path.is_file() and "CURRENT" not in path.parts:
            name = path.relative_to(local).as_posix()
            payload[f"XLDLIBS/{name}"] = changed.get(name, path.read_bytes())
    # 原版启动时先找 ALBION.EXE，再进入 DRIVERS，缺文件就直接退出
    for path in [args.game / "ALBION.EXE", *(args.game / "DRIVERS").rglob("*")]:
        if path.is_file():
            payload[path.relative_to(args.game).as_posix()] = path.read_bytes()
    if "ALBION.EXE" not in payload:
        sys.exit("GOG 游戏目录里没有 ALBION.EXE")
    setup = (args.game / "SETUP.INI").read_bytes()
    setup, count = re.subn(rb"(?m)^SOURCE_PATH=[^\r\n]*", b"SOURCE_PATH=" + CD.encode() + b"\\\\", setup)
    if count != 1:
        sys.exit("SETUP.INI 里找不到 SOURCE_PATH")
    payload["cnwords.dat"] = writer.aliases()

    for folder in ("SAVES", "XLDLIBS/CURRENT"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    for name, data in payload.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if not (out / "SETUP.INI").exists():
        (out / "SETUP.INI").write_bytes(setup)
    for path in sorted(args.runtime.iterdir()):
        if path.suffix == ".cfg" and (out / path.name).exists():
            continue
        if path.name == "Albion.cfg":
            text = path.read_text("latin1")
            for name, value in SETTINGS.items():
                text = re.sub(rf"(?m)^{name}=.*$", f"{name}={value}", text)
            (out / path.name).write_text(text, "latin1", newline="\r\n")
        else:
            shutil.copyfile(path, out / path.name)
    print(f"{out}：写入 {len(payload)} 个数据文件，其中译文和图片改动 {len(changed) + sum(not p.relative_to(args.art).as_posix().startswith('XLDLIBS/') for p in drawn)} 个")


if __name__ == "__main__":
    main()
