# -*- coding: utf-8 -*-
"""模拟战斗挂机: 按勾选的类别依次推关, 次数用完或战斗失败就换下一个类别。"""
from __future__ import annotations

import time

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from common import capture, click_at, click_box, log, ocr_texts, parse_param, safe_action

OCR_NODE = "文字OCR"
SKIP_NODE = "模拟战斗跳过"
DEFEAT_NODE = "模拟战斗失败"
CATEGORY_NODE = "模拟战斗类别页"


def _find_box(context, image, roi, expected):
    hits = ocr_texts(context, image, OCR_NODE, roi=roi, expected=expected)
    return hits[0].box if hits else None


@AgentServer.custom_action("simulate_battle")
class SimulateBattle(CustomAction):
    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        param = parse_param(argv.custom_action_param)
        cats = [c for c in param.get("categories", []) if self._picked(context, c)]
        if not cats:
            log("没有勾选任何模拟战斗类别, 结束")
            return True

        self._load_formation_config(context, param)

        log("模拟战斗顺序: " + " -> ".join(c["name"] for c in cats))
        if not self._to_categories(context, param):
            log("没能走到模拟战斗类别页, 结束")
            return True

        for cat in cats:
            if context.tasker.stopping:
                return True
            retries = 0
            while True:
                outcome = self._run_category(context, param, cat)
                log(f"=== {cat['name']} 结束: {outcome} ===")
                if outcome != "home":
                    break
                retries += 1
                if retries > 3:
                    log("连续多次被弹回主界面, 跳过这个类别")
                    break
                log("被网络错误弹回主界面, 重新进入模拟战斗")
                if not self._to_categories(context, param):
                    log("无法回到类别页, 终止任务")
                    return True
            if outcome in ("timeout", "stopped"):
                log("战斗流程异常, 终止任务")
                context.tasker.post_stop()
                return False
            if not self._to_categories(context, param):
                log("无法回到类别页, 终止任务")
                return True

        log("勾选的模拟战斗类别都处理完了")
        return True

    @staticmethod
    def _enabled(context, node) -> bool:
        data = context.get_node_data(node)
        return bool(data and data.get("enabled"))

    def _picked(self, context, cat) -> bool:
        picked = self._enabled(context, cat["flag"])
        log(f"  类别 {cat['name']}: {'勾选' if picked else '未勾选'}")
        return picked

    def _load_formation_config(self, context, param) -> None:
        conf = param["formation"]
        self.auto_formation = self._enabled(context, conf["one_key"])
        self.formation = None
        for item in conf["types"]:
            if self._enabled(context, item["flag"]):
                self.formation = item
                break
        if self.formation is None:
            self.formation = conf["types"][-1]
        log(
            f"  一键编队: {'开' if self.auto_formation else '关'}"
            f", 类型 {self.formation['name']}"
        )

    def _run_category(self, context, param, cat) -> str:
        unlimited = bool(cat.get("unlimited"))
        if unlimited:
            log(f"  {cat['name']} 不限次数, 一直打到失败")
        click_at(context, *cat["pos"])
        if not self._wait_stage_list(context, param, 8):
            if self._at_home(context, param):
                return "home"
            log("点类别后没看到关卡列表, 放弃这个类别")
            return "no_stage_list"

        if unlimited:
            max_battles = int(param.get("unlimited_max_battles", 99))
        else:
            max_battles = int(param.get("max_battles", 12))
        for _ in range(max_battles):
            if context.tasker.stopping:
                return "stopped"

            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue
            if not unlimited and _find_box(context, image, param["roi"]["count"], [param["texts"]["count"]]):
                log("今日次数已用完")
                return "exhausted"
            if not _find_box(context, image, param["roi"]["stage_list"], [param["texts"]["stage_list"]]):
                if self._at_home(context, param):
                    return "home"
                log("没看到关卡列表, 放弃这个类别")
                return "no_stage_list"

            if not self._click_text(context, param, param["texts"]["stage_list"], param["roi"]["stage_list"], 8):
                return "home" if self._at_home(context, param) else "no_stage_list"
            time.sleep(2.2)

            self._prepare_formation(context, param)

            if not self._click_text(context, param, param["texts"]["out"], param["roi"]["out"], 8):
                return "home" if self._at_home(context, param) else "no_out_button"
            time.sleep(2.0)

            outcome = self._wait_battle(context, param)
            if outcome != "victory":
                return outcome

            if not self._wait_stage_list(context, param, 10):
                return "no_stage_list"

        return "max_battles"

    def _prepare_formation(self, context, param) -> None:
        if not self.auto_formation:
            return
        if not self._click_text(context, param, param["texts"]["formation"], param["roi"]["formation"], 6):
            return
        time.sleep(1.5)

        if not self._wait_dialog(context, param, 4):
            log("没等到一键编队类型弹窗, 跳过")
            return
        click_at(context, *self.formation["icon"])
        time.sleep(2.0)

    def _wait_dialog(self, context, param, timeout) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if context.tasker.stopping:
                return False
            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue
            if _find_box(context, image, param["roi"]["dialog_title"], [param["texts"]["dialog_title"]]):
                return True
            time.sleep(0.6)
        return False

    def _wait_stage_list(self, context, param, timeout) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if context.tasker.stopping:
                return False
            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue
            if _find_box(context, image, param["roi"]["stage_list"], [param["texts"]["stage_list"]]):
                return True
            if _find_box(context, image, param["roi"]["count"], ["今日还剩"]) and not self._on_formation(
                context, image, param
            ):
                return True
            time.sleep(0.7)
        return False

    def _on_formation(self, context, image, param) -> bool:
        return bool(_find_box(context, image, param["roi"]["formation_page"], ["关卡准备"]))

    def _at_home(self, context, param) -> bool:
        image = capture(context)
        return bool(_find_box(context, image, param["roi"]["bottom_nav"], ["商店", "招募"]))

    def _wait_battle(self, context, param) -> str:
        deadline = time.time() + float(param.get("battle_timeout", 240))
        while time.time() < deadline:
            if context.tasker.stopping:
                return "stopped"
            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue

            if self._is_defeat(context, image):
                log("战斗失败")
                return "defeat"

            if self._on_formation(context, image, param):
                self._prepare_formation(context, param)
                box = _find_box(context, image, param["roi"]["out"], [param["texts"]["out"]])
                if box:
                    click_box(context, box)
                else:
                    self._click_text(context, param, param["texts"]["out"], param["roi"]["out"], 3)
                time.sleep(1.5)
                continue

            if (
                _find_box(context, image, param["roi"]["stage_list"], [param["texts"]["stage_list"]])
                or _find_box(context, image, param["roi"]["count"], ["今日还剩"])
            ):
                log("战斗胜利")
                return "victory"

            if _find_box(context, image, param["roi"]["bottom_nav"], ["商店", "招募"]):
                log("战斗中回到了主界面")
                return "home"

            box = _find_box(context, image, param["roi"]["next"], [param["texts"]["next"]])
            if box:
                click_box(context, box)
                time.sleep(1.2)
                continue

            detail = context.run_recognition(SKIP_NODE, image)
            if detail and detail.hit:
                click_box(context, detail.box)
                time.sleep(0.5)
                continue

            box = _find_box(context, image, param["roi"]["skip_text"], ["SKIP", "跳过"])
            if box:
                click_box(context, box)
                time.sleep(0.5)
                continue

            box = _find_box(context, image, param["roi"]["popup"], ["确认", "确定", "领取", "下一步"])
            if box:
                click_box(context, box)
                time.sleep(0.8)
                continue

            time.sleep(1.0)

        log("等战斗结束超时")
        return "timeout"

    @staticmethod
    def _is_defeat(context, image) -> bool:
        detail = context.run_recognition(DEFEAT_NODE, image)
        return bool(detail and detail.hit)

    def _to_categories(self, context, param) -> bool:
        for _ in range(8):
            if context.tasker.stopping:
                return False
            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue

            box = _find_box(context, image, param["roi"]["result"], [param["texts"]["result"]])
            if box:
                click_box(context, box)
                time.sleep(2.0)
                continue

            stage = _find_box(context, image, param["roi"]["stage_list"], [param["texts"]["stage_list"]])
            counter = _find_box(context, image, param["roi"]["count"], ["今日还剩"])
            if stage or counter:
                click_at(context, *param["back"])
                time.sleep(1.5)
                continue

            detail = context.run_recognition(CATEGORY_NODE, image)
            if detail and detail.hit:
                return True

            if _find_box(context, image, param["roi"]["level_page"], ["主线关卡", "迷宫探索"]):
                click_at(context, *param["home"]["simulate_card"])
                time.sleep(2.0)
                continue

            # 只有看到底部导航(商店/招募)才敢盲点, 否则可能还停在结算页
            if _find_box(context, image, param["roi"]["bottom_nav"], ["商店", "招募"]):
                click_at(context, *param["home"]["level_tab"])
                time.sleep(1.5)
                click_at(context, *param["home"]["simulate_card"])
                time.sleep(2.0)
            else:
                time.sleep(1.2)

        log("没能回到模拟战斗类别页")
        return False

    def _click_text(self, context, param, text, roi, timeout) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if context.tasker.stopping:
                return False
            image = capture(context)
            if self._close_flash_sale(context, param, image):
                continue
            box = _find_box(context, image, roi, [text])
            if box:
                click_box(context, box)
                return True
            time.sleep(0.6)
        return False

    def _close_flash_sale(self, context, param, image) -> bool:
        box = _find_box(context, image, param["roi"]["flash_sale"], [param["texts"]["flash_sale"]])
        if not box:
            return False
        click_at(context, *param["flash_close"])
        log("关闭限时抢购弹窗")
        time.sleep(1.2)
        return True
