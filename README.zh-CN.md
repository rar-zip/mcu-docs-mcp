# mcu-docs-mcp（给 AI 装上的嵌入式硬件外挂 + 原厂手册阅读器）

<p align="center">
  <b>别再让 AI 瞎编 STM32 寄存器、算错死区炸 MOS 管！装一次插件，以后正常跟 AI 聊天——AI 自动查 SVD、算精确时序、审 <code>.ioc</code>/Keil 工程，并直接把原厂 PDF 翻到对应章节、页、行高亮给你看。</b>
</p>

<p align="center">
  <a href="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml"><img src="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" /></a>
  <a href="https://github.com/modelcontextprotocol/ext-apps"><img src="https://img.shields.io/badge/MCP%20Apps-SEP--1865-8B5CF6.svg" alt="MCP Apps SEP-1865" /></a>
  <a href="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp"><img src="https://img.shields.io/badge/Glama-MCP%20Directory-111827.svg" alt="Glama MCP Directory" /></a>
  <a href="./vscode-extension/"><img src="https://img.shields.io/badge/VS%20Code-原生扩展-007ACC.svg" alt="VS Code 扩展" /></a>
  <a href="./dsh-plugin/"><img src="https://img.shields.io/badge/DeepSeek%20Harness-dsh%20桌面端-4D6BFE.svg" alt="DeepSeek Harness" /></a>
  <a href="./integrations/codex/config.toml"><img src="https://img.shields.io/badge/OpenAI-Codex%20CLI-10A37F.svg" alt="Codex CLI" /></a>
</p>

