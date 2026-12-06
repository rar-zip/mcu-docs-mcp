# mcu-docs-mcp

<p align="center">
  <b>Stop letting AI guess STM32 registers or miscalculate dead-time and fry MOSFETs.<br/>Install once, chat with your AI normally—get deterministic register math, hardware audits, and the original PDF manual highlighted to exact Chapter, Page &amp; Line right inside your AI client or VS Code.</b>
</p>

<p align="center">
  <a href="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml"><img src="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" /></a>
  <a href="https://github.com/modelcontextprotocol/ext-apps"><img src="https://img.shields.io/badge/MCP%20Apps-SEP--1865-8B5CF6.svg" alt="MCP Apps SEP-1865" /></a>
  <a href="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp"><img src="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp/badge" alt="mcu-docs-mcp MCP server on Glama" /></a>
  <a href="./vscode-extension/"><img src="https://img.shields.io/badge/VS%20Code-Native%20Extension-007ACC.svg" alt="VS Code Extension" /></a>
  <a href="./dsh-plugin/"><img src="https://img.shields.io/badge/DeepSeek%20Harness-dsh%20Desktop-4D6BFE.svg" alt="DeepSeek Harness" /></a>
  <a href="./integrations/codex/config.toml"><img src="https://img.shields.io/badge/OpenAI-Codex%20CLI-10A37F.svg" alt="Codex CLI" /></a>
</p>

> **中文用户**: 原生支持 **简体中文版**（含中文 PDF 原生全文检索引擎、中文硬件审计/Diff 报告、阅读器 `中/EN` 实时切换、DeepSeek Harness (`dsh`) 桌面端、VS Code 原生扩展与 `mcu-docs-mcp-zh` 一键启动）👉 [查看完整简体中文文档](./README.zh-CN.md)

