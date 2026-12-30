# -*- coding: utf-8 -*-
"""公共工具: 日志、OCR 读数、点击。被 agent/ 下各业务模块共用。"""
from __future__ import annotations

import functools
import json
import re
import threading
import time
import traceback
from datetime import datetime

from maa.context import Context

_stop_lock = threading.Lock()
_stop_requested = False


def request_stop():
    global _stop_requested
    with _stop_lock:
        _stop_requested = True


def clear_stop_request():
    global _stop_requested
    with _stop_lock:
        _stop_requested = False


def take_stop_request() -> bool:
    global _stop_requested
    with _stop_lock:
        if not _stop_requested:
            return False
        _stop_requested = False
        return True


def log(*args):
    print(f"[{datetime.now():%H:%M:%S}]", *args, flush=True)


def safe_action(fn):
    """自定义动作里没兜住的异常会让框架回调卡住, tasker 永久停在 stopping, 之后所有任务
    都在 1ms 内直接失败 (2026-11-29 实测)。异常一律吞掉并返回 True, 交回状态机继续。"""

    @functools.wraps(fn)
    def wrapper(self, context, argv):
        try:
            return bool(fn(self, context, argv))
        except Exception:
            log("动作异常, 已忽略:\n" + traceback.format_exc())
            return True

    return wrapper


def safe_reco(fn):
    """识别异常按"未命中"处理, 让状态机去试 next 列表里的下一个节点。"""

    @functools.wraps(fn)
    def wrapper(self, context, argv):
        try:
            return fn(self, context, argv)
        except Exception:
            log("识别异常, 按未命中处理:\n" + traceback.format_exc())
            return None

    return wrapper


def parse_param(raw) -> dict:
    """pipeline 里的 custom_*_param 到 Python 侧是 JSON 字符串。"""
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    return json.loads(raw)


def capture(context: Context):
    """取一张当前画面 (已按 display_short_side 缩放, 坐标即 pipeline roi 坐标系)。

    截图后先过全局补丁 (网络错误 / 开始界面), 处理过就重拍一张再返回。
    延迟导入 global_patch: 它反过来要 import common, 顶层导入会成环。
    """
    if take_stop_request():
        log("收到快捷键停止请求, 停止任务")
        try:
            context.tasker.post_stop()
        except Exception:
            log("发送停止请求失败:\n" + traceback.format_exc())
    image = context.tasker.controller.post_screencap().wait().get()
    from global_patch import handle

    if handle(context, image):
        image = context.tasker.controller.post_screencap().wait().get()
    return image


def click_box(context: Context, box) -> None:
    """点矩形区域中心。box 为 (x, y, w, h)。"""
    x, y, w, h = (int(v) for v in box)
    context.tasker.controller.post_click(x + w // 2, y + h // 2).wait()


def click_at(context: Context, x: int, y: int) -> None:
    context.tasker.controller.post_click(int(x), int(y)).wait()


def ocr_texts(context: Context, image, node: str, roi=None, expected=None) -> list:
    """跑一个 OCR 节点, 返回识别结果列表 (可能为空)。roi/expected 临时覆盖。"""
    override: dict = {}
    if roi is not None:
        override["roi"] = roi
    if expected is not None:
        override["expected"] = expected
    pipeline_override = {node: override} if override else None
    detail = context.run_recognition(node, image, pipeline_override=pipeline_override)
    if not detail or not detail.hit:
        return []
    return detail.filtered_results


def read_number(context: Context, image, roi, node: str = "数字OCR") -> int | None:
    """OCR 一块区域里的数字。千分位逗号要去掉; 区域里出现多段数字时取位数最长的那段,
    这样 roi 万一切到边, 也不会把 1,171 拆成 "1" 和 "171" 再拼成一个假数。"""
    results = ocr_texts(context, image, node, roi=roi)
    text = " ".join(r.text or "" for r in results)
    tokens = re.findall(r"\d[\d,]*\d|\d", text)
    if not tokens:
        return None
    best = max(tokens, key=lambda s: len(s.replace(",", "")))
    return int(best.replace(",", ""))


def click_text(context: Context, text: str, roi, node: str = "文字OCR", retries: int = 6) -> bool:
    """在 roi 里反复找某个文字并点击, 找不到就重截图。"""
    for _ in range(retries):
        image = capture(context)
        results = ocr_texts(context, image, node, roi=roi, expected=[text])
        if results and results[0].box:
            click_box(context, results[0].box)
            log(f"点击 {text!r}")
            return True
        time.sleep(0.6)
    log(f"没找到 {text!r}")
    return False
