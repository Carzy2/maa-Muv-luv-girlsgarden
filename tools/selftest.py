# -*- coding: utf-8 -*-
"""本地自检: 不用开游戏、不用装通用 UI, 验证 Agent 通道 / 资源包 / OCR 是否可用。

通用 UI 干的事就是: 加载 resource 资源包 -> 绑一个窗口 -> 起 agent 子进程 -> 通过 IPC
把自定义识别/动作委托给子进程。这里用桌面窗口当替身把这条链路走一遍。

用法:
    python tools/selftest.py                    # 绑桌面(Program Manager)
    python tools/selftest.py --window MUV       # 游戏开着时更接近真实
"""
from __future__ import annotations

import argparse
import atexit
import os
import subprocess
import sys
import time
from pathlib import Path

from maa.agent_client import AgentClient
from maa.controller import (
    MaaWin32InputMethodEnum,
    MaaWin32ScreencapMethodEnum,
    Win32Controller,
)
from maa.resource import Resource
from maa.tasker import Tasker
from maa.toolkit import Toolkit

BASE = Path(__file__).parent.parent
RESOURCE_DIR = BASE / "assets" / "resource"

EXPECT_ACTIONS = {
    "ensure_window", "maze_init", "start_run", "recover", "daily_shop_config", "hotkey_config",
    # 调装范围选项就是在这几个注册名之间切换, 少一个 UI 里选到就会静默不干活
    "equip_tune", "equip_tune_combat", "equip_tune_type", "equip_tune_relic", "equip_tune_mine",
}
EXPECT_RECOS = {"relic_pick", "route_pick", "maze_rounds_done", "hotkey_stop"}

PROCS: list[subprocess.Popen] = []


@atexit.register
def kill_agents():
    for proc in PROCS:
        if proc.poll() is None:
            proc.terminate()


def find_window(keyword: str):
    for w in Toolkit.find_desktop_windows():
        if keyword and keyword.lower() in (w.window_name or "").lower():
            return w
    return None


def start_agent(script: str, identifier: str) -> subprocess.Popen:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.Popen(
        [sys.executable, str(BASE / script), identifier], cwd=BASE, env=env
    )


def wait_connected(client: AgentClient, proc: subprocess.Popen) -> bool:
    for _ in range(60):
        if proc.poll() is not None:
            print(f"!! agent 进程提前退出, code={proc.returncode}")
            return False
        if client.connect():
            return True
        time.sleep(0.25)
    return False


def run_round(args, entry: str, override: dict) -> AgentClient | None:
    print(f"\n================ {entry} ================")
    win = find_window(args.window)
    if win is None:
        print(f"!! 找不到标题含 {args.window!r} 的窗口")
        return None

    resource = Resource()
    resource.post_bundle(str(RESOURCE_DIR)).wait()

    controller = Win32Controller(
        hWnd=win.hwnd,
        screencap_method=MaaWin32ScreencapMethodEnum.FramePool,
        mouse_method=MaaWin32InputMethodEnum.SendMessage,
        keyboard_method=MaaWin32InputMethodEnum.SendMessage,
    )
    controller.post_connection().wait()

    tasker = Tasker()
    tasker.bind(resource, controller)
    if not tasker.inited:
        print("!! Tasker 初始化失败, 看 debug/maafw.log")
        return None

    client = AgentClient.create_tcp(0)
    client.bind(resource)
    client.register_sink(resource, controller, tasker)

    identifier = client.identifier
    proc = start_agent(args.script, identifier)
    PROCS.append(proc)
    print(f"agent: {args.script}  pid={proc.pid}  identifier={identifier}")

    if not wait_connected(client, proc):
        proc.terminate()
        return None

    tasker.post_task(entry, override).wait()
    return client


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="Program Manager", help="要绑定的窗口标题关键字")
    ap.add_argument("--script", default="tools/probe_agent.py", help="agent 入口脚本")
    args = ap.parse_args()

    Toolkit.init_option(str(BASE))

    # 第一轮: 最小 probe, 验证 Agent 子进程里能不能截图 + OCR
    client = run_round(
        args,
        "自检_probe",
        {
            "自检_probe": {
                "recognition": "DirectHit",
                "action": "Custom",
                "custom_action": "probe",
                "timeout": 20000,
            }
        },
    )
    if client is None:
        return 1
    actions, recos = set(client.custom_action_list), set(client.custom_recognition_list)
    print(f"probe 注册的动作: {sorted(actions)}")
    client.disconnect()

    # 第二轮起: 业务 agent。直接借用 pipeline 里的真实节点, 只把 action 改成 DoNothing,
    # 这样测的是生产配置本身, 而且不会点任何东西。
    args.script = "agent/main.py"
    client = None
    # 入口动作: 会真的把窗口客户区调成 1280x720 (就是挂机第一步干的事)
    client = run_round(args, "迷宫挂机", {"迷宫挂机": {"next": [], "timeout": 20000}})
    if client is None:
        return 1
    client.disconnect()

    for node in ("遗物选择", "路线选择"):
        client = run_round(
            args,
            node,
            {node: {"action": "DoNothing", "next": [], "timeout": 8000}},
        )
        if client is None:
            return 1

    actions, recos = set(client.custom_action_list), set(client.custom_recognition_list)
    print(f"\n业务 agent 注册的动作: {sorted(actions)}")
    print(f"业务 agent 注册的识别: {sorted(recos)}")
    miss_a, miss_r = EXPECT_ACTIONS - actions, EXPECT_RECOS - recos
    print("动作缺失:", sorted(miss_a) or "无")
    print("识别缺失:", sorted(miss_r) or "无")
    client.disconnect()
    return 0 if not (miss_a or miss_r) else 1


if __name__ == "__main__":
    sys.exit(main())
