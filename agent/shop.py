# -*- coding: utf-8 -*-
"""调装页「每日」商店: 按配置购买技能报告、磁盘、单元。

坐标与页面配置由 maze.json 的「调装页」节点 custom_action_param.shop 传入;
购买清单来自「每日购买配置」桩节点的 custom_action_param (由 interface.json 的
选项覆盖), 是否启用看「每日购买开关」桩节点。
"""
from __future__ import annotations

import re
import time
from datetime import date

from common import capture, click_at, log, ocr_texts, parse_param, read_number

DAILY_NODE = "调装-选中每日"
_bought_day = None
_bought_pages = set()
OCR_NODE = "文字OCR"
PAGE_ORDER = ("report1", "report2", "disk", "unit")
PAGE_NAMES = {
    "report1": "技能报告I",
    "report2": "技能报告II",
    "disk": "磁盘",
    "unit": "单元",
}
REPORT_GRID = {
    "勇猛": (0, 0),
    "聪慧": (0, 1),
    "害羞": (1, 0),
    "可爱": (1, 1),
    "逗趣": (2, 0),
    "机敏": (2, 1),
}
FULL_WORDS = ("最大", "无限", "不限", "满", "全部", "max", "MAX", "Max")


def reset_daily_state() -> None:
    global _bought_day, _bought_pages
    _bought_day = None
    _bought_pages = set()


def _prepare_day() -> None:
    global _bought_day, _bought_pages
    today = date.today()
    if _bought_day != today:
        _bought_day = today
        _bought_pages = set()


def _int_or_none(text):
    m = re.search(r"\d+", str(text or ""))
    return int(m.group()) if m else None


def _parse_one_count(raw, limit, default=None):
    """返回正整数 / 0(不买) / None(买满剩余)。"""
    if raw is None:
        return default
    s = str(raw).strip()
    if not s:
        return default
    if any(w in s for w in FULL_WORDS):
        return None
    n = _int_or_none(s)
    if n is None:
        return default
    if n <= 0:
        return 0
    return min(n, limit)


def parse_reports(raw) -> list:
    """解析 "勇猛=10,聪慧=5"; 返回 [(名称, 数量或 None), ...] 按配置顺序去重合并。"""
    text = str(raw or "").strip()
    if not text:
        return []
    merged = {}
    for token in re.split(r"[,，;；\n]+", text):
        token = token.strip()
        if not token:
            continue
        parts = re.split(r"[=＝:：]", token, maxsplit=1)
        if len(parts) == 2:
            name_part, count_part = parts
        else:
            m = re.match(r"^(.+?)\s*(\d+)$", token)
            if not m:
                log(f"每日购买: 无法识别配置项 {token!r}, 应为 名称=数量")
                continue
            name_part, count_part = m.group(1), m.group(2)
        name = next((k for k in REPORT_GRID if k in name_part), None)
        if name is None:
            log(f"每日购买: 未知技能报告 {name_part!r}, 可选: {'/'.join(REPORT_GRID)}")
            continue
        count_part = count_part.strip()
        if any(w in count_part for w in FULL_WORDS):
            count = None
        else:
            count = _int_or_none(count_part)
            if count is None:
                log(f"每日购买: {token!r} 缺少数量, 跳过")
                continue
            count = max(0, count)
        if count == 0:
            continue
        if name in merged:
            if merged[name] is None or count is None:
                merged[name] = None
            else:
                merged[name] += count
        else:
            merged[name] = count
    return list(merged.items())


def normalize_config(raw) -> dict:
    cfg = parse_param(raw) if raw else {}
    if not isinstance(cfg, dict):
        cfg = {}
    out = {
        "report1": parse_reports(cfg.get("report1", "")),
        "report2": parse_reports(cfg.get("report2", "")),
    }
    for key in ("disk", "unit"):
        n = _parse_one_count(cfg.get(key, ""), 99, default=0)
        out[key] = [(key, n)] if n is None or n > 0 else []
    return out


def _tab_selected(image, rect) -> bool:
    """选中的顶部页签是饱和蓝色; 未选中是浅灰蓝。真实截图为 BGR。"""
    try:
        x, y, w, h = (int(v) for v in rect)
        crop = image[y + 5:y + h - 5, x + 5:x + w - 5]
        if crop is None or crop.size == 0:
            return False
        b = crop[..., 0].astype(int)
        r = crop[..., 2].astype(int)
        return float(((b - r) > 80).mean()) > 0.5
    except Exception:
        return False


def _on_daily(context, image) -> bool:
    detail = context.run_recognition(DAILY_NODE, image)
    return bool(detail and detail.hit)


