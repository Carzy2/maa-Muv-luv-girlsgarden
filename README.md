<!-- markdownlint-disable MD033 MD041 -->
<div align="center">

  <img alt="LOGO" src="./assets/logo.png" width="160" height="160" />

# MaaMLG

  <p align="center">
    Muv-Luv Girls Garden 庭院迷宫挂机小助手
    <br/>
    <a href="https://github.com/Carzy2/maa-Muv-luv-girlsgarden/releases"><strong>下载</strong></a>
    ·
    <a href="https://github.com/Carzy2/maa-Muv-luv-girlsgarden/issues">报告 Bug</a>
  </p>
  <p align="center">
    <img src="https://img.shields.io/badge/Platform-Windows-0078D7?style=flat-square&logo=Windows" alt="Platform" />
    <img src="https://img.shields.io/badge/Language-Python%20%2F%20PipeLine-blue?style=flat-square&logo=Python" alt="Language" />
    <img alt="license" src="https://img.shields.io/github/license/Carzy2/maa-Muv-luv-girlsgarden?style=flat-square">
    <br>
    <a href="https://maafw.com/" target="_blank"><img alt="maafw" src="https://raw.githubusercontent.com/MaaXYZ/MaaFramework/refs/heads/main/docs/static/maafw.svg"></a>
    <img src="https://img.shields.io/github/stars/Carzy2/maa-Muv-luv-girlsgarden?style=flat-square&logo=github&color=darkgreen" alt="Stars" />
  </p>

由 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 强力驱动！

</div>

> [!Tip]
> 本项目由AI辅助完成
> 个人练手项目，开源免费，功能以「能稳定挂完一轮」为准，不追求覆盖面。
> 使用前请先看下面的 **注意事项** 和 **常见问题**，出问题带上日志提 Issue。

## ⚠️ 免责声明与风险提示

> [!Note]
>
> 本软件为第三方工具，通过识别游戏画面模拟常规的鼠标点击，简化庭院迷宫的重复操作。**不修改游戏文件、内存或网络数据包**。

> [!Caution]
>
> 使用任何自动化工具都可能违反游戏的用户协议，存在被处罚（包括封禁账号）的风险。
> **请充分了解并自行承担使用本工具带来的一切后果。**
> 本项目仅供学习交流，禁止用于商业用途或二次售卖。

## ✨ 功能一览

- 🗺️ 自动刷庭院迷宫
  - 🧭 按优先级自动选路线（高风险战斗 / 普通战斗）
  - 🔁 可设置挂机轮数，最大为不限
  - 🛒 可自动购买每日商店的技能报告、磁盘和单元
- ✈ 模拟战斗
  - 可自由选择属性类型
- 剧情推关
  - 可以推剧情

## 📥 下载与使用

