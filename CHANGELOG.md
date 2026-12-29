# Changelog

All notable changes to `mcu-docs-mcp` are documented in this file.

## [0.9.9](https://github.com/rar-zip/mcu-docs-mcp/compare/v0.9.8...v0.9.9) (2026-12-29)


### Features

* **dsh:** direct chat send/pill attach and streamlined single-bar workbench UI ([c3a200d](https://github.com/rar-zip/mcu-docs-mcp/commit/c3a200d68c4f7c1e66e1f7cd4076177dc96455ad))
* **ui:** fuse import with library, sync zh/en globally, and polish monochrome viewer ([c77678e](https://github.com/rar-zip/mcu-docs-mcp/commit/c77678eb8346e03651c43dc75dd43ed2836531c3))


### Bug Fixes

* **catalog:** allow Clash/TUN fake-ip (198.18.0.0/15) DNS for public domains ([4580349](https://github.com/rar-zip/mcu-docs-mcp/commit/4580349af0be0dcda79b1c3fc020f847462c5fd3))
* **dsh:** allow Electron stripped-Origin proxy POSTs and prevent viewer RPC hangs ([aa56391](https://github.com/rar-zip/mcu-docs-mcp/commit/aa563913eae7a3ad73450730684f58c7f9b67edf))
* **dsh:** improve viewer parity, stale-path self-healing, quiet updates, and release-please automation ([1fc5553](https://github.com/rar-zip/mcu-docs-mcp/commit/1fc55531c108e9ea26767fcbc14c18293e9ba3ea))
* **ui:** hide duplicate viewer language toggle in DSH main tab ([b26a691](https://github.com/rar-zip/mcu-docs-mcp/commit/b26a691343c8b5af004722f133f732fb9f500b33))
* **ui:** remove hardcoded STM32 wording and make Ask AI prompts context-aware ([f8df957](https://github.com/rar-zip/mcu-docs-mcp/commit/f8df9570f0ad7b3297265788fb95abc36cf481d6))

## [0.9.8] - 2026-12-27

### MCP App Viewer UI Overhaul, Multi-Host Security Hardening & 27s Showcase Refresh
- **Zero-Flicker MCP App Viewer Rebuild (`ui/src/*`, `ui/tsconfig.json`, `src/mcu_docs_mcp/static/viewer.html`)**:
  - Modularized `viewer.ts` into strict TypeScript (`types.ts`, `i18n.ts`, `viewer.ts`) with a persistent DOM shell and targeted region patching — eliminating `root.innerHTML` rebuilds that previously reset scroll position, blurred search/IME input, and flickered images on every click or toast expiry.
  - Added direct page-jump numeric input (`#page-jump-input`), instant chapter TOC filter (`#toc-filter`), single active-section TOC highlight, `↑`/`↓` keyboard line stepping, 2-click delete confirmation, responsive narrow-pane overlay TOC drawer (`<=680px`), automatic HD DPI upgrade on zoomed payloads, and complete `:root[data-theme="light"]` / `:root[data-theme="dark"]` token sheets with WCAG AA contrast.
  - Fixed SEP-1865 `app.sendMessage` (`Ask AI`) to send spec-compliant `content: [{ type: "text", text }]`, added Antigravity citation pill `_meta["com.google.antigravity/ui"]` to `updateModelContext`, gated `app.openLink` on `hostCapabilities.openLinks`, validated `data:image/*` URLs against DOM XSS, and fixed `Space`-pan vs `boxMode` gesture conflicts and startup race conditions.
- **Backend Security, XML/SSRF, Protocol Budget & Calculator Fixes (`src/mcu_docs_mcp/*`)**:
  - Added `safe_parse_xml()` in `parsing.py` blocking `<!DOCTYPE` / `<!ENTITY` (XXE & Billion Laughs) and oversized XML across `.uvprojx`, CMSIS-SVD, and Pin AF XML parsers.
  - Hardened `download_pdf_from_url()` in `manual_catalog.py` with DNS `getaddrinfo` global-IP validation and per-hop `_SafeRedirectHandler` anti-SSRF enforcement; blocked `.ssh` / `.aws` / `.gnupg` / `.kube` in `is_protected_system_path()` and added `threading.RLock` around `ManualIndex` SQLite/LRU access.
  - Added `< 1 MiB` SEP-1865 payload budgeting (`toc_truncated` + adaptive DPI step-down), `hideFloatingComposer: true` on `aux_pane`, empty-library `structuredContent.empty`, `active_doc_id` preservation on `app_delete_doc`, bounded highlight spans (`<=200`) / stdio lines (`32 MiB`), and removed `inline_meta` from `analyze_project`.
  - Hardened `LocalViewerServer` (`web_viewer.py`) with loopback `Host` / `Origin` / `Sec-Fetch-Site` checks, `secrets.compare_digest`, `ALLOWED_APP_TOOLS` `/rpc` allowlist, security headers, and live `matchMedia` theme sync.
  - Fixed `NameError` in `calc_can_bittiming`, rejected `bool` inputs in `eval_can_bittiming`, and clamped FDCAN `NBRP` to its hardware 9-bit limit (`1..512`).
- **DSH Plugin, VS Code Extension, CI & Docs (`dsh-plugin/*`, `vscode-extension/*`, `.github/workflows/mcu-config-diff.yml`, `README*.md`)**:
  - Updated DSH plugin to sync light/dark theme via same-origin `postMessage` (`ui/notifications/host-context-changed`) without reloading the PDF iframe, pass dynamic UI language, and send `X-Content-Type-Options: nosniff`.
  - Hardened VS Code Webview (`viewerPanel.ts`, `mcpClient.ts`) with cryptographic nonce CSP, `ALLOWED_APP_TOOLS` allowlist, SEP-1865 array `ui/message` handling, `HighContrastLight` support, startup mutex, `child`/`stdin` error handlers, and 32 MiB stdout buffer cap.
  - Fixed shell word-splitting in `.github/workflows/mcu-config-diff.yml`, added `tests/test_v098_hardening_and_ui.py` (269 pytest passing), refreshed bilingual READMEs, and rebuilt 27s 4-scene bilingual `hero-demo.gif` / `hero-demo-zh.gif`.

## [0.9.7] - 2026-12-07

### Critical DSH Viewer Fix, ST Chinese Portal Restoration & Comprehensive Fuzz/Security Hardening (MCU-01..MCU-16)
- **Critical Fix — DSH Blank Dark-Blue Viewer Screen (`dsh-plugin/src/httpRoutes.js`)**:
  - Fixed two unescaped `\/` regex literals inside the `buildViewerHostHtml()` JavaScript template literal (`/\/viewer\/?$/` and `/^https?:\/\//i` rendered as `//` JS line comments, causing a `SyntaxError` that prevented `frame.src` from loading). Replaced with slash-free string operations (`endsWith` / `startsWith`).
  - Added automated `vm.Script` syntax compilation + mock DOM execution tests in `dsh-plugin/test/dsh-stress.test.mjs` and `tests/test_v097_hardening.py` covering every inline `<script>` in `buildViewerHostHtml()`, `buildMissingBackendHtml()`, and `web_viewer.py` so template-literal syntax regressions can never ship again.
- **ST Chinese Portal Link Restoration (`ui/src/viewer.ts`, `manual_catalog.py`, `dsh-plugin/client.js`, `static/viewer.html`)**:
  - Restored the ST Chinese portal URL from the broken `design_resource_detail` (`invalid url`) back to the working `https://www.stmcu.com.cn/Search?keyword=RM0090`.
- **Full Security, Validation & Stability Hardening (`MCU-01`..`MCU-16`)**:
  - **MCU-01 / MCU-02**: `app_render_page` and `open_manual_viewer` now strictly verify explicitly requested `doc_id` existence and return `isError: true` (and HTTP `404` on `/dsh-mcu-docs/focus`) instead of silently falling back to another document.
  - **MCU-03**: Added `killChildProcess()` (`SIGTERM` + `SIGKILL` + Windows `taskkill /PID /T /F`) on `_sendRaw` timeouts, spawn timeouts, and `dispose()` to eliminate orphan Python child process leaks.
  - **MCU-04 / MCU-15**: Added `is_protected_system_path()` blocking filesystem roots (`C:\`, `/`) and protected OS directories (`C:\Windows`, `System32`, `/etc`, `/proc`, etc.), bounded `index_directory()` and `rescan_manuals()` with pruned `os.walk` (`max_depth=4`, `max_files=100`, `max_dirs=300`, `max_file_bytes=150 MB`), and sanitized `PermissionError` messages to avoid leaking raw `[WinError 5]` OS internals.
  - **MCU-05 / MCU-06**: Declared `auth: 'required'` on `webServer.register(...)`, enforced DSH's `connection.requestRejection(req)` trust fence fail-closed, enabled `credentials: 'same-origin'` across client fetches, and tightened `isAllowedOrigin()` to reject missing `Origin`, `Origin: null`, cross-port loopback origins, and `Sec-Fetch-Site: cross-site`.
  - **MCU-07**: Replaced synchronous `detectBackend()` in `GET /dsh-mcu-docs/status` with deduplicated async `detectBackendCached()` (60 s TTL, invalidated on install/update), cutting 8x concurrent `/status` latency from ~1160 ms to ~14 ms.
  - **MCU-08**: Fixed oversized (>25 MB) JSON body handling in `readJsonBody()` to discard trailing bytes cleanly and return `HTTP 413 Payload Too Large` JSON instead of triggering TCP `RST` (`ConnectionResetError(10054)`).
  - **MCU-09 / MCU-10**: Added strict schema-driven argument type & length validation in both `dsh-plugin/src/index.js` (`validateToolArgs`) and `src/mcu_docs_mcp/mcp_server.py` (`_validate_tool_args`), plus 512-char query limits and SQLite `OperationalError` guards in `pdf_index.py`.
  - **MCU-11**: Hardened `diff_project_configs` to require at least one complete pair (`ioc_before/after` or `uvprojx_before/after`) of existing `.ioc`/`.uvprojx` files with valid CubeMX/Keil structure.
  - **MCU-12 / MCU-13 / MCU-14 / MCU-16**: Added `dryRun: true` support on `POST /self-update`, strict non-negative integer validation on `GET /poll?since=`, clearer parameter validation on `POST /fetch-part`, and corrected the registered tool count (`12`) in `dsh-plugin/cordis.patch.yml`.

## [0.9.6] - 2026-12-07

### DeepSeek Harness (`dsh-plugin`) Deep Audit, Real Self-Update, Starter Pack & Bootstrap Hardening
- **Real DSH Plugin Self-Update & Zero Fake-Success (`dsh-plugin/src/mcpBridge.js`, `src/index.js`)**:
  - Wired `hostCtx.get('profileContext')` into `McuMcpBridge` to upgrade DSH plugins natively via DSH Desktop's bundled `packageManager` (`pnpm` in-place overlay), with fallback to `pnpm` / `npm` in the active profile directory and `dsh` CLI.
  - Added proxy environment translation (`HTTPS_PROXY` → `npm_config_https_proxy`), safe Windows `.cmd`/`.bat` `cmd.exe /d /s /c` spawning (fixing Node 24 CVE-2024-27980 `EINVAL`), mandatory **on-disk `package.json` version verification** (never fakes `'updated'` if disk files didn't change), and Windows file-lock (`EBUSY`) detection.
  - Preferred `python -m mcu_docs_mcp.mcp_server` over potentially stale global `Scripts/` binaries so `pip install --upgrade --user` upgrades take effect immediately.
- **Starter Pack & Workspace Bootstrap Freeze Fix (`workspace_state.py`, `pdf_index.py`, `manual_catalog.py`, `ui/src/viewer.ts`, `dsh-plugin/src/httpRoutes.js`, `client.js`)**:
  - Replaced unpruned `Path.rglob("*")` in `WorkspaceRegistry.ensure_bootstrapped()` with bounded directory-pruning `os.walk` (eliminating multi-minute hangs/timeouts on workspaces containing `node_modules` / `.git` / `AppData`).
  - Added SQLite `timeout=15.0` + `PRAGMA busy_timeout = 10000` in `ManualIndex` so concurrent Antigravity / DSH / VS Code sessions never silently fail starter-pack seeding due to WAL lock contention; surfaced real errors instead of swallowing exceptions.
  - Added a direct **"Load Starter Manuals (RM0440/RM0090)"** button to the viewer empty state, bumped viewer reload key after starter/PDF imports, and added document removal (`POST /dsh-mcu-docs/delete-doc`) in the DSH Library tab.
- **DSH UI & Bridge Hardening (`dsh-plugin/client.js`, `src/httpRoutes.js`, `src/mcpBridge.js`)**:
  - Removed the useless **`新窗口`** button from both the full-page viewer bar and right-sidebar viewer header.
  - Fixed trailing-slash `/dsh-mcu-docs/viewer/` 404 via dynamic `BASE_PATH`, aligned `isAllowedOrigin` with DSH Desktop proxy/same-host rules, routed update changelog links through `handleOpenExternal`, added `child.on('error')` / `stdin.on('error')` guards and rolling `stderr` crash diagnostics, and eliminated zombie Python processes on init failure.
  - Added brutal fault-injection & stress suite (`dsh-plugin/test/dsh-stress.test.mjs`).

## [0.9.5] - 2026-12-07

### Full Automated Release Pipeline, VS Code Marketplace Polish & One-Line Onboarding
- **Single-Source Version Automation (`scripts/bump_version.py`)**:
  - Synchronizes and verifies all 7 version declarations (`pyproject.toml`, `__init__.py`, `dsh-plugin/package.json`, `dsh-plugin/src/index.js`, `dsh-plugin/client.js`, `vscode-extension/package.json`, `vscode-extension/src/viewerPanel.ts`) with `--verify` and CI tag gate `--check-tag`.
- **Push-Tag Automated Five-Target Publishing (`.github/workflows/publish-pypi.yml`, `publish-vscode.yml`, `ci.yml`)**:
  - Pushing `vX.Y.Z` runs the unified gate (version consistency, prebuilt `viewer.html`, full `pytest`, `dsh-plugin` E2E tests), builds & verifies PyPI wheel/sdist, publishes to **PyPI** (Trusted Publishing OIDC + `PYPI_API_TOKEN` fallback), **VS Code Marketplace** (`VSCE_PAT`), and **Open VSX** (`OVSX_PAT`), and automatically creates/updates the **GitHub Release** with CHANGELOG notes, versioned `.vsix`, and `dsh-mcu-docs-*.tgz`.
- **VS Code Marketplace & Keil `.uvprojx` UX Upgrade (`vscode-extension/`)**:
  - Added right-click Explorer/Editor context menus on **`.uvprojx`** (and `.ioc`) for both **Hardware Audit** (`mcuDocs.auditIoc`) and **Panoramic Project Analysis** (`mcuDocs.analyzeProject`).
  - Optimized Marketplace metadata (`displayName`, curated high-weight `keywords` for STM32/Keil/CubeMX/SVD/Datasheet/PDF/HardFault/MCP/Embedded/GD32/ESP32, dark `galleryBanner`, and hero GIF/screenshot `README.md`).
- **One-Line Installation & Comprehensive Documentation Refresh**:
  - Switched `installers.py` (`use_uvx=True`) and `cli.py` (`mcu-docs update`) to PyPI-first (`uvx mcu-docs-mcp` / `pip install -U mcu-docs-mcp` with GitHub fallback).
  - Refreshed `README.md`, `README.zh-CN.md`, `vscode-extension/README.md`, `dsh-plugin/README.md`, and `dsh-plugin/README.zh-CN.md` with PyPI/VS Code/Open VSX badges, all 12 tools, dual-source zero-`.ioc` Keil workflow, and one-line setup commands.

## [0.9.1] - 2026-12-07

### Quality Polish & Cross-Platform Alignment (NEW-09, Floating Zoom, External Link Bridges & Silent Updates)
- **NEW-09 Keil `.map` Path Discovery (`uvprojx_parser.py`, `project_ir.py`, `optimizer.py`)**:
  - Extracted `<OutputDirectory>` and `<ListingPath>` from Keil `<TargetCommonOption>`, expanded `$(PROJ_DIR)` / `$PROJ_DIR$` macros, and validated paths strictly inside `project_root`.
  - Upgraded `parse_keil_map_file()` with P1 (`<ListingPath>` / `<OutputDirectory>`, exact `{OutputName}.map` then newest `mtime`) → P2 (`.uvprojx` sibling `Listings/` / `Objects/`) → P3 (`project_root` fallbacks), always returning `searched_paths` and emitting transparent `INFO MAP_NOT_FOUND` diagnostics when absent.
- **Floating Bottom-Left Zoom Pill (`ui/src/viewer.ts`, `ui/src/styles.css`, `static/viewer.html`)**:
  - Moved zoom controls (`-` / `100%` / `+` / `Fit`) out of the top toolbar into a frosted-glass `.zoom-fab` pinned to the bottom-left of `.viewport-stage` (light & dark adaptive) across Antigravity, DSH, VS Code, and standalone browser viewers.
- **Cross-Platform External Link Bridge & ST CN-Only Alignment (`ui/src/viewer.ts`, `web_viewer.py`, `vscode-extension/src/viewerPanel.ts`, `dsh-plugin/src/httpRoutes.js`, `dsh-plugin/client.js`, `manual_catalog.py`)**:
  - Replaced sandbox-blocked `<a target="_blank">` in the viewer with `openExternalUrl()` (`app.openLink({ url })` → `window.open` → clipboard toast fallback).
  - Added `ui/open-link` handling in `web_viewer.py`, `vscode-extension/src/viewerPanel.ts` (`vscode.env.openExternal`), and `dsh-plugin/src/httpRoutes.js` (`POST /dsh-mcu-docs/open-external` OS browser launcher).
  - Aligned all ST entries in `manual_catalog.py` to `stmcu.com.cn` and removed the redundant `st.com` button from `dsh-plugin/client.js`.
- **DSH Background Silent Auto-Update (`dsh-plugin/src/mcpBridge.js`, `src/index.js`, `client.js`)**:
  - Added non-blocking 5s-delayed silent update check (6h cooldown, same-major only, `autoSilentUpdate: true` by default, PyPI-first with GitHub git fallback, silent on offline errors, subtle completion notice on restart).
- **Zero-Rate-Limit 3-Tier Update Checker (`dsh-plugin/src/mcpBridge.js`, `cli.py`)**:
  - Replaced anonymous `api.github.com` polling with `github.com/.../releases/latest` 302 redirect → `raw.githubusercontent.com` manifest → optional token-authenticated API fallback.
- **Verification**: `255 passed` in `pytest`, `4/4` `mapdir.py` green, `dsh-plugin` E2E green, `0` crashes across all fuzz harnesses.

## [0.9.0] - 2026-12-06

### Panoramic Dual-Source Project Analyzer, 8-Rule Optimizer & Privacy-Safe GitHub Reference Kit
- **Panoramic Project Analyzer (`project_analyzer.py`)**:
  - Single-pass offline `analyze_project()` reusing `_run_audit_pipeline()` with zero duplicate parsing (`~101 ms`/project on real Keil projects).
  - Extracts hardware & toolchain profile (MCU, core, max Flash/RAM, Keil compiler/AC6/C99/MicroLIB/FPU, HAL/LL/SPL/FreeRTOS/FatFS/LwIP/LVGL detection), clock/pin topology, layered module architecture (`Application`/`Board_Drivers`/`Middleware`/`Vendor_HAL_SPL`/`Startup`) with Mermaid `flowchart LR` dependency graph, test readiness rating (`BLOCKED_BUILD`/`HIGH_HW_RISK`/`NEEDS_ATTENTION`/`READY_FOR_TEST`), and user `goal`-focused triage.
- **Deterministic Optimization Engine (`optimizer.py`)**:
  - 8 evidence-backed optimization rules (`OPT_COMPILER_LEVEL_O0`, `OPT_FPU_UNUSED`, `OPT_ISR_BLOCKING_CALL`, `OPT_PERIPH_NO_DMA`, `OPT_CLOCK_UNDERUTILIZED`, `OPT_MAP_MEMORY_PRESSURE`, `OPT_PIN_CONFLICT_ALTERNATIVE`, `OPT_DEAD_OR_UNTRACKED_CODE`).
  - Boundary-safe, fast tail-read ArmLink `.map` parser reporting exact Flash/RAM usage percentages.
- **Privacy-Safe GitHub Reference Kit & Optional Search (`github_reference.py`)**:
  - Strict whitelist-only fingerprinting (zero leakage of local paths, user/team names, comments, or private filenames), generating 3-tier queries (`exact_match`, `architecture_upgrade`, `issue_reference`) and host AI Agent collaboration instructions.
  - Optional `search_similar_github_projects` with `GITHUB_TOKEN` auth, 24h disk cache, multi-factor re-ranking, and graceful offline/403 degradation.
- **4-Layer Entrypoints**:
  - Added MCP tools `analyze_project` and `search_similar_github_projects`, CLI `mcu-docs analyze`, and DSH tools `mcu_analyze_project` & `mcu_search_similar_github_projects` (12 DSH tools total) + updated `MCU_SYSTEM_PROMPT`.

## [0.8.5] - 2026-12-06

### Anti-Silent-Drop Hardening (NEW-05, NEW-06, NEW-07, NEW-08)
- **NEW-08 (`discovery.py`, `auditor.py`)**: Passing an explicit single-side file (`ioc_path` or `uvprojx_path`) together with `path` now automatically pairs the missing side via 4-tier matching (`pairing_tier="explicit_with_paired"`), or records `DISCOVERY_PAIR_AMBIGUOUS` with relative candidates when ambiguous — never silently degrading to single-source with 0 warnings.
- **NEW-07 (`parsing.py`, `source_scanner.py`, `rules_uv.py`, `auditor.py`)**: Added `read_text_safe_ex` with 4 MB cap and head (3 MB) + tail (1 MB) dual-window sampling; files > 4 MB always emit `WARN SOURCE_FILE_TRUNCATED` and scan both head & tail (`10 MB` single-line file scanned in `41 ms`, hitting both tail conflict and truncation warning).
- **NEW-05 (`parsing.py`)**: Extended Keil variable expansion to Keil 4 bracketless `$PROJ_DIR$` / `$ProjectDir$` and unresolved `$TOOLS_DIR$` / `$TOOLKIT_DIR$` macros while preserving traversal rejection.
- **NEW-06 (`parsing.py`, `discovery.py`, `source_scanner.py`)**: Unified backup/copy recognition (`is_backup_or_copy_name` / `is_backup_or_copy_path`) adding `.orig` / `.rej` / `.bak*`.

## [0.8.0] - 2026-12-06

### Formal Milestone Release — Zero False Positives, Path Invariants, Keil Macro Expansion & 4-Layer Parity
- **Path Safety Single-Source-of-Truth (`parsing.py`) — Fixes NEW-01, NEW-04 & Q-03**:
  - Unified all path rejection codes into `PathReason(str, Enum)` (aliased as `PATH_REASON`).
  - Fixed the `_verified_dirs` batch fast-path root bug where `<IncludePath>.\</IncludePath>` / `./` checked `boundary.parent` and falsely triggered `SYMLINK_ESCAPE_OUTSIDE_ROOT` (`HIGH UV_UNSAFE_PATH_TRAVERSAL`).
  - Enforced strict mathematical equivalence between fast path (`_verified_dirs`) and slow path (`_verified_dirs=None`) across 34+ path patterns, CubeMX `MDK-ARM/` layouts, and NTFS junctions/symlinks (fast path never manufactures error codes and falls back to `raw_cand.resolve()` on any ambiguity).
- **Keil Macro Variable Expansion & Offline Degradation (`parsing.py`, `uvprojx_parser.py`, `project_ir.py`) — Fixes NEW-02**:
  - Added `expand_keil_path_vars` expanding project-local macros (`$(PROJ_DIR)$`, `$(PROJ_DIR)`, `$(ProjectDir)`, leading `$P`, sanitized `$(TARGET_NAME)` / `#T`) across `<FilePath>`, `<IncludePath>`, and `<ScatterFile>` before whitelist validation and disk existence checks.
  - Unresolved toolchain macros (`$(TOOLS_DIR)`, `$(SS_CC_DIR)`, `$K`, etc.) degrade gracefully into `target["unresolved_var_paths"]` and `diagnostics` (`UV_UNRESOLVED_KEIL_VAR`) without false `HIGH UV_BROKEN_FILE_REF`, while `check_unresolved_var_path_security` still blocks disguised sensitive OS attacks (`$(TOOLS_DIR)\..\..\..\etc\passwd`, `%USERPROFILE%\.ssh\id_rsa`).
- **Multi-Project Discovery UX & 4-Layer `include_backups` Parity (`discovery.py`, `auditor.py`, `mcp_server.py`, `cli.py`, `dsh-plugin/src/index.js`) — Fixes NEW-03, Q-01 & Q-02**:
  - Upgraded `AmbiguousProjectError` with sorted relative `candidates`, structured `candidate_entries`, `ignored_count`, and readable candidate listings in `str(e)` & `to_dict()`; allowed positional `discover_project(path)`.
  - Wired `include_backups` across all 4 entrypoints (`audit_project`, MCP `audit_project`, CLI `mcu-docs audit --include-backups`, DSH `mcu_audit_project`), and printed skipped rule groups in CLI output.
  - Deduplicated `UVPROJX_PARSE_ERROR` handling in `auditor.py` and added consistent `category` (`clock`/`memory`/`compile`/`pin`/`path`/`errata`/`config`) and `confidence` metadata to every finding.
- **Verification (M1–M6)**:
  - `pytest tests -q`: **207 passed, 0 skipped, 0 failed** in `< 10 s` (including live NTFS junction escape verification and 68 fast/slow path equivalence assertions).
  - Brutal adversarial fuzzing: **75/75 (`v0.8.0`) + 79/79 (`v0.7.8`) = 154 checks, 0 bugs**; `fuzz_mcu_docs.py` (106) + `fuzz_v077.py` (61) **0 `BUG_CRASH`**.
  - Real 14 Keil `.uvprojx` baseline: **14/14 OK**, 0 false positives, `< 100 ms`/project average.

## [0.7.8] - 2026-12-06

### Track A — Security Whitelist, Parser Tightening, SVD Diagnostics & Fetcher Short-Circuit (N-01..N-07)
- **Strict Root-Containment Whitelist (`parsing.py`, `uvprojx_parser.py`)**: Upgraded `resolve_safe_path` with `root_dir`, `allow_root`, and `resolved.is_relative_to(boundary)` containment checks, catching `..\User\main.c`, `..`, `.`, cross-drive paths, and symlink escapes (`SYMLINK_ESCAPE_OUTSIDE_ROOT`) while inferring CubeMX `MDK-ARM/` project roots cleanly with zero false positives.
- **Numeric & Unicode Tightening (`parsing.py`)**: Rejected scientific notation (`1e5`, `8e6`, `3e8`) from being misparsed as hex integers, removed redundant `int(low, 0)` fallback, and enforced ASCII-only digits in `parse_mcu_int` and `parse_freq_hz` (blocking full-width `"１２３"` / `"７２MHz"`).
- **SVD Structured Diagnostics (`svd_index.py`)**: Added `db.diagnostics` (`SVD_INVALID_NUMERIC`, `SVD_MISSING_OFFSET`, `SVD_NEGATIVE_OFFSET`) and per-register `warnings`; preserved malformed registers with `address_offset=None` / `reset_value=None` instead of silently dropping registers or fabricating `0x0`, and excluded `None`-offset registers from `_by_addr`.
- **Zero-Request Fetcher Short-Circuit (`fetcher.py`)**: Immediately short-circuits empty, overlong, or path/URL-injected `mcu_query` with 0 HTTP requests.

### Track B — Dual-Source & Pure Keil `.uvprojx` Audit Architecture (BUG-04 / BUG-06 / BUG-07)
- **Project Auto-Discovery (`discovery.py`)**: Added 4-tier pairing (`same_dir` > `cubemx_subdir` > `same_stem` > `unique_single`), strict single-file extension checks, backup/copy filtering with transparent `ignored_copies`, and structured `AmbiguousProjectError`.
- **Keil `.uvprojx` & Multi-Target `ProjectIR` (`uvprojx_parser.py`, `project_ir.py`)**: Added order-independent `<Cpu>` (`IROM`/`IRAM`/`CLOCK`/`CPUTYPE`), `<OnChipMemories>`, `uC99`/`uAC6`/`useUlib`/`pCCUsed`/`MiscControls`, `IncludeInBuild=0` exclusion, multi-target `TargetIR`, and `ORIGIN_RANK` (`source > ioc > uvprojx`) conflict tracking separating runtime `clocks["hse_hz"]` from debug `debug["keil_xtal_hz"]`.
- **Single-Pass O(N) C Source Scanner (`source_scanner.py`)**: Boundary-safe, mtime-cached scanner with ReDoS-proof O(N) comment/string stripping, `#ifdef/#else` preprocessor-aware `HSE_VALUE` extraction, 1-layer `#define` macro expansion for GPIO writes & AF mode inits (handling reused `GPIO_InitTypeDef` structs cleanly), and untracked user `.c` detection.
- **Modular 31-Rule Audit Engine (`auditor.py`, `rules_ioc.py`, `rules_uv.py`, `rules_cross.py`)**:
  - Added 9 low-false-positive `UV_*` rules (`UV_DEVICE_MEMORY_MISMATCH`, `UV_XTAL_CLOCK_INCONSISTENT`, `UV_STARTUP_MISMATCH`, `UV_C99_REQUIRED`, `UV_AC6_MIGRATION_RISK`, `UV_MICROLIB_PRINTF`, `UV_BROKEN_FILE_REF`, `UV_SOURCE_NOT_COMPILED`, `UV_DEFINE_CONFLICT`).
  - Upgraded `HSE_VALUE_MISMATCH` (3-way `.ioc` vs Keil `-DHSE_VALUE` vs compiled source `#define HSE_VALUE`), added `X_PIN_DRIVEN_BY_PERIPH_AND_GPIO` (3-path peripheral AF vs GPIO write conflict detection), and `X_IOC_PERIPH_NOT_COMPILED`.
  - Wired all 4 entrypoints (`audit_project`, `mcp_server.py`, `cli.py`, `dsh-plugin/src/index.js`) with optional `ioc_path`, `path` auto-discovery, `target_name`, lazy SVD/PinDB resolvers, and aggregated `skipped[]` reporting.
- **Verification**: 123 pytest passing (`test_v078_security_and_parsers.py` + `test_v078_dual_source_audit.py`), 79 brutal adversarial fuzz checks passing (0 bugs), 14/14 real Keil projects audited `< 100 ms`/project with 100% precision & 0 false positives, and 5/5 joint audit variants A–E passing.

## [0.7.7] - 2026-12-05

### Post-v0.7.6 Brutal Fuzzing Fixes (30+ Adversarial Edge Cases Eliminated)
- **Calculators Hardening (`calculators.py`)**:
  - Fixed `ZeroDivisionError` in `calc_uart_baud` when low `pclk_mhz` rounds `USART_BRR` to `0x0000`.
  - Fixed `OverflowError` / `AssertionError` / silent `NaN` propagation across `calc_tim_deadtime`, `calc_tim_pwm`, `calc_uart_baud`, `eval_can_bittiming`, `calc_can_bittiming`, and `calc_fdcan_bittiming` via `_require_finite_number`, strict `0 < sample_point_pct < 100`, `1 <= counter_bits <= 32`, and `bool` rejection.
  - Enforced strict 32-bit unsigned bounds (`0x00000000..0xFFFFFFFF`) in `decode_cortex_m_fault` so negative or >32-bit values raise `ValueError` instead of producing `"0x-0000001"`.
- **SVD & Pin XML Parser Hardening (`svd_index.py`, `pin_af.py`)**:
  - Fixed raw `int()` crash on non-numeric `<lsb>`/`<msb>` tags, handled reversed `<bitRange>`, clamped negative `bitOffset`/zero `bitWidth`, and eliminated OOM allocation on huge `<dimIndex>` ranges (e.g. `0-5000000`).
  - Wrapped `ET.ParseError` in clean `ValueError` in both `SvdDatabase.from_file` and `PinDatabase.from_xml`, enforced unsigned bounds in `decode_register_value`, and clamped `PinDatabase.lookup(limit)`.
- **Security & Path/Diff Hardening (`parsing.py`, `semantic_diff.py`, `pdf_index.py`, `manual_catalog.py`)**:
  - Blocked Windows Alternate Data Streams (`file.c:stream`), drive-relative paths (`C:win.ini`), and trailing-dot segment obfuscation (`Windows.`) in `resolve_safe_path`.
  - Hardened `diff_ioc` and `diff_uvprojx` against malformed `None`/non-dict inner fields (`pins`, `clocks`, `dma`, `targets`).
  - Added explicit `IsADirectoryError` guard in `ManualIndex.index_pdf` and loopback/link-local SSRF guard (`127.0.0.1`/`localhost`/`::1`/`169.254.x.x`) in `download_pdf_from_url`.
  - Solidified all adversarial regression cases in `tests/test_v077_fuzz_fixes.py`.

## [0.7.6] - 2026-12-05

### Hardening & Defect Elimination (BUG-01, 02, 03, 05, 08, 09, 10, 11, 12, 13 + Registry Persistence)
- **Unified Primitive Parser (`parsing.py`)**: Centralized `parse_mcu_int` (leading-zero hex `'00000010' -> 0x10`, 8-digit debugger register hex `'40000000' -> 0x40000000`, `#10xx` binary), `parse_freq_hz` (`72MHz` / `8,000,000` / `500kHz` normalization + negative/zero/NaN rejection), `resolve_safe_path` (path-traversal guard), and `read_text_safe` (directory guard + UTF-8/GB18030 + 1 MB size cap).
- **BUG-01 & BUG-08 (`svd_index.py`)**: Real 867 KB `STM32F103xx.svd` (`SPI3.I2SPR.resetValue=00000010`) now parses cleanly (`53` peripherals); registers/clusters missing `addressOffset` are skipped with `db.warnings` instead of silently overlapping at offset 0; `<dim>` expansion capped at `4096` to prevent fuzz DoS.
- **BUG-02 (`fetcher.py` + `static/stm32_pin_xml_index.json`)**: Bundled 2,282-file official ST Pin XML static index + ST Flash density bracket expansion (`(8-B)`, `(C-E)`, `T6 -> Tx`) so `fetch_stm32_open_data("STM32F103C8Tx")` resolves `STM32F103C(8-B)Tx.xml` (44 pins) via direct raw download with **zero GitHub API quota**; added local `pin_xml_path`/`svd_path` offline overrides, `GITHUB_TOKEN`/`GH_TOKEN` auth, and single 403 backoff retry.
- **BUG-03 (`calculators.py`)**: `decode_cortex_m_fault("00008200", "40000000")` now decodes unprefixed debugger hex snapshots cleanly without crashing.
- **BUG-05 & BUG-13 (`ioc_parser.py`, `auditor.py`)**: Normalized `72MHz` / `8,000,000` clocks, rejected negative/zero clocks (`IOC_INVALID_CLOCK_VALUE`), and surfaced incomplete `.ioc` inputs (`IOC_INCOMPLETE_CONFIG`) as structured audit findings instead of silent `0 findings`.
- **BUG-09 (`pin_af.py`)**: Added `<PinOut>` nested wrapper fallback with `db.warnings` and explicit `ValueError` when a pin XML contains 0 `<Pin>` elements.
- **BUG-10, BUG-11, BUG-12 (`ioc_parser.py`, `uvprojx_parser.py`, `semantic_diff.py`, `auditor.py`)**: Explicit `IsADirectoryError` when a directory is passed as a file; strict `dict` contract validation in `diff_ioc`/`diff_uvprojx`; Keil `<FilePath>`/`<IncludePath>` traversal detection (`unsafe_paths` + `UV_UNSAFE_PATH_TRAVERSAL` finding).
- **Registry Persistence (`workspace_state.py`, `mcp_server.py`)**: Persisted registered SVD & Pin XML paths to `data_dir/registry_state.json` across server restarts, added actionable missing-DB guidance, and structured error handling in `fetch_stm32_data`.

## [0.7.5] - 2026-12-05

### Added & Improved
- **Chinese-First Bilingual DSH Plugin Storefront (`dsh-plugin/README.md`)**: Rewrote `dsh-plugin/README.md` with Simplified Chinese first (30-second quickstart, right-sidebar viewer, built-in manuals & auto-update) followed by English overview so the DeepSeek Harness plugin details page renders natively in Chinese.
- **Built-In Starter Manuals & Mainstream MCU Manual Catalog (`manual_catalog.py`, `static/starter_manuals/`, `workspace_state.py`, `dsh-plugin/client.js`, `ui/src/viewer.ts`)**:
  - Shipped lightweight built-in starter manuals (`RM0440_STM32G4_Starter.pdf` featuring `§26.4.18 TIMx_BDTR`, `RM0090_STM32F407_ZH_Starter.pdf`, and `ES0182_STM32F407_Errata_Starter.pdf`) bundled inside the Python package and automatically seeded once on virgin startup so first-time users immediately have manuals ready to test and highlight.
  - Added a searchable **Mainstream MCU & Sensor Manual Directory** covering STM32 (F1/F4/G4/H7/L4/G0/F7/U5), GigaDevice GD32, WCH CH32V, Espressif ESP32 (direct Chinese TRM PDFs), Raspberry Pi RP2040/RP2350, NXP, TI, Nordic, and popular sensors/drivers (MPU6050/ICM-42688-P, DRV8323/TMC2209, W25Q128JV), plus official vendor search portals (ST, ST China, LCSC/立创商城, AllDatasheet) and 1-click direct PDF URL download & indexing (`app_import_url` / `/dsh-mcu-docs/import-url` / `mcu-docs catalog`).
- **Auto Version Check & 1-Click Self-Update (`dsh-plugin/src/mcpBridge.js`, `httpRoutes.js`, `client.js`, `cli.py`)**:
  - Automatically checks GitHub Releases for newer versions (6-hour cache, non-blocking) and shows a monochrome new-version notification bar with a **1-click Update (`一键更新`)** button that upgrades the Python engine + restarts the bridge + upgrades the DSH plugin package with live logs, plus `mcu-docs update` CLI support.

## [0.7.1] - 2026-12-04

### Fixed & Added
- **Viewer Highlight Jump Race Fix (`ui/src/viewer.ts`)**: Added a brief host-push grace window and post-await `if (state)` guard in `init()` so host-pushed highlighted pages (e.g., DSH right-sidebar / Antigravity / VS Code citation jumps) are never overwritten by the fallback Page-1 load.
- **`dsh-market` Storefront Screenshots (`dsh-plugin/screenshots.json`)**: Added 4 native 2× Retina screenshots (dark monochrome workbench, right-sidebar docked PDF highlight viewer, indexed library & auto-detected MCU chips, light monochrome workbench) for the DeepSeek Harness plugin marketplace carousel.
- **Automated Distribution Pipelines**: Added PyPI release workflow (`.github/workflows/publish-pypi.yml`) and VS Code `.vsix` packaging & publish workflow (`.github/workflows/publish-vscode.yml`, plus `.vscodeignore`), and published pre-built `mcu-docs-vscode-0.7.1.vsix` on GitHub Releases.

## [0.7.0] - 2026-12-04

### Added & Redesigned
- **DSH Monochrome Minimalist Pure-SVG UI (`dsh-plugin/client.js`)**:
  - Completely redesigned the DSH left-sidebar **「MCU 助手」** workbench in a crisp black-and-white minimalist aesthetic (adaptive light/dark contrast, guaranteed inverted high-contrast primary buttons, zero emojis — 100% crisp 1.5px vector SVG icons, deduplicated workspace MCU chips).
- **DSH Native Right-Sidebar Docked PDF Manual Viewer (`dsh-plugin/client.js`)**:
  - Registers a native right-sidebar tab (`sidebarRightTabs` + `sidebar.right.pane.tab`, kind `mcu-viewer`) with a guide card and 1-click **「右侧栏打开阅读器」** button so you can view highlighted PDF manuals right alongside your chat conversation (Antigravity-style).
- **Automatic Background Python Engine Installer (`dsh-plugin/src/mcpBridge.js`, `src/httpRoutes.js`, `src/index.js`)**:
  - Installing/enabling `dsh-mcu-docs` now automatically detects if the local `mcu-docs-mcp` Python engine is missing and silently installs it in the background (via `python -m pip --user` or `uv tool install`, with live progress logs and 1-click retry button — zero manual terminal steps).
- **Manual Viewer Right-Side TOC + Zoom Drag-to-Pan (`ui/src/viewer.ts`, `ui/src/styles.css`, `viewer.html`)**:
  - Backed up original `v0.6.0` viewer files cleanly to `ui/backup_v060/`.
  - Moved the **章节目录 (TOC)** drawer from the left edge to the **right edge** (auto-collapsed on narrow/right-sidebar widths so it never obscures the PDF).
  - Added smooth **click-and-drag panning** (`grab` / `grabbing`) whenever zoomed in (plus middle-mouse / Space+drag, native scrollbar guard, and 5px click-vs-drag deadzone so line citation clicking still works seamlessly).

## [0.6.0] - 2026-12-04

### Fixed (Critical — DeepSeek Harness `dsh-plugin`)
- **Fixed fatal tool parameter JSON Schema bug that broke DeepSeek Harness chats after installing `dsh-mcu-docs`**: Previously `dsh-plugin/src/index.js` passed shorthand `defineTool` parameter maps directly to `ctx.tools.register()` without compiling them into strict JSON Schema (`type: "object"`, `properties`, top-level `required`), causing DSH's LLM adapters (`dsh-llm-deepseek` / `dsh-llm-pi-ai`) and `assertObjectJsonSchema` to reject every chat request. All 10 tools now compile to strict JSON Schema verified directly against real `@deepseek-ai/dsh-tools` and `@deepseek-ai/cordis`.
- **Fixed DSH working directory & AbortSignal handling**: Tool execution now resolves the session workspace via `ctx.get('workingDirectory')?.ensure(...)` and forwards `exec.signal` for cooperative cancellation, with `isConcurrencySafe` enabled for read-only tools.

### Added
- **DSH Prominent Left-Sidebar Chinese MCU Workbench (`dsh-plugin/client.js` & `src/httpRoutes.js`)**:
  - Registers a prominent **`MCU 助手`** (`MCU Docs`) entry in DSH's left sidebar (`sidebar.panellist`) opening a full-page 4-tab workbench (`功能与用法` / `手册阅读器` / `资料库与芯片` / `实时快查`).
  - **Embedded Same-Origin High-Res PDF Highlight Viewer**: Mounts `/dsh-mcu-docs/viewer` & allowlisted `/dsh-mcu-docs/rpc` directly on DSH's `webServer`, sharing the live `McuMcpBridge` backend so AI manual searches in chat auto-jump and highlight inside the left-sidebar viewer.
  - **Complete Chinese Localization**: Added `dsh-plugin/locale/zh.json`, `locale/en.json`, `README.zh-CN.md`, Chinese `presentCall` tool cards in DSH chat transcripts, bilingual descriptions, and lightweight `systemPrompt` hardware grounding rules.
- **Workspace Status Auto-Scan & Web Viewer Deep-Linking (`mcp_server.py`, `web_viewer.py`)**: Added internal `app_workspace_status` tool (auto-discovering CubeMX `.ioc` + parsed MCU part, `.uvprojx`, and local PDFs) and `?doc=&page=&l1=&l2=` deep-link query support in `web_viewer.py`.

## [0.5.1] - 2026-11-30

### Fixed & Hardened (Hardware Audit & Fuzzing Fixes)
- **USART_BRR 16-Bit Register Overflow & Zero-Mantissa Prevention (`calculators.py`, `auditor.py`)**:
  - Enforced strict hardware validity bounds on STM32 16-bit `USART_BRR` (`0x0000..0xFFFF`) and 12-bit mantissa (`1 <= mantissa <= 4095`).
  - Fixed silent baudrate corruption where extreme combinations (e.g. 84MHz / 300bps) produced 19-bit `0x445C0`, truncating into `0x45C0` (4704 bps) on actual silicon. Flagged with `CRITICAL` severity and explicit warning annotations.
  - Prevented mantissa=0 divide-by-zero hardware lockups under high-baud conditions.
- **CAN_BTR Parameter Validation & Mode-Bit Protection (`calculators.py`, `semantic_diff.py`, `auditor.py`)**:
  - Added strict parameter range validation and bitwise masking (`& 0x03`, `& 0x07`, `& 0x0F`, `& 0x03FF`) in `eval_can_bittiming` to prevent illegal shift values from contaminating `CAN_BTR` mode bits (Bit 26 `LBKM` loopback and Bit 27 `SILM` silent mode).
  - Explicitly separated classical bxCAN (1..16 TQ) and CAN FD (1..256 TQ) limits via `is_fdcan` parameter.
- **PWM Timer Nyquist Limit Verification (`calculators.py`)**:
  - Added physical frequency limit enforcement: `target_freq_hz <= tim_clk / 2` (minimum PWM cycle is 2 timer clock ticks). Out-of-spec requests now raise clear `ValueError` instead of emitting impossible 75% error rate configurations.
- **SQLite FTS5 BM25 Column Weight Alignment (`pdf_index.py`)**:
  - Corrected column weight ordering in `lines_fts` BM25 scoring: `bm25(lines_fts, 0.0, 2.0, 1.0)`, properly mapping `0.0` to unindexed `doc_id`, `2.0` to `section_title`, and `1.0` to body `text`.
- **Keil .uvprojx XML Parsing Resilience (`uvprojx_parser.py`, `auditor.py`)**:
  - Hardened XML parsing with `try...except (ET.ParseError, OSError)` handling.
  - Corrupted XML files or Git merge conflict markers (`<<<<<<< HEAD`) now produce structured `CRITICAL` findings (`UVPROJX_PARSE_ERROR`) instead of unhandled crashes.
- **FDCAN Data Phase Bitrate & TDC Audit (`auditor.py`)**:
  - Added comprehensive audit for CAN FD Data Phase: `DataPrescaler`, `DataTimeSeg1`, `DataTimeSeg2`, and `DataSyncJumpWidth`.
  - Audits `DataSJW <= DataTimeSeg2` (ISO 11898-1), detects data bitrate drift, warns on sub-optimal sample points (<60% or >85%), and verifies Transceiver Delay Compensation (`FDCAN_TDC_RECOMMENDED`) for high-speed data rates >= 2 Mbps.
- **Clean CLI Error Handling (`cli.py`)**:
  - Wrapped CLI entrypoints with top-level error formatting, converting internal `ValueError`, `KeyError`, and `FileNotFoundError` into clean single-line stderr diagnostics (with `--debug` / `MCU_DOCS_DEBUG=1` opt-in for full tracebacks).

## [0.5.0] - 2026-11-29

### Added
- **Official Native DeepSeek Harness (`dsh`) Plugin Package (`dsh-plugin/`)**:
  - Zero-dependency ESM Cordis bundle declaring `dsh.bundle.patch` (`./cordis.patch.yml`), 180×180 raster storefront icon (`assets/icon-180.png`), explicit prerelease `peerDependencies`, and prebuilt release tarball (`dsh-mcu-docs-0.5.0.tgz`).
  - Automatically registers all 10 deterministic MCU/STM32 hardware tools (`mcu_search_manual`, `mcu_open_manual_viewer`, `mcu_index_pdf_manual`, `mcu_lookup_register`, `mcu_lookup_pin_af`, `mcu_calc_peripheral_timing`, `mcu_decode_fault_registers`, `mcu_diff_project_configs`, `mcu_audit_project`, `mcu_fetch_stm32_data`) in DeepSeek Harness with automatic Python / `uvx` backend discovery and clean `dispose` lifecycle.
  - Added ready-to-submit `awesome-dsh-plugin` catalog entry (`integrations/deepseek-harness/rar-zip__mcu-docs-mcp--dsh-plugin.yml`).
- **Zero-Friction "Ask Your AI to Install It" Onboarding (`README.md`, `README.zh-CN.md`)**: Added copy-pasteable prompts so users on any AI client can simply paste one sentence and let their AI download, install, and wire `mcu-docs-mcp` into its own config automatically.

## [0.4.1] - 2026-11-29

### Fixed & Improved
- **Authentic DeepSeek Harness (`dsh`) Desktop/CLI Integration (`integrations/deepseek-harness/cordis.patch.yml`, `installers.py`, `cli.py`)**:
  - Added idempotent `mcu-docs install dsh` installer that safely updates `~/.dsh/profiles/<profile>/cordis.patch.yml` (skipping `node_modules`, with `.bak` backup) and installs all 4 `SKILL.md` skills into `~/.dsh/skills/`.
  - Removed the redundant custom `deepseek_harness.py` REST API wrapper and lazy-loaded heavy server/viewer imports in `cli.py` for leaner startup and zero dead code.
  - Removed outdated DeepSeek model version references across docs, CLI help text, and badges.
- **Clearer AI-First Documentation (`README.md`, `README.zh-CN.md`)**: Rewrote quick-start guides to lead with concrete natural-language AI workflows so embedded developers immediately see how `mcu-docs-mcp` works inside Antigravity, Claude, Cursor, VS Code, DeepSeek Harness (`dsh`), and Codex CLI without memorizing CLI flags.

## [0.4.0] - 2026-11-29

### Added
- **Native VS Code Extension (`vscode-extension/`)**: Full interactive MCU Manual Viewer inside VS Code (`Ctrl+Shift+P` → `MCU Docs: Open Interactive Manual Viewer`), right-click C/C++ symbol/register lookup straight to highlighted PDF pages, `.ioc` + `.uvprojx` hardware auditing directly into VS Code's native **Problems Panel**, Cortex-M HardFault decoder, and one-click `.vscode/mcp.json` configuration.
- **OpenAI-Compatible / DeepSeek API Agent Runner (`deepseek_harness.py`, `mcu-docs deepseek`)**: Zero-dependency tool-calling loop preserving `reasoning_content` for thinking models, live browser PDF viewer sync (`--viewer`), interactive REPL, and `--export-tools`.
- **OpenAI Codex CLI Adapter & Universal Installer (`installers.py`, `AGENTS.md`, `mcu-docs install codex|vscode|deepseek`)**: Idempotent `~/.codex/config.toml` merger (with backup), automatic 4-skill installation to `~/.codex/skills/`, and `.vscode/mcp.json` + `.github/copilot-instructions.md` generator.
- **Standalone Local Companion Viewer Bridge (`web_viewer.py`, `mcu-docs viewer`)**: Token-authenticated `127.0.0.1` SEP-1865 `postMessage` bridge letting DeepSeek, Codex, and terminal users run the exact same interactive `viewer.html` with live highlight pushing.
- **Viewer Multi-Document Import & Cross-Library Search (`viewer.ts`, `workspace_state.py`)**:
  - Toggle **`All Docs` / `This Doc`** (`全库` / `本册`) to search across every imported MCU, errata, and sensor PDF at once.
  - Import PDFs via **drag-and-drop** onto the viewer, multi-file picker (900 KB chunked upload supporting 30MB+ manuals), local file/folder path batch import (`app_import_path`, supporting Windows quoted paths), workspace rescan (`app_rescan_workspace`), and index removal (`app_delete_doc`).
- **Smooth `Ctrl + Scroll` Cursor-Anchored Zoom + Auto HD DPI (`viewer.ts`, `pdf_index.py`)**: 50%–300% zero-flicker in-place zoom (plus `Ctrl + +/-/0` & `Fit`), flexbox overflow-safe centering, and debounced automatic 175/225 DPI crisp page upgrades with 24-page client LRU cache.

### Fixed
- **Sandboxed Iframe Citation Copy Bug (`clipboard.py`, `mcp_server.py`, `viewer.ts`)**: Fixed "Copy Citation" silently failing inside sandboxed MCP App iframes where `navigator.clipboard.writeText()` is blocked by Permissions-Policy; added 64-bit-safe Win32 `CF_UNICODETEXT` / macOS `pbcopy` / Linux `wl-copy`/`xclip`/`xsel` native clipboard tool (`app_copy_to_clipboard`) + multi-layer fallback and selectable footer citation text.
- **Real Embedded Edge Cases (`pin_af.py`, `auditor.py`, `svd_index.py`, `pdf_index.py`, `workspace_state.py`)**:
  - Normalized CubeMX suffixed pins (`PA13 (JTMS-SWDIO)`, `PH0 - OSC_IN`) in `PinDatabase` to prevent false `INVALID_PIN_AF`.
  - Gated STM32F4 I2C1 `SWRST` errata strictly to I2C v1 families (no false alerts on STM32H7/G4/U5), expanded CAN auditing to `CAN1..3` / `FDCAN1..3` with `SJW <= TS2` enforcement, and honored `TIMx_CR1.CKD` in dead-time suggestions.
  - Added recursive CMSIS-SVD `<cluster>` (with `<dim>`) and alphabetic `<dimIndex>A-C</dimIndex>` expansion.
  - Enforced chunk-0 upload size caps, orphan `.upload_*.part` sweeping, encrypted/0-page PDF validation, atomic SQLite index transactions, fast `list_document_summaries()`, 64-page line LRU caching, and `hdZoomTimer` race cancellation.

## [0.3.0] - 2026-11-29

### Fixed
- **Windows Console UTF-8 Safety (`cli.py`)**: Reconfigure `stdout`/`stderr` to UTF-8 at CLI startup (`_ensure_utf8_stdio`) so Chinese/Unicode output never crashes with `UnicodeEncodeError` on Windows `cp1252`/`gbk` runners (fixes `windows-latest` CI).
- **Real CubeMX `.ioc` Escaped Pins & STM32H7/G4 Clocks (`ioc_parser.py`)**: Unescape `\ ` in `.ioc` values, match CubeMX pins with alternate/debug suffixes (`PA13 (JTMS-SWDIO)`, `PH0 - OSC_IN`), and recognize H7/G4 `APB1`/`APB2`/`FDCAN`/`TIMG1/2` clock keys.
- **Keil AC5/AC6 Space-Separated Defines (`uvprojx_parser.py`)**: Split `<Define>` lists on whitespace as well as `,` / `;` so `USE_HAL_DRIVER STM32F407xx HSE_VALUE=8000000U` parses cleanly.
- **GitHub Fetcher 1,000-File Truncation & Rate Limits (`fetcher.py`)**: Switch directory listing to GitHub Git Trees API (`git/trees/...?recursive=1`), add `GITHUB_TOKEN`/`GH_TOKEN` Bearer auth, zero-API direct raw probe, and 7-day `catalog_cache.json`.
- **PDF Search Ranking & Running Header/Footer Noise (`pdf_index.py`)**: Exclude repeating page headers/footers from line indexing (`PRAGMA user_version = 3`), prioritize substantive body lines over section headings or tiny diagram labels, and fix right-margin text clipping on `RM0090_STM32F407_ZH_Excerpt.pdf` Page 3.
- **Calculator Hardware Guardrails (`calculators.py`)**: Clamp 16-bit PWM `CCR` to `ARR` (`65535` max at 100% duty) instead of overflowing `uint16_t`, and enforce ISO 11898 `1 <= SJW <= 4` with `SJW <= TS2` in `calc_can_bittiming`.
- **MCP Server Error Handling (`mcp_server.py`)**: Catch invalid/missing arguments and I/O errors cleanly, returning spec-compliant MCP `isError: true` tool results instead of crashing JSON-RPC dispatch.

### Added
- **Cortex-M HardFault / BusFault / MemManage / UsageFault Decoder (`calculators.py`, `mcp_server.py`, `cli.py`)**: New `decode_fault_registers` MCP tool and `mcu-docs fault --cfsr ... --bfar ...` CLI command that decode `SCB->CFSR`/`HFSR`/`MMFAR`/`BFAR` and cross-resolve faulting addresses (e.g. `0x40010044 -> TIM1_BDTR`) against CMSIS-SVD with bilingual root-cause guidance.
- **STM32G4/H7/U5 FDCAN Bit-Timing Calculator & Auditor (`calculators.py`, `auditor.py`, `semantic_diff.py`)**: New `fdcan_bittiming` mode solving Nominal (`NBTP`) + Data (`DBTP`) phases with `TDC` recommendation, plus `FDCAN1`/`FDCAN2` audit checks.
- **SVD `<dim>` Array Expansion, Multi-Hop `derivedFrom` & O(1) Address Reverse Lookup (`svd_index.py`)**: Expands CMSIS-SVD register arrays (`CCR%s` → `CCR1..CCR4`), resolves chained `C -> B -> A` inheritance, and supports `lookup_register("0x40010044")`.
- **Multi-MCU Workspace Registry (`workspace_state.py`)**: Tracks all workspace and fetched SVD/Pin XML files and picks the best-matching database per MCU part (`get_svd_for_mcu` / `get_pin_db_for_mcu`).
- **PDF LRU Cache & Multi-Line Span Highlighting (`pdf_index.py`)**: Keeps up to 4 open `pymupdf.Document` handles and 24 rendered PNG pages in LRU caches, supports `include_toc=False` on page turns, and merges consecutive matching lines into unified bounding boxes.
- **MCP App Viewer UX Upgrades (`ui/src/viewer.ts`, `ui/src/styles.css`)**: Added client-side TOC caching, keyboard navigation (`←` / `→` page turn, `/` focus search, `Esc` clear selection), and drag-to-box **Region ("框选")** selection for waveforms, schematics, and multi-line tables.

## [0.2.0] - 2026-11-28

### Added
- **Full Bilingual (`zh-CN` / `en`) Adaptive Support (`i18n.py`)**:
  - Automatic language detection via `--lang zh|en|auto`, `MCU_DOCS_LANG`, CJK query auto-detection, or host UI locale, plus zero-config Chinese entrypoints `mcu-docs-zh` and `mcu-docs-mcp-zh`.
  - **Native CJK PDF Full-Text Indexing (`pdf_index.py`)**: Automatic CJK character segmentation inside SQLite FTS5 (`PRAGMA user_version = 2`) with multi-character Chinese phrase re-ranking, enabling instant search across Chinese MCU Reference Manuals without external tokenizers.
  - **Bilingual MCP App Manual Viewer (`viewer.ts`)**: Localized Chinese/English UI, `中/EN` live toolbar switcher, and localized `Ask AI` / `Attach Context` prompts.
  - **Bilingual Semantic Diff & Hardware Auditor (`semantic_diff.py`, `auditor.py`)**: Localized Chinese PR diff tables, derived clock/CAN drift warnings, and audit reports.
  - **Chinese Showcase Assets**: Added `RM0090_STM32F407_ZH_Excerpt.pdf`, `docs/assets/hero-demo-zh.gif`, and `docs/assets/pr-diff-preview-zh.svg`.

## [0.1.0] - 2026-11-28

### Added
- **PDF Line-Level Locator (`pdf_index.py`)**: PyMuPDF + SQLite FTS5 indexing tracking `(doc_id, section_num, page, line_no, x0, y0, x1, y1)` bounding boxes with SHA-256 caching and fast single-page PNG slice rendering.
- **Interactive MCP App Manual Viewer (`ui://mcu-docs/viewer.html`)**: Single-file `@modelcontextprotocol/ext-apps` (SEP-1865) UI featuring translucent yellow SVG line highlights, clickable `L1..LN` margin ruler, chapter TOC tree, search, and **Attach Context / Ask AI**.
- **CMSIS-SVD & Pin AF Engine (`svd_index.py`, `pin_af.py`)**: Peripheral register lookup with `derivedFrom` inheritance, 32-bit hex snapshot bitfield decoder, and `STM32_open_pin_data` XML alternate-function lookup.
- **Deterministic Silicon Calculators (`calculators.py`)**: 4-range nonlinear `TIMx_BDTR.DTG[7:0]` dead-time solver, `TIM` PWM `PSC/ARR/CCR`, `USART_BRR`, and `bxCAN` `CAN_BTR` bit timing.
- **CubeMX `.ioc` & Keil `.uvprojx` Diff & Auditor (`ioc_parser.py`, `uvprojx_parser.py`, `semantic_diff.py`, `auditor.py`)**: PR-ready semantic diffs, derived CAN/UART bitrate drift warnings, Keil dropped-file detection, `HSE_VALUE` mismatch checks, multi-family STM32 clock profiles (`silicon_profiles.py`), and Errata PDF cross-referencing.
- **Open-Data Fetcher & Git `textconv` (`fetcher.py`, `cli.py`)**: `mcu-docs fetch <PART>` for official `STM32_open_pin_data` & `cmsis-svd-data`, plus `mcu-docs norm` / `mcu-docs git-install`.
- **Portable Agent Skills (`skills/`) & Showcase (`examples/stm32f407_motor_drive/`)**: 4 ready-to-use `SKILL.md` workflows and a runnable STM32F407 motor drive dataset.