def _enter_daily(context, layout) -> bool:
    for attempt in range(3):
        if context.tasker.stopping:
            return False
        image = capture(context)
        if _on_daily(context, image):
            return True
        click_at(context, *layout["daily_tab"])
        log("每日购买: 点击「每日」页签")
        deadline = time.time() + 2.5
        while time.time() < deadline:
            time.sleep(0.5)
            image = capture(context)
            if _on_daily(context, image):
                return True
        if attempt < 2:
            log("每日购买: 还不在每日页, 重新点击页签")
    return False


def _select_tab(context, layout, key) -> bool:
    tab = layout["tabs"][key]
    for attempt in range(3):
        if context.tasker.stopping:
            return False
        image = capture(context)
        if _tab_selected(image, tab["rect"]):
            return True
        click_at(context, *tab["pos"])
        log(f"每日购买: 切换页签到 {PAGE_NAMES[key]}")
        time.sleep(0.8)
        image = capture(context)
        if _tab_selected(image, tab["rect"]):
            return True
        if attempt < 2:
            log(f"每日购买: 还不在 {PAGE_NAMES[key]} 页, 重试")
    return False


def _read_daily_count(context, layout):
    image = capture(context)
    texts = ocr_texts(context, image, OCR_NODE, roi=layout["count_roi"])
    raw = " ".join(r.text or "" for r in texts)
    m = re.search(r"(\d+)\s*/\s*(\d+)", raw)
    if not m:
        return None, raw
    return (int(m.group(1)), int(m.group(2))), raw


def _read_multiplier(context, layout):
    image = capture(context)
    texts = ocr_texts(context, image, OCR_NODE, roi=layout["mult_roi"])
    raw = "".join(r.text or "" for r in texts).upper().replace(" ", "").replace("×", "X")
    if "MAX" in raw:
        return "MAX"
    m = re.search(r"X?(\d+)", raw)
    if m:
        return str(int(m.group(1)))
    return None


def _set_multiplier(context, layout, target: str) -> bool:
    for _ in range(8):
        if context.tasker.stopping:
            return False
        cur = _read_multiplier(context, layout)
        if cur == target:
            return True
        click_at(context, *layout["mult_click"])
        log(f"每日购买: 切换购买倍率 {cur or '?'} -> {target}")
        time.sleep(0.6)
    return _read_multiplier(context, layout) == target


def _wait_count_change(context, layout, before: int, timeout: float = 3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.7)
        if context.tasker.stopping:
            return None
        pair, _ = _read_daily_count(context, layout)
        if pair is None:
            continue
        remaining = pair[0]
        if remaining != before:
            return remaining
    return None


def _click_buy(context, layout, grid) -> None:
    row, col = grid
    click_at(context, int(layout["columns"][col]), int(layout["rows"][row]))


def _buy_item_max(context, layout, key, name, grid, remaining: int) -> int:
    tag = f"{PAGE_NAMES[key]}-{name}"
    cur = remaining
    for _ in range(4):
        if context.tasker.stopping or cur <= 0:
            break
        _click_buy(context, layout, grid)
        log(f"每日购买[{tag}]: MAX 购买 (剩余 {cur})")
        nxt = _wait_count_change(context, layout, cur)
        if nxt is None or nxt >= cur:
            log(f"每日购买[{tag}]: 点了购买次数没变化, 停止本页")
            return cur
        cur = nxt
    if cur == 0:
        log(f"每日购买[{tag}]: MAX 购买完成")
    else:
        log(f"每日购买[{tag}]: MAX 购买后仍剩余 {cur} 次")
    return cur


def _buy_item_exact(context, layout, key, name, grid, want: int, remaining: int) -> int:
    tag = f"{PAGE_NAMES[key]}-{name}"
    left = want
    cur = remaining
    while left > 0 and cur > 0:
        if context.tasker.stopping:
            return cur
        if left >= 10:
            chunk = 10
            if not _set_multiplier(context, layout, "10"):
                log(f"每日购买[{tag}]: 倍率切不到 10, 改用 ×1")
                chunk = 1
        else:
            chunk = 1
        if chunk == 1 and not _set_multiplier(context, layout, "1"):
            log(f"每日购买[{tag}]: 倍率切不到 1, 放弃本页")
            return cur
        _click_buy(context, layout, grid)
        log(f"每日购买[{tag}]: 购买 ×{chunk} (已买 {want - left}, 剩余次数 {cur})")
        nxt = _wait_count_change(context, layout, cur)
        if nxt is None or nxt >= cur:
            log(f"每日购买[{tag}]: 点了购买次数没变化, 停止本页")
            return cur
        dropped = cur - nxt
        if dropped != chunk:
            log(f"每日购买[{tag}]: 倍率 ×{chunk} 但次数减少 {dropped}, 按实际扣减")
        cur = nxt
        left = max(0, left - dropped)
    log(f"每日购买[{tag}]: 完成, 页面剩余次数 {cur}")
    return cur


