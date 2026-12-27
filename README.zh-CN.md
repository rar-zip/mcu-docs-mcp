# mcu-docs-mcp（给 AI 装上的嵌入式硬件外挂 + 原厂手册阅读器）

<p align="center">
  <b>别再让 AI 瞎编 STM32 寄存器、算错死区炸 MOS 管！一行命令接入，以后正常跟 AI 聊天——自动查 SVD、算精确时序、零 <code>.ioc</code> 直审纯 Keil 工程、输出全景架构与优化报告，并把原厂 PDF 直接翻到对应章节、页、行高亮给你看。</b>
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

[English README](./README.md) · [VS Code 扩展文档](./vscode-extension/README.md) · [DeepSeek Harness 插件](./dsh-plugin/README.md) · [更新日志](./CHANGELOG.md) · [参与贡献](./CONTRIBUTING.md)

---

<p align="center">
  <img src="./docs/assets/hero-demo-zh.gif" alt="mcu-docs-mcp 四场景中文演示：TIM1_BDTR 死区计算与 RM0090 缩放高亮、双源工程审计与 ES0182 勘误目录筛选、纯 Keil 全景架构与 .map 内存分析、Cortex-M HardFault SVD 反查" width="960" />
</p>

## 30 秒搞懂核心能力（不再强依赖 `.ioc`，纯 Keil 也能直接审！）

`mcu-docs-mcp` 是装在 AI 背后的**本地硬件资料库 + 确定性计算器 + 双源工程全景体检仪**：

- **双源引擎突破（纯 Keil `.uvprojx` 零 `.ioc` 也能审）**：不管工程有没有 CubeMX `.ioc`，把工程目录或 `.uvprojx` 丢给 AI，即可通过单遍 O(N) C 源码扫描 + 9 条 `UV_*` 规则 + 3 条跨源规则 + ArmLink `.map` Flash/RAM 占用解析 + Mermaid 架构依赖图 + 8 维确定性优化建议 + 隐私脱敏 GitHub 同类参考检索，在 **~85 ms** 内完成全离线体检。
- **杜绝 AI 幻觉与心算死区**：`TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN`/`FDCAN` 位时序、Cortex-M `CFSR`/`HFSR`/`BFAR` 死机诊断全部由本地确定性引擎求解。
- **全端统一的高清 PDF 行级高亮阅读器（持久化零闪烁架构）**：自动跳转到 `[DocID §章节, P.页码, L.行号]` 并黄框高亮；支持**页码直跳输入**、**章节目录即时筛选**、`↑`/`↓` 键盘逐行切换、**左下角悬浮缩放控件**（`Ctrl+滚轮` 自动升 225 DPI 高清缩放）、放大后拖拽平移（框选模式下按住 `Space` 平移）、窄侧栏自适应抽屉、亮/暗主题无刷新实时同步、Antigravity 引用气泡附加与删除二次确认，拖放或 URL 导入任意品牌 PDF（STM32 / GD32 / CH32V / ESP32 / 传感器手册）。

| 你平时直接这样问 AI | AI 在后台自动帮你干什么 | 你立刻得到什么 |
| :--- | :--- | :--- |
| *“170MHz 要 1.2us 死区，BDTR 写多少？顺便翻 RM0440 原文给我核对”* | 调用确定性死区计算器 + 原厂 PDF 定位器（绝不心算） | 拿到精确值 `DTG=0x95` + C 代码，**阅读器自动翻到 RM0440 §26.4.18 黄框高亮公式行** |
| *“帮我全景分析这个 Keil 工程，看看能不能直接上板、有哪些优化空间”* | 调用 `analyze_project`（双源审计 + C 源码扫描 + `.map` 内存 + Mermaid 架构 + 8 维优化 + 脱敏 GitHub 检索包） | 上板就绪评级、Flash/RAM 精确占用率、中断阻塞/FPU/DMA/`-O0` 实证优化建议与模块依赖图 |
| *“板子进 HardFault 了，`CFSR=0x00008200, BFAR=0x40010044` 是啥问题？”* | 位域解码 Cortex-M 故障寄存器 + CMSIS-SVD 地址反查 | 一秒锁定 `PRECISERR`，定位出错外设为 **`TIM1_BDTR`**，提示核查 `RCC` 时钟使能 |

---

## 一行极简接入（全平台收敛，无需手敲 `git+https://`）

