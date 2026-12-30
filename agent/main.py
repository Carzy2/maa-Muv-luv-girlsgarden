import sys

from maa.agent.agent_server import AgentServer
from maa.toolkit import Toolkit

import my_action
import my_reco

# 庭院迷宫业务节点 (注册名要和 assets/resource/pipeline/maze.json 里的 custom_* 对上)
import window
import maze_reco
import maze_action
import equip
import shop
import hotkey
import sim_battle
import mainstory
import global_patch


def main():
    Toolkit.init_option("./")

    if len(sys.argv) < 2:
        print("Usage: python main.py <socket_id>")
        print("socket_id is provided by AgentIdentifier.")
        sys.exit(1)

    socket_id = sys.argv[-1]

    AgentServer.start_up(socket_id)
    AgentServer.join()
    AgentServer.shut_down()


if __name__ == "__main__":
    main()
