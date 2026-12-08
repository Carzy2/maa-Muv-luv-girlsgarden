# -*- coding: utf-8 -*-
"""两个需要"动脑子"的识别: 遗物三选一、路线选择。

都是 OCR 拿到候选文字后按策略挑一个, 返回要点的框; 返回 None 表示"当前画面不是这个界面",
框架才会继续往后试别的节点。
"""
from __future__ import annotations

import re

from maa.agent.agent_server import AgentServer
from maa.custom_recognition import CustomRecognition
from maa.define import RectType

from common import log, ocr_texts, parse_param, safe_reco

DEFAULT_CENTERS = [(290, 350), (640, 350), (992, 350)]

pick_count = 0  # 本轮已做过的遗物选择次数
incomplete = 0  # 连续"三张卡没读全"的次数, 读太久不齐就退让, 别死等


def reset_round() -> None:
    global pick_count, incomplete
    pick_count = 0
    incomplete = 0


def _miss(reason: str):
    # 必须返回 None: 返回 (0,0,0,0) 会被框架当成命中并去点左上角
    log(f"  [miss] {reason}")
    return None


def _col_of(x_center: float, centers: list) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i][0] - x_center))


@AgentServer.custom_recognition("relic_pick")
class RelicPick(CustomRecognition):
    """遗物三选一: 按 picks 里第 pick_count 条策略选卡, 点卡片中心而非左上角标题。

    每条策略的 texts 按优先级排列: 先拿第一个关键词扫三张卡, 都没有才试第二个。
    """

    @safe_reco
    def analyze(self, context, argv: CustomRecognition.AnalyzeArg):
        global pick_count, incomplete

        if context.tasker.stopping:
            return _miss("任务已停止")

        param = parse_param(argv.custom_recognition_param)
        picks = param.get("picks") or [{"text": "齿轮"}]
        centers = [tuple(c) for c in param.get("card_centers", DEFAULT_CENTERS)]
        rule = picks[min(pick_count, len(picks) - 1)]

        # 卡片名至少两个字: 路线页顶栏常被 OCR 成一串"口/鞋/酸"这种单字图标, 全得滤掉
        results = [
            r for r in ocr_texts(context, argv.image, param.get("ocr_node", "选项OCR"))
            if len((r.text or "").strip()) >= 2 and re.search(r"[一-鿿]", r.text)
        ]
        raw_keys = rule.get("texts") or ([rule["text"]] if rule.get("text") else [])
        key_list = [
            k.strip()
            for item in raw_keys
            for k in re.split(r"[,，、;；]+", item)
            if k.strip()
        ]
        match = None
        hit_key = None
        for key in key_list:
            match = next((r for r in results if key in (r.text or "")), None)
            if match is not None:
                hit_key = key
                break
        cols = sorted({_col_of(r.box[0] + r.box[2] / 2, centers) for r in results})

        # 真正的三选一是三列各有一个名字; 只读齐两列多半是切页动画中, 再等一帧。
        # 认到关键字就直接命中 (名字里有"齿轮"本身就是强信号)。
        # 只覆盖一列的 (主界面"探索开始区域"、路线页的"口口") 一律不算, 永不退让。
        if match is None and len(cols) < len(centers):
            if len(cols) < 2:
                return _miss(f"不像三选一界面 (只覆盖{len(cols)}列): {[r.text for r in results]}")
            incomplete += 1
            if incomplete < 10:
                return _miss(f"三张卡没读全 (列{cols}): {[r.text for r in results]}")
        incomplete = 0

        col = None
        hit_text = ""
        if "index" in rule:
            col = rule["index"] if 0 <= rule["index"] < len(centers) else 0
        elif match is not None:
            col = _col_of(match.box[0] + match.box[2] / 2, centers)
            hit_text = f"{match.text} (命中{hit_key})"
        elif key_list or cols:  # 没命中关键词(或没配关键词) -> 点已认到的最左边那张
            col = cols[0]
            label = key_list or "关键词"
            hit_text = f"(未找到{label}, 识别到 {[r.text for r in results]}, 点卡{col + 1})"

        cx, cy = centers[col]
        box: RectType = (cx - 1, cy - 1, 2, 2)
        pick_count += 1
        log(f"遗物第{pick_count}选 {rule!r} -> 卡{col + 1} {hit_text} @ {box}")
        return CustomRecognition.AnalyzeResult(box=box, detail=hit_text or "card")


