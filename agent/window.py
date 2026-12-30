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
import hotkey

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


def list_windows(include_hidden: bool = False) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []

    @EnumWindowsProc
    def cb(hwnd, _lparam):
        if not include_hidden and not user32.IsWindowVisible(hwnd):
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
    # 先找可见窗口; 客户端把窗口 SW_HIDE 掉时再退而求其次找隐藏窗口
    for include_hidden in (False, True):
        for hwnd, title in list_windows(include_hidden):
            if pattern.search(title):
                return hwnd, title
    return None, None


def _force_size(hwnd: int, w: int, h: int) -> bool:
    try:  # 按物理像素算坐标, 否则 DPI 缩放下量出来的尺寸是假的
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    if not user32.IsWindowVisible(hwnd):
        log("窗口处于隐藏状态, 重新显示")
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        time.sleep(0.5)

    if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # 恢复是异步的, 最小化时 GetWindowRect 会返回 -32000; 没等它真的恢复就拿这个坐标
        # 去 MoveWindow, 窗口会被搬到屏幕外 "消失" (2026-12-07 实际踩到)
        for _ in range(10):
            time.sleep(0.3)
            if not user32.IsIconic(hwnd):
                break
        if user32.IsIconic(hwnd):
            log("窗口恢复超时, 仍然继续调整尺寸")

    def _unhide() -> bool:
        """清掉客户端的"隐藏态": alpha=0 (全透明) 和 WS_EX_TRANSPARENT (点击穿透)。

        刚最小化就启动任务时客户端可能晚一步才设置, 所以外层会多确认一次。
        """
        changed = False
        alpha = wintypes.BYTE(0)
        flags = wintypes.DWORD(0)
        color = wintypes.COLORREF(0)
        if (
            user32.GetLayeredWindowAttributes(hwnd, ctypes.byref(color), ctypes.byref(alpha), ctypes.byref(flags))
            and (flags.value & 2)
            and alpha.value == 0
        ):
            user32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)  # LWA_ALPHA
            log("窗口被设为全透明 (alpha=0), 已恢复为不透明")
            changed = True

        ex_style = user32.GetWindowLongW(hwnd, -20)
        if ex_style & 0x20:  # WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, -20, ex_style & ~0x20)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0020 | 0x0040)
            log("窗口带有点击穿透 (WS_EX_TRANSPARENT), 已清除")
            changed = True
        return changed

    for _ in range(2):
        if not _unhide():
            break
        time.sleep(0.5)

    def borders():
        cr, wr = wintypes.RECT(), wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(cr))
        user32.GetWindowRect(hwnd, ctypes.byref(wr))
        return (cr.right, cr.bottom,
                (wr.right - wr.left) - cr.right, (wr.bottom - wr.top) - cr.bottom,
                wr.left, wr.top)

    cw, ch, dx, dy, left, top = borders()
    # MonitorFromWindow(..., 0) 返回 NULL = 窗口完全不在任何屏幕上
    if not user32.MonitorFromWindow(hwnd, 0) or left <= -30000 or top <= -30000:
        log(f"窗口不在可见屏幕内 ({left}, {top}), 移到 (100, 100) 防止消失")
        left, top = 100, 100
    user32.MoveWindow(hwnd, left, top, w + dx, h + dy, True)
    time.sleep(1.5)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.8)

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
        hotkey.bind(context)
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
