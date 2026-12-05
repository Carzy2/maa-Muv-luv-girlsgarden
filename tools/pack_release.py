# -*- coding: utf-8 -*-
"""把 install/ 变成"别人下载解压就能用"的发布包。

别人的电脑上没有 Python，所以按官方 agent.md「打包」一节的推荐做法：
附一份便携版 Python (embeddable) + 把 maafw 装进它自己的 site-packages，
再把 interface.json 里 agent.child_exec 从 "python" 改成 "./python/python.exe"。

用法（先在项目根目录跑过 tools/install.py）:
    python tools/pack_release.py            # 打包成 dist/MaaMLG-win-x86_64-v<版本>.zip
    python tools/pack_release.py --no-zip   # 只准备 install/（CI 用，zip 交给 workflow）
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

try:
    import jsonc
except ModuleNotFoundError:
    raise SystemExit(
        "缺依赖：pip install json-with-comments（install.py 也要它）。\n"
        f"  {sys.executable} -m pip install -r tools/requirements.txt"
    )

BASE = Path(__file__).parent.parent.resolve()
INSTALL = BASE / "install"
DIST = BASE / "dist"
CACHE = DIST / "cache"


def _fix_console_encoding() -> None:
    """CI 的 Windows runner 控制台是 cp1252，直接 print 中文会抛 UnicodeEncodeError。
    只在当前编码存不下中文时才切 UTF-8，别影响本地正常控制台。"""
    enc = sys.stdout.encoding or "ascii"
    try:
        "个尺寸".encode(enc)
    except (UnicodeEncodeError, LookupError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


_fix_console_encoding()

PY_VERSION = "3.13.13"  # 和开发机一致；对应 embed zip 在 python.org 上还在
MAAFW = "maafw==6.0.0b3"

# 这些是跑出来的运行状态，别人拿到不该继承
SKIP = {"logs", "debug", "config", "backup", "temp"}


def py_url(version: str) -> str:
    return f"https://www.python.org/ftp/python/{version}/python-{version}-embed-amd64.zip"


def die(msg: str) -> None:
    print(f"[x] {msg}")
    sys.exit(1)


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[=] 用缓存 {dest.name}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[>] 下载 {url}")
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    print(f"[+] {dest.name} {dest.stat().st_size / 1e6:.1f} MB")
    return dest


def check_install() -> None:
    need = [
        INSTALL / "interface.json",
        INSTALL / "resource" / "pipeline" / "maze.json",
        INSTALL / "agent" / "main.py",
        INSTALL / "runtimes" / "win-x64" / "native",
    ]
    missing = [str(p.relative_to(BASE)) for p in need if not p.exists()]
    if not ((INSTALL / "MFAAvalonia.exe").exists() or (INSTALL / "MaaMLG.exe").exists()):
        missing.insert(0, "install/MFAAvalonia.exe")
    if missing:
        die("install/ 不完整，先跑 `python tools/install.py v0.1.0 win x86_64`：\n  " + "\n  ".join(missing))


def strip_pip(site_pkgs: Path) -> None:
    """pip 运行时用不上，删掉省十几 MB。"""
    for p in site_pkgs.glob("pip*"):
        shutil.rmtree(p) if p.is_dir() else p.unlink()


def ensure_python(version: str) -> Path:
    py_dir = INSTALL / "python"
    py_exe = py_dir / "python.exe"
    site_pkgs = py_dir / "Lib" / "site-packages"
    if py_exe.exists() and (site_pkgs / "maa").exists():
        print("[=] 便携 Python 已就绪")
        strip_pip(site_pkgs)
        return py_exe

    if py_dir.exists():
        shutil.rmtree(py_dir)
    url = py_url(version)
    z = download(url, CACHE / Path(url).name)
    with zipfile.ZipFile(z) as f:
        f.extractall(py_dir)
    print(f"[+] 解压到 {py_dir.relative_to(BASE)}")

    # embeddable 版默认是"隔离模式"：不读 site-packages、也不把脚本所在目录加进 sys.path。
    # agent/main.py 要 import 同目录的 window / maze_reco 等，所以必须把 ..\agent 写进去。
    pth = next(py_dir.glob("python*._pth"), None)
    if pth is None:
        die("embed 包里找不到 python*._pth")
    tag = "".join(version.split(".")[:2])  # 3.13.13 -> 313
    pth.write_text(
        f"python{tag}.zip\n"
        ".\n"
        "..\\agent\n"
        "Lib\\site-packages\n"
        "import site\n",
        encoding="utf-8",
    )
    print(f"[+] 改写 {pth.name}")

    # 用宿主机的 pip 直接把包装进便携解释器的 site-packages：
    # --platform / --python-version / --only-binary 一起用，才能跨平台、跨 Python 版本
    # 挑对轮子（CI 的宿主是 3.12，便携解释器是 3.13，不指定会装成 cp312 的 numpy 而导入失败）。
    major_minor = ".".join(version.split(".")[:2])
    run([sys.executable, "-m", "pip", "install", "--upgrade",
         "--target", str(site_pkgs),
         "--platform", "win_amd64", "--python-version", major_minor,
         "--only-binary=:all:", "--disable-pip-version-check", MAAFW])
    if not (site_pkgs / "maa").exists():
        die("maafw 没装进便携 Python")
    strip_pip(site_pkgs)
    return py_exe


def run(cmd: list[str]) -> None:
    print("[>]", " ".join(Path(c).name if c.endswith(".exe") else c for c in cmd))
    r = subprocess.run(cmd)
    if r.returncode != 0:
        die(f"命令失败：{cmd[0]}")


def patch_interface() -> str:
    path = INSTALL / "interface.json"
    # 源文件是 jsonc（带注释），install/ 里可能是原样拷过来的，所以用 jsonc 解析
    with open(path, encoding="utf-8") as f:
        data = jsonc.load(f)
    data.setdefault("agent", {})["child_exec"] = "./python/python.exe"
    version = data.get("version", "v0.0.0")
    if not version.startswith("v"):
        version = f"v{version}"  # 和 tag / 文件名保持一致，否则 UI 会一直提示有新版本
        data["version"] = version
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
    print(f"[+] interface.json: agent.child_exec -> ./python/python.exe (版本 {version})")
    return version


def patch_exe_icon() -> None:
    """把 assets/logo.ico 写进 exe 的图标资源（只改资源，不重编译）。
    注意 CI 跑在 Linux 上做不了这步，那边的包仍是 MFAAvalonia 原图标。"""
    ico = BASE / "assets" / "logo.ico"
    if not ico.exists():
        print("[=] 没有 assets/logo.ico，跳过 exe 图标")
        return
    if not (INSTALL / "MFAAvalonia.exe").exists():
        print("[=] exe 已改名（图标改名时已经打过了），跳过")
        return
    if sys.platform != "win32":
        print("[=] 非 Windows，跳过 exe 图标（CI 产物保持原图标）")
        return
    r = subprocess.run([sys.executable, str(BASE / "tools" / "set_exe_icon.py")])
    if r.returncode != 0:
        die("exe 图标替换失败 —— 最常见的原因是 MFAAvalonia 还开着，关掉再试")


def rename_exe() -> None:
    """把 MFAAvalonia.exe 改名成 MaaMLG.exe —— 只在资源管理器/任务管理器里好看，
    程序行为不变。注意 MFAAvalonia.runtimeconfig.json / .deps.json 不能跟着改：
    apphost 在编译时把 "MFAAvalonia" 这个名字写死在 exe 里了，改成别的名它找不到配置文件
    （实测会报 hostpolicy.dll not found）。"""
    src = INSTALL / "MFAAvalonia.exe"
    dst = INSTALL / "MaaMLG.exe"
    if not src.exists():
        print("[=] 没有 MFAAvalonia.exe，跳过改名")
        return
    if dst.exists():
        dst.unlink()
    src.rename(dst)
    print("[+] MFAAvalonia.exe -> MaaMLG.exe（runtimeconfig/deps 保持原名）")


def reset_ui_settings() -> None:
    """清掉开发机上的界面状态：关掉"连接窗口后自动开始"，把欢迎提示放出来。
    这些值会被 MFAAvalonia 写回 appsettings.json，不清理的话别人一开就自动点游戏。"""
    path = INSTALL / "appsettings.json"
    path.write_text(
        json.dumps(
            {
                "Instances.List": "",
                "Instances.Order": "",
                "Instances.LastActive": "",
                "Instances.LastActiveName": "",
                "NoAutoStart": "True",
                "AnnouncementInfo.DoNotShowAgain": "False",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("[+] appsettings.json: 关掉自动开始、恢复欢迎提示")


def make_zip(version: str) -> Path:
    out = DIST / f"MaaMLG-win-x86_64-{version}.zip"
    if out.exists():
        out.unlink()
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(INSTALL.rglob("*")):
            rel = p.relative_to(INSTALL)
            if not p.is_file() or rel.parts[0] in SKIP:
                continue
            z.write(p, rel.as_posix())
            n += 1
    print(f"[+] {out.name}: {n} 个文件, {out.stat().st_size / 1e6:.1f} MB")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-zip", action="store_true", help="只准备 install/，不打 zip（CI 用）")
    ap.add_argument("--py-version", default=PY_VERSION, help="便携 Python 版本")
    args = ap.parse_args()

    check_install()
    patch_exe_icon()   # 必须在改名之前：set_exe_icon.py 认的是 MFAAvalonia.exe
    rename_exe()
    ensure_python(args.py_version)
    version = patch_interface()
    reset_ui_settings()
    if not args.no_zip:
        make_zip(version)
    print("\n[OK] 打包完成。发布前最好解压到别的目录双击 MaaMLG.exe 实跑一次。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
