# MCU 芯片手册与硬件审计助手 (`dsh-mcu-docs`)

专为嵌入式 / 单片机工程师打造的 **DeepSeek Harness (`dsh`)** 原生插件：黑白极简纯矢量界面、**左侧栏「MCU 助手」工作台** + **对话右侧栏原生内嵌 PDF 行级高亮阅读器**，搭配 **12 个零幻觉确定性硬件工具**，支持纯 Keil `.uvprojx` 零 `.ioc` 全景分析与无感后台静默更新。

---

## 核心亮点

- **对话右侧栏原生 PDF 高亮阅读器**：在左侧正常用中文跟 AI 聊天，右侧栏直接并排翻开原厂 PDF 手册并黄框高亮到精确的 `[DocID §章节, P.页码, L.行号]`；支持**页码直跳输入**、**章节目录即时筛选**、`↑`/`↓` 键盘逐行切换、**左下角悬浮缩放控件**（`Ctrl+滚轮` 自动升 225 DPI 无级高清缩放）、放大后拖拽平移与窄栏抽屉目录，深浅模式切换实时无刷新同步（不重载 PDF），外链一键走系统默认浏览器打开。
- **双源工程全景分析（纯 Keil `.uvprojx` 零 `.ioc` 也能直接审）**：
  - 只需提供工程目录或 `.uvprojx`，单遍全离线输出硬件画像、时钟/引脚拓扑、Mermaid 模块架构图、上板就绪度评级、ArmLink `.map` 精确 Flash/RAM 占用、8 维实证优化建议（中断阻塞、未开 FPU、`-O0` 等级、缺 DMA、未编译源码）及隐私脱敏 GitHub 同类参考检索。
- **开箱即用 + 主流芯片手册中心**：
  - 首次启用自带 **开箱示例手册包**（STM32G4 `RM0440 §26.4.18 TIMx_BDTR`、STM32F407 中文 `RM0090` 与 `ES0182` 勘误表）；
  - 内置主流芯片手册目录与国内直达入口（ST 中文官网、立创查手册、乐鑫 ESP32 中文文档、兆易创新 GD32、沁恒 CH32V），任意品牌矢量 PDF 拖进窗口即可秒建中英文全文索引。
- **自动安装 + 三级零限流静默更新**：
  - 首次启用自动在后台安装 `mcu-docs-mcp` Python 引擎（优先 PyPI 极速通道，无需手动配置）；
  - 采用三级零限流版本检测（彻底告别 GitHub API 403），并在空闲时后台无感静默更新同主版本补丁（默认开启，离线静默不打扰）。
- **12 个确定性硬件工具（杜绝 AI 幻觉）**：
  - `TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN`/`FDCAN` 双相位时序计算；
  - CMSIS-SVD 寄存器与 32 位十六进制地址反查、Cortex-M HardFault (`CFSR`/`HFSR`/`BFAR`) 一键诊断；
  - CubeMX `.ioc` / 纯 Keil `.uvprojx` 工程审计（31 条规则）、全景架构分析（`mcu_analyze_project`）与脱敏 GitHub 参考检索（`mcu_search_similar_github_projects`）。

## 30 秒上手

1. **安装并启用本插件**后，点击左侧栏 **「MCU 助手」** 图标进入工作台（首次启动自动装好引擎并预置开箱示例手册）。
2. 点击右上角 **「右侧栏打开阅读器」**（或在聊天右侧栏点 `+` 选择 **MCU 手册阅读器**），将 PDF 阅读器固定在对话右侧。
3. **像平时一样用中文直接问 AI**：
   - *“170MHz 要 1.2us 死区，BDTR 写多少？顺便翻手册原文给我核对”*
   - *“帮我全景分析当前 Keil 工程的架构、Flash/RAM 占用、上板风险与优化建议”*
   - *“板子进 HardFault 了，CFSR=0x00008200, BFAR=0x40010044，帮我诊断根因”*

## 一行安装与更新

```bash
# 在 dsh-market 搜索 dsh-mcu-docs 一键安装，或命令行安装：
dsh plugin add dsh-mcu-docs
```
后续版本会自动后台静默更新，也可在左侧栏 **「MCU 助手」** 顶部随时点击 **「检查更新 / 一键更新」**。

---

## English Overview

Native **DeepSeek Harness (`dsh`)** plugin for STM32 / MCU embedded engineers: monochrome pure-SVG **left-sidebar MCU Workbench**, **native right-sidebar docked PDF highlight viewer** (zero-flicker persistent DOM, direct page-jump, TOC filter, floating bottom-left zoom pill, `Ctrl+Wheel` auto-HD zoom, drag-to-pan, live theme sync without iframe reload, OS browser external links), dual-source & zero-`.ioc` pure Keil `.uvprojx` panoramic analyzer, built-in starter manuals, zero-rate-limit silent background updates (PyPI-first), and **12 strict JSON-Schema hardware tools**.

- **Repository & Issues**: https://github.com/rar-zip/mcu-docs-mcp
- **License**: MIT