@AgentServer.custom_recognition("route_pick")
class RoutePick(CustomRecognition):
    """路线选择页: 按 priority 点目标卡片; 卡片已选中(带 SELECT)时放行给路线确认节点。"""

    @safe_reco
    def analyze(self, context, argv: CustomRecognition.AnalyzeArg):
        if context.tasker.stopping:
            return _miss("任务已停止")

        param = parse_param(argv.custom_recognition_param)

        # 进度是 "当前/总数", 迷宫深度会变(5/10/15层), 所以按"还剩几层"判断, 不用固定阈值。
        # 到 boss 层时中间那张已走过的卡是自动选中的, 再去点它只会原地打转, 直接放行给路线确认。
        prog = ocr_texts(context, argv.image, param.get("progress_node", "进度OCR"))
        frac = re.search(r"(\d+)\s*/\s*(\d+)", " ".join(r.text or "" for r in prog))
        if frac:
            cur, total = int(frac.group(1)), int(frac.group(2))
            if total - cur <= param.get("boss_ahead", 1):
                return _miss(f"进度{cur}/{total}, 下一层就是 boss, 直接走路线确认")

        priority = param.get("priority") or ["RISKY BATTLE", "BATTLE"]
        selected_text = param.get("selected_text", "SELECT")

        def norm(s: str) -> str:
            return re.sub(r"[^A-Z0-9一-鿿]+", "", s.upper())

        results = ocr_texts(context, argv.image, param.get("ocr_node", "路线OCR"))
        if not results:
            return _miss("路线页 OCR 无结果")

        cands = [(norm(r.text), r) for r in results if (r.text or "").strip()]
        sel = norm(selected_text)
        for p in priority:
            pn = norm(p)
            hit = next((r for t, r in cands if pn and pn in t), None)
            if hit is None:
                continue
            lcx, lcy = hit.box[0] + hit.box[2] / 2, hit.box[1] + hit.box[3] / 2
            # 日志里这个标记常被读成 VSELECT / ZSELECT! 之类, 所以用包含而不是相等
            already = any(
                sel and sel in t
                and abs(r.box[0] + r.box[2] / 2 - lcx) < 300
                and r.box[1] + r.box[3] / 2 > lcy
                for t, r in cands
            )
            if already:
                return _miss(f"路线 {hit.text!r} 卡片已选中, 交给路线确认")
            log(f"路线选择 -> 点卡片 {hit.text!r} (优先 {p}) @ {tuple(hit.box)}")
            return CustomRecognition.AnalyzeResult(box=tuple(hit.box), detail=hit.text)

        return _miss(f"没找到优先路线 {priority}, 识别到: {[r.text for _, r in cands]}")

@AgentServer.custom_recognition("quit_ready")
class QuitReady(CustomRecognition):
    @safe_reco
    def analyze(self, context, argv: CustomRecognition.AnalyzeArg):
        if context.tasker.stopping:
            return _miss("任务已停止")
 
        param = parse_param(argv.custom_recognition_param)
        text = param.get("text", "中断探索")
        minimum = param.get("min_progress", 2)
 
        prog = ocr_texts(context, argv.image, param.get("progress_node", "进度OCR"))
        frac = re.search(r"(\d+)\s*/\s*(\d+)", " ".join(r.text or "" for r in prog))
        if not frac:
            return _miss(f"读不到进度: {[r.text for r in prog]}")
        cur, total = int(frac.group(1)), int(frac.group(2))
 
        if cur < minimum:
            return _miss(f"进度{cur}/{total}, 还没打够 {minimum} 层")
 
        hits = ocr_texts(context, argv.image, param.get("ocr_node", "文字OCR"), expected=[text])
        if not hits:
            return _miss("进度够了, 但没看到中断探索")
 
        log(f"进度{cur}/{total}, 点中断探索")
        return CustomRecognition.AnalyzeResult(box=tuple(hits[0].box), detail=f"{cur}/{total}")
