# -*- coding: utf-8 -*-
"""全局快捷键停止任务: 默认 Alt+Q, 可在 interface.json 的「停止快捷键」里修改。

用 GetAsyncKeyState 轮询而不是 RegisterHotKey:
- 不抢输入法/系统已经占用的快捷键注册, 即使被输入法占用也能触发;
- 不需要消息循环, 放在 agent 进程的后台线程里, 对前台窗口没有影响。

快捷键线程只做按键检测和置停止标记, 不碰任何 MaaFramework 对象:
在 agent 后台线程里直接调用 context.tasker.* 会因反向请求上下文失效而崩溃
(实测 OSError: access violation reading 0xFFFFFFFFFFFFFFFF)。
真正停止任务由 action 线程(common.capture)或迷宫状态机的 hotkey_stop 识别节点完成。
"""
from __future__ import annotations

import ctypes
import threading
import time
import traceback

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition

from common import (
    clear_stop_request,
    log,
    request_stop,
    safe_reco,
    take_stop_request,
)

DEFAULT_TEXT = "ALT+Q"
POLL_INTERVAL = 0.1

MOD_KEYS = {
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "ALT": 0x12,
    "SHIFT": 0x10,
    "WIN": 0x5B,
    "META": 0x5B,
    "CMD": 0x5B,
}
NAMED_KEYS = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "HOME": 0x24,
    "END": 0x23,
    "PGUP": 0x21,
    "PGDN": 0x22,
    "INS": 0x2D,
    "INSERT": 0x2D,
    "DEL": 0x2E,
    "DELETE": 0x2E,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
    "-": 0xBD,
    "=": 0xBB,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    ";": 0xBA,
    "'": 0xDE,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    "`": 0xC0,
}

try:
    _user32 = ctypes.windll.user32
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
except Exception:
    _user32 = None

_lock = threading.Lock()
_keys = ()
_label = None
_was_down = False
_started = False


def parse_combo(text):
    """把 "ALT+Q" / "CTRL+SPACE" 解析成虚拟键码元组; 无效返回 None。"""
    raw = str(text or "").strip()
    if not raw:
        return None
    tokens = [t.strip().upper() for t in raw.replace("＋", "+").split("+") if t.strip()]
    if not tokens:
        return None
    keys = []
    for token in tokens:
        if token in MOD_KEYS:
            vk = MOD_KEYS[token]
        elif token in NAMED_KEYS:
            vk = NAMED_KEYS[token]
        elif len(token) == 1 and (token.isalpha() or token.isdigit()):
            vk = ord(token)
        else:
            return None
        if vk not in keys:
            keys.append(vk)
    return tuple(keys) if keys else None


def configure(raw):
    global _keys, _label, _was_down
    text = str(raw or "").strip() or DEFAULT_TEXT
    keys = parse_combo(text)
    if not keys:
        log(f"停止任务快捷键 {text!r} 无法识别, 使用默认 {DEFAULT_TEXT}")
        text = DEFAULT_TEXT
        keys = parse_combo(text)
    with _lock:
        if _label == text:
            return
        _label = text
        _keys = keys
        _was_down = False
    log(f"停止任务快捷键: {text}")


def _key_down(vk) -> bool:
    if _user32 is None:
        return False
    try:
        return bool(_user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def _loop():
    global _was_down
    while True:
        time.sleep(POLL_INTERVAL)
        with _lock:
            keys = _keys
            label = _label
        if not keys:
            continue
        down = all(_key_down(vk) for vk in keys)
        if down and not _was_down:
            _was_down = True
            try:
                log(f"按下快捷键 {label}, 请求停止任务")
                request_stop()
            except Exception:
                log("快捷键请求停止异常:\n" + traceback.format_exc())
        elif not down:
            _was_down = False


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_loop, name="stop-hotkey", daemon=True).start()


def _node_param(context, node):
    try:
        data = context.get_node_data(node)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    param = data.get("custom_action_param")
    if isinstance(param, dict):
        return param
    action = data.get("action")
    if isinstance(action, dict):
        p = action.get("param")
        if isinstance(p, dict):
            inner = p.get("custom_action_param")
            if isinstance(inner, dict):
                return inner
    return {}


def bind(context, node="停止快捷键配置"):
    """每个任务入口(ensure_window)都会调用: 刷新快捷键配置并清掉上次残留的停止请求。"""
    try:
        clear_stop_request()
        param = _node_param(context, node)
        configure(param.get("hotkey", DEFAULT_TEXT))
        start()
    except Exception:
        log("快捷键初始化异常:\n" + traceback.format_exc())


@AgentServer.custom_action("hotkey_config")
class HotkeyConfig(CustomAction):
    """桩节点: 只用来把界面选项里的快捷键带到 agent, 从不真正触发。"""

    def run(self, context, argv: CustomAction.RunArg) -> bool:
        return True


@AgentServer.custom_recognition("hotkey_stop")
class HotkeyStop(CustomRecognition):
    """迷宫纯 pipeline 轮询时用: 收到停止请求就命中, 由后续动作 StopTask。"""

    @safe_reco
    def analyze(self, context, argv: CustomRecognition.AnalyzeArg):
        if context.tasker.stopping:
            return None
        if not take_stop_request():
            return None
        log("收到快捷键停止请求, 结束任务")
        return CustomRecognition.AnalyzeResult(box=(1, 1, 1, 1), detail="hotkey")
