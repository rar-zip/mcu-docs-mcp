# mcu-docs-mcp（嵌入式 AI 芯片手册阅读器 + 硬件审计套件）

<p align="center">
  <b>别再让 AI 瞎编 STM32 寄存器、算错死区炸 MOS 管！把原厂 PDF 手册（精确高亮到章/页/行）直接搬进你的 AI Agent、VS Code、DeepSeek 与 Codex。</b>
</p>

<p align="center">
  <a href="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml"><img src="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" /></a>
  <a href="https://github.com/modelcontextprotocol/ext-apps"><img src="https://img.shields.io/badge/MCP%20Apps-SEP--1865-8B5CF6.svg" alt="MCP Apps SEP-1865" /></a>
  <a href="./vscode-extension/"><img src="https://img.shields.io/badge/VS%20Code-原生扩展-007ACC.svg" alt="VS Code 扩展" /></a>
  <a href="./src/mcu_docs_mcp/deepseek_harness.py"><img src="https://img.shields.io/badge/DeepSeek-V3%20%26%20R1%20Harness-4D6BFE.svg" alt="DeepSeek V3/R1" /></a>
  <a href="./integrations/codex/config.toml"><img src="https://img.shields.io/badge/OpenAI-Codex%20CLI-10A37F.svg" alt="Codex CLI" /></a>
</p>

