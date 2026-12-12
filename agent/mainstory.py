# -*- coding: utf-8 -*-
"""主线推关: 在章节页循环点「开始关卡」/「播放剧情」, 战斗与剧情都用快进处理。"""
from __future__ import annotations

import time

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from common import capture, click_at, click_box, log, parse_param, safe_action

EXPAND_FALLBACK = (837, 42)  # 工具栏确认展开但快进模板没对上时, 点第一个图标


@AgentServer.custom_action("main_story")
class MainStory(CustomAction):
    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        param = parse_param(argv.custom_action_param)
        self.nodes = param["nodes"]
        self.level_tab = param.get("level_tab", [762, 685])
        self.battle_timeout = float(param.get("battle_timeout", 300))
        self.story_timeout = float(param.get("story_timeout", 300))
        self.max_battles = int(param.get("max_battles", 99))
        self.play_story = self._enabled(context, param.get("play_story_flag", "剧情开关"))
        self.elite = self._enabled(context, param.get("elite_flag", "精英开关"))
        self.difficulty_done = False

        log(
            f"主线推关开始 (自动播放剧情: {'开' if self.play_story else '关'}"
            f", 难度: {'精英' if self.elite else '普通'})"
        )
        battles = 0
        idle = 0
        story_fails = 0
        unknown = 0
        while not context.tasker.stopping:
            image = capture(context)

            if self._close_flash_sale(context, image):
                continue

            if self._reco_hit(context, image, "defeat"):
                log("战斗失败, 返回主页并结束")
                self._click(context, image, "back_home")
                return True

            if self._click_reward(context, image):
                continue

            if self._on_stage_page(context, image):
                if battles >= self.max_battles:
                    log(f"已达到场次上限 {self.max_battles}, 结束")
                    return True

                if not self.difficulty_done:
                    if not self._ensure_difficulty(context):
                        log("没能切换到目标难度, 结束")
                        return True
                    self.difficulty_done = True
                    continue

                detail = self._reco(context, image, "start_level")
                if detail and detail.hit:
                    log(f"第 {battles + 1} 场: 点击「开始关卡」")
                    if not self._start_battle(context):
                        return True
                    battles += 1
                    continue

                detail = self._reco(context, image, "play_story")
                if detail and detail.hit:
                    if not self.play_story:
                        log("遇到剧情关卡, 已关闭自动播放剧情, 任务结束 (请手动看完剧情)")
                        return True
                    log("遇到剧情关卡, 点击「播放剧情」")
                    click_box(context, detail.box)
                    if self._story(context):
                        story_fails = 0
                        continue
                    story_fails += 1
                    log("剧情处理异常, 回到主循环")
                    if story_fails >= 3:
                        return True
                    continue

                idle += 1
                if idle > 20:
                    log("章节页一直没有「开始关卡/播放剧情」, 可能体力不足, 结束")
                    return True
                time.sleep(1.0)
                continue

            idle = 0

            detail = self._reco(context, image, "main_card")
            if detail and detail.hit:
                click_box(context, detail.box)
                log("点击「主线关卡」进入章节页")
                time.sleep(2.0)
                continue

            if self._reco_hit(context, image, "sortie_page"):
                self._click(context, image, "sortie")
                log("在关卡准备页, 点击「出击」")
                time.sleep(2.0)
                continue

            # 启动时可能正停在战斗或结算页, 顺手往前推一步
            if self._click_battle_skip(context, image):
                time.sleep(0.6)
                continue
            if self._click(context, image, "next"):
                time.sleep(1.0)
                continue
            if self._in_story(context, image):
                log("当前已在剧情中, 继续播放")
                if self._wait_story(context):
                    story_fails = 0
                    continue
                story_fails += 1
                log("剧情处理异常, 回到主循环")
                if story_fails >= 3:
                    return True
                continue
            if self._reco_hit(context, image, "home_nav"):
                log("在主页, 点击「关卡」")
                click_at(context, *self.level_tab)
                time.sleep(1.5)
                continue

            unknown += 1
            if unknown >= 15:
                unknown = 0
                log("页面无法识别, 尝试返回上一页")
                click_at(context, 48, 45)
                time.sleep(1.5)
            else:
                time.sleep(1.0)

        return True

    def _start_battle(self, context) -> bool:
        for attempt in range(3):
            self._dismiss_reward(context)
            image = capture(context)
            if self._close_flash_sale(context, image):
                continue
            detail = self._reco(context, image, "start_level")
            if not detail or not detail.hit:
                return self._battle(context)
            click_box(context, detail.box)
            if attempt:
                log(f"重试点击「开始关卡」({attempt + 1}/3)")
            if self._wait_leave(context, "start_level", 4):
                return self._battle(context)
            log("点了开始关卡还停在章节页, 稍后重试")
            time.sleep(1.5)
        log("多次点击开始关卡都没有离开章节页, 结束 (可能被弹窗挡住或页面卡住)")
        return False

    def _battle(self, context) -> bool:
        deadline = time.time() + self.battle_timeout
        while time.time() < deadline and not context.tasker.stopping:
            image = capture(context)
            if self._close_flash_sale(context, image):
                continue

            if self._reco_hit(context, image, "defeat"):
                log("战斗失败, 返回主页并结束")
                self._click(context, image, "back_home")
                return False
            if self._on_stage_page(context, image):
                log("战斗结束, 回到关卡页")
                time.sleep(0.8)
                return True
            if self._reco_hit(context, image, "main_card"):
                return True

            if self._reco_hit(context, image, "sortie_page"):
                self._click(context, image, "sortie")
                time.sleep(2.0)
                continue
            if self._click(context, image, "next"):
                time.sleep(1.2)
                continue
            if self._click(context, image, "confirm"):
                time.sleep(1.0)
                continue
            if self._click_battle_skip(context, image):
                time.sleep(0.6)
                continue
            if self._reco_hit(context, image, "home_nav"):
                log("战斗中被弹回主页, 结束")
                return False

            time.sleep(1.0)

        log("等待战斗结束超时, 结束")
        return False

    def _story(self, context) -> bool:
        if not self._enter_story(context):
            return False
        return self._wait_story(context)

    def _wait_story(self, context) -> bool:
        skip_done = False
        skip_fails = 0
        self._story_taps = 0
        deadline = time.time() + self.story_timeout
        while time.time() < deadline and not context.tasker.stopping:
            image = capture(context)
            if self._close_flash_sale(context, image):
                continue

            if self._on_stage_page(context, image):
                time.sleep(1.2)  # 页面还在淡入时点击会被吃掉
                self._dismiss_reward(context)
                log("剧情播放完毕, 回到关卡页")
                return True

            if self._click_reward(context, image):
                continue

            boxes = self._story_option_boxes(context, image)
            if boxes:
                top = min(boxes, key=lambda b: (b[1], b[0]))
                click_box(context, top)
                log("出现剧情选项, 点击第一个")
                time.sleep(1.2)
                continue

            if self._click(context, image, "story_continue"):
                log("点击继续剧情")
                time.sleep(1.0)
                continue

            if not skip_done:
                skip_done = self._enable_skip(context)
                if skip_done:
                    skip_fails = 0
                else:
                    skip_fails += 1
                    log("没能确认剧情快进已打开, 继续等剧情自己播完")
                    if skip_fails >= 2:
                        log("剧情界面异常, 回到主循环")
                        return False
                continue

            time.sleep(1.0)

        log("等待剧情结束超时, 结束")
        return False

    def _enter_story(self, context) -> bool:
        """等剧情画面出现; 中途可能弹「是否下载语音数据」, 点无语音。"""
        deadline = time.time() + 12
        while time.time() < deadline and not context.tasker.stopping:
            image = capture(context)
            if self._close_flash_sale(context, image):
                continue
            if self._click(context, image, "voice_none"):
                log("选择「无语音」进入剧情")
                time.sleep(2.0)
                return True
            if self._in_story(context, image):
                return True
            time.sleep(0.8)

        log("点「播放剧情」后没等到剧情画面")
        return False

    def _enable_skip(self, context) -> bool:
        fallback_used = False
        expanded = False
        idle = 0
        for _ in range(8):
            if context.tasker.stopping:
                return False
            image = capture(context)

            if self._reco_hit(context, image, "chapter_title"):
                return True
            if self._skip_on(context, image):
                log("剧情快进已开启")
                return True

            detail = self._reco(context, image, "skip_blue")
            if detail and detail.hit:
                click_box(context, detail.box)
                log("点击剧情快进")
                time.sleep(1.0)
                continue

            box = self._skip_off_box(context, image)
            if box:
                click_box(context, box)
                log("点击剧情快进")
                time.sleep(1.0)
                continue

            detail = self._reco(context, image, "expand")
            if detail and detail.hit:
                click_box(context, detail.box)
                log("展开剧情工具栏")
                expanded = True
                time.sleep(1.2)
                continue

            # 刚展开工具栏但颜色/模板没认出来时, 直接点第一个图标(快进)
            if expanded:
                click_at(context, *EXPAND_FALLBACK)
                log("展开后直接点击快进")
                return True

            if self._reco_hit(context, image, "toolbar") and not fallback_used:
                fallback_used = True
                click_at(context, *EXPAND_FALLBACK)
                log("工具栏已展开但没识别到快进按钮, 点第一个图标")
                time.sleep(1.0)
                continue

            idle += 1
            if idle >= 2:
                idle = 0
                if self._story_taps >= 3:
                    return False
                self._story_taps += 1
                click_at(context, 640, 620)
                log("剧情界面被隐藏, 点击屏幕显示")
                time.sleep(1.2)
            else:
                time.sleep(0.8)

        return False

    def _dismiss_reward(self, context) -> None:
        for _ in range(3):
            if not self._click_reward(context, capture(context)):
                return

    def _click_reward(self, context, image) -> bool:
        detail = self._reco(context, image, "reward")
        if not detail or not detail.hit:
            return False
        boxes = [r.box for r in detail.filtered_results if r.box]
        if not boxes:
            return False
        lowest = max(boxes, key=lambda b: self._rect(b)[1])
        click_box(context, lowest)
        log("点击剧情奖励")
        time.sleep(1.2)
        return True

    def _close_flash_sale(self, context, image) -> bool:
        detail = self._reco(context, image, "flash_sale")
        if not detail or not detail.hit:
            return False
        click_at(context, 1247, 42)
        log("关闭限时抢购弹窗")
        time.sleep(1.2)
        return True

    def _ensure_difficulty(self, context) -> bool:
        want = "elite" if self.elite else "normal"
        name = "精英" if self.elite else "普通"
        for _ in range(4):
            if context.tasker.stopping:
                return False
            image = capture(context)
            if self._close_flash_sale(context, image):
                continue
            if not self._reco_hit(context, image, "chapter_title"):
                log("不是主线章节页, 保持当前难度")
                return True
            state = self._difficulty_state(context, image)
            if state == want:
                log(f"当前难度: {name}")
                return True
            box = self._difficulty_icon_box(context, image)
            if box:
                click_box(context, box)
            else:
                detail = self._reco(context, image, "diff_button")
                if not detail or not detail.hit:
                    log("没有找到「修改难度」按钮, 保持当前难度")
                    return True
                x, y, w, h = self._rect(detail.box)
                click_at(context, x + w + 35, y + h // 2)
            log(f"切换难度 -> {name}")
            time.sleep(2.0)
        log(f"没能切换到{name}难度")
        return False

    def _difficulty_state(self, context, image):
        if self._reco_hit(context, image, "diff_elite"):
            return "elite"
        if self._reco_hit(context, image, "diff_normal"):
            return "normal"
        return None

    def _difficulty_icon_box(self, context, image):
        for key in ("diff_elite", "diff_normal"):
            detail = self._reco(context, image, key)
            if detail and detail.hit:
                return detail.box
        return None

    def _click_battle_skip(self, context, image) -> bool:
        if self._click(context, image, "battle_skip"):
            return True
        if self._click(context, image, "battle_skip2"):
            return True
        detail = self._reco(context, image, "battle_skip_text")
        if detail and detail.hit:
            click_box(context, detail.box)
            log("识别到「跳过」, 点击")
            return True
        return False

    def _skip_on(self, context, image) -> bool:
        detail = self._reco(context, image, "skip_on")
        if not detail or not detail.hit:
            return False
        for r in detail.filtered_results:
            if not r.box:
                continue
            _, _, w, h = self._rect(r.box)
            if 28 <= w <= 60 and 20 <= h <= 40:
                return True
        return False

    def _skip_off_box(self, context, image):
        """蓝色双箭头；用宽高排除顶部栏的蓝钻石图标。"""
        detail = self._reco(context, image, "skip_off")
        if not detail or not detail.hit:
            return None
        for r in detail.filtered_results:
            if not r.box:
                continue
            box = self._rect(r.box)
            if 28 <= box[2] <= 60 and 20 <= box[3] <= 40:
                return box
        return None

    def _on_stage_page(self, context, image) -> bool:
        """主线章节页和活动关卡页都能识别: 有章节标题或开始关卡/播放剧情按钮。"""
        return any(
            self._reco_hit(context, image, key)
            for key in ("chapter_title", "start_level", "play_story")
        )

    def _story_option_boxes(self, context, image) -> list:
        detail = self._reco(context, image, "story_option")
        if not detail or not detail.hit:
            return []
        boxes = []
        for r in detail.filtered_results:
            if not r.box:
                continue
            x, y, w, h = self._rect(r.box)
            if w >= 400 and 40 <= h <= 90:
                boxes.append((x, y, w, h))
        return boxes

    def _in_story(self, context, image) -> bool:
        if self._story_option_boxes(context, image):
            return True
        if any(
            self._reco_hit(context, image, key)
            for key in ("story_continue", "skip_blue", "toolbar", "expand")
        ):
            return True
        return self._skip_on(context, image) or self._skip_off_box(context, image) is not None

    def _reco(self, context, image, key):
        return context.run_recognition(self.nodes[key], image)

    def _wait_leave(self, context, key, timeout) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline and not context.tasker.stopping:
            if not self._reco_hit(context, capture(context), key):
                return True
            time.sleep(0.8)
        return False

    @staticmethod
    def _rect(box) -> tuple:
        if hasattr(box, "w"):
            return box.x, box.y, box.w, box.h
        return tuple(box)

    def _reco_hit(self, context, image, key) -> bool:
        detail = self._reco(context, image, key)
        return bool(detail and detail.hit)

    def _click(self, context, image, key) -> bool:
        detail = self._reco(context, image, key)
        if not detail or not detail.hit:
            return False
        click_box(context, detail.box)
        return True

    @staticmethod
    def _enabled(context, node) -> bool:
        data = context.get_node_data(node)
        return bool(data and data.get("enabled"))
