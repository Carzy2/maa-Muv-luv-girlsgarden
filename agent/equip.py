# -*- coding: utf-8 -*-
"""调装页: 左侧三页 (类型装备 / 圣遗物 / 采掘), 前两页各有物理/EN/敏捷三个页签。
每页把倍率刷到 MAX、再按格子顺序强化到买不起, 最后点完成离开。

这一步逻辑是"一串带判断的连点", 用 pipeline 节点表达会很啰嗦, 所以整个放在一个
custom action 里, 坐标与页面配置由 pipeline 的 custom_action_param 传进来。

只刷某一页的做法是给 run 套一个 only 过滤, 再注册成另一个名字 —— 不能靠 pipeline_override
改 custom_action_param 里的单个键: 实测 (2026-12-05) 那个字段是整块替换, 一改就把其它坐标全冲掉。
"""
from __future__ import annotations

import time
import traceback

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

import shop
from common import capture, click_at, click_box, log, ocr_texts, parse_param, read_number, safe_action

last_equiptune = 0.0  # 上次执行调装的时间戳, 防止页面切换慢导致重复触发

DAILY_NODE = "调装-选中每日"


@AgentServer.custom_action("daily_shop_config")
class DailyShopConfig(CustomAction):
    """桩节点: 只用来通过 get_node_data 把购买清单带给调装动作, 从不真正触发。"""

    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        return True