def _buy_page(context, layout, key, items) -> bool:
    if not _select_tab(context, layout, key):
        log(f"每日购买: 没能切到 {PAGE_NAMES[key]} 页, 跳过本页")
        return False
    pair, raw = _read_daily_count(context, layout)
    if pair is None:
        log(f"每日购买[{PAGE_NAMES[key]}]: 读不到今日购买次数 ({raw!r}), 跳过本页")
        return False
    remaining, limit = pair
    log(f"每日购买[{PAGE_NAMES[key]}]: 今日剩余次数 {remaining}/{limit}")
    if remaining <= 0:
        log(f"每日购买[{PAGE_NAMES[key]}]: 今日次数已用完")
        return True

    if key in ("disk", "unit"):
        count = items[0][1]
        if count is None:
            want = remaining
        else:
            want = min(count, remaining)
        planned = [(layout[key + "_item"], want)] if want > 0 else []
    else:
        pool = remaining
        planned = []
        for name, count in items:
            if pool <= 0:
                break
            want = pool if count is None else min(count, pool)
            if want > 0:
                planned.append((name, want))
                pool -= want
        configured = sum(c for _, c in items if c is not None)
        if configured > remaining:
            log(f"每日购买[{PAGE_NAMES[key]}]: 配置总数 {configured} 超过剩余 {remaining}, 已截断")

    if not planned:
        log(f"每日购买[{PAGE_NAMES[key]}]: 没有需要购买的数量")
        return True

    costs = layout.get("costs") or {}
    unit_cost = int(costs.get(key, 0) or 0)
    if unit_cost > 0 and layout.get("currency_roi"):
        image = capture(context)
        currency = read_number(context, image, layout["currency_roi"])
        need = sum(want for _, want in planned) * unit_cost
        if currency is not None and currency < need:
            log(
                f"每日购买[{PAGE_NAMES[key]}]: 钻石不足 "
                f"(需要 {need}, 当前 {currency}), 跳过本页, 下次再试"
            )
            return False

    single = len(items) == 1
    plan_text = ", ".join(f"{n}x{c}" for n, c in planned)
    log(f"每日购买[{PAGE_NAMES[key]}]: 计划 {plan_text}")

    cur = remaining
    for name, want in planned:
        if context.tasker.stopping or cur <= 0:
            break
        grid = REPORT_GRID.get(name, (0, 0))
        if single and want == cur and _set_multiplier(context, layout, "MAX"):
            cur = _buy_item_max(context, layout, key, name, grid, cur)
        else:
            if single and want == cur:
                log(f"每日购买[{PAGE_NAMES[key]}-{name}]: 倍率切不到 MAX, 改用逐个购买")
            cur = _buy_item_exact(context, layout, key, name, grid, want, cur)
    if cur < remaining:
        return True
    log(f"每日购买[{PAGE_NAMES[key]}]: 本次没有成功购买, 不标记今日已买, 下次再试")
    return False


def run_daily_shop(context, layout, raw_config) -> None:
    cfg = normalize_config(raw_config)
    active = {k: cfg[k] for k in PAGE_ORDER if cfg.get(k)}
    if not active:
        log("每日购买: 没有配置任何要买的物品, 跳过")
        return
    if not layout.get("tabs"):
        log("每日购买: 缺少 shop 布局配置, 跳过")
        return
    _prepare_day()
    if all(k in _bought_pages for k in active):
        log("每日购买: 配置的页面今天都已经买过了, 跳过")
        return
    if not _enter_daily(context, layout):
        log("每日购买: 没能进入每日页, 跳过购买")
        return
    desc = []
    if cfg["report1"]:
        desc.append("技能报告I=" + ",".join(f"{n}:{c}" for n, c in cfg["report1"]))
    if cfg["report2"]:
        desc.append("技能报告II=" + ",".join(f"{n}:{c}" for n, c in cfg["report2"]))
    if cfg["disk"]:
        desc.append(f"磁盘={cfg['disk'][0][1]}")
    if cfg["unit"]:
        desc.append(f"单元={cfg['unit'][0][1]}")
    log("每日购买开始: " + "; ".join(desc))
    for key in PAGE_ORDER:
        if context.tasker.stopping:
            break
        if not active.get(key):
            continue
        if key in _bought_pages:
            log(f"每日购买[{PAGE_NAMES[key]}]: 今天已经买过了, 跳过")
            continue
        if _buy_page(context, layout, key, cfg[key]):
            _bought_pages.add(key)
    log("每日购买结束")
