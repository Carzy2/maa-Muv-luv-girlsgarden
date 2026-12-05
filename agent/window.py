# -*- coding: utf-8 -*-
"""任务启动时把游戏窗口客户区强制成 1280x720 (16:9)。

interface.json 没有"调整窗口尺寸"的字段, 而 pipeline 里所有 roi 都是按 1280x720
量的, 窗口比例不对就会整体偏位, 所以这一步自己做。

注意: AgentServer 子进程里 Toolkit 被 maafw 禁用 (会抛 ValueError), 找窗口只能用
Win32 的 EnumWindows 自己枚举。
"""
from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from common import log, parse_param, safe_action

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


def list_windows() -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []

    @EnumWindowsProc
    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        out.append((hwnd, buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return out


def _find_window(window_regex: str):
    pattern = re.compile(window_regex, re.IGNORECASE)
    for hwnd, title in list_windows():
        if pattern.search(title):
            return hwnd, title
    return None, None


def _force_size(hwnd: int, w: int, h: int) -> bool:
    try:  # 按物理像素算坐标, 否则 DPI 缩放下量出来的尺寸是假的
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.8)

    def borders():
        cr, wr = wintypes.RECT(), wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(cr))
        user32.GetWindowRect(hwnd, ctypes.byref(wr))
        return (cr.right, cr.bottom,
                (wr.right - wr.left) - cr.right, (wr.bottom - wr.top) - cr.bottom,
                wr.left, wr.top)

    cw, ch, dx, dy, left, top = borders()
    user32.MoveWindow(hwnd, left, top, w + dx, h + dy, True)
    time.sleep(1.5)

    # 游戏画面没跟着吸附到 16:9 时, 按当前宽二次修正高
    cw, ch, dx, dy, left, top = borders()
    if ch > 0 and abs(cw / ch - w / h) > 0.02:
        target_h = int(round(cw * h / w))
        user32.MoveWindow(hwnd, left, top, cw + dx, target_h + dy, True)
        time.sleep(1.2)
        cw, ch, *_ = borders()

    ok = ch > 0 and abs(cw / ch - w / h) <= 0.02
    log(f"窗口客户区 {cw}x{ch} (比例 {cw / ch:.3f}, 目标 {w / h:.3f})"
        + ("" if ok else " ! 未吸附到 16:9, roi 坐标会偏"))
    return ok


@AgentServer.custom_action("ensure_window")
class EnsureWindow(CustomAction):
    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        param = parse_param(argv.custom_action_param)
        window_regex = param.get("window_regex", ".*")
        size = param.get("size", [1280, 720])

        hwnd, title = _find_window(window_regex)
        if hwnd is None:
            # 找不到就跳过: 界面里已经绑定了窗口, 尺寸调整只是保险
            log(f"没找到标题匹配 {window_regex!r} 的窗口, 跳过尺寸调整")
            return True
        log(f"目标窗口: {title!r} hwnd={hwnd}")
        _force_size(hwnd, int(size[0]), int(size[1]))
        return True