@AgentServer.custom_action("equip_tune")
class EquipTune(CustomAction):
    only = None  # None = custom_action_param.pages 里全刷

    @safe_action
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        global last_equiptune

        p = parse_param(argv.custom_action_param)
        now = time.time()
        if now - last_equiptune < 8:
            log("调装刚执行过, 跳过重复触发(等待页面切换)")
            time.sleep(1.0)
            return True
        last_equiptune = now

        if self._purchase_enabled(context):
            try:
                data = context.get_node_data("每日购买配置") or {}
                shop.run_daily_shop(context, p.get("shop", {}), self._shop_config(data))
            except Exception:
                log("每日购买异常, 继续调装:\n" + traceback.format_exc())

        shared_subs = p.get("sub_tabs") or []
        for page in p.get("pages", []):
            if context.tasker.stopping:
                break
            if self.only and page["name"] not in self.only:
                continue
            if not self._enter_page(context, page):
                log(f"调装: {page['name']} 页签点了 3 次都还停在每日页, 跳过本页 (防止误买)")
                continue
            log(f"调装: 进入 {page['name']}")

            subs = page.get("sub_tabs", shared_subs) or [{"name": page["name"], "pos": None}]
            for sub in subs:
                if context.tasker.stopping:
                    break
                tag = page["name"] if not sub.get("pos") else f"{page['name']}-{sub['name']}"
                if sub.get("pos"):
                    click_at(context, *sub["pos"])
                    log(f"调装: 切换页签 {tag}")
                    time.sleep(0.8)
                self._max_multiplier(context, p, tag)
                self._upgrade_until_broke(context, p, tag, page.get("priority", [1, 2, 3, 4]))

        return self._leave(context, p)

    @staticmethod
    def _shop_config(data):
        """v6 的 get_node_data 返回解析后的节点结构, 参数在 action.param 里;
        兼容旧的顶层 custom_action_param 写法。"""
        if not isinstance(data, dict):
            return None
        if "custom_action_param" in data:
            return data["custom_action_param"]
        action = data.get("action")
        if isinstance(action, dict):
            param = action.get("param")
            if isinstance(param, dict):
                return param.get("custom_action_param")
        return None

    @staticmethod
    def _purchase_enabled(context) -> bool:
        try:
            data = context.get_node_data("每日购买开关")
        except Exception:
            return False
        return bool(data and data.get("enabled"))

    def _enter_page(self, context, page) -> bool:
        """点页签并确认「每日」已经不是选中态。

        卡顿时这一下点击可能没生效, 页面还停在每日页; 后面的强化点击落到每日页上
        就变成买商店道具了 (用户反馈有人买错), 所以切完必须验证, 最多重点三次。
        """
        for attempt in range(3):
            if context.tasker.stopping:
                return False
            click_at(context, *page["tab"])
            deadline = time.time() + 2.5
            while time.time() < deadline:
                time.sleep(0.5)
                image = capture(context)
                if not self._on_daily(context, image):
                    return True
            if attempt < 2:
                log(f"调装: 还停在每日页, 重新点 {page['name']} 页签 (第{attempt + 2}次)")
        return False

    @staticmethod
    def _on_daily(context, image) -> bool:
        detail = context.run_recognition(DAILY_NODE, image)
        return bool(detail and detail.hit)

    def _leave(self, context, p: dict) -> bool:
        """点一次完成然后只等结果; 页面切走要 1~2 秒, 以前点完不到 1 秒就补第二下, 那一下
        落在已经切回来的迷宫界面上 (2026-12-03 实测每次都点两下)。"""
        for attempt, wait in ((1, 5.0), (2, 3.0)):
            click_at(context, *p["done"])
            log("调装: 点击完成" + ("" if attempt == 1 else " (第一次没点到, 补一次)"))
            if self._wait_left(context, p, wait):
                return True
        log("调装: 仍停留在调装页, 交回状态机")
        return True

    def _wait_left(self, context, p: dict, seconds: float) -> bool:
        deadline = time.time() + seconds
        while time.time() < deadline:
            time.sleep(0.8)
            image = capture(context)
            if self._confirm_end(context, image, p):
                return True
            if not ocr_texts(context, image, "文字OCR", roi=p["tune_page_roi"],
                              expected=["类型装备"]):
                log("调装: 已离开调装页")
                return True
        return False

    def _max_multiplier(self, context, p: dict, tab_name: str) -> None:
        """把倍率连点到 MAX (最多 6 次)。"""
        for _ in range(6):
            if context.tasker.stopping:
                return
            image = capture(context)
            if ocr_texts(context, image, "文字OCR", roi=p["mult_max_roi"], expected=["MAX"]):
                log(f"调装[{tab_name}]: 倍率 MAX")
                return
            click_at(context, *p["mult_click"])
            time.sleep(0.5)

    def _upgrade_until_broke(self, context, p: dict, tab_name: str, priority) -> None:
        """按 priority 强化买得起的第一格, 直到没有买得起的。
        点了之后货币和花费都没变 = 这格现在买不了(满级/条件不满足), 拉黑名单别再空点:
        2026-12-03 实测 装备#1 花费20 连点 8 次, 货币 683 纹丝不动。"""
        dead: set[int] = set()
        clicked = None  # (slot, 点之前的货币, 点之前的花费)
        for _ in range(10):
            if context.tasker.stopping:
                return
            image = capture(context)
            if self._on_daily(context, image):
                log(f"调装[{tab_name}]: 当前在每日页, 停止本页强化 (避免误买)")
                return
            currency = read_number(context, image, p["currency_roi"])
            if currency is None:
                log(f"调装[{tab_name}]: 货币读不到, 换页签")
                return
            costs = {slot: read_number(context, image, p["slots"][str(slot)]["cost_roi"])
                     for slot in priority}
            if clicked:
                slot, was_currency, was_cost = clicked
                if currency == was_currency and costs.get(slot) == was_cost:
                    log(f"调装[{tab_name}]: 装备#{slot} 点了没变化 (花费{was_cost}, 货币{was_currency}), 跳过这格")
                    dead.add(slot)
            picked = None
            for slot in priority:
                cost = costs[slot]
                if slot in dead or cost is None or cost > currency:
                    continue
                bx, by, bw, bh = p["slots"][str(slot)]["button"]
                click_at(context, bx + bw // 2, by + bh // 2)
                log(f"调装[{tab_name}]: 强化 装备#{slot} (花费{cost}, 货币{currency})")
                picked = (slot, currency, cost)
                break
            if picked is None:
                log(f"调装[{tab_name}]: 无买得起的强化 (货币{currency}, 花费{costs}, 跳过{sorted(dead)}), 换页签")
                return
            clicked = picked
            time.sleep(0.8)

    def _confirm_end(self, context, image, p: dict) -> bool:
        """龙宫矿有剩余时点完成会弹确认框, 点右侧 OK 确认结束; 点到返回 True。"""
        ok = ocr_texts(context, image, "文字OCR", roi=p["confirm_ok_roi"], expected=["OK"])
        if ok:
            click_box(context, ok[0].box)
            log("调装: 确认弹窗点 OK, 结束")
            time.sleep(2.0)
            return True

        # 兜底: 有些弹窗只认得"取消", OK 在它右边
        cancel = ocr_texts(context, image, "文字OCR", roi=p["confirm_cancel_roi"],
                           expected=["取消"])
        if cancel:
            cx, cy, cw, ch = cancel[0].box
            click_at(context, cx + cw // 2 + 230, cy + ch // 2)
            log("调装: 确认弹窗点取消右侧 OK, 结束")
            time.sleep(2.0)
            return True
        return False


# 下面四个只是换了个"刷哪几页"的过滤, 通用 UI 的"调装范围"选项就是在换注册名
@AgentServer.custom_action("equip_tune_combat")
class EquipTuneCombat(EquipTune):
    only = ("类型装备", "圣遗物")


@AgentServer.custom_action("equip_tune_type")
class EquipTuneType(EquipTune):
    only = ("类型装备",)


@AgentServer.custom_action("equip_tune_relic")
class EquipTuneRelic(EquipTune):
    only = ("圣遗物",)


@AgentServer.custom_action("equip_tune_mine")
class EquipTuneMine(EquipTune):
    only = ("采掘",)
