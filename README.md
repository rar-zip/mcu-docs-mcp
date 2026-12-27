# mcu-docs-mcp

<p align="center">
  <b>Stop letting AI guess STM32 registers or miscalculate dead-time and fry MOSFETs.<br/>Install with one line, chat with your AI normally—get deterministic register math, zero-<code>.ioc</code> Keil/CubeMX audits, panoramic project analysis, and the original PDF manual highlighted to exact Chapter, Page &amp; Line right inside your AI client or VS Code.</b>
</p>

<p align="center">
  <a href="https://pypi.org/project/mcu-docs-mcp/"><img src="https://img.shields.io/pypi/v/mcu-docs-mcp?color=3776AB&label=PyPI&cacheSeconds=300" alt="PyPI Version" /></a>
  <a href="https://marketplace.visualstudio.com/items?itemName=rar-zip.mcu-docs-vscode"><img src="https://vsmarketplacebadges.dev/version-short/rar-zip.mcu-docs-vscode.svg" alt="VS Code Marketplace" /></a>
  <a href="https://open-vsx.org/extension/rar-zip/mcu-docs-vscode"><img src="https://img.shields.io/open-vsx/v/rar-zip/mcu-docs-vscode?color=A855F7&label=Open%20VSX&cacheSeconds=300" alt="Open VSX" /></a>
  <a href="https://github.com/rar-zip/mcu-docs-mcp/releases"><img src="https://img.shields.io/github/v/release/rar-zip/mcu-docs-mcp?color=2563EB&label=Release" alt="GitHub Release" /></a>
  <a href="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml"><img src="https://github.com/rar-zip/mcu-docs-mcp/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://glama.ai/mcp/servers/@rar-zip/mcu-docs-mcp"><img src="https://img.shields.io/badge/Glama-MCP%20Directory-111827.svg" alt="Glama MCP Directory" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
</p>

> **中文用户**: 原生支持 **简体中文版**（中文 PDF 原生全文检索、中文硬件审计/全景分析报告、阅读器 `中/EN` 实时切换、DeepSeek Harness (`dsh`) 原生插件、VS Code 官方商店扩展与 `uvx mcu-docs-mcp-zh` 一行启动）👉 [查看完整简体中文文档](./README.zh-CN.md)

