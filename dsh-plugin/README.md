# MCU 芯片手册与硬件审计助手 (`dsh-mcu-docs`)

专为嵌入式 / 单片机工程师打造的 **DeepSeek Harness (`dsh`)** 原生插件：黑白极简纯矢量界面、**左侧栏「MCU 助手」工作台** + **对话右侧栏原生内嵌 PDF 行级高亮阅读器**，搭配 10 个零幻觉确定性硬件工具，让 AI 不再瞎编 STM32 寄存器、不再心算死区炸 MOS 管。

---

## 核心亮点

- **对话右侧栏原生 PDF 高亮阅读器**：在左侧正常用中文跟 AI 聊天，右侧栏直接并排翻开原厂 PDF 手册并黄框高亮到精确的 `[DocID §章节, P.页码, L.行号]`；章节目录置右不挡正文，支持 `Ctrl+滚轮` 自动升 225 DPI 无级高清缩放与放大后鼠标拖拽平移。
- **开箱即用 + 主流芯片手册中心**：
  - 首次启用自带 **开箱示例手册包**（含 STM32G4 `RM0440 §26.4.18 TIMx_BDTR`、STM32F407 中文 `RM0090` 与 `ES0182` 勘误表），装完立刻能点开体验黄框高亮；
  - 内置 **主流芯片手册查找与下载中心**，覆盖 STM32（F1/F4/G4/H7/L4/G0/F7/U5）、兆易创新 GD32、沁恒 CH32V、乐鑫 ESP32（官方中文 PDF 支持一键在线导入）、树莓派 RP2040/RP2350、NXP、TI、Nordic 及常用传感器/电机驱动 IC，并集成 ST 中文社区与立创商城免费数据手册检索直达；
  - 任意品牌矢量 PDF 均可直接拖入阅读器窗口秒建中英文全文索引。
- **自动安装与一键在线更新**：
  - 首次启用自动在后台安装本地 `mcu-docs-mcp` Python 硬件引擎（无需手动敲终端命令）；
  - 工作台顶部自动检测 GitHub 最新版本，发现更新时一键点击 **「一键更新」** 即可同步升级引擎与插件。
- **10 个确定性硬件工具（杜绝 AI 幻觉）**：
  - `TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN` / `FDCAN` 双相位时序计算；
  - CMSIS-SVD 寄存器与 32 位十六进制地址反查（如 `0x40010044`）、Cortex-M HardFault (`CFSR`/`HFSR`/`BFAR`) 一键诊断；
  - STM32CubeMX `.ioc` 与 Keil `.uvprojx` 工程交叉审计（零死区炸管、总线超频、CAN 漂移、Keil 丢文件、芯片勘误表）及官方 SVD/Pin XML 自动拉取。

## 30 秒上手

1. **安装并启用本插件**后，点击左侧栏 **「MCU 助手」** 图标进入工作台（首次启动会自动后台装好 Python 引擎并预置开箱示例手册）。
2. 点击右上角 **「右侧栏打开阅读器」**（或在聊天右侧栏点 `+` 选择 **MCU 手册阅读器**），即可把 PDF 阅读器固定在对话右侧。
3. **像平时一样用中文直接问 AI**（无需记任何命令），例如：
   - *“170MHz 要 1.2us 死区，BDTR 写多少？顺便翻手册原文给我核对”*
   - *“板子进 HardFault 了，CFSR=0x00008200, BFAR=0x40010044，帮我诊断根因”*
   - *“帮我审计当前工程的 CubeMX `.ioc` 和 Keil `.uvprojx` 有没有炸管或 CAN 漂移风险”*
4. 需要其他芯片手册？切到工作台 **「资料库与芯片」**，直接搜型号一键导入/跳转官网下载，或把本地 PDF 拖进阅读器即可。

## 安装与更新

- 在 `dsh-market` 搜索 **`dsh-mcu-docs`** 一键安装，或命令行安装：
  ```bash
  dsh plugin add https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.9.0/dsh-mcu-docs-0.9.0.tgz
  ```
- 后续版本可在左侧栏 **「MCU 助手」** 顶部直接点击 **「检查更新 / 一键更新」** 完成升级。

---

## English Overview

Native **DeepSeek Harness (`dsh`)** plugin for STM32 / MCU embedded engineers: monochrome pure-SVG **left-sidebar MCU Workbench**, **native right-sidebar docked PDF highlight viewer** (right-docked TOC, `Ctrl+Wheel` auto-HD zoom, drag-to-pan), built-in starter manuals (`RM0440` STM32G4 + `RM0090` + `ES0182`), searchable mainstream MCU/sensor manual catalog (STM32, GD32, CH32V, ESP32, RP2040/RP2350, NXP, TI, Nordic, sensors) with 1-click direct PDF URL import, automatic background Python engine setup, 1-click self-update check, and 10 strict JSON-Schema hardware tools.

- **Repository & Issues**: https://github.com/rar-zip/mcu-docs-mcp
- **License**: MIT
