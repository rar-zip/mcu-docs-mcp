(() => {
  const __MCU_DOCS_MODULE_URL__ =
    typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : undefined

  window.__ModuleLoader__.load({
    id: 'dsh-mcu-docs',
    factory: (require) => {
      const ReactMod = require('react')
      const React = ReactMod && ReactMod.default ? ReactMod.default : ReactMod
      const h = React.createElement
      const { useState, useEffect, useCallback, useMemo } = React
      const useRef = typeof React.useRef === 'function'
        ? React.useRef
        : (initialValue) => useState(() => ({ current: initialValue }))[0]

      const NS = 'dsh-mcu-docs'
      const PLUGIN_VERSION = '0.9.8' // x-release-please-version
      const RIGHT_TAB_ID = 'dsh-mcu-docs/viewer'
      const RIGHT_TAB_KIND = 'mcu-viewer'

      const LOCALES = {
        zh: {
          'sidebar.label': 'MCU 助手',
          'right.tabTitle': 'MCU 手册阅读器',
          'right.guideTitle': 'MCU 手册阅读器',
          'right.guideDesc': '对话右侧同步高亮原厂 PDF 手册（支持放大拖拽平移）',
          'header.title': 'MCU 芯片手册与硬件审计',
          'header.subtitle': '原厂 PDF 行级高亮阅读器 · CMSIS-SVD 寄存器解析 · 硬件时序计算 · CubeMX / Keil 审计',
          'tab.overview': '功能与用法',
          'tab.viewer': '手册阅读器',
          'tab.library': '资料库与芯片',
          'btn.refresh': '刷新状态',
          'btn.copied': '已复制',
          'btn.copyPrompt': '复制',
          'btn.sendPrompt': '直接问 AI',
          'btn.openRight': '右侧栏并排',
          'btn.openViewer': '阅读器',
          'btn.import': '导入索引',
          'btn.rescan': '重扫工作区',
          'btn.fetchPart': '拉取官方数据',
          'btn.autoInstall': '自动安装引擎',
          'status.ready': '引擎就绪',
          'status.installing': '正在后台安装引擎...',
          'status.missing': '未安装 Python 引擎',
          'status.loading': '检测中...',
        },
        en: {
          'sidebar.label': 'MCU Docs',
          'right.tabTitle': 'MCU Manual Viewer',
          'right.guideTitle': 'MCU Manual Viewer',
          'right.guideDesc': 'Side-by-side PDF manual viewer synced with AI citations (Ctrl+Wheel & drag-to-pan)',
          'header.title': 'MCU Docs & Hardware Auditor',
          'header.subtitle': 'Line-level PDF manual viewer · CMSIS-SVD & HardFault decoder · Timing calculators · CubeMX / Keil audit',
          'tab.overview': 'Guide & Usage',
          'tab.viewer': 'Manual Viewer',
          'tab.library': 'Library & Chips',
          'btn.refresh': 'Refresh',
          'btn.copied': 'Copied',
          'btn.copyPrompt': 'Copy',
          'btn.sendPrompt': 'Ask AI',
          'btn.openRight': 'Dock Right',
          'btn.openViewer': 'Viewer',
          'btn.import': 'Import & Index',
          'btn.rescan': 'Rescan',
          'btn.fetchPart': 'Fetch Official Data',
          'btn.autoInstall': 'Auto-Install Engine',
          'status.ready': 'Engine Ready',
          'status.installing': 'Installing engine...',
          'status.missing': 'Python Engine Missing',
          'status.loading': 'Checking...',
        },
      }

      // Crisp 1.5px stroke monochrome SVG icon set (zero emojis)
      function VectorIcon({ name, size = 15, className }) {
        const props = {
          width: size,
          height: size,
          viewBox: '0 0 24 24',
          fill: 'none',
          stroke: 'currentColor',
          strokeWidth: 1.65,
          strokeLinecap: 'round',
          strokeLinejoin: 'round',
          'aria-hidden': true,
          className,
          style: { flexShrink: 0, display: 'inline-block', verticalAlign: 'middle' },
        }
        switch (name) {
          case 'chip':
            return h('svg', props,
              h('rect', { x: 6, y: 6, width: 12, height: 12, rx: 2 }),
              h('rect', { x: 9.5, y: 9.5, width: 5, height: 5, rx: 0.6 }),
              h('path', { d: 'M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4' }),
            )
          case 'compass':
            return h('svg', props,
              h('circle', { cx: 12, cy: 12, r: 9 }),
              h('polygon', { points: '15.8 8.2 13.7 13.7 8.2 15.8 10.3 10.3 15.8 8.2' }),
            )
          case 'book':
            return h('svg', props,
              h('path', { d: 'M4 5.5A2.5 2.5 0 0 1 6.5 3H20v18H6.5A2.5 2.5 0 0 1 4 18.5z' }),
              h('path', { d: 'M4 18.5A2.5 2.5 0 0 1 6.5 16H20' }),
              h('path', { d: 'M8.5 7.5h7M8.5 11h5' }),
            )
          case 'folder':
            return h('svg', props,
              h('path', { d: 'M3 7a2 2 0 0 1 2-2h4.2l2 2H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z' }),
            )
          case 'zap':
            return h('svg', props,
              h('polygon', { points: '13 2 4 14 11.5 14 11 22 20 10 12.5 10 13 2' }),
            )
          case 'calc':
            return h('svg', props,
              h('rect', { x: 4, y: 3, width: 16, height: 18, rx: 2 }),
              h('path', { d: 'M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01' }),
            )
          case 'search':
            return h('svg', props,
              h('circle', { cx: 11, cy: 11, r: 7 }),
              h('path', { d: 'm20 20-3.8-3.8' }),
            )
          case 'alert':
            return h('svg', props,
              h('path', { d: 'M10.3 3.9 2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z' }),
              h('path', { d: 'M12 9v4M12 16.8h.01' }),
            )
          case 'shield':
            return h('svg', props,
              h('path', { d: 'M12 3 4.5 6.2v5.4c0 4.8 3.2 8.2 7.5 9.4 4.3-1.2 7.5-4.6 7.5-9.4V6.2z' }),
              h('path', { d: 'm9.2 12.2 1.9 1.9 3.8-4.1' }),
            )
          case 'pin':
            return h('svg', props,
              h('path', { d: 'M9 3h6l-1 6 3 3v2H7v-2l3-3-1-6z' }),
              h('path', { d: 'M12 14v7' }),
            )
          case 'refresh':
            return h('svg', props,
              h('path', { d: 'M20 11a8 8 0 1 0 2 5.3' }),
              h('path', { d: 'M20 4v7h-7' }),
            )
          case 'copy':
            return h('svg', props,
              h('rect', { x: 9, y: 9, width: 11, height: 11, rx: 2 }),
              h('path', { d: 'M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1' }),
            )
          case 'check':
            return h('svg', props,
              h('path', { d: 'm5 12.5 4.5 4.5L19 7.5' }),
            )
          case 'panelRight':
            return h('svg', props,
              h('rect', { x: 3, y: 4, width: 18, height: 16, rx: 2 }),
              h('path', { d: 'M14.5 4v16' }),
            )
          case 'external':
            return h('svg', props,
              h('path', { d: 'M14 4h6v6' }),
              h('path', { d: 'M10 14 20 4' }),
              h('path', { d: 'M18 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6' }),
            )
          case 'download':
            return h('svg', props,
              h('path', { d: 'M12 3v12' }),
              h('path', { d: 'm7.5 10.5 4.5 4.5 4.5-4.5' }),
              h('path', { d: 'M4 19h16' }),
            )
          case 'upload':
            return h('svg', props,
              h('path', { d: 'M12 15V3' }),
              h('path', { d: 'm7.5 7.5 4.5-4.5 4.5 4.5' }),
              h('path', { d: 'M4 19h16' }),
            )
          case 'terminal':
            return h('svg', props,
              h('path', { d: 'm5 7 5 5-5 5' }),
              h('path', { d: 'M12 17h7' }),
            )
          case 'info':
            return h('svg', props,
              h('circle', { cx: 12, cy: 12, r: 9 }),
              h('path', { d: 'M12 16v-4.5M12 8h.01' }),
            )
          case 'close':
            return h('svg', props,
              h('path', { d: 'M18 6 6 18M6 6l12 12' }),
            )
          case 'send':
            return h('svg', props,
              h('path', { d: 'm22 2-7 20-4-9-9-4z' }),
              h('path', { d: 'M22 2 11 13' }),
            )
          case 'arrowRight':
            return h('svg', props,
              h('path', { d: 'M5 12h14' }),
              h('path', { d: 'm13 6 6 6-6 6' }),
            )
          default:
            return h('svg', props, h('circle', { cx: 12, cy: 12, r: 8 }))
        }
      }

      function McuChipIcon({ size = 18 } = {}) {
        return h(VectorIcon, { name: 'chip', size })
      }

      const FEATURE_CARDS = [
        {
          icon: 'book',
          title: 'PDF 芯片手册行级定位与高亮',
          tag: 'search_manual · open_manual_viewer',
          desc: '中英文 Reference Manual、Datasheet、Errata 全库检索，输出精确到 [DocID §章节, P.页码, L.行号] 的引用，并实时同步到右侧栏或整页 PDF 阅读器。',
          prompt: '帮我查一下手册里 TIMx_BDTR 的 DTG 死区配置说明，列出原文页码和行号并同步打开阅读器高亮定位。',
        },
        {
          icon: 'calc',
          title: '死区 / PWM / UART / CAN / FDCAN 确定性计算',
          tag: 'calc_peripheral_timing',
          desc: '内置芯片级数学公式求解器，杜绝人工与模型心算偏差：支持 TIMx_BDTR.DTG[7:0] 四段非线性死区、PWM PSC/ARR/CCR、串口 BRR 与 CAN/FDCAN 位时序。',
          prompt: 'STM32 TIM1 时钟 168MHz、CKD=1，请精确计算 500ns 死区对应的 DTG[7:0] 寄存器值，以及 20kHz 35% 占空比 PWM 参数。',
        },
        {
          icon: 'search',
          title: 'CMSIS-SVD 寄存器与十六进制地址反查',
          tag: 'lookup_register',
          desc: '按寄存器名（TIM1_BDTR）或 32 位地址（0x40010044）瞬时反查基址、偏移和位域，并逐位解码调试器读出的 32 位十六进制值。',
          prompt: '帮我反查 0x40010044 对应的外设寄存器定义，并把实测值 0x00008C22 逐位解码。',
        },
        {
          icon: 'alert',
          title: 'Cortex-M HardFault 死机诊断',
          tag: 'decode_fault_registers',
          desc: '贴入调试器捕获的 CFSR / HFSR / BFAR / MMFAR 寄存器快照，自动解码具体异常标志位，联动 SVD 定位触发故障的外设寄存器。',
          prompt: '板子进 HardFault 了，CFSR=0x00008200, HFSR=0x40000000, BFAR=0x40010044，帮我诊断具体死机根因。',
        },
        {
          icon: 'shield',
          title: 'CubeMX .ioc & Keil .uvprojx 工程审查与 Diff',
          tag: 'audit_project · diff_project_configs',
          desc: '交叉核对 F0..H7/U5 总线超频、互补 PWM 零死区直通炸管风险、CAN 采样点漂移、引脚复用冲突、硅片勘误表及改前/改后工程变更。',
          prompt: '请帮我全面审查当前工程里的 CubeMX .ioc 和 Keil .uvprojx 配置，列出所有严重硬件隐患和对应的手册勘误引用。',
        },
        {
          icon: 'pin',
          title: '引脚复用 AF 查询 & 官方芯片库拉取',
          tag: 'lookup_pin_af · fetch_stm32_data',
          desc: '核对引脚（PA9）或外设信号（TIM1_CH1N）合法 AF 编号；输入任意 STM32 型号自动拉取官方 STM32_open_pin_data XML 与 CMSIS-SVD。',
          prompt: '帮我查一下 TIM1_CH1N 可以复用到哪些 GPIO 引脚、对应 AF 编号是多少；如果缺少 STM32G474 数据先帮我拉取。',
        },
      ]

      // Pure Swiss/Linear Monochrome Minimalist stylesheet (zero neon/emoji noise, guaranteed high contrast in both light & dark modes)
      const STYLE_TEXT = `
.mcud-page,
.mcud-right-pane {
  --mcud-canvas: #ffffff;
  --mcud-surface: #fafafa;
  --mcud-subtle: #f4f4f5;
  --mcud-hover: #e4e4e7;
  --mcud-line: rgba(9, 9, 11, 0.12);
  --mcud-line-strong: rgba(9, 9, 11, 0.28);
  --mcud-fg: #09090b;
  --mcud-mute: #52525b;
  --mcud-faint: #71717a;
  --mcud-inv-bg: #09090b;
  --mcud-inv-fg: #ffffff;
  --mcud-ok: #16a34a;
  --mcud-warn: #ca8a04;
  --mcud-bad: #dc2626;
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--mcud-canvas);
  color: var(--mcud-fg);
  font: inherit;
  font-size: var(--dsh-content-font-size, 13.5px);
  line-height: 1.55;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}
body[data-ds-dark-theme] .mcud-page,
body[data-ds-dark-theme] .mcud-right-pane,
.mcud-page[data-theme="dark"],
.mcud-right-pane[data-theme="dark"] {
  --mcud-canvas: #09090b;
  --mcud-surface: #111113;
  --mcud-subtle: #18181b;
  --mcud-hover: #27272a;
  --mcud-line: rgba(255, 255, 255, 0.11);
  --mcud-line-strong: rgba(255, 255, 255, 0.26);
  --mcud-fg: #fafafa;
  --mcud-mute: #a1a1aa;
  --mcud-faint: #71717a;
  --mcud-inv-bg: #fafafa;
  --mcud-inv-fg: #09090b;
  --mcud-ok: #22c55e;
  --mcud-warn: #eab308;
  --mcud-bad: #f87171;
}
@media (prefers-color-scheme: dark) {
  body:not([data-ds-light-theme]) .mcud-page:not([data-theme="light"]),
  body:not([data-ds-light-theme]) .mcud-right-pane:not([data-theme="light"]) {
    --mcud-canvas: #09090b;
    --mcud-surface: #111113;
    --mcud-subtle: #18181b;
    --mcud-hover: #27272a;
    --mcud-line: rgba(255, 255, 255, 0.11);
    --mcud-line-strong: rgba(255, 255, 255, 0.26);
    --mcud-fg: #fafafa;
    --mcud-mute: #a1a1aa;
    --mcud-faint: #71717a;
    --mcud-inv-bg: #fafafa;
    --mcud-inv-fg: #09090b;
    --mcud-ok: #22c55e;
    --mcud-warn: #eab308;
    --mcud-bad: #f87171;
  }
}
.mcud-page *, .mcud-page *::before, .mcud-page *::after,
.mcud-right-pane *, .mcud-right-pane *::before, .mcud-right-pane *::after {
  box-sizing: border-box;
}
.mcud-top {
  flex: none;
  padding: 0 14px;
  min-height: 46px;
  border-bottom: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.mcud-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 46px;
  flex-wrap: wrap;
  padding: 6px 0;
}
.mcud-head-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}
.mcud-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.mcud-logo {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-surface);
  color: var(--mcud-fg);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.mcud-head h1 {
  margin: 0;
  font-size: 0.98em;
  font-weight: 600;
  letter-spacing: -0.015em;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
.mcud-ver {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.72em;
  font-weight: 500;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px solid var(--mcud-line);
  color: var(--mcud-mute);
  background: var(--mcud-surface);
}
.mcud-info-btn {
  appearance: none;
  width: 22px;
  height: 22px;
  padding: 0;
  border-radius: 999px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--mcud-mute);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background 0.14s ease, color 0.14s ease, border-color 0.14s ease;
}
.mcud-info-btn:hover,
.mcud-info-btn[aria-expanded="true"] {
  background: var(--mcud-subtle);
  border-color: var(--mcud-line-strong);
  color: var(--mcud-fg);
}
.mcud-divider {
  width: 1px;
  height: 16px;
  background: var(--mcud-line);
  flex: none;
}
.mcud-nav {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: var(--mcud-surface);
  border: 1px solid var(--mcud-line);
}
.mcud-nav button {
  appearance: none;
  border: 0;
  background: transparent;
  color: var(--mcud-mute);
  font: inherit;
  font-size: 0.84em;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: background 0.14s ease, color 0.14s ease;
}
.mcud-nav button:hover {
  color: var(--mcud-fg);
}
.mcud-nav button[aria-selected="true"] {
  background: var(--mcud-canvas);
  color: var(--mcud-fg);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.18);
}
.mcud-count {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.78em;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--mcud-subtle);
  color: var(--mcud-mute);
}
.mcud-btn.icon-only {
  padding: 5px 7px;
  border-color: transparent;
  background: transparent;
  color: var(--mcud-mute);
}
.mcud-btn.icon-only:hover:not(:disabled) {
  background: var(--mcud-subtle);
  border-color: var(--mcud-line);
  color: var(--mcud-fg);
}
.mcud-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(0, 0, 0, 0.56);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.mcud-modal {
  width: min(820px, 100%);
  max-height: min(84vh, 760px);
  background: var(--mcud-canvas);
  border: 1px solid var(--mcud-line-strong);
  border-radius: 12px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.42);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.mcud-modal-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 18px;
  border-bottom: 1px solid var(--mcud-line);
  background: var(--mcud-surface);
}
.mcud-modal-head h2 {
  margin: 0;
  font-size: 0.98em;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.mcud-modal-body {
  flex: 1;
  overflow: auto;
  padding: 16px 18px 20px;
}
.mcud-lib-wrap {
  max-width: 1080px;
  margin: 0 auto;
  width: 100%;
}
.mcud-lib-two {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}
.mcud-toast {
  position: fixed;
  right: 18px;
  bottom: 18px;
  z-index: 50;
  max-width: 420px;
  padding: 9px 13px;
  border-radius: 8px;
  background: var(--mcud-surface);
  border: 1px solid var(--mcud-line-strong);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.28);
  font-size: 0.84em;
  color: var(--mcud-fg);
}
.mcud-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  margin-bottom: 14px;
  font-size: 0.82em;
}
.mcud-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: 5px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-surface);
  color: var(--mcud-mute);
}
.mcud-pill strong {
  color: var(--mcud-fg);
  font-weight: 550;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.mcud-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--mcud-faint);
  flex: none;
}
.mcud-dot.ok { background: var(--mcud-ok); }
.mcud-dot.warn { background: var(--mcud-warn); }
.mcud-dot.bad { background: var(--mcud-bad); }
.mcud-dot.pulse {
  background: var(--mcud-fg);
  animation: mcud-blink 1.2s ease-in-out infinite;
}
@keyframes mcud-blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.25; }
}
.mcud-tabs {
  display: flex;
  gap: 4px;
  margin-top: 14px;
  overflow-x: auto;
}
.mcud-tabs button {
  appearance: none;
  border: 0;
  background: transparent;
  color: var(--mcud-mute);
  font: inherit;
  font-size: 0.92em;
  padding: 9px 12px;
  border-bottom: 1.5px solid transparent;
  margin-bottom: -1px;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: color 0.14s ease;
}
.mcud-tabs button:hover { color: var(--mcud-fg); }
.mcud-tabs button[aria-selected="true"] {
  color: var(--mcud-fg);
  border-bottom-color: var(--mcud-fg);
  font-weight: 600;
}
.mcud-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 20px clamp(16px, 3%, 32px) 32px;
}
.mcud-body.viewer-mode {
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.mcud-alert {
  border: 1px solid var(--mcud-line-strong);
  background: var(--mcud-surface);
  border-radius: 8px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.mcud-alert-h {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}
.mcud-alert h3 {
  margin: 0;
  font-size: 0.95em;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--mcud-fg);
}
.mcud-alert p {
  margin: 0 0 10px;
  font-size: 0.85em;
  color: var(--mcud-mute);
}
.mcud-code {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 11px;
  border-radius: 6px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.84em;
  overflow-x: auto;
}
.mcud-hero {
  border: 1px solid var(--mcud-line);
  border-radius: 8px;
  padding: 16px 18px;
  background: var(--mcud-surface);
  margin-bottom: 16px;
}
.mcud-hero-kicker {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.74em;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--mcud-faint);
  margin-bottom: 4px;
}
.mcud-hero h2 {
  margin: 0 0 6px;
  font-size: 1.02em;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.mcud-hero p {
  margin: 0;
  font-size: 0.87em;
  color: var(--mcud-mute);
}
.mcud-steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.mcud-step {
  border: 1px solid var(--mcud-line);
  border-radius: 6px;
  padding: 11px 13px;
  background: var(--mcud-canvas);
  font-size: 0.84em;
}
.mcud-step-num {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.78em;
  color: var(--mcud-faint);
  margin-bottom: 3px;
}
.mcud-step strong {
  display: block;
  margin-bottom: 4px;
  font-weight: 600;
  color: var(--mcud-fg);
}
.mcud-step span { color: var(--mcud-mute); }
.mcud-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
  gap: 12px;
}
.mcud-card {
  border: 1px solid var(--mcud-line);
  border-radius: 8px;
  padding: 15px 16px;
  background: var(--mcud-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.14s ease;
}
.mcud-card:hover { border-color: var(--mcud-line-strong); }
.mcud-card-h {
  display: flex;
  align-items: center;
  gap: 8px;
}
.mcud-card-ico {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  color: var(--mcud-fg);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.mcud-card-h h3 {
  margin: 0;
  font-size: 0.94em;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.mcud-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.74em;
  color: var(--mcud-faint);
}
.mcud-card p {
  margin: 0;
  font-size: 0.85em;
  color: var(--mcud-mute);
  flex: 1;
}
.mcud-prompt {
  padding: 8px 10px;
  border-radius: 6px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  font-size: 0.82em;
  color: var(--mcud-fg);
}
.mcud-prompt-lbl {
  display: block;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.8em;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--mcud-faint);
  margin-bottom: 3px;
}
.mcud-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.mcud-btn {
  appearance: none;
  border: 1px solid var(--mcud-line-strong);
  background: var(--mcud-surface);
  color: var(--mcud-fg);
  font: inherit;
  font-size: 0.84em;
  font-weight: 500;
  padding: 6px 11px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  text-decoration: none;
  transition: background 0.12s ease, opacity 0.12s ease, border-color 0.12s ease;
}
.mcud-btn:hover:not(:disabled) {
  background: var(--mcud-hover);
  border-color: var(--mcud-fg);
}
.mcud-btn.primary {
  background: var(--mcud-inv-bg);
  border-color: var(--mcud-inv-bg);
  color: var(--mcud-inv-fg);
  font-weight: 600;
}
.mcud-btn.primary:hover:not(:disabled) {
  opacity: 0.86;
  background: var(--mcud-inv-bg);
  color: var(--mcud-inv-fg);
}
.mcud-btn.sm {
  padding: 4px 9px;
  font-size: 0.8em;
}
.mcud-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.mcud-input {
  flex: 1;
  min-width: 220px;
  padding: 7px 11px;
  border-radius: 6px;
  border: 1px solid var(--mcud-line-strong);
  background: var(--mcud-canvas);
  color: var(--mcud-fg);
  font: inherit;
  font-size: 0.86em;
}
.mcud-input:focus {
  outline: none;
  border-color: var(--mcud-fg);
}
.mcud-sec {
  border: 1px solid var(--mcud-line);
  border-radius: 8px;
  padding: 16px;
  background: var(--mcud-surface);
  margin-bottom: 14px;
}
.mcud-sec h3 {
  margin: 0 0 6px;
  font-size: 0.96em;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.mcud-sec .hint { margin: 0 0 12px; font-size: 0.84em; color: var(--mcud-mute); }
.mcud-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--mcud-line);
  border-radius: 6px;
  overflow: hidden;
  background: var(--mcud-canvas);
}
.mcud-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--mcud-line);
  flex-wrap: wrap;
}
.mcud-item:last-child { border-bottom: 0; }
.mcud-item-title { font-weight: 600; font-size: 0.9em; }
.mcud-item-meta {
  font-size: 0.78em;
  color: var(--mcud-mute);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  word-break: break-all;
}
.mcud-msg {
  margin-top: 10px;
  padding: 8px 11px;
  border-radius: 6px;
  font-size: 0.84em;
  background: var(--mcud-canvas);
  border: 1px solid var(--mcud-line-strong);
  white-space: pre-wrap;
  word-break: break-word;
}
.mcud-msg.ok { border-left: 3px solid var(--mcud-ok); }
.mcud-msg.bad { border-left: 3px solid var(--mcud-bad); }
.mcud-update-bar {
  margin-top: 12px;
  padding: 10px 13px;
  border-radius: 7px;
  border: 1px solid var(--mcud-line-strong);
  background: var(--mcud-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.mcud-update-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 0.85em;
}
.mcud-chip-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 0 12px;
}
.mcud-chip-btn {
  appearance: none;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  color: var(--mcud-mute);
  font: inherit;
  font-size: 0.78em;
  padding: 3px 9px;
  border-radius: 5px;
  cursor: pointer;
  transition: border-color 0.12s ease, background 0.12s ease, color 0.12s ease;
}
.mcud-chip-btn:hover { border-color: var(--mcud-fg); color: var(--mcud-fg); }
.mcud-chip-btn[aria-pressed="true"] {
  background: var(--mcud-inv-bg);
  border-color: var(--mcud-inv-bg);
  color: var(--mcud-inv-fg);
  font-weight: 600;
}
.mcud-badge {
  display: inline-block;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.72em;
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--mcud-line-strong);
  color: var(--mcud-mute);
  margin-left: 6px;
  vertical-align: middle;
}
.mcud-portal-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}
.mcud-sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}
.mcud-sec-head h3 { margin: 0; }
.mcud-viewer-bar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 0.82em;
  color: var(--mcud-mute);
}
.mcud-viewer-frame {
  flex: 1;
  width: 100%;
  min-height: 420px;
  border: 1px solid var(--mcud-line);
  border-radius: 8px;
  background: var(--mcud-canvas);
}
.mcud-right-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--mcud-line);
  background: var(--mcud-surface);
  font-size: 0.82em;
}
.mcud-right-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--mcud-fg);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mcud-right-frame {
  flex: 1;
  width: 100%;
  height: 100%;
  border: 0;
  background: var(--mcud-canvas);
}
.mcud-seg {
  display: inline-flex;
  border: 1px solid var(--mcud-line-strong);
  border-radius: 6px;
  overflow: hidden;
  background: var(--mcud-canvas);
}
.mcud-seg button {
  appearance: none;
  border: 0;
  border-right: 1px solid var(--mcud-line);
  background: transparent;
  color: var(--mcud-mute);
  font: inherit;
  font-size: 0.83em;
  font-weight: 500;
  padding: 6px 12px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.mcud-seg button:last-child { border-right: 0; }
.mcud-seg button:hover { color: var(--mcud-fg); }
.mcud-seg button[aria-pressed="true"] {
  background: var(--mcud-inv-bg);
  color: var(--mcud-inv-fg);
  font-weight: 600;
}
.mcud-pre {
  margin: 12px 0 0;
  padding: 12px 14px;
  border-radius: 6px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-canvas);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.83em;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 440px;
  overflow: auto;
}
`

      function apiUrl(p) {
        try {
          const page = new URL(window.location.href || window.location.origin + '/')
          const modUrl = new URL(__MCU_DOCS_MODULE_URL__ || page.href, page)
          let base
          const marker = modUrl.pathname.indexOf('/plugins/')
          if (modUrl.origin === page.origin && marker >= 0) {
            base = new URL(modUrl.pathname.slice(0, marker + 1), page)
          } else {
            const declared = typeof document !== 'undefined' && document.baseURI
            const cand = declared ? new URL(declared, page) : page
            base = cand.origin === page.origin ? new URL(cand.href) : new URL(page.href)
            if (!base.pathname.endsWith('/')) base.pathname += '/'
          }
          base.search = ''
          base.hash = ''
          if (typeof p !== 'string' || !p.startsWith('/') || p.startsWith('//')) return p
          return new URL(p.slice(1), base).toString()
        } catch {
          return p
        }
      }

      async function fetchJson(path, init) {
        const res = await fetch(apiUrl(path), { cache: 'no-store', credentials: 'same-origin', ...init })
        const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }))
        if (!res.ok && !data.error) data.error = `HTTP ${res.status}`
        return data
      }

      async function copyText(text) {
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text)
            return true
          }
        } catch {}
        try {
          const ta = document.createElement('textarea')
          ta.value = text
          ta.style.position = 'fixed'
          ta.style.opacity = '0'
          document.body.appendChild(ta)
          ta.select()
          const ok = document.execCommand('copy')
          document.body.removeChild(ta)
          return ok
        } catch {
          return false
        }
      }

      function detectDarkMode() {
        if (typeof document === 'undefined') return true
        if (document.body && document.body.hasAttribute('data-ds-dark-theme')) return true
        if (document.body && document.body.hasAttribute('data-ds-light-theme')) return false
        return Boolean(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches)
      }

      let activeTranslate = (k) => LOCALES.zh[k] || k
      const hostServices = {
        sidebarRight: null,
        layout: null,
        conversation: null,
        sessions: null,
        uiSession: null,
        uiWorkspace: null,
      }
      const hostServiceListeners = new Set()
      function notifyHostServices() {
        for (const fn of hostServiceListeners) {
          try { fn() } catch {}
        }
      }
      function useHostServices() {
        const [, setTick] = useState(0)
        useEffect(() => {
          const onChange = () => setTick((n) => n + 1)
          hostServiceListeners.add(onChange)
          return () => hostServiceListeners.delete(onChange)
        }, [])
        return hostServices
      }
      function useDarkMode() {
        const [dark, setDark] = useState(() => detectDarkMode())
        useEffect(() => {
          if (typeof MutationObserver === 'undefined' || !document.body) return
          const obs = new MutationObserver(() => setDark(detectDarkMode()))
          obs.observe(document.body, { attributes: true, attributeFilter: ['data-ds-dark-theme', 'data-ds-light-theme'] })
          return () => obs.disconnect()
        }, [])
        return dark
      }

      function openInRightSidebar() {
        const sr = hostServices.sidebarRight
        const layout = hostServices.layout
        if (!sr || typeof sr.openTab !== 'function') return false
        try {
          const mounted = sr.mounted && typeof sr.mounted.getSnapshot === 'function' ? sr.mounted.getSnapshot() : null
          if (mounted) {
            sr.openTab(RIGHT_TAB_KIND)
            return true
          }
          if (layout && typeof layout.selectPanel === 'function') {
            let done = false
            let unsub = null
            const tryOpen = () => {
              if (done) return
              try {
                const nowMounted = sr.mounted && typeof sr.mounted.getSnapshot === 'function' ? sr.mounted.getSnapshot() : null
                if (nowMounted) {
                  done = true
                  if (typeof unsub === 'function') unsub()
                  sr.openTab(RIGHT_TAB_KIND)
                }
              } catch {}
            }
            if (sr.mounted && typeof sr.mounted.subscribe === 'function') {
              unsub = sr.mounted.subscribe(tryOpen)
            }
            layout.selectPanel(null)
            tryOpen()
            setTimeout(() => {
              tryOpen()
              if (!done && typeof unsub === 'function') unsub()
              done = true
            }, 1200)
            return true
          }
        } catch {}
        return false
      }

      function openWorkbenchMainPanel() {
        const layout = hostServices.layout
        if (layout && typeof layout.selectPanel === 'function') {
          try {
            layout.selectPanel('dsh-mcu-docs')
            return true
          } catch {}
        }
        return false
      }

      async function resolveOrCreateTargetSession(preferredSessionId, { openAside = false } = {}) {
        const sessions = hostServices.sessions
        const uiSession = hostServices.uiSession
        const uiWorkspace = hostServices.uiWorkspace
        const layout = hostServices.layout
        if (!sessions) return null

        let targetId = preferredSessionId || null
        if (!targetId) {
          try {
            const cur = uiSession && uiSession.adapter && uiSession.adapter.current && typeof uiSession.adapter.current.getSnapshot === 'function'
              ? uiSession.adapter.current.getSnapshot()
              : null
            if (cur && cur.key) targetId = cur.key
          } catch {}
        }
        if (!targetId) {
          try {
            const snap = sessions.list && typeof sessions.list.getSnapshot === 'function' ? sessions.list.getSnapshot() : null
            if (snap) {
              const byId = snap.byId || {}
              const mainEntry = Object.values(byId).find((s) => s && s.retainedBy && (s.retainedBy.mainView || 0) > 0)
              targetId = (mainEntry && mainEntry.id) || (Array.isArray(snap.ids) && snap.ids[0]) || null
            }
          } catch {}
        }
        if (!targetId && typeof sessions.create === 'function') {
          try {
            targetId = await sessions.create()
          } catch {}
        }
        if (!targetId) return null

        try {
          if (uiWorkspace && typeof uiWorkspace.openSession === 'function') {
            uiWorkspace.openSession(targetId)
          } else if (layout && typeof layout.selectPanel === 'function') {
            layout.selectPanel(null)
          }
        } catch {}

        if (openAside) {
          setTimeout(() => {
            try { openInRightSidebar() } catch {}
          }, 80)
        }

        let scope = typeof sessions.scope === 'function' ? sessions.scope(targetId) : null
        let binding = typeof sessions.binding === 'function' ? sessions.binding(targetId) : null
        for (let i = 0; i < 30 && !scope && !binding; i += 1) {
          await new Promise((r) => setTimeout(r, 40))
          scope = typeof sessions.scope === 'function' ? sessions.scope(targetId) : null
          binding = typeof sessions.binding === 'function' ? sessions.binding(targetId) : null
        }
        return { sessionId: targetId, scope, binding }
      }

      async function sendPromptToDshChat(promptText, preferredSessionId, { openAside = false } = {}) {
        const text = String(promptText || '').trim()
        if (!text) return { ok: false, mode: 'empty' }
        try {
          const resolved = await resolveOrCreateTargetSession(preferredSessionId, { openAside })
          if (resolved && resolved.scope) {
            const scopedConv = typeof resolved.scope.get === 'function' ? resolved.scope.get('conversation') : null
            if (scopedConv && typeof scopedConv.send === 'function') {
              await scopedConv.send(text)
              return { ok: true, mode: 'sent' }
            }
          }
          if (resolved && resolved.binding && resolved.binding.session && typeof resolved.binding.session.prompt === 'function') {
            await resolved.binding.session.prompt([{ type: 'text', text }], 'queue')
            return { ok: true, mode: 'sent' }
          }
        } catch {}
        await copyText(text)
        return { ok: false, mode: 'copied' }
      }

      async function attachCitationToDshChat(payload, preferredSessionId, directInputActions, { openAside = false } = {}) {
        const text = String((payload && payload.text) || '').trim()
        if (!text) return { ok: false, mode: 'empty' }
        const label = String((payload && payload.label) || 'MCU 手册引用').trim()
        const body = String((payload && payload.description) || text).trim()
        const summary = {
          label,
          title: label,
          detail: 'MCU 芯片手册精确引用',
          body,
        }
        try {
          if (directInputActions && typeof directInputActions.insertQuote === 'function') {
            const inserted = directInputActions.insertQuote(text, summary)
            if (inserted) {
              try {
                const scope = preferredSessionId && hostServices.sessions && hostServices.sessions.scope(preferredSessionId)
                const input = scope && hostServices.conversation && hostServices.conversation.input && hostServices.conversation.input.for(scope)
                if (input && typeof input.focus === 'function') input.focus()
              } catch {}
              return { ok: true, mode: 'attached' }
            }
          }
          const resolved = await resolveOrCreateTargetSession(preferredSessionId, { openAside })
          const conv = hostServices.conversation
          if (resolved && resolved.scope && conv && conv.input && typeof conv.input.for === 'function') {
            const sessionInput = conv.input.for(resolved.scope)
            if (sessionInput) {
              let applied = false
              if (typeof sessionInput.insertQuote === 'function') {
                applied = Boolean(sessionInput.insertQuote(text, summary))
              }
              if (!applied && typeof sessionInput.setDraft === 'function') {
                sessionInput.setDraft(text)
                applied = true
              }
              if (applied) {
                if (typeof sessionInput.focus === 'function') sessionInput.focus()
                return { ok: true, mode: 'attached' }
              }
            }
          }
        } catch {}
        await copyText(text)
        return { ok: false, mode: 'copied' }
      }

      function detectUiLang() {
        try {
          return activeTranslate('tab.viewer') === 'Manual Viewer' ? 'en' : 'zh'
        } catch {
          return 'zh'
        }
      }

      function postThemeToIframe(iframeEl, targetUrl, isDark) {
        try {
          const win = iframeEl && iframeEl.contentWindow
          if (!win) return
          let targetOrigin = '*'
          try {
            const u = new URL(targetUrl, window.location.href)
            if (u.origin && u.origin !== 'null' && !u.origin.startsWith('file:')) {
              targetOrigin = u.origin
            }
          } catch {}
          win.postMessage({ type: 'dsh-theme-change', theme: isDark ? 'dark' : 'light' }, targetOrigin)
        } catch {}
      }

      // Right-sidebar docked PDF manual viewer (alongside chat, Antigravity-style)
      function RightSidebarViewerBody(props = {}) {
        const t = activeTranslate
        const boundSessionId = props && props.sessionId
        const boundInputActions = props && props.inputActions
        const [reloadKey, setReloadKey] = useState(0)
        const [promptNotice, setPromptNotice] = useState('')
        const isDark = useDarkMode()
        const initialDarkRef = useRef(isDark)
        const iframeRef = useRef(null)
        const uiLang = detectUiLang()
        const viewerUrl = useMemo(() => {
          const base = apiUrl('/dsh-mcu-docs/viewer')
          const sep = base.includes('?') ? '&' : '?'
          return `${base}${sep}lang=${uiLang}&theme=${initialDarkRef.current ? 'dark' : 'light'}&v=${reloadKey}`
        }, [uiLang, reloadKey])

        useEffect(() => {
          postThemeToIframe(iframeRef.current, viewerUrl, isDark)
        }, [isDark, viewerUrl])

        useEffect(() => {
          if (typeof window === 'undefined') return
          let clearTimer = null
          const flash = (msg) => {
            setPromptNotice(msg)
            if (clearTimer) clearTimeout(clearTimer)
            clearTimer = setTimeout(() => setPromptNotice(''), 3200)
          }
          const onMsg = (ev) => {
            if (!ev || !ev.data || typeof ev.data.type !== 'string') return
            if (iframeRef.current && iframeRef.current.contentWindow && ev.source !== iframeRef.current.contentWindow) return
            if (ev.data.type === 'dsh-viewer-send' && typeof ev.data.text === 'string') {
              void sendPromptToDshChat(ev.data.text, boundSessionId, { openAside: false }).then((res) => {
                flash(res && res.ok ? '已直接发送给 AI' : '已复制引用提问词，请 Ctrl+V 发送')
              })
            } else if (ev.data.type === 'dsh-viewer-attach' && typeof ev.data.text === 'string') {
              void attachCitationToDshChat(ev.data, boundSessionId, boundInputActions, { openAside: false }).then((res) => {
                flash(res && res.ok ? '已插入对话引用胶囊' : '已复制手册上下文，请 Ctrl+V 粘贴')
              })
            }
          }
          window.addEventListener('message', onMsg)
          return () => {
            window.removeEventListener('message', onMsg)
            if (clearTimer) clearTimeout(clearTimer)
          }
        }, [boundSessionId, boundInputActions])

        return h(
          'div',
          { className: 'mcud-right-pane', 'data-theme': isDark ? 'dark' : 'light' },
          h('style', null, STYLE_TEXT),
          h(
            'div',
            { className: 'mcud-right-head' },
            h(
              'span',
              { className: 'mcud-right-title' },
              h(VectorIcon, { name: 'chip', size: 14 }),
              promptNotice || t('right.tabTitle'),
            ),
            h(
              'div',
              { className: 'mcud-row', style: { gap: '4px' } },
              h(
                'button',
                { type: 'button', className: 'mcud-btn icon-only', onClick: () => setReloadKey((k) => k + 1), title: '刷新阅读器' },
                h(VectorIcon, { name: 'refresh', size: 13 }),
              ),
              h(
                'button',
                { type: 'button', className: 'mcud-btn sm', onClick: () => openWorkbenchMainPanel(), title: '管理手册库与芯片数据' },
                h(VectorIcon, { name: 'folder', size: 12 }),
                '资料库',
              ),
            ),
          ),
          h('iframe', {
            ref: iframeRef,
            key: reloadKey,
            className: 'mcud-right-frame',
            src: viewerUrl,
            title: t('right.tabTitle'),
            allow: 'clipboard-write',
          }),
        )
      }

      function McuWorkbenchPage() {
        const t = activeTranslate
        const [tab, setTab] = useState('viewer')
        const [showHelp, setShowHelp] = useState(false)
        const [status, setStatus] = useState(null)
        const [loading, setLoading] = useState(true)
        const [copiedKey, setCopiedKey] = useState('')
        const [viewerReloadKey, setViewerReloadKey] = useState(0)
        const [rightNotice, setRightNotice] = useState('')

        const [importPath, setImportPath] = useState('')
        const [importUrlInput, setImportUrlInput] = useState('')
        const [partInput, setPartInput] = useState('')
        const [libBusy, setLibBusy] = useState(false)
        const [libMsg, setLibMsg] = useState(null)

        const [catalogQuery, setCatalogQuery] = useState('')
        const [catalogVendor, setCatalogVendor] = useState('all')
        const [catalogData, setCatalogData] = useState(null)
        const [catalogLoading, setCatalogLoading] = useState(false)
        const [downloadingId, setDownloadingId] = useState('')

        const [checkingUpdate, setCheckingUpdate] = useState(false)
        const [manualUpdateCheck, setManualUpdateCheck] = useState(false)
        const [updateNotice, setUpdateNotice] = useState('')

        const loadStatus = useCallback(async () => {
          setLoading(true)
          try {
            const data = await fetchJson('/dsh-mcu-docs/status')
            setStatus(data)
          } catch (err) {
            setStatus({ ok: false, backendInstalled: false, backendError: String(err), docs: [], svds: [], pin_files: [] })
          } finally {
            setLoading(false)
          }
        }, [])

        useEffect(() => {
          loadStatus()
        }, [loadStatus])

        // Auto-poll while Python engine is auto-installing or self-updating in the background
        const installStatus = status && status.installState ? status.installState.status : 'idle'
        const updateStatus = status && status.updateState ? status.updateState.status : 'idle'
        const updateChecked = Boolean(status && status.updateInfo && status.updateInfo.checked)
        useEffect(() => {
          if (installStatus !== 'installing' && updateStatus !== 'updating') return
          const timer = setInterval(() => {
            loadStatus()
          }, 2800)
          return () => clearInterval(timer)
        }, [installStatus, updateStatus, loadStatus])

        // Re-fetch status once after initial background update check finishes so new versions surface automatically
        useEffect(() => {
          if (!status || updateChecked) return
          const timer = setTimeout(() => {
            loadStatus()
          }, 2200)
          return () => clearTimeout(timer)
        }, [status, updateChecked, loadStatus])

        const loadCatalog = useCallback(async (q = '', vendor = 'all') => {
          setCatalogLoading(true)
          try {
            const params = new URLSearchParams()
            if (q.trim()) params.set('q', q.trim())
            if (vendor && vendor !== 'all') params.set('vendor', vendor)
            const res = await fetchJson(`/dsh-mcu-docs/catalog?${params.toString()}`)
            if (res && res.catalog) setCatalogData(res.catalog)
          } catch {} finally {
            setCatalogLoading(false)
          }
        }, [])

        useEffect(() => {
          if (tab === 'library' && status && status.backendInstalled) {
            loadCatalog(catalogQuery, catalogVendor)
          }
        }, [tab, status && status.backendInstalled, catalogQuery, catalogVendor, loadCatalog])

        const handleCheckUpdate = useCallback(async () => {
          setCheckingUpdate(true)
          setManualUpdateCheck(true)
          setUpdateNotice('')
          try {
            const res = await fetchJson('/dsh-mcu-docs/update-check?force=1')
            if (res && res.updateInfo) {
              setStatus((prev) => ({
                ...(prev || { ok: false, backendInstalled: false, docs: [], svds: [], pin_files: [] }),
                updateInfo: res.updateInfo,
                updateState: res.updateState || (prev && prev.updateState) || null,
              }))
              if (res.updateInfo.hasUpdate) {
                setUpdateNotice(`检测到新版本 v${res.updateInfo.latestVersion}，可点击「一键更新」直接升级。`)
              } else if (res.updateInfo.error) {
                setUpdateNotice(`版本检测失败（${res.updateInfo.error}），请稍后重试。`)
              } else {
                setUpdateNotice(`当前 v${PLUGIN_VERSION} 已是最新版本。`)
                setTimeout(() => setUpdateNotice(''), 3500)
              }
            } else {
              setUpdateNotice(res && res.error ? `版本检测失败：${res.error}` : '版本检测失败，请稍后重试。')
            }
          } catch (err) {
            setUpdateNotice(`检查更新失败：${String(err)}`)
          } finally {
            setCheckingUpdate(false)
          }
        }, [])

        const handleSelfUpdate = useCallback(async () => {
          setManualUpdateCheck(true)
          setUpdateNotice('')
          setStatus((prev) => prev ? {
            ...prev,
            updateState: {
              ...(prev.updateState || {}),
              status: 'updating',
              silent: false,
              logs: ['正在启动更新...'],
            },
          } : prev)
          try {
            const res = await fetchJson('/dsh-mcu-docs/self-update', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: '{}',
            })
            if (!res || res.ok === false) {
              setUpdateNotice(`启动更新失败：${(res && res.error) || '请稍后重试'}`)
            }
            await loadStatus()
          } catch (err) {
            setUpdateNotice(`启动更新失败：${String(err)}`)
          }
        }, [loadStatus])

        const handleLoadStarter = useCallback(async () => {
          setLibBusy(true)
          setLibMsg({ ok: true, text: '正在加载内置开箱示例手册（RM0440 / RM0090 / ES0182）...' })
          try {
            const res = await fetchJson('/dsh-mcu-docs/load-starter', { method: 'POST' })
            if (res && res.ok) {
              setLibMsg({ ok: true, text: '已加载内置开箱示例手册（RM0440 STM32G4 §26.4.18 + RM0090 中文节选 + ES0182），已同步高亮到阅读器！' })
              setViewerReloadKey((k) => k + 1)
              await loadStatus()
              if (!openInRightSidebar()) {
                setTab('viewer')
              }
            } else {
              setLibMsg({ ok: false, text: (res && res.error) || '加载示例手册失败，请检查后端引擎是否已就绪。' })
            }
          } catch (err) {
            setLibMsg({ ok: false, text: `加载示例手册失败：${String(err)}` })
          } finally {
            setLibBusy(false)
          }
        }, [loadStatus])

        const handleDeleteDoc = useCallback(async (docId) => {
          if (!docId) return
          setLibBusy(true)
          setLibMsg(null)
          try {
            const res = await fetchJson('/dsh-mcu-docs/delete-doc', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ doc_id: docId }),
            })
            if (res && res.ok) {
              setLibMsg({ ok: true, text: `已从索引库移除：${docId}（不删除本地源文件）` })
              setViewerReloadKey((k) => k + 1)
              await loadStatus()
            } else {
              setLibMsg({ ok: false, text: (res && res.error) || '移除失败' })
            }
          } catch (err) {
            setLibMsg({ ok: false, text: String(err) })
          } finally {
            setLibBusy(false)
          }
        }, [loadStatus])

        const handleImportUrl = useCallback(async (urlOverride, itemId = '', suggestedName = '') => {
          const targetUrl = String(urlOverride ?? importUrlInput).trim()
          if (!targetUrl) return
          setLibBusy(true)
          setDownloadingId(itemId || 'custom')
          setLibMsg({ ok: true, text: `正在后台下载并建立行级索引：${suggestedName || targetUrl}（大体积手册可能需要 10~30 秒）...` })
          try {
            const res = await fetchJson('/dsh-mcu-docs/import-url', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ url: targetUrl, filename: suggestedName || undefined }),
            })
            if (res.ok) {
              setLibMsg({ ok: true, text: `下载并索引完成！可在上方「已索引 PDF 手册库」中直接打开。` })
              if (!urlOverride) setImportUrlInput('')
              setViewerReloadKey((k) => k + 1)
              await loadStatus()
            } else {
              setLibMsg({ ok: false, text: res.error || res.text || '在线下载失败，请点击「官网下载」后拖入阅读器。' })
            }
          } catch (err) {
            setLibMsg({ ok: false, text: String(err) })
          } finally {
            setLibBusy(false)
            setDownloadingId('')
          }
        }, [importUrlInput, loadStatus])

        const handleCopy = useCallback(async (key, text) => {
          await copyText(text)
          setCopiedKey(key)
          setTimeout(() => setCopiedKey((cur) => (cur === key ? '' : cur)), 1800)
        }, [])

        const handleOpenExternal = useCallback(async (e, rawUrl) => {
          if (e && typeof e.preventDefault === 'function') e.preventDefault()
          const url = String(rawUrl || '').trim()
          if (!/^https?:\/\//i.test(url)) return
          try {
            const res = await fetchJson('/dsh-mcu-docs/open-external', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ url }),
            })
            if (res && res.ok) return
          } catch {}
          try {
            const win = window.open(url, '_blank', 'noopener,noreferrer')
            if (win) return
          } catch {}
          await copyText(url)
          setLibMsg({ ok: true, text: `宿主禁止直接跳转，已复制链接到剪贴板：${url}` })
        }, [])

        const handleAutoInstall = useCallback(async () => {
          try {
            await fetchJson('/dsh-mcu-docs/install-backend', { method: 'POST' })
            await loadStatus()
          } catch {}
        }, [loadStatus])

        const handleOpenRightSidebar = useCallback(() => {
          const ok = openInRightSidebar()
          if (!ok) {
            setRightNotice('请先在左侧选中任意一个对话，然后在对话右侧栏点「+」即可打开 MCU 手册阅读器。')
            setTimeout(() => setRightNotice(''), 4000)
          }
        }, [])

        const openDocInViewer = useCallback(async (docId, page = 1, target = 'tab') => {
          try {
            await fetchJson('/dsh-mcu-docs/focus', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ doc_id: docId, page }),
            })
          } catch {}
          if (target === 'right') {
            if (!openInRightSidebar()) setTab('viewer')
          } else {
            setTab('viewer')
          }
        }, [])

        const handleImport = useCallback(async () => {
          const p = importPath.trim()
          if (!p) return
          setLibBusy(true)
          setLibMsg(null)
          try {
            const res = await fetchJson('/dsh-mcu-docs/import', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ path: p }),
            })
            if (res.ok) {
              setLibMsg({ ok: true, text: `已导入并建立行级索引：${p}` })
              setImportPath('')
              setViewerReloadKey((k) => k + 1)
              await loadStatus()
            } else {
              setLibMsg({ ok: false, text: res.error || res.text || '导入失败' })
            }
          } catch (err) {
            setLibMsg({ ok: false, text: String(err) })
          } finally {
            setLibBusy(false)
          }
        }, [importPath, loadStatus])

        const handleRescan = useCallback(async () => {
          setLibBusy(true)
          setLibMsg(null)
          try {
            const res = await fetchJson('/dsh-mcu-docs/rescan', { method: 'POST' })
            setLibMsg({ ok: Boolean(res.ok), text: res.ok ? '工作区 PDF 手册已重新扫描完成。' : (res.error || '扫描失败') })
            await loadStatus()
          } catch (err) {
            setLibMsg({ ok: false, text: String(err) })
          } finally {
            setLibBusy(false)
          }
        }, [loadStatus])

        const handleFetchPart = useCallback(async (overridePart) => {
          const part = String(overridePart ?? partInput).trim()
          if (!part) return
          setLibBusy(true)
          setLibMsg(null)
          try {
            const res = await fetchJson('/dsh-mcu-docs/fetch-part', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ part }),
            })
            if (res.ok) {
              setLibMsg({ ok: true, text: `已成功拉取并加载 ${part} 官方 SVD 与引脚复用库。` })
              if (!overridePart) setPartInput('')
              await loadStatus()
            } else {
              setLibMsg({ ok: false, text: res.error || res.text || '拉取失败' })
            }
          } catch (err) {
            setLibMsg({ ok: false, text: String(err) })
          } finally {
            setLibBusy(false)
          }
        }, [partInput, loadStatus])

        useEffect(() => {
          if (!showHelp || typeof window === 'undefined') return
          const onKey = (ev) => {
            if (ev.key === 'Escape') setShowHelp(false)
          }
          window.addEventListener('keydown', onKey)
          return () => window.removeEventListener('keydown', onKey)
        }, [showHelp])

        const handleAskExample = useCallback(async (prompt) => {
          setShowHelp(false)
          const res = await sendPromptToDshChat(prompt, null, { openAside: true })
          if (!res || !res.ok) {
            setRightNotice('已复制示例提问词，可直接粘贴 (Ctrl+V) 到对话框发送。')
            setTimeout(() => setRightNotice(''), 4000)
          }
        }, [])

        const isDark = useDarkMode()
        const initialDarkRef = useRef(isDark)
        const viewerIframeRef = useRef(null)
        const uiLang = detectUiLang()
        const services = useHostServices()
        const viewerUrl = useMemo(() => {
          const base = apiUrl('/dsh-mcu-docs/viewer')
          const sep = base.includes('?') ? '&' : '?'
          return `${base}${sep}lang=${uiLang}&theme=${initialDarkRef.current ? 'dark' : 'light'}&v=${viewerReloadKey}`
        }, [uiLang, viewerReloadKey])

        useEffect(() => {
          postThemeToIframe(viewerIframeRef.current, viewerUrl, isDark)
        }, [isDark, viewerUrl])

        useEffect(() => {
          if (typeof window === 'undefined') return
          let clearTimer = null
          const flash = (msg) => {
            setRightNotice(msg)
            if (clearTimer) clearTimeout(clearTimer)
            clearTimer = setTimeout(() => setRightNotice(''), 4000)
          }
          const onMsg = (ev) => {
            if (!ev || !ev.data || typeof ev.data.type !== 'string') return
            if (viewerIframeRef.current && viewerIframeRef.current.contentWindow && ev.source !== viewerIframeRef.current.contentWindow) return
            if (ev.data.type === 'dsh-viewer-send' && typeof ev.data.text === 'string') {
              void sendPromptToDshChat(ev.data.text, null, { openAside: true }).then((res) => {
                if (!res || !res.ok) flash('已复制手册精确引用提问词，可直接粘贴 (Ctrl+V) 到对话框发送。')
              })
            } else if (ev.data.type === 'dsh-viewer-attach' && typeof ev.data.text === 'string') {
              void attachCitationToDshChat(ev.data, null, null, { openAside: true }).then((res) => {
                if (!res || !res.ok) flash('已复制手册上下文，可直接粘贴 (Ctrl+V) 到对话框。')
              })
            }
          }
          window.addEventListener('message', onMsg)
          return () => {
            window.removeEventListener('message', onMsg)
            if (clearTimer) clearTimeout(clearTimer)
          }
        }, [])

        const docs = (status && Array.isArray(status.docs)) ? status.docs : []
        const svds = (status && Array.isArray(status.svds)) ? status.svds : []
        const pinFiles = (status && Array.isArray(status.pin_files)) ? status.pin_files : []
        const iocFiles = (status && status.discovered && Array.isArray(status.discovered.ioc_files)) ? status.discovered.ioc_files : []
        const uniqueMcus = useMemo(() => {
          if (status && status.discovered && Array.isArray(status.discovered.unique_mcus) && status.discovered.unique_mcus.length > 0) {
            return Array.from(new Set(status.discovered.unique_mcus.filter(Boolean)))
          }
          return Array.from(new Set(iocFiles.map((f) => f.mcu).filter(Boolean)))
        }, [status, iocFiles])

        const installCmd = (status && status.installCommand) || 'pip install git+https://github.com/rar-zip/mcu-docs-mcp.git'
        const backendOk = Boolean(status && status.backendInstalled)
        const isInstalling = installStatus === 'installing'
        const isUpdating = updateStatus === 'updating'
        const installLogs = (status && status.installState && Array.isArray(status.installState.logs)) ? status.installState.logs : []
        const updateInfo = (status && status.updateInfo) || null
        const updateState = (status && status.updateState) || null
        const isSilentUpdating = isUpdating && Boolean(updateState && updateState.silent)
        const isSilentUpdated = Boolean(updateState && updateState.status === 'updated' && updateState.silent)
        const updateLogs = (updateState && Array.isArray(updateState.logs)) ? updateState.logs : []
        const hasNewVersion = Boolean(updateInfo && updateInfo.hasUpdate)
        const hasRightSidebar = Boolean(services.sidebarRight)

        return h(
          'div',
          { className: 'mcud-page', 'data-theme': isDark ? 'dark' : 'light' },
          h('style', null, STYLE_TEXT),

          // Single-row compact Antigravity/Linear-style header bar
          h(
            'div',
            { className: 'mcud-top' },
            h(
              'div',
              { className: 'mcud-head' },
              h(
                'div',
                { className: 'mcud-head-left' },
                h(
                  'div',
                  { className: 'mcud-brand' },
                  h('div', { className: 'mcud-logo' }, h(VectorIcon, { name: 'chip', size: 15 })),
                  h(
                    'h1',
                    null,
                    t('header.title'),
                    h('span', { className: 'mcud-ver' }, `v${PLUGIN_VERSION}`),
                    h(
                      'button',
                      {
                        type: 'button',
                        className: 'mcud-info-btn',
                        title: t('tab.overview'),
                        'aria-label': t('tab.overview'),
                        'aria-expanded': showHelp ? 'true' : 'false',
                        onClick: () => setShowHelp((v) => !v),
                      },
                      h(VectorIcon, { name: 'info', size: 14 }),
                    ),
                  ),
                ),
                h('span', { className: 'mcud-divider', 'aria-hidden': true }),
                h(
                  'div',
                  { className: 'mcud-nav', role: 'tablist' },
                  h(
                    'button',
                    {
                      type: 'button',
                      role: 'tab',
                      'aria-selected': tab === 'viewer' ? 'true' : 'false',
                      onClick: () => setTab('viewer'),
                    },
                    h(VectorIcon, { name: 'book', size: 13 }),
                    t('tab.viewer'),
                    docs.length > 0 ? h('span', { className: 'mcud-count' }, String(docs.length)) : null,
                  ),
                  h(
                    'button',
                    {
                      type: 'button',
                      role: 'tab',
                      'aria-selected': tab === 'library' ? 'true' : 'false',
                      onClick: () => setTab('library'),
                    },
                    h(VectorIcon, { name: 'folder', size: 13 }),
                    t('tab.library'),
                  ),
                ),
              ),
              h(
                'div',
                { className: 'mcud-row', style: { gap: '5px' } },
                h(
                  'button',
                  {
                    type: 'button',
                    className: 'mcud-btn icon-only',
                    onClick: handleCheckUpdate,
                    disabled: checkingUpdate || isUpdating,
                    title: checkingUpdate ? '检测中...' : (manualUpdateCheck && hasNewVersion ? `新版本 v${updateInfo.latestVersion}` : '检查更新'),
                    'aria-label': '检查更新',
                  },
                  h(VectorIcon, { name: 'download', size: 14 }),
                ),
                h(
                  'button',
                  {
                    type: 'button',
                    className: 'mcud-btn icon-only',
                    onClick: loadStatus,
                    disabled: loading,
                    title: loading ? '检测中...' : t('btn.refresh'),
                    'aria-label': t('btn.refresh'),
                  },
                  h(VectorIcon, { name: 'refresh', size: 14 }),
                ),
                hasRightSidebar
                  ? h(
                      'button',
                      { type: 'button', className: 'mcud-btn primary sm', onClick: handleOpenRightSidebar },
                      h(VectorIcon, { name: 'panelRight', size: 13 }),
                      t('btn.openRight'),
                    )
                  : null,
              ),
            ),

            manualUpdateCheck && ((hasNewVersion && !isSilentUpdated && !isSilentUpdating) || (isUpdating && !isSilentUpdating) || (updateState && ((updateState.status === 'updated' && !updateState.silent) || updateState.status === 'failed')))
              ? h(
                  'div',
                  { className: 'mcud-update-bar', style: { marginBottom: '10px', marginTop: '4px' } },
                  h(
                    'div',
                    { className: 'mcud-update-head' },
                    h(
                      'span',
                      { style: { display: 'inline-flex', alignItems: 'center', gap: '7px' } },
                      h(VectorIcon, { name: isUpdating ? 'refresh' : 'download', size: 14 }),
                      isUpdating
                        ? '正在后台升级本地 Python 硬件引擎与 DSH 插件...'
                        : updateState && updateState.status === 'updated'
                          ? (updateState.needsRestart ? '更新完成！重载或重启 DeepSeek Harness 即可启用新版界面。' : '全部组件已是最新版本。')
                          : updateState && updateState.status === 'failed'
                            ? `自动更新失败：${updateState.error || '请检查网络'}`
                            : `发现新版本 v${updateInfo.latestVersion}（当前 v${PLUGIN_VERSION}）`,
                    ),
                    h(
                      'div',
                      { className: 'mcud-row', style: { gap: '6px' } },
                      updateInfo && updateInfo.releaseUrl
                        ? h(
                            'a',
                            {
                              href: updateInfo.releaseUrl,
                              target: '_blank',
                              rel: 'noopener noreferrer',
                              className: 'mcud-btn sm',
                              onClick: (e) => handleOpenExternal(e, updateInfo.releaseUrl),
                            },
                            h(VectorIcon, { name: 'external', size: 12 }),
                            '更新日志',
                          )
                        : null,
                      updateInfo && updateInfo.updateCommand
                        ? h(
                            'button',
                            { type: 'button', className: 'mcud-btn sm', onClick: () => handleCopy('update-cmd', updateInfo.updateCommand) },
                            h(VectorIcon, { name: copiedKey === 'update-cmd' ? 'check' : 'copy', size: 12 }),
                            copiedKey === 'update-cmd' ? '已复制' : '复制插件更新命令',
                          )
                        : null,
                      h(
                        'button',
                        { type: 'button', className: 'mcud-btn primary sm', onClick: handleSelfUpdate, disabled: isUpdating },
                        h(VectorIcon, { name: 'download', size: 12 }),
                        isUpdating ? '升级中...' : '一键更新',
                      ),
                    ),
                  ),
                  updateLogs.length > 0
                    ? h('pre', { className: 'mcud-pre', style: { marginTop: 0, maxHeight: '115px' } }, updateLogs.join('\n'))
                    : null,
                )
              : null,
          ),

          // Main tab body (Viewer default full-bleed, or clean Library)
          h(
            'div',
            { className: `mcud-body${tab === 'viewer' ? ' viewer-mode' : ''}` },

            // TAB 1 (Default): Full-Page Embedded High-Res PDF Highlight Viewer
            tab === 'viewer'
              ? h('iframe', {
                  ref: viewerIframeRef,
                  key: viewerReloadKey,
                  className: 'mcud-viewer-frame',
                  src: viewerUrl,
                  title: t('right.tabTitle'),
                  allow: 'clipboard-write',
                  style: { border: 'none', borderRadius: 0 },
                })
              : null,

            // TAB 2: Clean Centered Document Library & Official ST Chip Data
            tab === 'library'
              ? h(
                  'div',
                  { className: 'mcud-lib-wrap' },

                  !loading && !backendOk
                    ? h(
                        'div',
                        { className: 'mcud-alert' },
                        h(
                          'div',
                          { className: 'mcud-alert-h' },
                          h(
                            'h3',
                            null,
                            h(VectorIcon, { name: isInstalling ? 'download' : 'terminal', size: 15 }),
                            isInstalling ? '正在后台自动安装 Python 阅读器与硬件引擎...' : '本机尚未安装 mcu-docs-mcp Python 引擎',
                          ),
                          !isInstalling
                            ? h(
                                'button',
                                { type: 'button', className: 'mcud-btn primary sm', onClick: handleAutoInstall },
                                h(VectorIcon, { name: 'download', size: 13 }),
                                t('btn.autoInstall'),
                              )
                            : null,
                        ),
                        h(
                          'p',
                          null,
                          isInstalling
                            ? '首次启用已自动触发后台安装，完成后页面将自动切换为就绪状态，无需重启 DSH。'
                            : '点击右上角「自动安装引擎」即可全自动安装；如果网络受限，也可手动在终端运行以下命令：',
                        ),
                        isInstalling && installLogs.length > 0
                          ? h('pre', { className: 'mcud-pre', style: { marginTop: 0, maxHeight: '140px' } }, installLogs.join('\n'))
                          : h(
                              'div',
                              { className: 'mcud-code' },
                              h('code', null, installCmd),
                              h(
                                'button',
                                { type: 'button', className: 'mcud-btn sm', onClick: () => handleCopy('install', installCmd) },
                                h(VectorIcon, { name: copiedKey === 'install' ? 'check' : 'copy', size: 12 }),
                                copiedKey === 'install' ? t('btn.copied') : '复制命令',
                              ),
                            ),
                      )
                    : null,

                  h(
                    'div',
                    { className: 'mcud-strip' },
                    h(
                      'span',
                      { className: 'mcud-pill' },
                      h('span', { className: `mcud-dot ${loading ? '' : backendOk ? 'ok' : isInstalling ? 'pulse' : 'warn'}` }),
                      loading
                        ? t('status.loading')
                        : backendOk
                          ? t('status.ready')
                          : isInstalling
                            ? t('status.installing')
                            : t('status.missing'),
                    ),
                    h('span', { className: 'mcud-pill' }, h(VectorIcon, { name: 'book', size: 12 }), '手册 ', h('strong', null, String(docs.length))),
                    h('span', { className: 'mcud-pill' }, h(VectorIcon, { name: 'chip', size: 12 }), 'SVD ', h('strong', null, String(svds.length)), ' · 引脚 ', h('strong', null, String(pinFiles.length))),
                    uniqueMcus.length > 0
                      ? h(
                          'span',
                          { className: 'mcud-pill' },
                          h(VectorIcon, { name: 'pin', size: 12 }),
                          '识别芯片 ',
                          h('strong', null, uniqueMcus.join(', ')),
                        )
                      : null,
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, h(VectorIcon, { name: 'upload', size: 15 }), '导入本地 PDF 手册（单文件或文件夹）'),
                    h('p', { className: 'hint' }, '支持任意芯片中英文参考手册、Datasheet、勘误表（STM32 / GD32 / CH32V / ESP32 / 传感器），也可直接拖进阅读器窗口。'),
                    h(
                      'div',
                      { className: 'mcud-row' },
                      h('input', {
                        type: 'text',
                        className: 'mcud-input',
                        value: importPath,
                        onChange: (e) => setImportPath(e.target.value),
                        onKeyDown: (e) => { if (e.key === 'Enter') handleImport() },
                        placeholder: '粘贴本机 .pdf 文件或目录路径，例如 D:\\datasheets\\RM0090.pdf',
                      }),
                      h('button', { type: 'button', className: 'mcud-btn primary', onClick: handleImport, disabled: libBusy || !backendOk }, h(VectorIcon, { name: 'upload', size: 13 }), t('btn.import')),
                      h('button', { type: 'button', className: 'mcud-btn', onClick: handleRescan, disabled: libBusy || !backendOk }, h(VectorIcon, { name: 'refresh', size: 13 }), t('btn.rescan')),
                    ),
                    libMsg ? h('div', { className: `mcud-msg ${libMsg.ok ? 'ok' : 'bad'}` }, libMsg.text) : null,
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h(
                      'div',
                      { className: 'mcud-sec-head' },
                      h('h3', null, h(VectorIcon, { name: 'book', size: 15 }), `已索引 PDF 手册库（${docs.length}）`),
                      h(
                        'button',
                        { type: 'button', className: 'mcud-btn sm', onClick: handleLoadStarter, disabled: libBusy || !backendOk },
                        h(VectorIcon, { name: 'book', size: 12 }),
                        '加载开箱示例手册 (RM0440/RM0090)',
                      ),
                    ),
                    docs.length === 0
                      ? h(
                          'div',
                          { className: 'mcud-row', style: { marginTop: '8px' } },
                          h('p', { className: 'hint', style: { margin: 0 } }, '当前尚未索引任何 PDF 手册。可一键加载内置体验手册，或在下方「主流芯片手册中心」下载/在线导入。'),
                          h(
                            'button',
                            { type: 'button', className: 'mcud-btn primary sm', onClick: handleLoadStarter, disabled: libBusy || !backendOk },
                            h(VectorIcon, { name: 'book', size: 12 }),
                            '一键加载开箱示例',
                          ),
                        )
                      : h(
                          'div',
                          { className: 'mcud-list' },
                          docs.map((d) =>
                            h(
                              'div',
                              { key: d.doc_id, className: 'mcud-item' },
                              h(
                                'div',
                                null,
                                h('div', { className: 'mcud-item-title' }, d.title || d.doc_id),
                                h('div', { className: 'mcud-item-meta' }, `${d.doc_id} · ${d.page_count} 页`),
                              ),
                              h(
                                'div',
                                { className: 'mcud-row' },
                                hasRightSidebar
                                  ? h(
                                      'button',
                                      { type: 'button', className: 'mcud-btn primary sm', onClick: () => openDocInViewer(d.doc_id, 1, 'right') },
                                      h(VectorIcon, { name: 'panelRight', size: 12 }),
                                      '右侧栏打开',
                                    )
                                  : null,
                                h(
                                  'button',
                                  { type: 'button', className: 'mcud-btn sm', onClick: () => openDocInViewer(d.doc_id, 1, 'tab') },
                                  h(VectorIcon, { name: 'book', size: 12 }),
                                  '当前页打开',
                                ),
                                docs.length > 1
                                  ? h(
                                      'button',
                                      {
                                        type: 'button',
                                        className: 'mcud-btn sm',
                                        disabled: libBusy,
                                        onClick: () => handleDeleteDoc(d.doc_id),
                                      },
                                      '移除',
                                    )
                                  : null,
                              ),
                            ),
                          ),
                        ),
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, h(VectorIcon, { name: 'search', size: 15 }), '主流芯片手册查找与官网下载中心'),
                    h('p', { className: 'hint' }, '涵盖 STM32 / 兆易 GD32 / 沁恒 CH32V / 乐鑫 ESP32 / RP2040 / NXP / TI / Nordic 与常见传感器。标有「一键在线导入」的可直接后台下载建索引；其余点「官网下载」保存后拖入阅读器即可。'),
                    h(
                      'div',
                      { className: 'mcud-row' },
                      h('input', {
                        type: 'text',
                        className: 'mcud-input',
                        value: catalogQuery,
                        onChange: (e) => setCatalogQuery(e.target.value),
                        placeholder: '搜芯片或手册编号：RM0440 / G474 / F103 / GD32 / CH32V / ESP32-S3 / RP2040 / DRV8323',
                      }),
                    ),
                    h(
                      'div',
                      { className: 'mcud-chip-bar' },
                      [
                        ['all', '全部'],
                        ['ST', 'STM32'],
                        ['Espressif', 'ESP32 (直链)'],
                        ['Raspberry Pi', 'RP2040/2350 (直链)'],
                        ['GigaDevice', '兆易 GD32'],
                        ['WCH', '沁恒 CH32V'],
                        ['NXP', 'NXP'],
                        ['TI', 'TI'],
                        ['Nordic', 'Nordic'],
                      ].map(([val, label]) =>
                        h(
                          'button',
                          {
                            key: val,
                            type: 'button',
                            className: 'mcud-chip-btn',
                            'aria-pressed': catalogVendor === val ? 'true' : 'false',
                            onClick: () => setCatalogVendor(val),
                          },
                          label,
                        ),
                      ),
                    ),
                    catalogLoading && !catalogData
                      ? h('p', { className: 'hint' }, '正在加载主流芯片手册目录...')
                      : catalogData && Array.isArray(catalogData.items) && catalogData.items.length > 0
                        ? h(
                            'div',
                            { className: 'mcud-list', style: { maxHeight: '320px', overflowY: 'auto' } },
                            catalogData.items.map((item) =>
                              h(
                                'div',
                                { key: item.id, className: 'mcud-item' },
                                h(
                                  'div',
                                  { style: { flex: '1', minWidth: '220px' } },
                                  h(
                                    'div',
                                    { className: 'mcud-item-title' },
                                    item.id,
                                    h('span', { className: 'mcud-badge' }, `${item.vendor} · ${item.family}`),
                                    item.starter_included ? h('span', { className: 'mcud-badge' }, '已含体验节选') : null,
                                  ),
                                  h('div', { className: 'mcud-item-meta', style: { fontFamily: 'inherit', marginTop: '2px' } }, item.title_zh),
                                ),
                                h(
                                  'div',
                                  { className: 'mcud-row', style: { gap: '6px' } },
                                  item.direct_import
                                    ? h(
                                        'button',
                                        {
                                          type: 'button',
                                          className: 'mcud-btn primary sm',
                                          disabled: libBusy || !backendOk,
                                          onClick: () => handleImportUrl(item.official_url, item.id, `${item.id}.pdf`),
                                        },
                                        h(VectorIcon, { name: 'download', size: 12 }),
                                        downloadingId === item.id ? '导入中...' : '一键在线导入',
                                      )
                                    : null,
                                  item.cn_url || item.vendor === 'ST' || String(item.official_url || '').includes('st.com')
                                    ? h(
                                        'a',
                                        {
                                          href: item.cn_url || 'https://www.stmcu.com.cn/Search?keyword=RM0090',
                                          target: '_blank',
                                          rel: 'noopener noreferrer',
                                          className: 'mcud-btn sm',
                                          onClick: (e) => handleOpenExternal(e, item.cn_url || 'https://www.stmcu.com.cn/Search?keyword=RM0090'),
                                        },
                                        h(VectorIcon, { name: 'external', size: 12 }),
                                        'ST 中文网',
                                      )
                                    : h(
                                        'a',
                                        {
                                          href: item.official_url,
                                          target: '_blank',
                                          rel: 'noopener noreferrer',
                                          className: 'mcud-btn sm',
                                          onClick: (e) => handleOpenExternal(e, item.official_url),
                                        },
                                        h(VectorIcon, { name: 'external', size: 12 }),
                                        '官网下载',
                                      ),
                                ),
                              ),
                            ),
                          )
                        : h('p', { className: 'hint' }, '目录中未直接命中该型号，请点击下方官方/立创商城快捷入口检索 PDF：'),

                    catalogData && Array.isArray(catalogData.portals)
                      ? h(
                          'div',
                          { className: 'mcud-portal-row' },
                          catalogData.portals.map((p) =>
                            h(
                              'a',
                              {
                                key: p.id,
                                href: p.resolved_url || p.url,
                                target: '_blank',
                                rel: 'noopener noreferrer',
                                className: 'mcud-btn sm',
                                title: p.name_zh,
                                onClick: (e) => handleOpenExternal(e, p.resolved_url || p.url),
                              },
                              h(VectorIcon, { name: 'external', size: 11 }),
                              p.vendor,
                            ),
                          ),
                        )
                      : null,

                    h(
                      'div',
                      { className: 'mcud-row', style: { marginTop: '12px' } },
                      h('input', {
                        type: 'text',
                        className: 'mcud-input',
                        value: importUrlInput,
                        onChange: (e) => setImportUrlInput(e.target.value),
                        onKeyDown: (e) => { if (e.key === 'Enter') handleImportUrl() },
                        placeholder: '或粘贴任意官方 PDF 直链地址（https://.../manual.pdf）一键下载并建索引',
                      }),
                      h(
                        'button',
                        { type: 'button', className: 'mcud-btn', onClick: () => handleImportUrl(), disabled: libBusy || !backendOk || !importUrlInput.trim() },
                        h(VectorIcon, { name: 'download', size: 13 }),
                        downloadingId === 'custom' ? '下载中...' : 'URL 在线导入',
                      ),
                    ),
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, h(VectorIcon, { name: 'chip', size: 15 }), 'ST 官方芯片数据（CMSIS-SVD + 引脚复用 XML）'),
                    h('p', { className: 'hint' }, '自动识别当前工作区 .ioc 芯片型号，或手动输入型号拉取 ST 官方开源寄存器与引脚定义。'),
                    uniqueMcus.length > 0
                      ? h(
                          'div',
                          { style: { marginBottom: '12px' } },
                          h(
                            'div',
                            { className: 'mcud-list' },
                            uniqueMcus.map((mcu) => {
                              const matchedFiles = iocFiles.filter((f) => f.mcu === mcu).map((f) => f.name)
                              return h(
                                'div',
                                { key: mcu, className: 'mcud-item' },
                                h(
                                  'div',
                                  null,
                                  h('div', { className: 'mcud-item-title' }, mcu),
                                  h('div', { className: 'mcud-item-meta' }, `关联工程：${matchedFiles.join(', ')}`),
                                ),
                                h(
                                  'button',
                                  { type: 'button', className: 'mcud-btn primary sm', disabled: libBusy || !backendOk, onClick: () => handleFetchPart(mcu) },
                                  h(VectorIcon, { name: 'download', size: 12 }),
                                  `拉取 ${mcu}`,
                                ),
                              )
                            }),
                          ),
                        )
                      : null,
                    h(
                      'div',
                      { className: 'mcud-row' },
                      h('input', {
                        type: 'text',
                        className: 'mcud-input',
                        value: partInput,
                        onChange: (e) => setPartInput(e.target.value),
                        onKeyDown: (e) => { if (e.key === 'Enter') handleFetchPart() },
                        placeholder: '输入 STM32 型号，例如 STM32F103C8Tx、STM32G474RETx、STM32H743VITx',
                      }),
                      h('button', { type: 'button', className: 'mcud-btn primary', onClick: () => handleFetchPart(), disabled: libBusy || !backendOk }, h(VectorIcon, { name: 'download', size: 13 }), t('btn.fetchPart')),
                    ),
                    h(
                      'p',
                      { className: 'hint', style: { marginTop: '10px', marginBottom: 0 } },
                      `已加载 SVD：${svds.length ? svds.join(', ') : '无'} ｜ 已加载引脚表：${pinFiles.length ? pinFiles.join(', ') : '无'}`,
                    ),
                  ),
                )
              : null,
          ),

          // Floating toast notice (non-intrusive, zero layout jump)
          (rightNotice || (updateNotice && !hasNewVersion && !isUpdating))
            ? h('div', { className: 'mcud-toast', role: 'status' }, rightNotice || updateNotice)
            : null,

          // Info Modal: 功能与用法 (opened by the `i` icon beside the title)
          showHelp
            ? h(
                'div',
                {
                  className: 'mcud-modal-backdrop',
                  role: 'dialog',
                  'aria-modal': 'true',
                  'aria-label': t('tab.overview'),
                  onClick: (e) => { if (e.target === e.currentTarget) setShowHelp(false) },
                },
                h(
                  'div',
                  { className: 'mcud-modal' },
                  h(
                    'div',
                    { className: 'mcud-modal-head' },
                    h('h2', null, h(VectorIcon, { name: 'info', size: 15 }), `${t('tab.overview')} · 三步闭环`),
                    h(
                      'button',
                      { type: 'button', className: 'mcud-btn icon-only', onClick: () => setShowHelp(false), title: '关闭 (Esc)', 'aria-label': '关闭' },
                      h(VectorIcon, { name: 'close', size: 15 }),
                    ),
                  ),
                  h(
                    'div',
                    { className: 'mcud-modal-body' },
                    h(
                      'div',
                      { className: 'mcud-steps', style: { marginTop: 0, marginBottom: '14px' } },
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('div', { className: 'mcud-step-num' }, '01 / MANUALS'),
                        h('strong', null, '开箱即用 · 随时导入 PDF'),
                        h('span', null, '已内置 RM0440 / RM0090 示例手册；可拖入任意芯片 PDF 或在「资料库与芯片」在线导入。'),
                      ),
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('div', { className: 'mcud-step-num' }, '02 / DIRECT ASK'),
                        h('strong', null, '选中原文一键直发 AI'),
                        h('span', null, '在阅读器点击或框选任意行，点「提问 AI」直接发给对话，点「附加上下文」直接插入引用胶囊。'),
                      ),
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('div', { className: 'mcud-step-num' }, '03 / SIDE-BY-SIDE'),
                        h('strong', null, '右侧栏并排对照核验'),
                        h('span', null, '点右上角「右侧栏并排」在对话旁同步高亮 [DocID §章节, P.页码, L.行号]，支持缩放拖拽。'),
                      ),
                    ),
                    h(
                      'div',
                      { className: 'mcud-grid' },
                      FEATURE_CARDS.map((card, idx) =>
                        h(
                          'div',
                          { key: card.title, className: 'mcud-card' },
                          h(
                            'div',
                            { className: 'mcud-card-h' },
                            h('span', { className: 'mcud-card-ico' }, h(VectorIcon, { name: card.icon, size: 14 })),
                            h('h3', null, card.title),
                          ),
                          h('div', { className: 'mcud-tag' }, card.tag),
                          h('p', null, card.desc),
                          h(
                            'div',
                            { className: 'mcud-prompt' },
                            h('span', { className: 'mcud-prompt-lbl' }, 'PROMPT EXAMPLE'),
                            card.prompt,
                          ),
                          h(
                            'div',
                            { className: 'mcud-row', style: { gap: '6px' } },
                            h(
                              'button',
                              {
                                type: 'button',
                                className: 'mcud-btn primary sm',
                                onClick: () => handleAskExample(card.prompt),
                              },
                              h(VectorIcon, { name: 'send', size: 12 }),
                              t('btn.sendPrompt'),
                            ),
                            h(
                              'button',
                              {
                                type: 'button',
                                className: 'mcud-btn sm',
                                onClick: () => handleCopy(`card-${idx}`, card.prompt),
                              },
                              h(VectorIcon, { name: copiedKey === `card-${idx}` ? 'check' : 'copy', size: 12 }),
                              copiedKey === `card-${idx}` ? t('btn.copied') : t('btn.copyPrompt'),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              )
            : null,
        )
      }

      function PluginSettingsView({ view } = {}) {
        if (view === 'summary') {
          return h('span', null, `MCU 芯片手册与硬件审计 · v${PLUGIN_VERSION}`)
        }
        return h(McuWorkbenchPage)
      }

      function apply(ctx) {
        if (ctx.locale && typeof ctx.locale.register === 'function') {
          ctx.effect(() => ctx.locale.register(NS, LOCALES), 'dsh-mcu-docs: locale')
          const rawT = ctx.locale.bind(NS)
          activeTranslate = (k) => {
            try {
              const v = rawT(k)
              return v && v !== k ? v : (LOCALES.zh[k] || k)
            } catch {
              return LOCALES.zh[k] || k
            }
          }
        }

        // Soft-bind layout, conversation, session & workspace services so viewer can send/attach directly to DSH chat
        if (typeof ctx.inject === 'function') {
          ctx.inject(['layout'], (layoutCtx) => {
            hostServices.layout = layoutCtx.layout
            notifyHostServices()
            layoutCtx.effect(() => () => {
              if (hostServices.layout === layoutCtx.layout) {
                hostServices.layout = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: layout ref')
          })

          ctx.inject(['sessions'], (sCtx) => {
            hostServices.sessions = sCtx.sessions
            notifyHostServices()
            sCtx.effect(() => () => {
              if (hostServices.sessions === sCtx.sessions) {
                hostServices.sessions = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: sessions ref')
          })

          ctx.inject(['conversation'], (cCtx) => {
            hostServices.conversation = cCtx.conversation
            notifyHostServices()
            cCtx.effect(() => () => {
              if (hostServices.conversation === cCtx.conversation) {
                hostServices.conversation = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: conversation ref')
          })

          ctx.inject(['uiSession'], (uCtx) => {
            hostServices.uiSession = uCtx.uiSession
            notifyHostServices()
            uCtx.effect(() => () => {
              if (hostServices.uiSession === uCtx.uiSession) {
                hostServices.uiSession = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: uiSession ref')
          })

          ctx.inject(['uiWorkspace'], (wCtx) => {
            hostServices.uiWorkspace = wCtx.uiWorkspace
            notifyHostServices()
            wCtx.effect(() => () => {
              if (hostServices.uiWorkspace === wCtx.uiWorkspace) {
                hostServices.uiWorkspace = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: uiWorkspace ref')
          })

          // Register native DSH Right-Sidebar docked PDF manual viewer tab (`mcu-viewer`)
          ctx.inject(['sidebarRight', 'sidebarRightTabs'], (rightCtx) => {
            hostServices.sidebarRight = rightCtx.sidebarRight
            notifyHostServices()
            rightCtx.effect(() => () => {
              if (hostServices.sidebarRight === rightCtx.sidebarRight) {
                hostServices.sidebarRight = null
                notifyHostServices()
              }
            }, 'dsh-mcu-docs: sidebarRight ref')

            rightCtx.effect(
              () =>
                rightCtx.sidebarRightTabs.register({
                  id: RIGHT_TAB_ID,
                  kind: RIGHT_TAB_KIND,
                  priority: 'extension',
                  keepMounted: true,
                  title: () => activeTranslate('right.tabTitle'),
                  guide: [
                    {
                      id: RIGHT_TAB_KIND,
                      order: 45,
                      title: () => activeTranslate('right.guideTitle'),
                      description: () => activeTranslate('right.guideDesc'),
                      icon: McuChipIcon,
                    },
                  ],
                }),
              'dsh-mcu-docs: right-sidebar tab type',
            )

            rightCtx.effect(
              () =>
                rightCtx.slots.inject('sidebar.right.pane.tab', () =>
                  rightCtx.slots.register(
                    {
                      name: 'sidebar.right.pane.tab',
                      key: RIGHT_TAB_ID,
                      locale: NS,
                    },
                    RightSidebarViewerBody,
                  ),
                ),
              'dsh-mcu-docs: right-sidebar tab body',
            )
          })
        }

        if (ctx.slots && typeof ctx.slots.inject === 'function') {
          // Left-sidebar workbench entry
          ctx.slots.inject('sidebar.panellist', () =>
            ctx.slots.register(
              {
                name: 'sidebar.panellist',
                id: 'dsh-mcu-docs',
                order: 28,
                locale: NS,
                label: () => activeTranslate('sidebar.label'),
              },
              McuChipIcon,
            ),
          )

          // Full-page monochrome MCU Workbench
          ctx.slots.inject('main', () =>
            ctx.slots.register(
              {
                name: 'main',
                key: 'dsh-mcu-docs',
                locale: NS,
              },
              McuWorkbenchPage,
            ),
          )

          // Settings -> Plugins detail panel
          ctx.slots.inject('plugins.bundle.config', () =>
            ctx.slots.register(
              {
                name: 'plugins.bundle.config',
                key: 'dsh-mcu-docs',
              },
              PluginSettingsView,
            ),
          )
          ctx.slots.inject('plugins.row.config', () =>
            ctx.slots.register(
              {
                name: 'plugins.row.config',
                key: 'dsh-mcu-docs#dsh-mcu-docs',
              },
              PluginSettingsView,
            ),
          )
        }
      }

      return {
        __esModule: true,
        name: 'dsh-mcu-docs',
        inject: ['slots', 'locale'],
        apply,
        McuChipIcon,
        McuWorkbenchPage,
        RightSidebarViewerBody,
      }
    },
  })
})()