### 万能懒人法（推荐！适合所有 AI 客户端）
直接把下面这句话发给你正在用的 AI（Antigravity / Claude / Cursor / Codex / VS Code Copilot / DeepSeek Harness）：

> `请帮我安装 mcu-docs-mcp（pip install -U mcu-docs-mcp）并配置接入到当前 AI 客户端，完成后帮我验证一次工具是否可正常调用。`

### 各端一行命令速查

| 使用场景 | 一行命令 | 效果说明 |
| :--- | :--- | :--- |
| **Python / CLI 全局安装** | `pip install -U mcu-docs-mcp` | 安装 `mcu-docs` / `mcu-docs-zh` CLI 与 MCP 引擎 |
| **Claude Code 免安装直连** | `claude mcp add mcu-docs --scope user -- uvx mcu-docs-mcp-zh` | 聊天时直接内嵌侧栏弹出高清 PDF 高亮阅读器 |
| **VS Code / Cursor / Windsurf** | `code --install-extension rar-zip.mcu-docs-vscode` | 微软商店 & Open VSX 原生扩展：右键 C 寄存器直跳手册，右键 `.ioc`/`.uvprojx` 一键审计与全景分析 |
| **DeepSeek Harness (`dsh`)** | `dsh plugin add dsh-mcu-docs` | `dsh-market` 市场直搜安装：左侧栏「MCU 助手」+ 右侧栏内嵌阅读器 + 自动静默安装与更新 + 12 个工具 |
| **OpenAI Codex CLI** | `uvx mcu-docs-mcp install codex --lang zh` | 无损合并 `~/.codex/config.toml` + 安装 4 套 `SKILL.md` |
| **独立高亮 PDF 阅读器** | `uvx mcu-docs-mcp viewer` | 本地 `127.0.0.1` 伴随阅读器（Keil / CubeIDE 旁随时查阅） |
| **任意 Keil / CubeMX 工程一键体检** | `uvx mcu-docs-mcp analyze ./your-project` | 100 ms 内输出架构图、风险清单、`.map` 内存占用与优化建议 |

<details>
<summary>Antigravity / Claude Desktop / Cursor（<code>mcp_config.json</code>）</summary>

```json
{
  "mcpServers": {
    "mcu_docs_mcp": {
      "command": "uvx",
      "args": ["mcu-docs-mcp-zh", "--workspace", "/path/to/your/firmware-repo"]
    }
  }
}
```

</details>

<details>
<summary>DeepSeek Harness (<code>dsh</code>) 界面截图</summary>

<p align="center">
  <img src="./dsh-plugin/assets/screenshots/02-right-viewer-highlight.png" alt="DeepSeek Harness 左侧对话与右侧栏原生内嵌 RM0090 黄框高亮阅读器" width="900" />
</p>
<p align="center">
  <img src="./dsh-plugin/assets/screenshots/01-workbench-dark.png" alt="黑白极简暗色 MCU 工作台" width="440" />
  <img src="./dsh-plugin/assets/screenshots/04-workbench-light.png" alt="黑白极简浅色 MCU 工作台" width="440" />
</p>

</details>

---

## 核心能力全景（12 个确定性硬件工具）