[English README](./README.md) · [VS Code 扩展文档](./vscode-extension/README.md) · [更新日志](./CHANGELOG.md) · [参与贡献](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo-zh.gif" alt="mcu-docs-mcp 中文版演示：左侧零幻觉算出 TIM1_BDTR 死区并审出工程隐患，右侧实时弹开中文版 RM0090 精确高亮对应页和行" width="960" />
</p>

## 为什么嵌入式工程师都在用 `mcu-docs-mcp`？

写单片机固件和写普通业务代码完全不同：**`TIM1_BDTR.DTG[7:0]` 死区写错一位直接炸半桥 MOS 管，`APB1` 分频改了忘了重算 `CAN_BTR` 直接全车掉线。**

通用 AI 编程助手在嵌入式场景有三个致命痛点：
1. **寄存器与非线性计算极易幻觉**：大模型裸算四段式死区 `DTG[7:0]` 或 `FDCAN` 双相位时序十次错八次。
2. **不敢直接信 AI 答案**：传统 RAG 切片把寄存器位图切碎、时序波形图全丢，烧录前你还是得自己翻 2000 页原厂 PDF 肉眼核对。
3. **`.ioc` 与 `.uvprojx` 团队协作黑盒**：CubeMX 一重新生成，键序乱跳、`HSE_VALUE` 与 Keil 脱节、手写 `.c` 文件莫名丢失，普通 `git diff` 根本看不懂。

`mcu-docs-mcp` 用一个**零臃肿的纯本地工具包**（仅依赖 Python + PyMuPDF + SQLite FTS5）彻底解决这三个问题：
- **确定性硬件大脑**：CMSIS-SVD 全解析（多级 `derivedFrom`、`<dim>` 寄存器数组、`<cluster>`、Hex 地址反查 `0x40010044 → TIM1_BDTR`）、官方 Pin AF 校验、5 大时序计算器（`DTG[7:0]` / PWM / `USART_BRR` / `bxCAN` / `FDCAN`）与 **Cortex-M HardFault (`CFSR/HFSR/BFAR/MMFAR`) 死机一键解码**。
- **Agent & VS Code 内嵌原版 PDF 阅读器**：直接渲染原厂矢量 PDF，荧光黄高亮到**哪一章、哪一页、哪一行**（`[RM0090 §17.4.18, P.3, L.10]`），支持 **`Ctrl + 滚轮` 光标锚定丝滑缩放**（放大自动切 225 DPI 高清图不糊！）、**直接拖拽 PDF 导入 / 文件夹批量导入**、**全库跨手册搜索**、**波形/原理图「框选」引用**，以及**绕过沙箱限制的原生系统剪贴板一键复制**。
- **CubeMX `.ioc` & Keil `.uvprojx` 工程护栏**：GitHub PR 自动语义 Diff 机器人、本地 `git diff` 净化驱动、`F0..H7/U5` 全系总线限频与勘误表联动审计，以及 **VS Code 原生 Problems 面板红波浪线告警**。

---

## 全生态无缝接入矩阵

| 使用环境 | 接入方式 | 交互式高亮 PDF 阅读器 | 一行命令启动/安装 |
| :--- | :--- | :---: | :--- |
| **VS Code** | **原生独立扩展**（`vscode-extension/`）+ `.vscode/mcp.json` | ✅ 内嵌 Webview + Problems 标红 | `mcu-docs install vscode --lang zh` |
| **Antigravity / Claude / Cursor** | 原生 MCP + SEP-1865 MCP Apps (`ui://`) | ✅ 侧边栏/内嵌卡片实时联动 | `uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh` |
| **DeepSeek V3 / R1** | 原生 **DeepSeek Harness**（完整保留 `reasoning_content`） | ✅ 本地浏览器实时联动高亮 | `mcu-docs deepseek --viewer --lang zh` |
| **OpenAI Codex CLI** | `~/.codex/config.toml` + 4 套 `SKILL.md` + `AGENTS.md` | ✅ 伴侣命令 `mcu-docs viewer` | `mcu-docs install codex --lang zh` |
| **Keil / CubeIDE / 任意终端** | 独立命令行 + 本地 `127.0.0.1` 浏览器阅读器 | ✅ 独立浏览器阅读器 | `mcu-docs viewer --lang zh` |

---

## 30 秒极速上手

### 方式一：`uvx` 一行免安装启动中文版 MCP Server

```bash
uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh
```

### 方式二：本地 `pip` 安装，立刻体验全套硬件神器

```bash
git clone https://github.com/rar-zip/mcu-docs-mcp.git
cd mcu-docs-mcp
pip install -e ".[dev]"

# 1. 中文语义级对比 CubeMX .ioc 与 Keil .uvprojx（自动发现 CAN 漂移与丢失源文件）
mcu-docs-zh diff \
  --ioc-before examples/stm32f407_motor_drive/motor_ctrl_v1.ioc \
  --ioc-after examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx-before examples/stm32f407_motor_drive/motor_ctrl_v1.uvprojx \
  --uvprojx-after examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 2. 一键中文硬件审计（炸管死区、HSE 宏冲突、CAN/FDCAN 漂移、芯片勘误精确页行引用）
mcu-docs-zh audit examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 3. 确定性计算 168MHz 200ns 死区 DTG[7:0] 与 STM32G4/H7 FDCAN 双相位时序
mcu-docs-zh calc tim_deadtime --clk-mhz 168 --target-ns 200
mcu-docs-zh calc fdcan_bittiming --clk-mhz 170 --kbps 500 --data-kbps 2000

# 4. Cortex-M HardFault 死机一键解码 + SVD 地址反查（0x40010044 -> TIM1_BDTR）
mcu-docs-zh fault --cfsr 0x00008200 --bfar 0x40010044

# 5. 批量导入你的本地芯片手册目录，并在浏览器启动独立高亮阅读器
mcu-docs-zh index "D:\MCU_Docs"
mcu-docs-zh viewer
```

---

## 一键接入 VS Code / DeepSeek / Codex / Claude

<details>
<summary><b>VS Code（原生独立扩展 + Copilot / Cline MCP）</b></summary>

1. **配置 VS Code 原生 MCP（Copilot / Agent Mode）**：
   ```bash
   mcu-docs install vscode --lang zh --workspace /path/to/your/firmware-repo
   ```
2. **原生独立 VS Code 扩展**（**无需任何 AI 订阅也能单独使用！**）：
   - 在 `main.c` 中选中 `TIM1->BDTR` 或 `SPI_SR_BSY` 右键 → 直接查 SVD 并侧栏打开高亮 PDF 对应页行。
   - 右键任意 `.ioc` 文件 → 硬件审计结果直接标红到 VS Code **问题（Problems）面板**并弹开勘误页。
   - 在阅读器内直接 **`Ctrl + 滚轮`** 无级缩放、拖入任意本地 PDF 手册、全库跨手册检索。
   - 详见 [`vscode-extension/README.md`](./vscode-extension/README.md)。

</details>

<details>
<summary><b>DeepSeek V3 / R1 Harness（支持思考模式 + 实时联动阅读器）</b></summary>

```bash
export DEEPSEEK_API_KEY="sk-..."
# 启动交互式问答 + 本地实时高亮 PDF 阅读器（DeepSeek 每查一次手册，浏览器自动跳页高亮！）
mcu-docs deepseek --viewer --model deepseek-reasoner --lang zh

# 完美兼容硅基流动、火山引擎、本地 Ollama / vLLM 等 OpenAI 协议接口：
DEEPSEEK_BASE_URL="https://api.siliconflow.cn/v1" mcu-docs deepseek --viewer --lang zh
```

</details>

<details>
<summary><b>OpenAI Codex CLI</b></summary>

```bash
# 一键无损写入 ~/.codex/config.toml（自动备份原配置）并安装全部 4 套嵌入式 SKILL.md
mcu-docs install codex --lang zh --workspace /path/to/your/firmware-repo
```

</details>

<details>
<summary><b>Antigravity / Claude Code / Claude Desktop / Cursor</b></summary>

```bash
# Claude Code 一行接入：
claude mcp add mcu-docs --scope user -- uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh --workspace .
```

或写入 `mcp_config.json`：
```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/rar-zip/mcu-docs-mcp", "mcu-docs-mcp-zh", "--workspace", "/path/to/firmware-repo"]
    }
  }
}
```

</details>

---

## 全部 MCP 工具一览

| 工具名 | 核心能力 | 联动高亮阅读器 |
| :--- | :--- | :---: |
| `open_manual_viewer` | 打开原版 PDF 高亮阅读器（`Ctrl+滚轮` 高清缩放、拖拽/目录导入、全库搜索、图示框选、可靠一键复制） | ✅ |
| `search_manual` | 支持中英文混搜的 FTS5 定位器，剔除页眉页脚噪点并返回 `[DocID §Sec, P.x, L.y]` 多行高亮 | ✅ |
| `index_pdf_manual` | 秒级索引任意本地单个 PDF 或**整个芯片手册文件夹**（STM32/GD32/CH32V/ESP32/传感器） | — |
| `lookup_register` | 查询 CMSIS-SVD（多级 `derivedFrom`、`<dim>`、`<cluster>`、Hex 地址反查）并按位域解码 | ✅ |
| `lookup_pin_af` | 反查 `STM32_open_pin_data` XML 引脚与 `GPIO_AFx` 复用映射（兼容 CubeMX 后缀引脚名） | — |
| `calc_peripheral_timing` | 确定性求解 `DTG[7:0]` 四段死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN` 与 `FDCAN` 双相位时序 | — |
| `decode_fault_registers` | 解码 Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` 死机寄存器并反查 SVD 故障外设与中文排障建议 | — |
| `diff_project_configs` | `.ioc` / `.uvprojx` 中英文语义级 Diff，自动计算 `APB1` 改频引发的 CAN/FDCAN/UART 漂移 | — |
| `audit_project` | 跨文件硬件审计（全系列时钟上限、炸管死区、`CAN1..3`/`FDCAN1..3`、丢文件、分家族勘误引用） | ✅ |
| `fetch_stm32_data` | 通过 Git Trees API + 本地 7 天缓存拉取 ST 官方 Pin XML 与 `.svd`（突破 1000 文件截断） | — |

---

## GitHub PR 自动 Diff 机器人 & 本地 `git diff` 净化

<p align="center">
  <img src="./docs/assets/pr-diff-preview-zh.svg" alt="GitHub PR 评论自动汇报 PA9 引脚修改、CAN 波特率漂移与 Keil 丢文件预警" width="840" />
</p>

- **PR 自动巡检**：将 [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) 放进你的固件仓库，每次提交 `.ioc` 或 `.uvprojx` PR 时自动贴出语义级硬件变更与风险预警。
- **本地 `git diff` 一键可读**：在任意固件仓库运行 `mcu-docs git-install`，此后原生 `git diff` 直接输出有序语义摘要。

---

## 兼容性与支持

- **内置全系 STM32 总线规格**（[silicon_profiles.py](src/mcu_docs_mcp/silicon_profiles.py)）：`STM32F0`、`F1`、`F3`、`F401/411/405/407/429/446`、`F7`、`G0`、`G4`、`L4`、`H7`、`U5`。
- **PDF 定位与高亮阅读器不限芯片品牌**：只要是带文字层的原厂矢量 PDF，无论是 **STM32 中文/英文参考手册、GD32、沁恒 CH32V、ESP32、NXP、TI、Nordic** 还是外围传感器手册（**MPU6050、ADS1256、W25Q128、TMC2209**）均可一键拖入、跨库混搜、逐行高亮引用。

如果 `mcu-docs-mcp` 帮你少炸了一对 MOS 管、秒定了一个 HardFault 或省下了翻 2000 页手册的时间，欢迎点一颗 **Star ⭐** 支持！

## 开源协议

[MIT License](./LICENSE)
