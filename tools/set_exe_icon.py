# -*- coding: utf-8 -*-
"""把 assets/logo.ico 塞进 MFAAvalonia.exe 的图标资源 —— 不重编译、不下载任何工具。

原理和 rcedit 一样，直接调 Windows 的资源 API：
BeginUpdateResourceW -> UpdateResourceW(RT_ICON / RT_GROUP_ICON) -> EndUpdateResourceW。
只改图标资源，exe 其它字节不动。

    python tools/set_exe_icon.py              # 用 assets/logo.ico 替换 install/MFAAvalonia.exe
    python tools/set_exe_icon.py --check      # 只列出 exe 里现有的图标组
"""
from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import wintypes
from pathlib import Path

BASE = Path(__file__).parent.parent.resolve()
ICO = BASE / "assets" / "logo.ico"


def _fix_console_encoding() -> None:
    """CI 的 Windows runner 控制台是 cp1252，print 中文会抛 UnicodeEncodeError。"""
    enc = sys.stdout.encoding or "ascii"
    try:
        "个尺寸".encode(enc)
    except (UnicodeEncodeError, LookupError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


_fix_console_encoding()


def find_exe() -> Path:
    """改名前后都能用：打图标时叫 MFAAvalonia.exe，发布包里叫 MaaMLG.exe。"""
    for name in ("MFAAvalonia.exe", "MaaMLG.exe"):
        p = BASE / "install" / name
        if p.exists():
            return p
    raise SystemExit("install/ 下找不到 MFAAvalonia.exe 或 MaaMLG.exe")

RT_ICON, RT_GROUP_ICON = 3, 14
LOAD_LIBRARY_AS_DATAFILE = 0x00000002

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
k32.LoadLibraryExW.restype = wintypes.HMODULE
k32.EnumResourceNamesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p,
                                   ctypes.c_void_p, wintypes.LPARAM]
k32.EnumResourceNamesW.restype = wintypes.BOOL
k32.FreeLibrary.argtypes = [wintypes.HMODULE]
k32.FreeLibrary.restype = wintypes.BOOL
k32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
k32.BeginUpdateResourceW.restype = wintypes.HANDLE
k32.UpdateResourceW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.WORD, ctypes.c_void_p, wintypes.DWORD]
k32.UpdateResourceW.restype = wintypes.BOOL
k32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
k32.EndUpdateResourceW.restype = wintypes.BOOL


def parse_ico(path: Path) -> tuple[list[tuple[int, int, int, int, int]], list[bytes]]:
    data = path.read_bytes()
    _, typ, n = struct.unpack_from("<HHH", data, 0)
    if typ != 1:
        raise SystemExit(f"{path.name} 不是 ICO 文件（类型 {typ}，应为 1）")
    sizes, images = [], []
    for i in range(n):
        w, h, cc, _r, planes, bpp, size, off = struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
        sizes.append((w, h, cc, planes, bpp))
        images.append(data[off:off + size])
    return sizes, images


def build_group(sizes, images, first_id: int = 1) -> bytes:
    out = struct.pack("<HHH", 0, 1, len(sizes))  # reserved, type=1(icon), count
    for i, (w, h, cc, planes, bpp) in enumerate(sizes):
        out += struct.pack("<BBBBHHIH", w, h, cc, 0, planes, bpp, len(images[i]), first_id + i)
    return out


def list_icon_groups(exe: Path) -> list[int]:
    h = k32.LoadLibraryExW(str(exe), None, LOAD_LIBRARY_AS_DATAFILE)
    if not h:
        raise SystemExit(f"打不开 {exe.name}: {ctypes.get_last_error()}")
    ids: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p,
                        ctypes.c_void_p, wintypes.LPARAM)
    def cb(_mod, _type, name, _lp):
        ids.append(int(name or 0))
        return True

    k32.EnumResourceNamesW(h, ctypes.c_void_p(RT_GROUP_ICON), cb, 0)
    k32.FreeLibrary(h)
    return sorted(ids)


def _update(h, rtype: int, name: int, blob: bytes) -> bool:
    buf = ctypes.create_string_buffer(blob, len(blob))
    return bool(k32.UpdateResourceW(h, ctypes.c_void_p(rtype), ctypes.c_void_p(name),
                                    0, ctypes.cast(buf, ctypes.c_void_p), len(blob)))


def patch(exe: Path, ico: Path) -> None:
    sizes, images = parse_ico(ico)
    print(f"[i] {ico.name}: {len(sizes)} 个尺寸 "
          f"{[f'{w or 256}x{h or 256}' for w, h, *_ in sizes]}")

    groups = list_icon_groups(exe) or [1]
    print(f"[i] {exe.name} 现有的图标组 id: {groups}")

    h = k32.BeginUpdateResourceW(str(exe), False)
    if not h:
        raise SystemExit(f"BeginUpdateResource 失败: {ctypes.get_last_error()}")
    try:
        # 图片统一用 id 1..N；每个组都指向这同一批图片
        for i, blob in enumerate(images):
            if not _update(h, RT_ICON, i + 1, blob):
                raise OSError(f"写 RT_ICON {i + 1} 失败")
        group = build_group(sizes, images)
        for gid in groups:
            if not _update(h, RT_GROUP_ICON, gid, group):
                raise OSError(f"写 RT_GROUP_ICON {gid} 失败")
    except OSError as e:
        k32.EndUpdateResourceW(h, True)  # True = 放弃修改
        raise SystemExit(f"{e}（已回滚，exe 未改动）")
    if not k32.EndUpdateResourceW(h, False):
        raise SystemExit(f"EndUpdateResource 失败: {ctypes.get_last_error()}")
    print(f"[+] 已写入图标 -> {exe.name}")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("这个脚本只能在 Windows 上跑（要用 Win32 资源 API）")
    if "--check" in sys.argv:
        print("[i] 现有图标组:", list_icon_groups(find_exe()))
    else:
        if not ICO.exists():
            raise SystemExit(f"找不到 {ICO}")
        patch(find_exe(), ICO)