[English README](./README.md) · [VS Code 扩展文档](./vscode-extension/README.md) · [更新日志](./CHANGELOG.md) · [参与贡献](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo-zh.gif" alt="mcu-docs-mcp 中文版演示：左侧零幻觉算出 TIM1_BDTR 死区并审出工程隐患，右侧实时弹开中文版 RM0090 精确高亮对应页和行" width="960" />
</p>

## 30 秒搞懂怎么用（别再一知半解！）

很多同学第一次看这类工具会懵：“装完以后我到底要点哪？这么多命令难道要天天手敲吗？”

**记住一句话就够了**：`mcu-docs-mcp` 是装在 AI 背后的**本地硬件资料库 + 计算器 + 工程体检仪**，整个使用闭环只有 3 步：

1. **放进你的手册（可选）**：把你的芯片 PDF（STM32 / GD32 / CH32V / ESP32 / 传感器手册）直接拖进阅读器窗口，或在左侧栏工作台导入文件夹；如果工程里有 CubeMX `.ioc`，还能自动识别芯片型号一键拉取 ST 官方 SVD 与引脚复用库。
2. **平时正常用中文跟 AI 聊天**：不用背任何命令或工具名，直接把你的寄存器、死区/PWM/CAN 参数、HardFault 报错或 `.ioc`/`.uvprojx` 工程丢给 AI，AI 会在后台自动调工具查证，**绝不靠记忆瞎编、绝不心算死区**。
3. **点击高亮阅读器核对原文**：AI 回复会附带精确到 `[DocID §章节, P.页码, L.行号]` 的原文引用；在 **Antigravity / VS Code / DeepSeek Harness 左侧栏「MCU 助手」** 里可直接看到同步高亮的原版 PDF 页面！

| 你平时直接这样问 AI | AI 在后台自动帮你干什么 | 你立刻得到什么 |
| :--- | :--- | :--- |
| *“TIM1 在 168MHz 下配 200ns 死区，DTG 写多少？顺便翻手册给我核对”* | 自动调用确定性死区计算器 + 原厂 PDF 定位器（绝不心算、绝不瞎编） | 拿到精确值 `0x22`（`202.38 ns`），**阅读器自动翻到 RM0090 对应页黄框高亮公式行** |
| *“帮我审一下我刚改完的 `motor_ctrl.ioc` 和 Keil `.uvprojx` 有没有坑”* | 自动交叉解析 `.ioc`、Keil、官方 Pin XML 与芯片勘误表 PDF | 立刻揪出**互补 PWM 零死区炸管、APB1 改频导致 CAN 漂移、Keil 丢源文件、HSE 宏冲突**，附精确勘误页行引用 |
| *“板子进 HardFault 了，`CFSR=0x00008200, BFAR=0x40010044` 是啥问题？”* | 自动位域解码 Cortex-M 故障寄存器 + SVD 地址反查 | 一秒锁定 `PRECISERR`，定位故障地址命中 **`TIM1_BDTR`**，提示先检查 `RCC` 时钟是否开启 |

> **还想查其他芯片或外设传感器？** 把你手头的任意 PDF（STM32H7、GD32、沁恒 CH32V、ESP32、MPU6050、W25Q128、TMC2209 等）**直接拖进阅读器窗口**或粘贴手册文件夹路径，立刻建好全文索引，支持全库跨手册检索、`Ctrl + 滚轮` 高清无级缩放、框选波形图追问 AI、一键复制带行号引用！

---

## 全生态支持：无论你用哪款 AI 或 IDE

| 你常用的软件 | 怎么接入 | 效果说明 |
| :--- | :--- | :--- |
| **Antigravity / Claude / Cursor** | 标准 MCP + SEP-1865 MCP Apps | 聊天时直接内嵌/侧栏弹出高清 PDF 高亮阅读器 |
| **DeepSeek Harness (`dsh`) 桌面端** | 在 `dsh-market` 搜索 **`dsh-mcu-docs`** 一键安装 | **黑白极简风左侧栏「MCU 助手」工作台 + 右侧栏内嵌 PDF 高亮阅读器**（支持放大拖拽平移、自动后台安装 Python 引擎）+ 10 个原生硬件工具 |
| **VS Code（嵌入式主战场）** | **原生独立扩展**（`vscode-extension/`）+ `mcu-docs install vscode` | **既给 Copilot/Cline 当 AI 外挂，也可不开 AI 独立用**：右键 C 代码 `TIM1->BDTR` 直达 PDF 高亮页，右键 `.ioc` 直接把隐患标红到 VS Code **问题（Problems）面板**！ |
| **OpenAI Codex CLI** | 一行命令 `mcu-docs install codex --lang zh` | 无损合并 `~/.codex/config.toml` + 安装 4 套 `SKILL.md` + 根目录 `AGENTS.md` |
| **独立浏览器阅读器（任意终端/Keil 旁）** | `mcu-docs viewer` | 在本地 `127.0.0.1` 打开完整高亮 PDF 阅读器（支持拖拽导入、`Ctrl+滚轮` 缩放） |

---

## 1 分钟接入指南（最省心：直接让你的 AI 自己装！）

### 万能懒人法（推荐！适合所有 AI 客户端）
不想记任何命令、不想手改配置文件？**直接把下面这句话复制发给你正在用的 AI（Antigravity / Claude / Cursor / Codex / VS Code Copilot / DeepSeek Harness）**，让 AI 自己帮你下载、安装并写入当前客户端配置：

> `请帮我下载安装 https://github.com/rar-zip/mcu-docs-mcp ，并自动配置接入到你当前所在的 AI 客户端（MCP Server 或原生插件），完成后帮我验证一次工具是否可正常调用。`

---

### 1. DeepSeek Harness (`dsh`) 桌面端（已收录 `dsh-market`，右侧栏直开阅读器 + 自动装引擎）

仓库内置原生 Cordis 插件包 [`dsh-plugin/`](./dsh-plugin/README.zh-CN.md)（黑白极简纯矢量图标设计、左侧栏 **「MCU 助手」** 整页工作台、**对话右侧栏原生内嵌 PDF 高亮阅读器**、自动后台安装 Python 引擎、10 个标准 JSON Schema 硬件工具）：

```bash
# 在 DeepSeek Harness 的 dsh-market 直接搜索 dsh-mcu-docs 安装，或命令行安装（首次启用会自动后台安装 Python 阅读器引擎）：
dsh plugin add https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.7.6/dsh-mcu-docs-0.7.6.tgz
```
安装启用后，既可在**左侧栏「MCU 助手」**管理手册与芯片库，也可直接在**对话右侧栏**打开高亮 PDF 阅读器对照聊天看原厂手册（支持 `Ctrl+滚轮` 缩放与放大后拖拽平移）：

<p align="center">
  <img src="./dsh-plugin/assets/screenshots/02-right-viewer-highlight.png" alt="DeepSeek Harness 左侧对话与右侧栏原生内嵌 RM0090 死区公式黄框高亮阅读器" width="900" />
</p>
<details>
<summary>查看更多界面截图（黑白极简暗色 / 浅色工作台）或手工 MCP 配置方式</summary>

<p align="center">
  <img src="./dsh-plugin/assets/screenshots/01-workbench-dark.png" alt="黑白极简暗色 MCU 工作台" width="440" />
  <img src="./dsh-plugin/assets/screenshots/04-workbench-light.png" alt="黑白极简浅色 MCU 工作台" width="440" />
</p>

```bash
mcu-docs install dsh --lang zh --workspace /path/to/your/firmware-repo
```
写完后**重启 DeepSeek Harness** 即可在工具列表看到全部 `mcp__mcu_docs_mcp__*` 工具。

</details>

### 2. VS Code（原生独立 `.vsix` 扩展 + Copilot / Agent Mode）

```bash
# 1) 直接下载安装预打包好的 VS Code 扩展（.vsix）：
#    https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.7.6/mcu-docs-vscode-0.7.6.vsix
code --install-extension mcu-docs-vscode-0.7.6.vsix

# 2) 安装 Python 硬件引擎并一键生成工作区 .vscode/mcp.json 与 Copilot 防幻觉规范：
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
mcu-docs install vscode --lang zh --workspace /path/to/your/firmware-repo
```
同时仓库内置开源原生 VS Code 扩展源码（[`vscode-extension/`](./vscode-extension/README.md)）：支持在 C/C++ 代码里**右键寄存器直跳手册**、**右键 `.ioc` 审计并把告警标红到 Problems 面板**、以及在侧栏直接打开带 `Ctrl+滚轮` 缩放与拖拽导入的 PDF 阅读器。

### 3. OpenAI Codex CLI

```bash
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
mcu-docs install codex --lang zh --workspace /path/to/your/firmware-repo
```

### 4. Antigravity / Claude Code / Claude Desktop / Cursor

```bash
# Claude Code 一行免安装接入：
claude mcp add mcu-docs --scope user -- uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh --workspace .
```
<details>
<summary>Antigravity / Claude Desktop / Cursor（<code>mcp_config.json</code>）</summary>

```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/rar-zip/mcu-docs-mcp",
        "mcu-docs-mcp-zh",
        "--workspace",
        "/path/to/your/firmware-repo"
      ]
    }
  }
}
```

</details>

---

## 核心能力全景（AI 自动调用的 10 个确定性工具）

| 工具名 | 解决什么痛点 | 联动高亮阅读器 |
| :--- | :--- | :---: |
| `open_manual_viewer` | 直接摊开原厂 PDF 阅读器（`Ctrl+滚轮` 自动升 225 DPI 高清缩放、拖拽/目录导入 PDF、全库跨手册搜索、图示框选、原生剪贴板一键复制） | ✅ |
| `search_manual` | 中英文原厂 PDF 全文 FTS5 定位（自动剔除页眉页脚噪点），返回 `[DocID §Sec, P.x, L.y]` 多行高亮 | ✅ |
| `index_pdf_manual` | 秒级索引任意本地单个 PDF 或**整个芯片手册目录**（STM32/GD32/CH32V/ESP32/各类传感器） | — |
| `lookup_register` | CMSIS-SVD 完整解析（多级 `derivedFrom`、`<dim>` 数组、`<cluster>`、Hex 地址反查 `0x40010044`）与 32 位 Hex 按位域解码 | ✅ |
| `lookup_pin_af` | 对照 ST 官方 `STM32_open_pin_data` XML 核查引脚与 `GPIO_AFx` 复用映射（兼容 CubeMX 后缀引脚名） | — |
| `calc_peripheral_timing` | 确定性计算 `TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN` 与 `FDCAN` 双相位时序 | — |
| `decode_fault_registers` | 一键解码 Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` 死机现场并反查 SVD 故障外设 | — |
| `diff_project_configs` | `.ioc` / `.uvprojx` 语义级对比，自动预警 `APB1` 改频引发的 CAN/FDCAN/UART 波特率漂移与 Keil 丢失源文件 | — |
| `audit_project` | 跨文件硬件审计（`F0..H7/U5` 全系总线限频、炸管死区、`CAN1..3`/`FDCAN1..3` `SJW<=TS2`、分家族勘误表联动） | ✅ |
| `fetch_stm32_data` | 通过 Git Trees API + 本地 7 天缓存拉取官方 Pin XML 与 `.svd`（突破 GitHub 1000 文件截断） | — |

---

## 进阶玩法（可选）：GitHub PR 自动巡检 & 本地 `git diff` 净化

平时跟 AI 聊天不需要这些命令；但如果你想让团队的每次 `.ioc` / `.uvprojx` 提交都清清楚楚：

<p align="center">
  <img src="./docs/assets/pr-diff-preview-zh.svg" alt="GitHub PR 评论自动汇报 PA9 引脚修改、CAN 波特率漂移与 Keil 丢文件预警" width="840" />
</p>

- **GitHub PR 自动 Diff 机器人**：复制 [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) 到你的固件仓库即可。
- **本地 `git diff` 净化**：在固件仓库跑一次 `mcu-docs git-install`，以后普通 `git diff` 不再是几百行乱序 `.ioc`，直接展示清晰的人类可读变更。
- **独立试跑示例工程**（仓库自带完整的 STM32F407 电机驱动示例数据集）：
  ```bash
  git clone https://github.com/rar-zip/mcu-docs-mcp.git && cd mcu-docs-mcp
  pip install -e ".[dev]"
  mcu-docs-zh audit examples/stm32f407_motor_drive/motor_ctrl_v2.ioc --uvprojx examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx
  mcu-docs-zh viewer   # 在浏览器体验完整高亮阅读器
  ```

---

## 芯片与手册兼容性

- **内置 STM32 全系列总线规格库**（[silicon_profiles.py](src/mcu_docs_mcp/silicon_profiles.py)）：`STM32F0`、`F1`、`F3`、`F401/411/405/407/429/446`、`F7`、`G0`、`G4`、`L4`、`H7`、`U5`。
- **PDF 定位与高亮阅读器完全不限品牌**：任何带文字层的矢量 PDF（**STM32 中文/英文参考手册、GD32、沁恒 CH32V、ESP32、NXP、TI、Nordic、MPU6050、ADS1256、W25Q128、TMC2209**）拖进去就能搜、能高亮、能逐行引用。

如果 `mcu-docs-mcp` 帮你秒定了一个 HardFault，或者省下翻 2000 页原厂 PDF 的时间，欢迎点一颗 **Star ⭐** 支持，也欢迎到 [Issues](https://github.com/rar-zip/mcu-docs-mcp/issues) 投票告诉我们下一批优先适配哪款芯片（GD32 / CH32V / ESP32 / NXP / TI...）或 IDE！

## Star History

<a href="https://www.star-history.com/#rar-zip/mcu-docs-mcp&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" width="680" />
  </picture>
</a>

## 开源协议

[MIT License](./LICENSE)
