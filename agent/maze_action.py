# -*- coding: utf-8 -*-
"""迷宫主界面的"探索准备"点击, 以及跑到外面页面时的回正。"""
from __future__ import annotations

import time

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

import maze_reco
from common import capture, click_box, click_text, log, parse_param, safe_action

last_runstart = 0.0  # 上次点"探索准备"的时间戳, 回正靠它判断是不是还在加载
last_recover = 0.0  # 上次回正的时间戳, 等页面加载完再允许下一次


@AgentServer.custom_action("start_run")
class StartRun(CustomAction):
    """点"探索准备"进入新一轮迷宫, 重置遗物选择计数。

    点完必须等开始页真的消失: 进图转场要好几秒, 以前只用一个 6 秒时间戳猜"点击没生效",
    结果转场还没走完, 同一个模板又命中一次, 就直接判失败把整个任务停了
    (2026-12-03/04/05 各失败一次, 全是这个原因, 是日志里唯一的失败源)。
    """

    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        global last_runstart

        maze_reco.reset_round()
        box = argv.box
        for attempt in range(1, 4):
            last_runstart = time.time()
            click_box(context, box)
            log(f"新一轮迷宫开始, 遗物选择计数已重置 (第{attempt}次点探索准备)")
            if not self._still_on_start(context, 8.0):
                return True
            box = self._start_box(context) or box  # 还在开始页, 用新坐标再点一次
        log("点了三次探索准备还停在开始页, 停止任务。")
        context.tasker.post_stop()
        return False

    @staticmethod
    def _start_box(context):
        """开始页还在就返回它的按钮框。注意 RecognitionDetail 没有 __bool__,
        没命中时对象仍然是 True, 必须看 .hit。"""
        hit = context.run_recognition("迷宫主界面", capture(context))
        return hit.box if hit and hit.hit else None

    @classmethod
    def _still_on_start(cls, context, seconds: float) -> bool:
        """最多等 seconds 秒, 看开始页是不是还没切走。"""
        deadline = time.time() + seconds
        while time.time() < deadline:
            time.sleep(1.0)
            if context.tasker.stopping or not cls._start_box(context):
                return False
        return True


@AgentServer.custom_action("recover")
class Recover(CustomAction):
    """回正: 误跑到外面页面时, 关卡(底部导航) -> 迷宫探索(右上卡) -> 普通区域。"""

    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        global last_recover

        param = parse_param(argv.custom_action_param)
        node = param.get("ocr_node", "回正OCR")
        now = time.time()
        if now - last_runstart < 20:
            log("刚点过探索准备(加载中), 忽略回正触发")
            time.sleep(1.5)
            return True
        if now - last_recover < 15:
            log("回正冷却中, 等待页面加载")
            time.sleep(1.5)
            return True
        last_recover = now

        log("执行回正流程")
        for step in param.get("steps", []):
            if context.tasker.stopping:
                return False
            click_text(context, step["text"], step["roi"], node=node)
            time.sleep(step.get("wait", 1.5))
        log("回正流程结束")
        return True
