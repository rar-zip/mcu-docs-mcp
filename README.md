# mcu-docs-mcp

<p align="center">
  <b>Stop guessing STM32 registers &amp; frying MOSFETs. Put the original PDF manual—highlighted down to exact Chapter, Page &amp; Line—inside your AI Agent and VS Code.</b>
</p>

<p align="center">
  <a href="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml"><img src="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" /></a>
  <a href="https://github.com/modelcontextprotocol/ext-apps"><img src="https://img.shields.io/badge/MCP%20Apps-SEP--1865-8B5CF6.svg" alt="MCP Apps SEP-1865" /></a>
  <a href="./vscode-extension/"><img src="https://img.shields.io/badge/VS%20Code-Native%20Extension-007ACC.svg" alt="VS Code Extension" /></a>
  <a href="./src/mcu_docs_mcp/deepseek_harness.py"><img src="https://img.shields.io/badge/DeepSeek-V3%20%26%20R1%20Harness-4D6BFE.svg" alt="DeepSeek V3/R1" /></a>
  <a href="./integrations/codex/config.toml"><img src="https://img.shields.io/badge/OpenAI-Codex%20CLI-10A37F.svg" alt="Codex CLI" /></a>
</p>

> **中文用户**: 原生支持 **简体中文版**（含中文 PDF 原生全文检索引擎、中文硬件审计/Diff 报告、阅读器 `中/EN` 实时切换、DeepSeek V3/R1 套件、VS Code 扩展与 `mcu-docs-mcp-zh` 一键启动）👉 [查看完整简体中文文档](./README.zh-CN.md)