1. 到 [Releases](https://github.com/Carzy2/maa-Muv-luv-girlsgarden/releases) 下载最新的 `MaaMLG-win-x86_64-v*.zip`，**解压到一个英文路径**（比如 `D:\MaaMLG`）
2. 打开游戏，切到**窗口模式**
3. 双击解压目录里的 `MaaMLG.exe`
4. 左边选中「迷宫挂机」，点「开始」

包内已经带了便携版 Python 和 MaaFramework，**不需要自己装 Python**。如果双击后提示缺少 .NET 运行库，先跑一下目录里的 `DependencySetup_依赖库安装_win.bat`。

### ⚙️ 选项说明

| 选项 | 作用 |
| --- | --- |
| 遗物关键字 | 三选一时优先选名字里含这两个字的遗物，默认「优先选择龙宫矿」；想优先别的（比如「齿轮」）直接改 |
| 路线优先级 | 高风险战斗优先 / 普通战斗优先 |
| 调装范围 | 三页全部强化 / 战斗两页（不强化采掘）/三选一  |
| 挂机轮数 | 打几轮迷宫后自动停止；填「最大 / 无限 / 0」为不限轮数 |
| 每日购买 | 开启后在调装页的每日商店自动购买；下面填写购买清单 |
| 每日购买清单 | 技能报告格式如 `勇猛=10,聪慧=10`（I 页上限 20、II 页上限 10）；磁盘、单元填数量，0 或留空不买 |
| 停止快捷键 | 全局选项，三个任务共用；任务运行时按下的全局快捷键，默认 `ALT+Q`，可改成其他组合（用 `+` 连接） |

## ❓ 常见问题

### 🤔 任务运行失败？

先看 `logs/` 里最新的日志。目前唯一的失败来源是连点三次「探索准备」都还停在开始页（日志会写
`点了三次探索准备还停在开始页`），一般是游戏窗口被别的窗口挡住，或者有弹窗（比如下载更新）压在中间。

### 🖱️ 点了没反应 / 截图黑屏？

改 `interface.json` → `controller.win32`：黑屏把 `screencap` 换成 `DXGI_DesktopDup`，点不到把 `mouse`
换成 `PostMessage` 或 `ScreenSpace`。详见 [控制方式文档](https://maafw.xyz/docs/2.4-ControlMethods)。

### 📄 日志在哪？

解压目录下的 `logs/`。提 Issue 时请带上 `logs/log-*.log` 和 `debug/maafw.log`。

## 💡 注意事项

- 游戏请用 **窗口模式**，窗口会被自动调整成 1280×720；所有识别坐标都按这个尺寸量的
- 运行期间**别最小化游戏窗口**，也别抢鼠标（输入方式是 Seize，会抢占）
- 改了 `agent/*.py` 之后必须**完全关掉 MFAAvalonia 再重开**，只点「停止」不会重新加载代码
- 目前游戏服务器有时会卡顿,脚本运行可能不会特别流畅

## 💻 开发指南

### 目录结构

```
assets/
├── interface.json              # 通用 UI 的窗口/任务/选项定义（改这里 = 改界面）
├── resource/
│   ├── pipeline/maze.json      # 状态机：每个界面长什么样、命中后做什么
│   ├── image/*.png             # 模板图（start_maze / explore / skip / next_step）
│   └── model/ocr/*.onnx        # OCR 模型
└── MaaCommonAssets/            # 模板 submodule，OCR 模型来源

agent/                          # 需要写逻辑的部分（Python），由 UI 拉起为独立进程
├── main.py                     # 入口：import 即注册所有自定义节点
├── common.py                   # 截图 / OCR / 点击 / 安全兜底的公共封装
├── window.py                   # ensure_window：把窗口客户区调成 1280x720
├── maze_reco.py                # relic_pick 遗物三选一、route_pick 路线选择
├── maze_action.py              # start_run 开新一轮、recover 跑偏回正、maze_init 轮数初始化
├── equip.py                    # equip_tune 调装连点（含只刷某页的变体）
├── shop.py                     # 每日商店自动购买（技能报告 / 磁盘 / 单元）
├── hotkey.py                   # 全局快捷键停止任务（默认 Alt+Q）
└── my_action.py / my_reco.py   # 模板自带的官方示例，留着当参考

tools/
├── install.py                  # 把 SDK + 资源 + agent 拼到 install/
├── pack_release.py             # 附便携 Python + 改 child_exec + 打发布 zip
├── selftest.py                 # 不开 UI 也能验证 Agent 通道
└── probe_agent.py              # selftest 用的最小 agent
```### 发布

打 tag 后 CI 会自动打包并发 Release（Windows runner，含便携 Python 和 exe 图标）：

```bash
git tag v0.1.0
git push origin v0.1.0
```

### 想改行为，改哪里

| 目标 | 位置 |
| --- | --- |
| 换优先路线 / 遗物关键字 / 调装刷哪几页 | 通用 UI 的选项（定义在 `assets/interface.json` 的 `option`） |
| 调装强化的优先级、页签坐标 | `maze.json` → `调装页` → `custom_action_param`（`pages` 三页 + `sub_tabs` 三形态 + `slots` 五格）；格子数固定是 类型装备 4、圣遗物 5、采掘 3 |
| 回正点哪几个按钮 | `maze.json` → `回正` → `custom_action_param.steps` |
| 某个界面的识别区域 | 对应节点的 `roi: [x, y, 宽, 高]` |
| 识别顺序（谁先命中） | `挂机检查` 的 `next` 数组顺序 |
| 窗口标题 / 截图方式 / 点击方式 | `assets/interface.json` → `controller.win32` |
| 遗物选择策略的算法本身 | `agent/maze_reco.py` |

参数全在 pipeline 和 interface.json 里，UI 能直接看到，没有单独的 config.json。

⚠️ 写选项时注意：`pipeline_override` 对 `custom_action_param` / `custom_recognition_param` 是**整块替换**，
不是深合并（2026-12-05 实测）。所以选项要么把整组参数写全，要么只改 `custom_action` 这种顶层字段 ——
「调装范围」选的就是后者：换注册名（`equip_tune_*`），坐标仍然只在 maze.json 存一份。

### 已知待确认

- 如果点完「离开」会弹 `暂时离开` 确认框（位置约 751,546），需要再加一个弹窗节点；目前日志里没出现过。
- 结算界面靠 OCR 找 `确认/确定/领取`。`OK` 已经去掉了：MAA 的 OCR 是子串匹配，实测会把乱码
  `HONELEUREEROKSED` 认成 `OK` 并点屏幕中间。调装那个确认弹窗由 `equip.py` 自己处理，不受影响。

## ❤️ 鸣谢

### 开源项目

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework)
  基于图像识别的自动化黑盒测试框架
- [MaaPracticeBoilerplate](https://github.com/MaaXYZ/MaaPracticeBoilerplate)
  本项目就是从这份模板创建的
- [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia)
  本项目使用的通用图形界面

### 参考

- Pipeline 协议：https://maafw.xyz/docs/3.1-PipelineProtocol
- ProjectInterface V2：https://maafw.xyz/docs/3.3-ProjectInterfaceV2
- 控制方式（截图/点击枚举值）：https://maafw.xyz/docs/2.4-ControlMethods

## ⭐Star History

如果这个项目帮到了你，点个 Star 吧 ⭐

<a href="https://www.star-history.com/?repos=Carzy2%2Fmaa-Muv-luv-girlsgarden&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=Carzy2/maa-Muv-luv-girlsgarden&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Carzy2/maa-Muv-luv-girlsgarden&type=date&theme=light&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=Carzy2/maa-Muv-luv-girlsgarden&type=date&legend=top-left" />
 </picture>
</a>

## 📄 License

[MIT](LICENSE)
