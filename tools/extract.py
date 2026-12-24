"""从 GOG 安装目录取出光盘内容，放进 original/（不入库）。"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from albion.cdimage import CdImage  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", type=Path, required=True)
    args = ap.parse_args()
    out = ROOT / "original"
    manifest = {}
    with CdImage(args.game / "game.gog") as cd:
        for name, path in cd.extract("ALBION/", out / "cd"):
            data = path.read_bytes()
            manifest[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    exe = (args.game / "MAIN.EXE").read_bytes()
    (out / "MAIN.EXE").write_bytes(exe)
    manifest["MAIN.EXE"] = {"size": len(exe), "sha256": hashlib.sha256(exe).hexdigest()}
    (ROOT / "inputs.json").write_text(json.dumps(manifest, indent=1), "utf-8", newline="\n")
    print(f"{len(manifest)} 个文件")


if __name__ == "__main__":
    main()