[简体中文文档](./README.zh-CN.md) · [VS Code Extension](./vscode-extension/README.md) · [Changelog](./CHANGELOG.md) · [Contributing](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo.gif" alt="mcu-docs-mcp live demo: AI calculates exact TIM1_BDTR dead-time and audits hardware configs while opening RM0090 highlighted at the exact page and line" width="960" />
</p>

## Why Embedded Engineers Star `mcu-docs-mcp`

Firmware bugs don't just crash a browser tab—a wrong `TIM1_BDTR.DTG[7:0]` bit destroys half-bridge MOSFETs, and a silent CubeMX `APB1` divider shift knocks an entire CAN bus offline.

Generic coding AI tools fail on hardware because:
1. **Register & Math Hallucinations** — LLMs guess register offsets and botch STM32's 4-range nonlinear dead-time formula or FDCAN dual-phase timing.
2. **Unverifiable Chunked RAG** — Vector chunks shred register bitmaps and delete timing waveforms, forcing you to `Ctrl+F` 2,000-page PDFs manually before flashing.
3. **Unreadable `.ioc` & `.uvprojx` Diffs** — Regenerating CubeMX reshuffles hundreds of lines, silently shifts peripheral clocks, or drops hand-added Keil `.c` files with zero PR visibility.

`mcu-docs-mcp` solves all three in **one zero-bloat local toolkit** (just Python + PyMuPDF + SQLite FTS5):
- **Deterministic Silicon Brain**: CMSIS-SVD decoder (multi-hop `derivedFrom`, `<dim>` arrays, `<cluster>`, reverse hex lookup `0x40010044 → TIM1_BDTR`), `STM32_open_pin_data` AF verifier, 5 timing calculators (`DTG[7:0]`, PWM, `USART_BRR`, `bxCAN`, `FDCAN`), and a **Cortex-M HardFault (`CFSR/HFSR/BFAR/MMFAR`) decoder**.
- **Interactive Original-PDF Viewer**: Opens the actual vendor PDF inside **Antigravity, Claude, VS Code, or your browser** with glowing yellow SVG line highlights (`[RM0090 §17.4.18, P.3, L.10]`), **`Ctrl + Scroll` smooth cursor-anchored zoom** (auto 225 DPI HD upgrade!), **drag-and-drop PDF import**, **folder batch indexing**, **cross-library search (`All Docs` / `This Doc`)**, **diagram box-select (`Region`)**, and **1-click native OS clipboard copy**.
- **CubeMX `.ioc` & Keil `.uvprojx` Guardrails**: Semantic PR Diff bot, `git diff` textconv driver, multi-family bus limit audits (`STM32F0..H7/U5`), Errata PDF cross-links, and **native VS Code Problems Panel red squiggles**.

---

## Works Everywhere You Build Firmware

| Environment | Integration Mode | Interactive PDF Viewer? | 1-Command Setup |
| :--- | :--- | :---: | :--- |
| **VS Code** | **Native Extension** (`vscode-extension/`) + `.vscode/mcp.json` | ✅ Built-in Webview + Problems Panel | `mcu-docs install vscode` |
| **Antigravity / Claude / Cursor** | Native MCP + SEP-1865 MCP Apps (`ui://`) | ✅ Embedded Side Pane / Card | `uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp` |
| **DeepSeek V3 / R1** | Native **DeepSeek Harness** (`reasoning_content`-safe) | ✅ Live-synced Local Browser Viewer | `mcu-docs deepseek --viewer` |
| **OpenAI Codex CLI** | `~/.codex/config.toml` + 4 Bundled `SKILL.md` + `AGENTS.md` | ✅ Companion `mcu-docs viewer` | `mcu-docs install codex` |
| **Keil / CubeIDE / Any Terminal** | Standalone CLI + Local `127.0.0.1` PDF Viewer | ✅ Browser Viewer | `mcu-docs viewer` |

---

## 30-Second Quick Start

### Option A: Zero-Install via `uvx` (Recommended)

```bash
# English / Auto-detect MCP Server
uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp

# Simplified Chinese MCP Server
uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp-zh
```

### Option B: Local Install (`pip`) & Try Every Feature Instantly

```bash
git clone https://github.com/rar-zip/mcu-docs-mcp.git
cd mcu-docs-mcp
pip install -e ".[dev]"

# 1. Semantic diff of CubeMX .ioc + Keil .uvprojx (flags CAN drift & dropped .c files)
mcu-docs diff \
  --ioc-before examples/stm32f407_motor_drive/motor_ctrl_v1.ioc \
  --ioc-after examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx-before examples/stm32f407_motor_drive/motor_ctrl_v1.uvprojx \
  --uvprojx-after examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 2. Cross-audit hardware config against clock limits, SVD, pins & Errata PDFs
mcu-docs audit examples/stm32f407_motor_drive/motor_ctrl_v2.ioc \
  --uvprojx examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx

# 3. Deterministic TIM1_BDTR.DTG[7:0] dead-time & FDCAN dual-phase bit-timing solvers
mcu-docs calc tim_deadtime --clk-mhz 168 --target-ns 200
mcu-docs calc fdcan_bittiming --clk-mhz 170 --kbps 500 --data-kbps 2000

# 4. Cortex-M HardFault decoder with SVD reverse address lookup (0x40010044 -> TIM1_BDTR)
mcu-docs fault --cfsr 0x00008200 --bfar 0x40010044

# 5. Batch-index your local PDF manuals folder & open the standalone viewer
mcu-docs index /path/to/your/mcu-pdfs
mcu-docs viewer
```

---

## Connect to Your Favorite IDE or AI Harness

<details>
<summary><b>VS Code (Native Extension + Copilot / Agent Mode MCP)</b></summary>

1. **Copilot / Cline / Agent Mode MCP** (one command):
   ```bash
   mcu-docs install vscode --workspace /path/to/firmware-repo
   ```
2. **Native Standalone VS Code Extension** (works even *without* an AI subscription!):
   - Right-click any C/C++ symbol (`TIM1->BDTR`, `SPI_SR_BSY`) → jump straight to the highlighted PDF page.
   - Right-click any `.ioc` file → run hardware audit into VS Code's native **Problems Panel** + open highlighted Errata side-by-side.
   - See [`vscode-extension/README.md`](./vscode-extension/README.md).

</details>

<details>
<summary><b>DeepSeek V3 / R1 Harness (<code>deepseek-chat</code> &amp; <code>deepseek-reasoner</code>)</b></summary>

```bash
export DEEPSEEK_API_KEY="sk-..."
# Interactive REPL + live browser PDF viewer that auto-jumps on every DeepSeek search/audit!
mcu-docs deepseek --viewer --model deepseek-reasoner --lang zh

# Works with any OpenAI-compatible DeepSeek endpoint (SiliconFlow, Volcengine, Ollama, vLLM):
DEEPSEEK_BASE_URL="https://api.siliconflow.cn/v1" mcu-docs deepseek --viewer
```

</details>

<details>
<summary><b>OpenAI Codex CLI</b></summary>

```bash
# Safely merges [mcp_servers.mcu_docs_mcp] into ~/.codex/config.toml & installs 4 SKILL.md workflows
mcu-docs install codex --workspace /path/to/firmware-repo
```

</details>

<details>
<summary><b>Claude Code / Antigravity / Claude Desktop / Cursor</b></summary>

```bash
# Claude Code one-liner:
claude mcp add mcu-docs --scope user -- uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp --workspace .
```

Or add to `mcp_config.json`:
```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/rar-zip/mcu-docs-mcp", "mcu-docs-mcp", "--workspace", "/path/to/firmware-repo"]
    }
  }
}
```

</details>

---

## Architecture

```mermaid
flowchart LR
    A["Firmware Repo<br/>.ioc · .uvprojx · .svd · PDFs"] --> B["mcu-docs-mcp Core<br/>(Python · PyMuPDF · SQLite FTS5)"]
    B --> C["Deterministic Hardware Engines<br/>SVD (&lt;dim&gt;/&lt;cluster&gt;) · Pin AF · 5x Timing Calcs<br/>HardFault Decoder · F0..H7/U5 Profiles"]
    B --> D["Line-BBox Manual Index<br/>(section, page, line_no, x0..y1)<br/>LRU Cache + CJK Full-Text"]
    D --> E["Unified SEP-1865 Viewer (viewer.html)<br/>Ctrl+Scroll HD Zoom · Drag-Drop PDF Import<br/>Cross-Doc Search · Region Box-Select"]
    E --> F["Antigravity · Claude · VS Code Extension<br/>DeepSeek Harness · Codex CLI Companion"]
    A --> G["GitHub PR Diff Bot &amp; git textconv<br/>mcu-docs diff / git-install"]
```

---

## MCP Tools Reference (10 Model Tools + App-Only Viewer Tools)

| Tool | Purpose | Interactive Viewer? |
| :--- | :--- | :---: |
| `open_manual_viewer` | Opens the SEP-1865 PDF viewer (`Ctrl+Scroll` HD zoom, drag-drop PDF import, `All Docs`/`This Doc` search, `Region` box-select) | ✅ |
| `search_manual` | FTS5 hardware-token + CJK search returning `[DocID §Sec, P.x, L.y]` citations + multi-line span highlight | ✅ |
| `index_pdf_manual` | Indexes any local PDF manual **or an entire folder of PDFs** (STM32, GD32, CH32V, ESP32, TI, sensors) | — |
| `lookup_register` | CMSIS-SVD lookup (multi-hop `derivedFrom`, `<dim>`, `<cluster>`, reverse hex `0x40010044`) + 32-bit hex decoder | ✅ |
| `lookup_pin_af` | Queries `STM32_open_pin_data` XML for valid alternate functions (`PA9` ↔ `USART1_TX AF7`, CubeMX suffix-safe) | — |
| `calc_peripheral_timing` | Deterministic solver for `TIMx_BDTR.DTG[7:0]`, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN`, and `FDCAN` `NBTP/DBTP` | — |
| `decode_fault_registers` | Decodes Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` and resolves faulting peripheral addresses via SVD | — |
| `diff_project_configs` | Semantic `.ioc` & `.uvprojx` diff with derived CAN/FDCAN/UART drift and dropped-file alerts | — |
| `audit_project` | Full hardware audit against silicon bus limits (`F0..H7/U5`), shoot-through, `CAN1..3`/`FDCAN1..3` & family-gated Errata | ✅ |
| `fetch_stm32_data` | Downloads & caches official `STM32_open_pin_data` XML and `cmsis-svd-data` `.svd` via Git Trees API | — |

---

## GitHub PR Diff Bot & Local `git diff`

<p align="center">
  <img src="./docs/assets/pr-diff-preview.svg" alt="GitHub PR semantic diff comment preview" width="840" />
</p>

1. **Pull Request Bot**: Copy [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) into your firmware repo for automatic sticky semantic diff comments on every `.ioc` / `.uvprojx` PR.
2. **Local `git diff` Driver**: Run `mcu-docs git-install` once inside any repo to make plain `git diff` human-readable forever.

---

## Works With Any Vendor PDF & STM32 Family

- **Built-in Silicon Bus Profiles** (`silicon_profiles.py`): `STM32F0`, `F1`, `F3`, `F401/411/405/407/429/446`, `F7`, `G0`, `G4`, `L4`, `H7`, `U5`.
- **Vendor-Agnostic PDF Viewer & Locator**: Drop in **any** vector PDF manual — **STM32, GD32, WCH CH32V, ESP32, NXP, TI, Nordic**, plus external ICs & sensors (**MPU6050, ADS1256, W25Q128, TMC2209**).

## Bundled Portable Agent Skills (`skills/`)

- [`cubemx-pr-audit`](./skills/cubemx-pr-audit/SKILL.md) — Semantic PR review for `.ioc` & `.uvprojx`
- [`register-timing-calc`](./skills/register-timing-calc/SKILL.md) — Grounded `DTG[7:0]`, PWM, `BRR`, `CAN_BTR` & `FDCAN` math
- [`hardfault-silicon-triage`](./skills/hardfault-silicon-triage/SKILL.md) — Cortex-M HardFault & hex dump decoding + Errata triage
- [`manual-deep-locator`](./skills/manual-deep-locator/SKILL.md) — Line-level PDF citation & interactive viewer workflow

## Star History & License

If `mcu-docs-mcp` saved you from a fried MOSFET, a stuck I2C bus, or an hour of `Ctrl+F` in a 2,000-page PDF, please consider giving it a **Star ⭐**!

[MIT License](./LICENSE)