| 工具名 | 解决什么痛点 | 联动高亮阅读器 |
| :--- | :--- | :---: |
| `open_manual_viewer` | 打开零闪烁高清 PDF 阅读器（页码直跳、章节筛选、`↑`/`↓` 逐行切换、左下角悬浮缩放控件、`Ctrl+滚轮` 自动升 225 DPI、拖拽/`Space` 平移、拖放/URL 导入 PDF、全库搜索、图示框选、亮暗主题实时同步） | ✅ |
| `search_manual` | 中英文原厂 PDF 全文 FTS5 检索，返回 `[DocID §章节, P.页码, L.行号]` 多行黄框高亮 | ✅ |
| `index_pdf_manual` | 秒级索引任意本地单个 PDF 或**整个芯片手册目录**（STM32/GD32/CH32V/ESP32/传感器） | — |
| `lookup_register` | CMSIS-SVD 完整解析（多级 `derivedFrom`、`<dim>`、`<cluster>`、Hex 地址反查 `0x40010044`）与 32 位 Hex 逐位解码 | ✅ |
| `lookup_pin_af` | 对照 ST 官方 `STM32_open_pin_data` XML 核查引脚与 `GPIO_AFx` 复用映射 | — |
| `calc_peripheral_timing` | 确定性计算 `TIMx_BDTR.DTG[7:0]` 四段非线性死区、PWM `PSC/ARR/CCR`、`USART_BRR`、`bxCAN` 与 `FDCAN` 双相位时序 | — |
| `decode_fault_registers` | 一键解码 Cortex-M `CFSR`/`HFSR`/`MMFAR`/`BFAR` 死机现场并反查 SVD 故障外设 | — |
| `diff_project_configs` | `.ioc` / `.uvprojx` 语义级对比，自动预警 `APB1` 改频导致的 CAN/FDCAN/UART 波特率漂移与 Keil 丢失源文件 | — |
| `audit_project` | 双源联合 + 纯 Keil `.uvprojx` 硬件审计（31 条规则：`F0..H7/U5` 超频、零死区炸管、`UV_*` 编译/启动文件/C99/AC6/MicroLIB、跨源引脚冲突与勘误表联动） | ✅ |
| `analyze_project` | 单遍全离线全景分析：硬件与工具链画像、时钟/引脚拓扑、Mermaid 模块架构图、上板就绪评级、ArmLink `.map` Flash/RAM 占用、8 维确定性优化建议与脱敏 GitHub 检索包 | — |
| `search_similar_github_projects` | 严格白名单脱敏的 GitHub 同类开源工程检索（零本地路径/私有名泄露，24h 磁盘缓存，离线优雅降级） | — |
| `fetch_stm32_data` | 内置 2,282 份 ST 官方 Pin XML 索引零 API 配额直下，自动拉取并缓存 `.svd` 与引脚复用库 | — |

---

## 安全与可靠性加固

- **防 XXE / 实体炸弹与路径越界**：`.uvprojx`、CMSIS-SVD 与 Pin AF XML 统一接入 `safe_parse_xml`（拦截 `<!DOCTYPE` / `<!ENTITY` 与超大文件）；Keil 路径解析严格执行根边界白名单，阻断目录穿越、符号链接逃逸与 Windows ADS。
- **防 SSRF 与敏感目录隔离**：PDF 直链下载在初始请求与每一跳 HTTP 重定向均执行 DNS 解析与公网 IP 校验（阻断回环/私网/链路本地绕过）；系统目录与敏感凭证目录（`.ssh` / `.aws` / `.gnupg` / `.kube`）均在索引前直接拦截。
- **多端宿主隔离与并发安全**：本地伴随阅读器与 DSH HTTP 桥接均强制回环 `Host`/`Origin`/`Sec-Fetch-Site`/Token 校验与 `app_*` 工具白名单；VS Code Webview 启用每面板随机 nonce CSP；SEP-1865 模型侧响应内置 `< 1 MiB` 载荷预算，SQLite FTS5 与页面缓存由可重入锁保护。

---

## 进阶玩法：GitHub PR 自动巡检 & 本地 `git diff` 净化

<p align="center">
  <img src="./docs/assets/pr-diff-preview-zh.svg" alt="GitHub PR 评论自动汇报 PA9 引脚修改、CAN 波特率漂移与 Keil 丢文件预警" width="840" />
</p>

- **GitHub PR 自动 Diff 机器人**：复制 [`.github/workflows/mcu-config-diff.yml`](./.github/workflows/mcu-config-diff.yml) 到你的固件仓库即可。
- **本地 `git diff` 净化**：在固件仓库跑一次 `mcu-docs git-install`，普通 `git diff` 自动转为清晰有序的硬件配置差异。

---

## 芯片与手册兼容性

- **内置 STM32 全系列总线规格库**（[silicon_profiles.py](src/mcu_docs_mcp/silicon_profiles.py)）：`STM32F0`、`F1`、`F3`、`F401/411/405/407/429/446`、`F7`、`G0`、`G4`、`L4`、`H7`、`U5`。
- **PDF 定位与高亮阅读器不限品牌**：任何带文字层的矢量 PDF（**STM32 中英文参考手册、GD32、沁恒 CH32V、ESP32、RP2040、NXP、TI、Nordic、MPU6050、ADS1256、W25Q128、TMC2209**）拖进去就能搜、能高亮、能逐行引用。

如果 `mcu-docs-mcp` 帮你秒定了一个 HardFault 或省下翻 2000 页原厂 PDF 的时间，欢迎点一颗 **Star ⭐** 支持，也欢迎到 [Issues](https://github.com/rar-zip/mcu-docs-mcp/issues) 告诉我们下一批想支持的芯片或 IDE！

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
