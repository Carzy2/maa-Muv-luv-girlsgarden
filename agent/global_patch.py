# -*- coding: utf-8 -*-
"""全局补丁: 网络连接错误弹窗 -> 返回标题界面 -> 开始界面 -> 点击进入游戏。

两处接入:
- common.capture() 每次截图后调用 handle(), 覆盖所有 agent 等待循环;
- pipeline 的「全局补丁」节点供纯 pipeline 任务 (迷宫挂机) 轮询时触发。
"""
from __future__ import annotations

import time

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from common import click_at, click_box, log, safe_action

NET_ERROR_NODE = "网络连接错误"
BACK_TITLE_NODE = "返回标题界面"
START_NODE = "游戏开始界面"

START_CLICK = (640, 360)
BACK_FALLBACK = (640, 547)
START_CHECK_INTERVAL = 2.0  # OCR 约 70ms, 开始界面不会自己消失, 没必要每次截图都查

_next_start_check = 0.0


def _grab(context):
    """直接截图, 绕开 capture(), 避免补丁里再触发补丁。"""
    return context.tasker.controller.post_screencap().wait().get()


def _hit(context, image, node):
    detail = context.run_recognition(node, image)
    return detail if detail and detail.hit else None


def handle(context, image=None) -> bool:
    """处理干扰页面。返回 True 表示点过鼠标, 调用方应重新截图。"""
    global _next_start_check

    if context.tasker.stopping:
        return False
    if image is None:
        image = _grab(context)

    if _hit(context, image, NET_ERROR_NODE):
        return _recover(context, image)

    now = time.time()
    if now >= _next_start_check:
        _next_start_check = now + START_CHECK_INTERVAL
        if _hit(context, image, START_NODE):
            _click_start(context)
            return True
    return False


def _click_start(context):
    global _next_start_check

    log("检测到游戏开始界面, 点击进入游戏")
    click_at(context, *START_CLICK)
    time.sleep(2.0)
    _next_start_check = time.time() + START_CHECK_INTERVAL


def _recover(context, image) -> bool:
    log("检测到网络连接错误, 点击「返回标题界面」")
    for attempt in range(1, 4):
        detail = _hit(context, image, BACK_TITLE_NODE)
        if detail:
            click_box(context, detail.box)
        else:
            click_at(context, *BACK_FALLBACK)

        deadline = time.time() + 20
        while time.time() < deadline:
            time.sleep(1.0)
            if context.tasker.stopping:
                return True
            image = _grab(context)
            if _hit(context, image, START_NODE):
                log("已回到开始界面")
                _click_start(context)
                return True
            if _hit(context, image, NET_ERROR_NODE):
                log(f"网络仍未恢复, 再点一次返回标题 (第{attempt}次)")
                break
        else:
            log("返回标题后没等到开始界面, 先继续执行")
            return True
    log("连续 3 次网络错误, 先继续执行")
    return True


@AgentServer.custom_action("global_patch")
class GlobalPatch(CustomAction):
    @safe_action
    def run(self, context, argv):
        handle(context)
        return True
