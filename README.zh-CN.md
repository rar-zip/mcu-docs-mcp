# mcu-docs-mcp（原生中文自适应版）

[![CI](https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![MCP Apps SEP-1865](https://img.shields.io/badge/MCP%20Apps-SEP--1865-8B5CF6.svg)](https://github.com/modelcontextprotocol/ext-apps)

**嵌入式 MCU 手册章节/页/行级精准定位 + Agent 内嵌交互式 PDF 高亮阅读器 + CMSIS-SVD / 引脚复用 / 时序计算器 + CubeMX `.ioc` & Keil `.uvprojx` 语义 Diff 与硬件审计套件**

[English README](./README.md) · [更新日志](./CHANGELOG.md) · [参与贡献](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo-zh.gif" alt="mcu-docs-mcp 中文版演示：左侧零幻觉算出 TIM1_BDTR 死区并审出工程隐患，右侧实时弹开中文版 RM0090 第3页高亮第10行" width="960" />
</p>

## 为什么做 `mcu-docs-mcp`？

写单片机固件和写普通业务代码完全不同：**`TIM1_BDTR.DTG[7:0]` 死区写错一位直接炸 MOS 管，`APB1` 分频改了忘了重算 `CAN_BTR` 直接全车掉线。**

现有的 AI 编程工具在嵌入式场景有三个死穴：
1. **寄存器与非线性计算极易幻觉**：大模型裸算四段式死区 `DTG[7:0]` 或 `CAN_BTR` 十次错八次。
2. **不敢直接信 AI 答案**：传统向量库把 PDF 切得稀碎，丢掉时序波形图和跨页表格，工程师还是得自己翻 2000 页原版 PDF 肉眼核对才敢烧录。
3. **`.ioc` 与 `.uvprojx` 团队协作黑盒**：CubeMX 重新生成一次工程，键序乱跳、`HSE_VALUE` 宏与 Keil 脱节、手写 `.c` 文件被覆盖丢失，普通 `git diff` 基本不可读。

`mcu-docs-mcp` 从 `v0.2.0` 起内置**完整中英双语自适应引擎**：
- **左手读懂你的工程**：解析 `.ioc`、Keil `.uvprojx`、CMSIS-SVD 与 `STM32_open_pin_data` XML，覆盖 `F0/F1/F3/F4/F7/G0/G4/L4/H7/U5` 全系总线限制校验与确定性计算，支持输出**纯中文审计与 Diff 报告**。
- **右手直接在 Agent 面板摊开原版手册**：通过官方 **MCP Apps (`ui://`)** 协议在 **Antigravity / Claude / VS Code / Cursor** 中直接渲染原版 PDF 页面（内置原生中文全文分词，支持中英文手册混搜！），精准荧光黄高亮到**哪一章、哪一页、哪一行**，并带 **`中/EN`** 一键切换、点击任意行号追问 AI！

---

## 30 秒极速上手（开箱即用中文版）

### 方式一：使用 `uvx` 一行免安装启动中文版 MCP Server

```bash
uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh
```

### 方式二：本地 `pip` 安装并使用 `mcu-docs-zh`

```bash
git clone https://github.com/rar-zip/mcu-docs-mcp.git
cd mcu-docs-mcp
pip install -e ".[dev]"

# 1. 中文语义级对比 v1/v2 的 .ioc 与 Keil .uvprojx 变更（含 CAN 波特率漂移与丢文件预警）
mcu-docs-zh diff \
  --ioc-before examples/stm32f407_motor_drive/motor_ctrl_v1.ioc \
  --ioc-after examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx-before examples/stm32f407_motor_drive/motor_ctrl_v1.uvprojx \
  --uvprojx-after examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 2. 一键中文硬件审计（检测炸管死区、HSE 宏不一致、CAN 漂移及勘误表精确页行引用）
mcu-docs-zh audit examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 3. 确定性计算 168MHz 下 200ns 死区 DTG[7:0] 与 STM32G4/H7 FDCAN 双相位时序
mcu-docs-zh calc tim_deadtime --clk-mhz 168 --target-ns 200
mcu-docs-zh calc fdcan_bittiming --clk-mhz 170 --kbps 500 --data-kbps 2000

# 4. 一键解码 Cortex-M HardFault 寄存器并反查 SVD 故障外设地址（0x40010044 -> TIM1_BDTR）
mcu-docs-zh fault --cfsr 0x00008200 --bfar 0x40010044

# 5. 中文参考手册行级精准检索（支持 CJK 词组与寄存器混搜）
mcu-docs-zh search "死区时间 DTG"
```

---

## 接入你的 AI 客户端（中文模式）

> 提示：只要使用 `mcu-docs-mcp-zh`、传入 `--lang zh`、设置环境变量 `MCU_DOCS_LANG=zh`，或在对话中用中文提问（自动触发 CJK 语言识别），阅读器 UI 与工具输出均会自动切换为简体中文！

<details>
<summary><b>Claude Code（一行命令接入中文版）</b></summary>

```bash
claude mcp add mcu-docs --scope user -- uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh --workspace .
```

</details>

<details>
<summary><b>Antigravity / Claude Desktop / Cursor / VS Code（<code>mcp_config.json</code>）</b></summary>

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

## 全部 MCP 工具一览

| 工具名 | 核心能力 | 联动高亮阅读器 |
| :--- | :--- | :---: |
| `open_manual_viewer` | 在 Agent 内嵌卡片、侧边栏或全屏视图打开原版手册阅读器（支持 `中/EN` 切换、键盘 `←`/`→`/`/` 与图示「框选」） | ✅ |
| `search_manual` | 支持中英文混搜的 FTS5 定位器，自动剔除页眉页脚噪点并返回 `[DocID §Sec, P.x, L.y]` 多行高亮 | ✅ |
| `index_pdf_manual` | 秒级索引任意本地中文/英文芯片手册、勘误表或传感器 Datasheet PDF | — |
| `lookup_register` | 查询 CMSIS-SVD（多级 `derivedFrom`、`<dim>` 寄存器数组、Hex 地址反查 `0x40010044`）并按位域解码 | ✅ |
| `lookup_pin_af` | 反查 `STM32_open_pin_data` XML 引脚与 `GPIO_AFx` 复用映射 | — |
| `calc_peripheral_timing` | 确定性求解 `DTG[7:0]` 四段死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN` 与 `FDCAN` 双相位时序 | — |
| `decode_fault_registers` | 解码 ARM Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` 死机寄存器并反查 SVD 故障外设与中文排障建议 | — |
| `diff_project_configs` | `.ioc` / `.uvprojx` 中英文语义级 Diff，自动计算 `APB1` 改频引发的 CAN/FDCAN/UART 波特率漂移 | — |
| `audit_project` | 跨文件硬件审计（全系列时钟上限、炸管死区、FDCAN/bxCAN、丢文件、勘误表引用） | ✅ |
| `fetch_stm32_data` | 通过 Git Trees API + 本地 7 天缓存拉取 ST 官方 Pin XML 与 `.svd`（突破 1000 文件截断） | — |

---

## GitHub PR 自动 Diff 机器人 & 本地 `git diff` 净化

<p align="center">
  <img src="./docs/assets/pr-diff-preview-zh.svg" alt="GitHub PR 评论自动汇报 PA9 引脚修改、CAN 波特率漂移与 Keil 丢文件预警" width="840" />
</p>

- **PR 自动巡检**：将 [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) 放进你的固件仓库，每次提交 `.ioc` 或 `.uvprojx` PR 时自动在评论区贴出语义级硬件变更与风险预警。
- **本地 `git diff` 一键可读**：在任何固件 Git 仓库执行一次即可让原生 `git diff` 直接输出排序后的语义摘要：
  ```bash
  mcu-docs git-install
  ```

---

## 兼容性说明

- **内置芯片总线规格库**（[silicon_profiles.py](src/mcu_docs_mcp/silicon_profiles.py)）：`STM32F0`、`F1`、`F3`、`F401/411/405/407/429/446`、`F7`、`G0`、`G4`、`L4`、`H7`、`U5`。
- **中英文 PDF 定位与高亮阅读器不限芯片品牌**：只要是带文字层的原厂矢量 PDF，无论是 **STM32 中文参考手册、GD32、沁恒 CH32V、ESP32、NXP、TI** 还是外围传感器手册（**MPU6050、ADS1256、W25Q128**）均可直接索引、高亮与逐行引用。

## 开源协议

[MIT License](./LICENSE)