[简体中文文档](./README.zh-CN.md) · [VS Code Extension](./vscode-extension/README.md) · [DeepSeek Harness Plugin](./dsh-plugin/README.md) · [Changelog](./CHANGELOG.md) · [Contributing](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo.gif" alt="mcu-docs-mcp 4-scene live demo: TIM1_BDTR dead-time math + RM0090 zoom highlight, dual-source Keil/CubeMX audit + ES0182 Errata TOC filter, panoramic .map &amp; architecture analysis, and Cortex-M HardFault SVD triage" width="960" />
</p>

## Why `mcu-docs-mcp`? (Dual-Source Hardware Engine + Highlighted PDF Viewer)

`mcu-docs-mcp` plugs a **deterministic hardware engine** and an **interactive line-level PDF viewer** into your AI agent or VS Code. Install once, then just talk to your AI normally:

- **Zero-`.ioc` Pure Keil `.uvprojx` Auditing & Panoramic Analysis**: No CubeMX `.ioc` file? No problem. Point it at any Keil MDK project folder—single-pass O(N) C source scanning + 9 `UV_*` build rules + 3 cross-source rules + ArmLink `.map` Flash/RAM analysis + Mermaid module architecture graph + 8 evidence-backed optimization diagnostics + privacy-sanitized GitHub open-source reference search (`~85 ms`/project, 100% offline).
- **Exact Hardware Math & SVD Grounding**: Never lets an LLM do mental math on `TIMx_BDTR.DTG[7:0]` 4-range dead-time, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN`/`FDCAN` bit timing, or Cortex-M `CFSR`/`HFSR`/`BFAR` HardFault registers.
- **Zero-Flicker Line-BBox PDF Manual Viewer**: Persistent DOM architecture (preserves scroll, focus, and IME on every click) with yellow bounding-box highlights at `[DocID §Section, P.Page, L.Line]`, **direct page-jump input**, **instant chapter TOC filter**, `↑`/`↓` keyboard line stepping, bottom-left floating zoom pill (`Ctrl + Scroll` auto-HD up to 225 DPI), drag-to-pan (`Space`-pan in box-select mode), responsive narrow-pane TOC drawer, live host light/dark theme sync, Antigravity citation pill context, 2-click delete protection, and drag-and-drop / URL import for **any** MCU or sensor datasheet (STM32, GD32, CH32V, ESP32, RP2040, NXP, TI, Nordic, MPU6050, W25Q128...).

| What you ask your AI | What `mcu-docs-mcp` runs automatically | What you get back |
| :--- | :--- | :--- |
| *"Compute `TIM1_BDTR.DTG[7:0]` for 1.2 us dead-time at 170 MHz and open RM0440."* | Exact 4-range dead-time solver + line-bbox PDF locator | Exact `DTG=0x95` + **RM0440 §26.4.18 opens automatically with the formula line highlighted** |
| *"Analyze my Keil project before bench testing and suggest optimizations."* | `analyze_project`: dual-source audit + C scanner + `.map` Flash/RAM + Mermaid arch + 8 optimizer rules + sanitized GitHub query kit | Test readiness verdict (`BLOCKED_BUILD` / `HIGH_HW_RISK` / `READY_FOR_TEST`), exact Flash/RAM %, blocking ISR/DMA/FPU/-O0 fixes & module diagram |
| *"HardFault: `CFSR=0x00008200, BFAR=0x40010044`. What crashed?"* | Cortex-M fault bitfield decoder + CMSIS-SVD address reverse lookup | Pinpoints `PRECISERR` hitting **`TIM1_BDTR`** and checks `RCC` clock enable |

---

## One-Line Setup Across Every AI Client & IDE

### Universal Zero-Effort Option (Let Your AI Install It)
Paste this single sentence into Antigravity, Claude Code, Cursor, Codex, VS Code Copilot, or DeepSeek Harness:

> `Please install mcu-docs-mcp (pip install -U mcu-docs-mcp) and configure it in your current AI client, then verify that its tools respond cleanly.`

### Direct One-Line Commands

| Environment | One-Line Command | What You Get |
| :--- | :--- | :--- |
| **Python / CLI (Global)** | `pip install -U mcu-docs-mcp` | Full CLI (`mcu-docs`, `mcu-docs-zh`) + MCP server (`mcu-docs-mcp`) |
| **Claude Code (Zero-Install)** | `claude mcp add mcu-docs --scope user -- uvx mcu-docs-mcp` | Instant MCP + SEP-1865 side-pane viewer (use `mcu-docs-mcp-zh` for Chinese) |
| **VS Code / Cursor / Windsurf** | `code --install-extension rar-zip.mcu-docs-vscode` | Native extension (VS Code Marketplace & Open VSX): right-click C registers, `.ioc` & `.uvprojx` audit/analysis + embedded PDF viewer |
| **DeepSeek Harness (`dsh`)** | `dsh plugin add dsh-mcu-docs` | Left-sidebar MCU Workbench + right-sidebar docked PDF viewer + silent background engine & plugin updates + 12 tools |
| **OpenAI Codex CLI** | `uvx mcu-docs-mcp install codex` | Merges `~/.codex/config.toml` + installs 4 `SKILL.md` workflows |
| **Standalone PDF Viewer** | `uvx mcu-docs-mcp viewer` | Local `127.0.0.1` highlight viewer alongside Keil or CubeIDE |
| **Instant Project Analysis** | `uvx mcu-docs-mcp analyze ./your-project` | Full offline architecture, readiness, `.map` memory & optimization report in `< 120 ms` |

<details>
<summary>Antigravity / Claude Desktop / Cursor (<code>mcp_config.json</code>)</summary>

```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": ["mcu-docs-mcp", "--workspace", "/path/to/your/firmware-repo"]
    }
  }
}
```

</details>

<details>
<summary>DeepSeek Harness (<code>dsh</code>) Screenshots</summary>

<p align="center">
  <img src="./dsh-plugin/assets/screenshots/02-right-viewer-highlight.png" alt="DeepSeek Harness chat alongside docked right-sidebar PDF manual viewer" width="900" />
</p>
<p align="center">
  <img src="./dsh-plugin/assets/screenshots/01-workbench-dark.png" alt="Monochrome MCU Workbench (Dark)" width="440" />
  <img src="./dsh-plugin/assets/screenshots/04-workbench-light.png" alt="Monochrome MCU Workbench (Light)" width="440" />
</p>

</details>

---

## Architecture

```mermaid
flowchart LR
    A["Firmware Repo<br/>.uvprojx · .ioc · .c/.h · .map · PDFs"] --> B["mcu-docs-mcp Engine<br/>(Python · PyMuPDF · SQLite FTS5)"]
    B --> C["Dual-Source Audit & Analyzer<br/>31 Audit Rules · O(N) C Scanner<br/>ArmLink .map · 8 Optimizer Rules<br/>Mermaid Arch · Sanitized GitHub Kit"]
    B --> D["Deterministic Silicon Engines<br/>SVD (&lt;dim&gt;/&lt;cluster&gt;) · Pin AF<br/>5x Timing Calcs · HardFault Decoder"]
    B --> E["Unified SEP-1865 Viewer (viewer.html)<br/>Zero-Flicker DOM · Page-Jump &amp; TOC Filter<br/>Floating Zoom Pill · Drag/Space-Pan · Live Theme Sync"]
    E --> F["VS Code · Open VSX · Antigravity<br/>Claude · Cursor · DeepSeek Harness · Codex"]
