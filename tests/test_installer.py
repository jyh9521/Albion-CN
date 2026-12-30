"""不开窗口地测试安装器：安装、重装、修复、更新、卸载，以及各种不该动手的情况。

用法：python tests/test_installer.py --setup <安装器> --game <GOG 游戏目录> --work <测试用的空目录>

只在 --work 里写文件，GOG 目录只读取，也不创建快捷方式。
"""
import argparse
import ctypes
import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

NO_GAME, NEW, INSTALLED, OLDER, BROKEN, OCCUPIED, BAD_PLACE = range(7)
OK, RUNNING, DENIED, UNSUPPORTED, BAD_TARGET, SPACE, FAILED = range(7)
passed = 0


def check(name, got, want):
    global passed
    if got != want:
        sys.exit(f"失败：{name}，得到 {got}，应为 {want}")
    passed += 1
    print("通过：" + name, flush=True)


def tree(folder):
    return {p.relative_to(folder).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(folder.rglob("*")) if p.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--setup", type=Path, required=True)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    work = args.work.resolve()
    if work.exists() and any(work.iterdir()):
        sys.exit("--work 要是空目录")
    work.mkdir(parents=True, exist_ok=True)
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in args.game.rglob("*") if p.is_file()}

    def run(action, target, game=args.game):
        return subprocess.run([args.setup, "--game", game, "--target", target, "--" + action]).returncode

    home = work / "空格 和中文" / "阿尔比恩"
    check("空位置可以安装", run("state", home), NEW)
    check("安装", run("install", home), OK)
    check("安装后的状态", run("state", home), INSTALLED)
    clean = tree(home)
    for line in (home / "albion-cn.txt").read_text("utf-8").splitlines()[2:]:
        digest, name = line.split(" ", 1)
        if digest != "-" and clean[name.replace("\\", "/")][0] != digest:
            sys.exit(f"失败：{name} 与安装记录不同")
    check("没有留下临时文件", [n for n in clean if n.endswith(".tmp")], [])

    check("再装一次", run("install", home), OK)
    again = tree(home)
    check("内容没变的文件不重写", [n for n in clean if n != "albion-cn.txt" and clean[n] != again.get(n)], [])

    (home / "SAVES/SAVE.001").write_bytes(b"save")
    (home / "Albion.cfg").write_bytes(b"Display_Fullscreen=yes\r\n")
    (home / "cnwords.dat").unlink()
    check("缺文件能看出来", run("state", home), BROKEN)
    broken = home / "ALBIONCD/XLDLIBS/ENGLISH/SYSTEXTS"
    data = bytearray(broken.read_bytes())
    data[100] ^= 1
    broken.write_bytes(data)
    check("修复", run("install", home), OK)
    fixed = tree(home)
    check("缺的和坏的都恢复了", [n for n in clean if n not in ("Albion.cfg", "albion-cn.txt") and clean[n][0] != fixed[n][0]], [])
    check("设置保留", (home / "Albion.cfg").read_bytes(), b"Display_Fullscreen=yes\r\n")
    check("存档保留", (home / "SAVES/SAVE.001").read_bytes(), b"save")

    mark = home / "albion-cn.txt"
    lines = mark.read_text("utf-8").splitlines()
    gone, mine = home / "old.dat", home / "old-changed.dat"
    gone.write_bytes(b"old")
    mine.write_bytes(b"changed")
    old = hashlib.sha256(b"old").hexdigest()
    outside = work / "outside.txt"
    outside.write_bytes(b"old")
    mark.write_text("\n".join(["Albion-CN 0.0.1", *lines[1:], f"{old} old.dat", f"{old} old-changed.dat", f"{old} ..\\..\\outside.txt"]) + "\n", "utf-8", newline="\n")
    check("旧版本可以更新", run("state", home), OLDER)
    check("更新", run("install", home), OK)
    check("更新后的状态", run("state", home), INSTALLED)
    check("旧版本多出的文件删掉，改过的留下，文件夹外的不碰", (gone.exists(), mine.exists(), outside.exists()), (False, True, True))

    with open(home / "SR-Main.exe", "rb"):
        check("程序被占用时不安装", run("install", home), RUNNING)
        check("程序被占用时不卸载", run("uninstall", home), RUNNING)
    check("占用时什么都没删", run("state", home), INSTALLED)

    (home / "cnwords.dat").write_bytes(b"mine")
    (home / "XLDLIBS/CURRENT/AUTOMAP1.XLD").write_bytes(b"x")
    (home / "runlog.txt").write_bytes(b"x")
    check("卸载", run("uninstall", home), OK)
    check("只留下存档和改过的文件", sorted(tree(home)), ["SAVES/SAVE.001", "cnwords.dat", "old-changed.dat"])
    check("没装过的文件夹不能卸载", run("uninstall", home), BAD_TARGET)
    check("有其他东西的文件夹不能装", (run("state", home), run("install", home)), (OCCUPIED, BAD_TARGET))

    empty = work / "empty"
    check("装完就卸载", (run("install", empty), run("uninstall", empty), empty.exists()), (OK, OK, False))

    check("没有 game.gog", (run("state", empty, work), run("install", empty, work)), (NO_GAME, UNSUPPORTED))
    for name, target in (("GOG 目录里", args.game / "CN"), ("GOG 目录本身", args.game), ("GOG 的上级目录", args.game.parent),
                         ("Program Files", Path("C:/Program Files/Albion-CN")), ("磁盘根目录", "C:\\"),
                         ("用 .. 绕进 GOG 目录", f"{args.game}\\..\\{args.game.name}\\CN")):
        check(f"不能装在{name}", (run("state", target), run("install", target)), (BAD_PLACE, BAD_TARGET))

    fake = work / "game"
    fake.mkdir()
    image = fake / "game.gog"
    shutil.copyfile(args.game / "game.gog", image)
    where = clean_offset(args.game / "game.gog")
    with open(image, "r+b") as f:
        f.seek(where)
        byte = f.read(1)[0]
        f.seek(where)
        f.write(bytes([byte ^ 1]))
    check("光盘映像有一个字节不同", (run("install", empty, fake), empty.exists()), (UNSUPPORTED, False))
    with open(image, "r+b") as f:
        f.truncate(1 << 20)
    check("光盘映像不完整", (run("install", empty, fake), empty.exists()), (UNSUPPORTED, False))
    image.write_bytes(b"")
    check("光盘映像是空文件", (run("install", empty, fake), empty.exists()), (UNSUPPORTED, False))
    image.unlink()

    locked = work / "locked"
    locked.mkdir()
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["icacls", locked, "/deny", f"{user}:(OI)(CI)(WD,AD)"], check=True, capture_output=True)
    try:
        check("没有写入权限", run("install", locked / "cn"), DENIED)
    finally:
        subprocess.run(["icacls", locked, "/remove:d", user], check=True, capture_output=True)

    part = work / "part"
    process = subprocess.Popen([args.setup, "--game", args.game, "--target", part, "--install"])
    while not (part / "ALBIONCD").exists() and process.poll() is None:
        time.sleep(.002)
    process.kill()
    process.wait()
    check("中途断掉能看出来", run("state", part), BROKEN)
    check("断掉以后接着装", (run("install", part), run("state", part)), (OK, INSTALLED))
    check("接着装的结果与正常安装相同", {n: h for n, (h, _) in tree(part).items()}, {n: h for n, (h, _) in clean.items()})
    check("最后卸载干净", (run("uninstall", part), part.exists()), (OK, False))

    after = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in args.game.rglob("*") if p.is_file()}
    check("GOG 目录没有变化", after, before)
    print(f"共 {passed} 项通过")


def clean_offset(path):
    """光盘里 SYSTEXTS 第一个字节在映像中的位置。"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from albion.cdimage import DATA_OFFSET, SECTOR, CdImage
    with CdImage(path) as cd:
        return cd.files["ALBION/XLDLIBS/ENGLISH/SYSTEXTS"][0] * SECTOR + DATA_OFFSET


if __name__ == "__main__":
    main()