[简体中文文档](./README.zh-CN.md) · [VS Code Extension](./vscode-extension/README.md) · [Changelog](./CHANGELOG.md) · [Contributing](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo.gif" alt="mcu-docs-mcp live demo: AI calculates exact TIM1_BDTR dead-time and audits hardware configs while opening RM0090 highlighted at the exact page and line" width="960" />
</p>

## How You Actually Use It (No CLI Commands to Memorize!)

`mcu-docs-mcp` is an **MCP hardware brain + interactive PDF manual viewer** that plugs into your AI agent or VS Code. Set it up once, then **just talk to your AI normally**—it calls the deterministic tools automatically behind the scenes:

| What you ask your AI | What `mcu-docs-mcp` executes automatically | What you get back |
| :--- | :--- | :--- |
| *"Compute `TIM1_BDTR.DTG[7:0]` for 200 ns dead-time at 168 MHz and show me the RM0090 formula."* | Runs the exact 4-range dead-time solver + line-bbox PDF locator (zero mental math!) | Exact `DTG=0x22` (`202.38 ns`) + **RM0090 Page 3 opens automatically with the formula line highlighted in yellow** |
| *"Audit my updated `motor_ctrl.ioc` and Keil `.uvprojx` before I flash the board."* | Cross-checks clocks, Pin XML, SVD, CAN/FDCAN timing, Keil files & Errata PDFs | Catches **zero-deadtime shoot-through, APB1 CAN bitrate drift, dropped Keil `.c` files & `HSE_VALUE` mismatch** with exact Errata citations |
| *"My MCU hit HardFault: `CFSR=0x00008200, BFAR=0x40010044`. What crashed?"* | Decodes Cortex-M fault bits + reverse-resolves `0x40010044` against CMSIS-SVD | Pinpoints `PRECISERR` hitting **`TIM1_BDTR`** and tells you to verify `RCC` peripheral clock enable |

> **Need another chip or sensor datasheet?** Simply **drag and drop any PDF** (STM32H7, GD32, CH32V, ESP32, MPU6050, W25Q128, TMC2209...) directly onto the viewer—or paste a folder path—to index your whole library with cross-doc search, `Ctrl + Scroll` auto-HD zoom (up to 225 DPI), diagram box-select, and 1-click OS clipboard citation copy.

---

## Works With Your Favorite AI Client & IDE

| Environment | Integration | What You Get |
| :--- | :--- | :--- |
| **Antigravity / Claude / Cursor** | Native MCP + SEP-1865 MCP Apps | Embedded side-pane PDF viewer auto-jumping to highlighted lines during chat |
| **DeepSeek Harness (`dsh`) Desktop** | Install **`dsh-mcu-docs`** from `dsh-market` | Monochrome SVG **left-sidebar MCU Workbench + native right-sidebar docked PDF highlight viewer** (with drag-to-pan & automatic background Python engine install) + 10 JSON-Schema tools |
| **VS Code** | **Native Extension** (`vscode-extension/`) + `mcu-docs install vscode` | Works **with OR without AI**: right-click `TIM1->BDTR` in C code to jump straight to the PDF, right-click `.ioc` for native **Problems Panel** diagnostics, plus Copilot/Cline MCP |
| **OpenAI Codex CLI** | `mcu-docs install codex` | Safely merges `~/.codex/config.toml` + installs 4 `SKILL.md` workflows + `AGENTS.md` |
| **Standalone Browser Viewer** | `mcu-docs viewer` | Local `127.0.0.1` companion PDF viewer alongside Keil, CubeIDE, or any terminal |

---

## 1-Minute Setup (Easiest Way: Let Your AI Install It!)

### Universal Zero-Effort Setup (Works for Every AI Client)
Don't want to hand-edit JSON, TOML, or YAML? **Just paste this single sentence into your AI client (Antigravity, Claude, Cursor, Codex, VS Code Copilot, or DeepSeek Harness)** and let your AI download, install, and wire it up automatically:

> `Please install https://github.com/rar-zip/mcu-docs-mcp and configure it in your current AI client (as an MCP server or native plugin), then verify that its tools respond cleanly.`

---

### 1. DeepSeek Harness (`dsh`) Desktop (Listed in `dsh-market`, Right-Sidebar PDF Viewer + Auto-Install)

Ships a native Cordis bundle [`dsh-plugin/`](./dsh-plugin/README.md) with a monochrome SVG **left-sidebar MCU Workbench**, a **native right-sidebar docked PDF highlight viewer** (alongside chat, with `Ctrl+Wheel` zoom and drag-to-pan), automatic background Python engine installation, and 10 strict JSON-Schema hardware tools:

```bash
# Install from dsh-market (search dsh-mcu-docs) or via CLI (auto-installs Python engine on first activation):
dsh plugin add https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.7.8/dsh-mcu-docs-0.7.8.tgz
```
<p align="center">
  <img src="./dsh-plugin/assets/screenshots/02-right-viewer-highlight.png" alt="DeepSeek Harness chat alongside docked right-sidebar PDF manual viewer highlighting RM0090 TIMx_BDTR dead-time formulas" width="900" />
</p>
<details>
<summary>More screenshots (Monochrome Dark &amp; Light Workbench) or manual MCP attach</summary>

<p align="center">
  <img src="./dsh-plugin/assets/screenshots/01-workbench-dark.png" alt="Monochrome minimalist MCU Workbench (Dark)" width="440" />
  <img src="./dsh-plugin/assets/screenshots/04-workbench-light.png" alt="Monochrome minimalist MCU Workbench (Light)" width="440" />
</p>

```bash
mcu-docs install dsh --workspace /path/to/your/firmware-repo
# Restart DeepSeek Harness so the mounted MCP tools appear in the tool list
```

</details>

### 2. VS Code (Native `.vsix` Extension + Copilot / Agent Mode)

```bash
# 1) Install the pre-built VS Code extension (.vsix) directly from GitHub Releases:
#    https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.7.8/mcu-docs-vscode-0.7.8.vsix
code --install-extension mcu-docs-vscode-0.7.8.vsix

# 2) Install the Python hardware engine & wire workspace .vscode/mcp.json:
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
mcu-docs install vscode --workspace /path/to/your/firmware-repo
```
Also includes source for the standalone **VS Code Extension** ([`vscode-extension/`](./vscode-extension/README.md)) with C/C++ right-click register lookup, `.ioc` Problems Panel diagnostics, and built-in interactive PDF Manual Viewer.

### 3. OpenAI Codex CLI

```bash
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
mcu-docs install codex --workspace /path/to/your/firmware-repo
```

### 4. Antigravity / Claude Code / Claude Desktop / Cursor

```bash
# Claude Code zero-install one-liner:
claude mcp add mcu-docs --scope user -- uvx --from git+https://github.com/rar-zip/mcu-docs-mcp mcu-docs-mcp --workspace .
```
<details>
<summary>Antigravity / Claude Desktop / Cursor (<code>mcp_config.json</code>)</summary>

```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/rar-zip/mcu-docs-mcp",
        "mcu-docs-mcp",
        "--workspace",
        "/path/to/your/firmware-repo"
      ]
    }
  }
}
```

</details>

---

## Architecture

```mermaid
flowchart LR
    A["Firmware Repo<br/>.ioc · .uvprojx · .svd · PDFs"] --> B["mcu-docs-mcp Server<br/>(Python · PyMuPDF · SQLite FTS5)"]
    B --> C["Deterministic Hardware Engines<br/>SVD (&lt;dim&gt;/&lt;cluster&gt;) · Pin AF · 5x Timing Calcs<br/>HardFault Decoder · F0..H7/U5 Profiles"]
    B --> D["Line-BBox Manual Index<br/>(section, page, line_no, x0..y1)<br/>LRU Cache + EN/CJK Full-Text"]
    D --> E["Unified SEP-1865 Viewer (viewer.html)<br/>Ctrl+Scroll HD Zoom · Drag-Drop PDF Import<br/>Cross-Doc Search · Region Box-Select"]
    E --> F["Antigravity · Claude · VS Code Extension<br/>DeepSeek Harness (dsh) · Codex CLI"]
    A --> G["GitHub PR Diff Bot &amp; git textconv<br/>mcu-docs diff / git-install"]
```

---

## MCP Tools Reference (10 Model Tools + Interactive Viewer)

| Tool | Purpose | Interactive Viewer? |
| :--- | :--- | :---: |
| `open_manual_viewer` | Opens the SEP-1865 PDF viewer (`Ctrl+Scroll` auto-HD zoom, drag-drop PDF import, `All Docs`/`This Doc` search, `Region` box-select, reliable OS clipboard copy) | ✅ |
| `search_manual` | FTS5 hardware-token + CJK search returning `[DocID §Sec, P.x, L.y]` citations + multi-line span highlight | ✅ |
| `index_pdf_manual` | Indexes any local PDF manual **or entire folder of PDFs** (STM32, GD32, CH32V, ESP32, TI, sensors) | — |
| `lookup_register` | CMSIS-SVD lookup (multi-hop `derivedFrom`, `<dim>`, `<cluster>`, reverse hex `0x40010044`) + 32-bit hex bitfield decoder | ✅ |
| `lookup_pin_af` | Queries `STM32_open_pin_data` XML for valid alternate functions (`PA9` ↔ `USART1_TX AF7`, CubeMX suffix-safe) | — |
| `calc_peripheral_timing` | Deterministic solver for `TIMx_BDTR.DTG[7:0]`, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN`, and `FDCAN` `NBTP/DBTP` | — |
| `decode_fault_registers` | Decodes Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` and resolves faulting peripheral addresses via SVD | — |
| `diff_project_configs` | Semantic `.ioc` & `.uvprojx` diff with derived CAN/FDCAN/UART drift and dropped-file alerts | — |
| `audit_project` | Full hardware audit against silicon bus limits (`F0..H7/U5`), shoot-through, `CAN1..3`/`FDCAN1..3` `SJW<=TS2` & family-gated Errata | ✅ |
| `fetch_stm32_data` | Downloads & caches official `STM32_open_pin_data` XML and `cmsis-svd-data` `.svd` via Git Trees API | — |

---

## Optional Power Tools: GitHub PR Bot & Local `git diff`

<p align="center">
  <img src="./docs/assets/pr-diff-preview.svg" alt="GitHub PR semantic diff comment preview" width="840" />
</p>

- **GitHub PR Bot**: Copy [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) into your firmware repo to post sticky semantic diff warnings on every `.ioc` / `.uvprojx` PR.
- **Local `git diff` Driver**: Run `mcu-docs git-install` once in any firmware repo to turn noisy `.ioc` diffs into clean sorted hardware summaries.
- **Try the Included STM32F407 Motor Drive Demo**:
  ```bash
  git clone https://github.com/rar-zip/mcu-docs-mcp.git && cd mcu-docs-mcp
  pip install -e ".[dev]"
  mcu-docs audit examples/stm32f407_motor_drive/motor_ctrl_v2.ioc --uvprojx examples/stm32f407_motor_drive/motor_ctrl_v2.uvprojx
  mcu-docs viewer
  ```

---

## Supported Silicon & Vendor Manuals

- **Built-in STM32 Bus Profiles** (`silicon_profiles.py`): `STM32F0`, `F1`, `F3`, `F401/411/405/407/429/446`, `F7`, `G0`, `G4`, `L4`, `H7`, `U5`.
- **Vendor-Agnostic PDF Viewer**: Works with **any** vector PDF manual — **STM32, GD32, WCH CH32V, ESP32, NXP, TI, Nordic**, plus external ICs & sensors (**MPU6050, ADS1256, W25Q128, TMC2209**).

If `mcu-docs-mcp` saved you from a fried MOSFET, a stuck I2C bus, or an hour of `Ctrl+F` in a 2,000-page PDF, please consider giving it a **Star ⭐** — and tell us which MCU family (GD32, CH32V, ESP32, NXP, TI...) or IDE you want next in [Issues](https://github.com/rar-zip/mcu-docs-mcp/issues)!

<p align="center">
  <a href="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp">
    <img width="380" height="200" src="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp/badge" alt="mcu-docs-mcp MCP server" />
  </a>
</p>

## Star History

<a href="https://www.star-history.com/#rar-zip/mcu-docs-mcp&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" width="680" />
  </picture>
</a>

[MIT License](./LICENSE)