```

---

## Complete MCP Tools Reference (12 Deterministic Tools)

| Tool | Purpose | Interactive Viewer? |
| :--- | :--- | :---: |
| `open_manual_viewer` | Opens the zero-flicker SEP-1865 PDF viewer (direct page-jump, TOC filter, `↑`/`↓` line stepping, bottom-left floating zoom pill, `Ctrl+Scroll` HD zoom, drag/`Space`-pan, drag-drop/URL PDF import, `All Docs`/`This Doc` search, `Region` box-select, live host theme sync) | ✅ |
| `search_manual` | FTS5 hardware-token + CJK search returning `[DocID §Sec, P.x, L.y]` citations + multi-line yellow bbox highlight | ✅ |
| `index_pdf_manual` | Indexes any local PDF manual **or entire folder of PDFs** (STM32, GD32, CH32V, ESP32, RP2040, TI, NXP, sensors) | — |
| `lookup_register` | CMSIS-SVD lookup (multi-hop `derivedFrom`, `<dim>`, `<cluster>`, reverse hex `0x40010044`) + 32-bit hex bitfield decoder | ✅ |
| `lookup_pin_af` | Queries `STM32_open_pin_data` XML for valid alternate functions (`PA9` ↔ `USART1_TX AF7`, CubeMX suffix-safe) | — |
| `calc_peripheral_timing` | Deterministic solver for `TIMx_BDTR.DTG[7:0]`, PWM `PSC/ARR/CCR`, `USART_BRR`, `bxCAN`, and `FDCAN` `NBTP/DBTP` | — |
| `decode_fault_registers` | Decodes Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` and resolves faulting peripheral addresses via SVD | — |
| `diff_project_configs` | Semantic `.ioc` & `.uvprojx` diff with derived CAN/FDCAN/UART drift and dropped-file alerts | — |
| `audit_project` | Dual-source & pure Keil `.uvprojx` hardware audit (31 rules: `F0..H7/U5` clocks, zero-deadtime shoot-through, `UV_*` build/startup/C99/AC6/MicroLIB, cross-source GPIO conflicts, family-gated Errata) | ✅ |
| `analyze_project` | Single-pass panoramic analyzer: hardware/toolchain profile, clock/pin topology, Mermaid module graph, test readiness verdict, ArmLink `.map` Flash/RAM %, 8 optimization rules & privacy-sanitized GitHub query kit | — |
| `search_similar_github_projects` | Optional privacy-safe GitHub search using strictly whitelisted MCU/peripheral/library fingerprints (24h cache + graceful offline degradation) | — |
| `fetch_stm32_data` | Downloads & caches official `STM32_open_pin_data` XML (bundled 2,282-file index, zero GitHub API quota) and `cmsis-svd-data` `.svd` | — |

---

## Security & Reliability Hardening

- **XML & Parser Defenses**: Unified `safe_parse_xml` rejects `<!DOCTYPE` / `<!ENTITY` (XXE & Billion Laughs) and oversized XML inputs across `.uvprojx`, CMSIS-SVD, and Pin AF XML parsers; Keil path validation enforces strict root-containment whitelists against traversal, symlinks, and Windows ADS.
- **Anti-SSRF & Credential Isolation**: Remote PDF URL imports resolve DNS and verify every IP is globally routable on both initial requests and every HTTP redirect hop; protected OS roots and credential folders (`.ssh`, `.aws`, `.gnupg`, `.kube`) are blocked before any filesystem scan.
- **Host Bridge & Protocol Isolation**: Local `web_viewer` and DSH HTTP bridges enforce loopback `Host` / `Origin` / `Sec-Fetch-Site` / token checks and strict `app_*` tool allowlists; VS Code Webview runs under a per-panel cryptographic nonce CSP; SEP-1865 model payloads stay within `< 1 MiB` trajectory budgets and `ManualIndex` guards SQLite FTS5 + caches with a re-entrant lock.

---

## GitHub PR Bot & Local `git diff`

<p align="center">
  <img src="./docs/assets/pr-diff-preview.svg" alt="GitHub PR semantic diff comment preview" width="840" />
</p>

- **GitHub PR Bot**: Copy [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) into your firmware repo for automatic semantic diff comments on `.ioc` / `.uvprojx` PRs.
- **Local `git diff` Driver**: Run `mcu-docs git-install` once in any firmware repo to turn noisy `.ioc` diffs into clean sorted hardware summaries.

---

## Supported Silicon & Vendor Manuals

- **Built-in STM32 Bus Profiles** (`silicon_profiles.py`): `STM32F0`, `F1`, `F3`, `F401/411/405/407/429/446`, `F7`, `G0`, `G4`, `L4`, `H7`, `U5`.
- **Vendor-Agnostic PDF Viewer**: Works with **any** vector PDF manual — **STM32, GD32, WCH CH32V, ESP32, RP2040/RP2350, NXP, TI, Nordic**, plus sensors & drivers (**MPU6050, ICM-42688-P, ADS1256, W25Q128, TMC2209, DRV8323**).

If `mcu-docs-mcp` saved you from a fried MOSFET, a stuck I2C bus, or an hour of `Ctrl+F` in a 2,000-page PDF, please give it a **Star ⭐** and share what MCU or IDE you'd like next in [Issues](https://github.com/rar-zip/mcu-docs-mcp/issues)!


## Star History

<a href="https://www.star-history.com/#rar-zip/mcu-docs-mcp&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=rar-zip/mcu-docs-mcp&type=Date" width="680" />
  </picture>
</a>

[MIT License](./LICENSE)
