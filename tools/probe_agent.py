# -*- coding: utf-8 -*-
"""自检专用的最小 AgentServer: 只验证 Agent 通道能力, 不点任何东西。

被 tools/selftest.py 拉起, 不属于业务代码。
"""
from __future__ import annotations

import sys

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition


@AgentServer.custom_action("probe")
class Probe(CustomAction):
    def run(self, context, argv: CustomAction.RunArg) -> bool:
        print("[probe] action 被调用了", flush=True)
        image = context.tasker.controller.post_screencap().wait().get()
        print(f"[probe] Agent 内截图成功 shape={image.shape}", flush=True)

        detail = context.run_recognition(
            "文字OCR", image,
            pipeline_override={"文字OCR": {"roi": [0, 0, 400, 120]}},
        )
        texts = [r.text for r in (detail.filtered_results if detail else [])][:5]
        print(f"[probe] Agent 内 OCR hit={bool(detail and detail.hit)} {texts}", flush=True)
        return True


@AgentServer.custom_recognition("probe_reco")
class ProbeReco(CustomRecognition):
    def analyze(self, context, argv: CustomRecognition.AnalyzeArg):
        print(f"[probe] reco 被调用了 image shape={argv.image.shape}", flush=True)
        return CustomRecognition.AnalyzeResult(box=None, detail="always miss")


def main():
    socket_id = sys.argv[-1]
    AgentServer.start_up(socket_id)
    AgentServer.join()
    AgentServer.shut_down()


if __name__ == "__main__":
    main()
