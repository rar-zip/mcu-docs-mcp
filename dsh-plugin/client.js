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

      const NS = 'dsh-mcu-docs'
      const PLUGIN_VERSION = '0.6.0'

      const LOCALES = {
        zh: {
          'sidebar.label': 'MCU 助手',
          'header.title': 'MCU 芯片手册与硬件审计助手',
          'header.subtitle': '本地 PDF 行级高亮阅读器 · CMSIS-SVD 寄存器解析 · 硬件时序计算 · CubeMX/Keil 工程审查',
          'tab.overview': '🧭 功能与用法',
          'tab.viewer': '📖 手册阅读器',
          'tab.library': '📂 资料库与芯片',
          'tab.quick': '⚡ 实时快查',
          'btn.refresh': '刷新状态',
          'btn.copied': '已复制',
          'btn.copyPrompt': '复制提问示例',
          'btn.openViewer': '打开阅读器',
          'btn.openWindow': '新窗口打开',
          'btn.import': '导入并建索引',
          'btn.rescan': '重扫工作区',
          'btn.fetchPart': '拉取官方 SVD & 引脚库',
          'btn.search': '立即查询',
          'status.ready': 'Python 引擎已就绪',
          'status.missing': '需安装 Python 引擎',
          'status.loading': '正在检测本地引擎...',
        },
        en: {
          'sidebar.label': 'MCU Docs',
          'header.title': 'MCU Docs & Hardware Auditor',
          'header.subtitle': 'Line-level PDF manual viewer · CMSIS-SVD & HardFault decoder · Timing calculators · CubeMX/Keil audit',
          'tab.overview': '🧭 Overview & Guide',
          'tab.viewer': '📖 Manual Viewer',
          'tab.library': '📂 Library & Chips',
          'tab.quick': '⚡ Quick Lookup',
          'btn.refresh': 'Refresh',
          'btn.copied': 'Copied',
          'btn.copyPrompt': 'Copy Prompt',
          'btn.openViewer': 'Open Viewer',
          'btn.openWindow': 'Open in Window',
          'btn.import': 'Import & Index',
          'btn.rescan': 'Rescan Workspace',
          'btn.fetchPart': 'Fetch Official SVD & Pins',
          'btn.search': 'Search',
          'status.ready': 'Python Engine Ready',
          'status.missing': 'Python Engine Missing',
          'status.loading': 'Checking local engine...',
        },
      }

      const FEATURE_CARDS = [
        {
          icon: '📖',
          title: 'PDF 芯片手册行级定位与高亮',
          tag: 'search_manual / open_manual_viewer',
          desc: '支持中英文 Reference Manual、Datasheet、Errata 勘误表全库检索，输出精确到 [DocID §章节, P.页码, L.行号] 的可核对引用，并自动同步高亮到本页「手册阅读器」。',
          prompt: '帮我查一下手册里 TIMx_BDTR 的 DTG 死区配置说明，列出原文页码和行号并打开手册阅读器高亮定位。',
        },
        {
          icon: '🧮',
          title: '死区 / PWM / UART / CAN / FDCAN 确定性计算',
          tag: 'calc_peripheral_timing',
          desc: '内置芯片级公式引擎，杜绝 AI 心算出错：支持 TIMx_BDTR.DTG[7:0] 4 段非线性死区、PWM PSC/ARR/CCR、串口 BRR、bxCAN CAN_BTR 与 FDCAN NBTP/DBTP。',
          prompt: 'STM32 TIM1 时钟 168MHz、CKD=1，请精确计算 500ns 死区对应的 DTG[7:0] 寄存器值，以及 20kHz 35% 占空比的 PWM 参数。',
        },
        {
          icon: '🔍',
          title: 'CMSIS-SVD 寄存器与十六进制地址反查',
          tag: 'lookup_register',
          desc: '按寄存器名（TIM1_BDTR）或 32 位地址（0x40010044）瞬时查出基址、偏移和位域，并能把调试器读出的 32 位十六进制值逐位解码。',
          prompt: '帮我反查 0x40010044 对应的外设寄存器定义，并把实测寄存器值 0x00008C22 逐位解码。',
        },
        {
          icon: '🚨',
          title: 'Cortex-M HardFault 死机一键诊断',
          tag: 'decode_fault_registers',
          desc: '贴入调试器看到的 CFSR / HFSR / BFAR / MMFAR 快照，自动解码具体故障位、结合 SVD 定位触发总线异常的外设地址，并给出排查清单。',
          prompt: '板子进 HardFault 了，CFSR=0x00008200, HFSR=0x40000000, BFAR=0x40010044，帮我诊断具体死机原因。',
        },
        {
          icon: '🩺',
          title: 'CubeMX .ioc & Keil .uvprojx 工程审查与 Diff',
          tag: 'audit_project / diff_project_configs',
          desc: '交叉核对时钟树超频（F0..H7/U5）、互补 PWM 无死区直通炸管风险、CAN 采样点偏差、引脚复用冲突、已知硅片勘误以及改前/改后工程变更。',
          prompt: '请帮我全面审查当前工程里的 CubeMX .ioc 和 Keil .uvprojx 配置，列出所有严重硬件隐患和对应的手册/勘误引用。',
        },
        {
          icon: '📌',
          title: '引脚复用 AF 查询 & ST 官方芯片数据拉取',
          tag: 'lookup_pin_af / fetch_stm32_data',
          desc: '核对引脚（PA9）或外设信号（TIM1_CH1N）合法 AF 编号；输入任意 STM32 型号即可一键拉取官方 STM32_open_pin_data XML 与 CMSIS-SVD。',
          prompt: '帮我查一下 TIM1_CH1N 可以复用到哪些 GPIO 引脚、对应 AF 编号是多少；如果缺 STM32G474 数据先帮我拉取。',
        },
      ]

      const STYLE_TEXT = `
.mcud-page {
  --mcud-line: var(--dsw-alias-border-l1, rgba(127, 127, 127, 0.24));
  --mcud-bg: var(--dsw-alias-bg-layer-1, transparent);
  --mcud-bg-2: var(--dsw-alias-bg-layer-2, rgba(127, 127, 127, 0.08));
  --mcud-fg: var(--dsw-alias-label-primary, currentColor);
  --mcud-mute: var(--dsw-alias-label-secondary, rgba(127, 127, 127, 0.82));
  --mcud-accent: var(--dsw-alias-brand-primary, #4d6bfe);
  --mcud-ok: var(--dsw-alias-state-success-primary, #1f9d55);
  --mcud-warn: var(--dsw-alias-state-warn-primary, #d97706);
  --mcud-bad: var(--dsw-alias-state-error-primary, #dc2626);
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  color: var(--mcud-fg);
  font: inherit;
  font-size: var(--dsh-content-font-size, 14px);
  line-height: 1.55;
  overflow: hidden;
}
.mcud-page *, .mcud-page *::before, .mcud-page *::after { box-sizing: border-box; }
.mcud-top {
  flex: none;
  padding: 18px clamp(14px, 2.8%, 28px) 0;
  border-bottom: 1px solid var(--mcud-line);
}
.mcud-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.mcud-head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.mcud-logo {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  border: 1px solid var(--mcud-line);
  background: color-mix(in srgb, var(--mcud-accent) 14%, var(--mcud-bg-2));
  color: var(--mcud-accent);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.mcud-head h1 {
  margin: 0;
  font-size: 1.24em;
  font-weight: 650;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.mcud-ver {
  font-size: 0.72em;
  font-weight: 500;
  padding: 1px 7px;
  border-radius: 999px;
  border: 1px solid var(--mcud-line);
  color: var(--mcud-mute);
}
.mcud-sub {
  margin: 2px 0 0;
  font-size: 0.85em;
  color: var(--mcud-mute);
}
.mcud-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin-top: 12px;
  font-size: 0.84em;
  color: var(--mcud-mute);
}
.mcud-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-bg-2);
  color: var(--mcud-fg);
}
.mcud-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--mcud-mute);
  flex: none;
}
.mcud-dot.ok { background: var(--mcud-ok); }
.mcud-dot.warn { background: var(--mcud-warn); }
.mcud-dot.bad { background: var(--mcud-bad); }
.mcud-tabs {
  display: flex;
  gap: 4px;
  margin-top: 12px;
  overflow-x: auto;
}
.mcud-tabs button {
  appearance: none;
  border: 0;
  background: transparent;
  color: var(--mcud-mute);
  font: inherit;
  font-size: 0.96em;
  padding: 9px 14px;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  cursor: pointer;
  white-space: nowrap;
}
.mcud-tabs button:hover { color: var(--mcud-fg); }
.mcud-tabs button[aria-selected="true"] {
  color: var(--mcud-fg);
  border-bottom-color: var(--mcud-accent);
  font-weight: 600;
}
.mcud-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 18px clamp(14px, 2.8%, 28px) 28px;
}
.mcud-body.viewer-mode {
  padding: 10px clamp(10px, 1.8%, 18px) 14px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.mcud-alert {
  border: 1px solid color-mix(in srgb, var(--mcud-warn) 45%, var(--mcud-line));
  background: color-mix(in srgb, var(--mcud-warn) 10%, transparent);
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.mcud-alert h3 { margin: 0 0 6px; font-size: 0.98em; color: var(--mcud-warn); }
.mcud-alert p { margin: 0 0 8px; font-size: 0.88em; }
.mcud-code {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-bg-2);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.86em;
  overflow-x: auto;
}
.mcud-hero {
  border: 1px solid var(--mcud-line);
  border-radius: 12px;
  padding: 16px 18px;
  background: var(--mcud-bg-2);
  margin-bottom: 16px;
}
.mcud-hero h2 { margin: 0 0 6px; font-size: 1.05em; font-weight: 650; }
.mcud-hero p { margin: 0; font-size: 0.9em; color: var(--mcud-mute); }
.mcud-steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 10px;
  margin-top: 12px;
}
.mcud-step {
  border: 1px solid var(--mcud-line);
  border-radius: 9px;
  padding: 10px 12px;
  background: var(--mcud-bg);
  font-size: 0.86em;
}
.mcud-step strong { display: block; margin-bottom: 3px; color: var(--mcud-fg); }
.mcud-step span { color: var(--mcud-mute); }
.mcud-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
  gap: 12px;
}
.mcud-card {
  border: 1px solid var(--mcud-line);
  border-radius: 11px;
  padding: 14px 16px;
  background: var(--mcud-bg);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.mcud-card-h {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.mcud-card-h h3 {
  margin: 0;
  font-size: 0.98em;
  font-weight: 620;
  display: flex;
  align-items: center;
  gap: 6px;
}
.mcud-tag {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 0.75em;
  color: var(--mcud-mute);
}
.mcud-card p {
  margin: 0;
  font-size: 0.87em;
  color: var(--mcud-mute);
  flex: 1;
}
.mcud-prompt {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px dashed var(--mcud-line);
  background: var(--mcud-bg-2);
  font-size: 0.84em;
  color: var(--mcud-fg);
}
.mcud-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.mcud-btn {
  appearance: none;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-bg-2);
  color: var(--mcud-fg);
  font: inherit;
  font-size: 0.86em;
  font-weight: 500;
  padding: 6px 12px;
  border-radius: 8px;
  cursor: pointer;
  white-space: nowrap;
}
.mcud-btn:hover:not(:disabled) {
  border-color: var(--mcud-accent);
  color: var(--mcud-accent);
}
.mcud-btn.primary {
  background: var(--mcud-accent);
  border-color: var(--mcud-accent);
  color: #fff;
}
.mcud-btn.primary:hover:not(:disabled) { opacity: 0.9; color: #fff; }
.mcud-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.mcud-input {
  flex: 1;
  min-width: 220px;
  padding: 7px 11px;
  border-radius: 8px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-bg);
  color: var(--mcud-fg);
  font: inherit;
  font-size: 0.88em;
}
.mcud-input:focus {
  outline: none;
  border-color: var(--mcud-accent);
}
.mcud-sec {
  border: 1px solid var(--mcud-line);
  border-radius: 11px;
  padding: 16px;
  background: var(--mcud-bg);
  margin-bottom: 14px;
}
.mcud-sec h3 { margin: 0 0 8px; font-size: 1em; font-weight: 620; }
.mcud-sec .hint { margin: 0 0 12px; font-size: 0.85em; color: var(--mcud-mute); }
.mcud-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--mcud-line);
  border-radius: 9px;
  overflow: hidden;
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
.mcud-item-title { font-weight: 600; font-size: 0.92em; }
.mcud-item-meta { font-size: 0.8em; color: var(--mcud-mute); font-family: ui-monospace, Menlo, Consolas, monospace; word-break: break-all; }
.mcud-msg {
  margin-top: 10px;
  padding: 8px 11px;
  border-radius: 8px;
  font-size: 0.85em;
  background: var(--mcud-bg-2);
  border: 1px solid var(--mcud-line);
  white-space: pre-wrap;
  word-break: break-word;
}
.mcud-msg.ok { border-color: color-mix(in srgb, var(--mcud-ok) 45%, var(--mcud-line)); color: var(--mcud-ok); }
.mcud-msg.bad { border-color: color-mix(in srgb, var(--mcud-bad) 45%, var(--mcud-line)); color: var(--mcud-bad); }
.mcud-viewer-bar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 0.84em;
  color: var(--mcud-mute);
}
.mcud-viewer-frame {
  flex: 1;
  width: 100%;
  min-height: 420px;
  border: 1px solid var(--mcud-line);
  border-radius: 10px;
  background: #111827;
}
.mcud-pre {
  margin: 12px 0 0;
  padding: 12px 14px;
  border-radius: 9px;
  border: 1px solid var(--mcud-line);
  background: var(--mcud-bg-2);
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 0.84em;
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
        const res = await fetch(apiUrl(path), { cache: 'no-store', ...init })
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

      function McuChipIcon({ size = 18 } = {}) {
        return h(
          'svg',
          {
            width: size,
            height: size,
            viewBox: '0 0 24 24',
            fill: 'none',
            stroke: 'currentColor',
            strokeWidth: 1.75,
            strokeLinecap: 'round',
            strokeLinejoin: 'round',
            'aria-hidden': true,
          },
          h('rect', { x: 6, y: 6, width: 12, height: 12, rx: 2 }),
          h('rect', { x: 9.5, y: 9.5, width: 5, height: 5, rx: 0.8 }),
          h('path', { d: 'M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4' }),
        )
      }

      let activeTranslate = (k) => LOCALES.zh[k] || k

      function McuWorkbenchPage() {
        const t = activeTranslate
        const [tab, setTab] = useState('overview')
        const [status, setStatus] = useState(null)
        const [loading, setLoading] = useState(true)
        const [copiedKey, setCopiedKey] = useState('')
        const [viewerReloadKey, setViewerReloadKey] = useState(0)

        const [importPath, setImportPath] = useState('')
        const [partInput, setPartInput] = useState('')
        const [libBusy, setLibBusy] = useState(false)
        const [libMsg, setLibMsg] = useState(null)

        const [queryMode, setQueryMode] = useState('manual')
        const [queryText, setQueryText] = useState('')
        const [queryBusy, setQueryBusy] = useState(false)
        const [queryOut, setQueryOut] = useState(null)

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

        const handleCopy = useCallback(async (key, text) => {
          await copyText(text)
          setCopiedKey(key)
          setTimeout(() => setCopiedKey((cur) => (cur === key ? '' : cur)), 1800)
        }, [])

        const openDocInViewer = useCallback(async (docId, page = 1) => {
          setTab('viewer')
          try {
            await fetchJson('/dsh-mcu-docs/focus', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ doc_id: docId, page }),
            })
          } catch {}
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
              setLibMsg({ ok: true, text: `导入成功：${p}` })
              setImportPath('')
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
              setLibMsg({ ok: true, text: `已成功拉取并加载 ${part} 官方芯片数据！` })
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

        const handleQuickQuery = useCallback(async () => {
          const q = queryText.trim()
          if (!q) return
          setQueryBusy(true)
          setQueryOut(null)
          try {
            const res = await fetchJson('/dsh-mcu-docs/quick-query', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ mode: queryMode, query: q }),
            })
            setQueryOut(res)
          } catch (err) {
            setQueryOut({ ok: false, error: String(err) })
          } finally {
            setQueryBusy(false)
          }
        }, [queryMode, queryText])

        const isDark = typeof document !== 'undefined' && document.body && document.body.hasAttribute('data-ds-dark-theme')
        const viewerUrl = useMemo(() => {
          const base = apiUrl('/dsh-mcu-docs/viewer')
          const sep = base.includes('?') ? '&' : '?'
          return `${base}${sep}lang=zh&theme=${isDark ? 'dark' : 'light'}&v=${viewerReloadKey}`
        }, [isDark, viewerReloadKey])

        const docs = (status && Array.isArray(status.docs)) ? status.docs : []
        const svds = (status && Array.isArray(status.svds)) ? status.svds : []
        const pinFiles = (status && Array.isArray(status.pin_files)) ? status.pin_files : []
        const iocFiles = (status && status.discovered && Array.isArray(status.discovered.ioc_files)) ? status.discovered.ioc_files : []
        const installCmd = (status && status.installCommand) || 'pip install git+https://github.com/rar-zip/mcu-docs-mcp.git'
        const backendOk = Boolean(status && status.backendInstalled)

        return h(
          'div',
          { className: 'mcud-page' },
          h('style', null, STYLE_TEXT),

          // Top header & live status strip
          h(
            'div',
            { className: 'mcud-top' },
            h(
              'div',
              { className: 'mcud-head' },
              h(
                'div',
                { className: 'mcud-head-left' },
                h('div', { className: 'mcud-logo' }, h(McuChipIcon, { size: 20 })),
                h(
                  'div',
                  null,
                  h(
                    'h1',
                    null,
                    t('header.title'),
                    h('span', { className: 'mcud-ver' }, `v${PLUGIN_VERSION}`),
                  ),
                  h('p', { className: 'mcud-sub' }, t('header.subtitle')),
                ),
              ),
              h(
                'div',
                { className: 'mcud-row' },
                h(
                  'button',
                  { type: 'button', className: 'mcud-btn', onClick: loadStatus, disabled: loading },
                  loading ? '检测中...' : t('btn.refresh'),
                ),
                h(
                  'button',
                  { type: 'button', className: 'mcud-btn primary', onClick: () => setTab('viewer') },
                  t('btn.openViewer'),
                ),
              ),
            ),

            h(
              'div',
              { className: 'mcud-strip' },
              h(
                'span',
                { className: 'mcud-pill' },
                h('span', { className: `mcud-dot ${loading ? '' : backendOk ? 'ok' : 'warn'}` }),
                loading ? t('status.loading') : backendOk ? t('status.ready') : t('status.missing'),
              ),
              h('span', { className: 'mcud-pill' }, `📚 已索引手册：${docs.length} 本`),
              h('span', { className: 'mcud-pill' }, `🧩 芯片数据：${svds.length} SVD / ${pinFiles.length} 引脚表`),
              iocFiles.length > 0
                ? h('span', { className: 'mcud-pill' }, `🎯 识别工程芯片：${iocFiles.map((f) => f.mcu || f.name).join('、')}`)
                : null,
            ),

            h(
              'div',
              { className: 'mcud-tabs', role: 'tablist' },
              [
                ['overview', t('tab.overview')],
                ['viewer', t('tab.viewer')],
                ['library', t('tab.library')],
                ['quick', t('tab.quick')],
              ].map(([id, label]) =>
                h(
                  'button',
                  {
                    key: id,
                    type: 'button',
                    role: 'tab',
                    'aria-selected': tab === id ? 'true' : 'false',
                    onClick: () => setTab(id),
                  },
                  label,
                ),
              ),
            ),
          ),

          // Main tab body
          h(
            'div',
            { className: `mcud-body${tab === 'viewer' ? ' viewer-mode' : ''}` },

            // Missing backend banner (shown automatically whenever engine isn't installed yet)
            !loading && !backendOk && tab !== 'viewer'
              ? h(
                  'div',
                  { className: 'mcud-alert' },
                  h('h3', null, '⚠️ 尚未检测到本机 mcu-docs-mcp Python 引擎'),
                  h(
                    'p',
                    null,
                    '插件界面已就绪，但 PDF 渲染与硬件计算需要本机 Python 引擎。复制下面命令运行一次即可（或直接发给 DSH 里的 AI 帮你执行），装完点右上角「刷新状态」立即生效：',
                  ),
                  h(
                    'div',
                    { className: 'mcud-code' },
                    h('code', null, installCmd),
                    h(
                      'button',
                      {
                        type: 'button',
                        className: 'mcud-btn',
                        onClick: () => handleCopy('install', installCmd),
                      },
                      copiedKey === 'install' ? t('btn.copied') : '复制安装命令',
                    ),
                  ),
                )
              : null,

            // TAB 1: Overview & Full Usage Guide
            tab === 'overview'
              ? h(
                  React.Fragment,
                  null,
                  h(
                    'div',
                    { className: 'mcud-hero' },
                    h('h2', null, '这个插件怎么用？（30 秒上手）'),
                    h(
                      'p',
                      null,
                      '你不需要背任何命令或工具名——装好它之后，它就是你聊天窗口背后自带的「本地芯片资料库 + 硬件寄存器计算器 + 工程体检仪」。正常用中文跟 AI 对话，AI 会自动调用这些工具查证，并把命中的 PDF 原文高亮同步到上方「📖 手册阅读器」。',
                    ),
                    h(
                      'div',
                      { className: 'mcud-steps' },
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('strong', null, '① 导入你的芯片手册'),
                        h('span', null, '切到「📂 资料库与芯片」填入本地 PDF/文件夹，或直接把 PDF 拖进「📖 手册阅读器」窗口，自动建立中英文行级索引。'),
                      ),
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('strong', null, '② 像平时一样用中文问 AI'),
                        h('span', null, '问寄存器、算死区/PWM/CAN、丢 HardFault 报错、审 CubeMX .ioc 工程——AI 会自动调本地工具查实，不再靠背书瞎编。'),
                      ),
                      h(
                        'div',
                        { className: 'mcud-step' },
                        h('strong', null, '③ 切回阅读器核对高亮原文'),
                        h('span', null, 'AI 回复会带精确 [DocID §章节, P.页码, L.行号]，切到「📖 手册阅读器」直接看原版高亮行并一键复制引用。'),
                      ),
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
                          h('h3', null, card.icon, ' ', card.title),
                        ),
                        h('div', { className: 'mcud-tag' }, card.tag),
                        h('p', null, card.desc),
                        h('div', { className: 'mcud-prompt' }, `💬 这样问 AI：「${card.prompt}」`),
                        h(
                          'div',
                          { className: 'mcud-row' },
                          h(
                            'button',
                            {
                              type: 'button',
                              className: 'mcud-btn',
                              onClick: () => handleCopy(`card-${idx}`, card.prompt),
                            },
                            copiedKey === `card-${idx}` ? '✓ 已复制到剪贴板' : t('btn.copyPrompt'),
                          ),
                        ),
                      ),
                    ),
                  ),
                )
              : null,

            // TAB 2: Embedded High-Res PDF Highlight Manual Viewer
            tab === 'viewer'
              ? h(
                  React.Fragment,
                  null,
                  h(
                    'div',
                    { className: 'mcud-viewer-bar' },
                    h('span', null, '支持全库检索、Ctrl+滚轮无级高清缩放、拖放上传 PDF、点击文本行高亮并复制精确引用。AI 在对话中检索手册时此处会自动同步跳转。'),
                    h(
                      'div',
                      { className: 'mcud-row' },
                      h(
                        'button',
                        { type: 'button', className: 'mcud-btn', onClick: () => setViewerReloadKey((k) => k + 1) },
                        '刷新阅读器',
                      ),
                      h(
                        'a',
                        {
                          href: viewerUrl,
                          target: '_blank',
                          rel: 'noopener noreferrer',
                          className: 'mcud-btn',
                          style: { textDecoration: 'none' },
                        },
                        t('btn.openWindow'),
                      ),
                    ),
                  ),
                  h('iframe', {
                    key: viewerReloadKey,
                    className: 'mcud-viewer-frame',
                    src: viewerUrl,
                    title: 'MCU 芯片手册高精度阅读器',
                    allow: 'clipboard-write',
                  }),
                )
              : null,

            // TAB 3: Document Library & Official ST Chip Data
            tab === 'library'
              ? h(
                  React.Fragment,
                  null,
                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, '📥 导入本地 PDF 手册（单个文件或整个文件夹）'),
                    h('p', { className: 'hint' }, '支持任意芯片的中文/英文参考手册、Datasheet、勘误表（STM32 / GD32 / ESP32 / 传感器均适用）。也可直接在「📖 手册阅读器」里拖放上传 PDF。'),
                    h(
                      'div',
                      { className: 'mcud-row' },
                      h('input', {
                        type: 'text',
                        className: 'mcud-input',
                        value: importPath,
                        onChange: (e) => setImportPath(e.target.value),
                        onKeyDown: (e) => { if (e.key === 'Enter') handleImport() },
                        placeholder: '粘贴本机 PDF 文件或文件夹路径，例如 D:\\datasheets\\RM0090.pdf',
                      }),
                      h('button', { type: 'button', className: 'mcud-btn primary', onClick: handleImport, disabled: libBusy || !backendOk }, t('btn.import')),
                      h('button', { type: 'button', className: 'mcud-btn', onClick: handleRescan, disabled: libBusy || !backendOk }, t('btn.rescan')),
                    ),
                    libMsg
                      ? h('div', { className: `mcud-msg ${libMsg.ok ? 'ok' : 'bad'}` }, libMsg.text)
                      : null,
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, `📚 已索引 PDF 手册库（${docs.length} 本）`),
                    docs.length === 0
                      ? h('p', { className: 'hint' }, '当前尚未索引任何 PDF 手册。导入后即可在对话与阅读器中秒级检索定位。')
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
                                h('div', { className: 'mcud-item-meta' }, `ID: ${d.doc_id} · 共 ${d.page_count} 页`),
                              ),
                              h(
                                'button',
                                { type: 'button', className: 'mcud-btn', onClick: () => openDocInViewer(d.doc_id, 1) },
                                '在阅读器中打开',
                              ),
                            ),
                          ),
                        ),
                  ),

                  h(
                    'div',
                    { className: 'mcud-sec' },
                    h('h3', null, '🧩 ST 官方芯片数据（CMSIS-SVD 寄存器 + 引脚复用 XML）'),
                    h('p', { className: 'hint' }, '输入你的 STM32 芯片型号，自动从 ST 官方开源库下载对应的引脚复用 XML 与 CMSIS-SVD 定义。'),
                    iocFiles.length > 0
                      ? h(
                          'div',
                          { style: { marginBottom: '12px' } },
                          h('div', { className: 'mcud-list' }, iocFiles.map((f) =>
                            h(
                              'div',
                              { key: f.path, className: 'mcud-item' },
                              h(
                                'div',
                                null,
                                h('div', { className: 'mcud-item-title' }, `发现工程配置：${f.name}${f.mcu ? `（${f.mcu}）` : ''}`),
                                h('div', { className: 'mcud-item-meta' }, f.path),
                              ),
                              f.mcu
                                ? h(
                                    'button',
                                    { type: 'button', className: 'mcud-btn primary', disabled: libBusy || !backendOk, onClick: () => handleFetchPart(f.mcu) },
                                    `一键拉取 ${f.mcu}`,
                                  )
                                : null,
                            ),
                          )),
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
                        placeholder: '输入 STM32 型号，例如 STM32G474RETx、STM32H743VITx、STM32F103C8Tx',
                      }),
                      h('button', { type: 'button', className: 'mcud-btn primary', onClick: () => handleFetchPart(), disabled: libBusy || !backendOk }, t('btn.fetchPart')),
                    ),
                    h(
                      'p',
                      { className: 'hint', style: { marginTop: '10px', marginBottom: 0 } },
                      `已加载 SVD：${svds.length ? svds.join(', ') : '无'} ｜ 已加载引脚表：${pinFiles.length ? pinFiles.join(', ') : '无'}`,
                    ),
                  ),
                )
              : null,

            // TAB 4: Instant Quick Lookup
            tab === 'quick'
              ? h(
                  'div',
                  { className: 'mcud-sec' },
                  h('h3', null, '⚡ 实时快查（不发聊天消息，直接验引擎与查资料）'),
                  h('p', { className: 'hint' }, '可直接搜已索引手册关键词、按寄存器名/32位十六进制地址查 SVD，或查 STM32 引脚复用通道。'),
                  h(
                    'div',
                    { className: 'mcud-row', style: { marginBottom: '10px' } },
                    [
                      ['manual', '📖 搜手册关键词'],
                      ['register', '🔍 查寄存器 / 0x地址'],
                      ['pin', '📌 查引脚复用 AF'],
                    ].map(([m, label]) =>
                      h(
                        'button',
                        {
                          key: m,
                          type: 'button',
                          className: `mcud-btn${queryMode === m ? ' primary' : ''}`,
                          onClick: () => setQueryMode(m),
                        },
                        label,
                      ),
                    ),
                  ),
                  h(
                    'div',
                    { className: 'mcud-row' },
                    h('input', {
                      type: 'text',
                      className: 'mcud-input',
                      value: queryText,
                      onChange: (e) => setQueryText(e.target.value),
                      onKeyDown: (e) => { if (e.key === 'Enter') handleQuickQuery() },
                      placeholder:
                        queryMode === 'manual'
                          ? '例如：TIMx_BDTR DTG 或 死区时间 或 I2C1 BUSY'
                          : queryMode === 'register'
                            ? '例如：TIM1_BDTR 或 0x40010044'
                            : '例如：PA9 或 TIM1_CH1N',
                    }),
                    h('button', { type: 'button', className: 'mcud-btn primary', onClick: handleQuickQuery, disabled: queryBusy || !backendOk }, queryBusy ? '查询中...' : t('btn.search')),
                    queryOut && queryOut.ok && queryMode === 'manual'
                      ? h('button', { type: 'button', className: 'mcud-btn', onClick: () => setTab('viewer') }, '在阅读器查看高亮页 →')
                      : null,
                  ),
                  queryOut
                    ? h('pre', { className: 'mcud-pre' }, queryOut.ok ? (queryOut.text || JSON.stringify(queryOut.result, null, 2)) : (queryOut.error || '查询失败'))
                    : null,
                )
              : null,
          ),
        )
      }

      function PluginSettingsView({ view } = {}) {
        if (view === 'summary') {
          return h('span', null, `MCU 芯片手册与硬件审计助手 · v${PLUGIN_VERSION}`)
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

        if (ctx.slots && typeof ctx.slots.inject === 'function') {
          // Prominent left-sidebar entry (Antigravity style)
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

          // Full-page Chinese MCU Workbench in DSH main panel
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

          // Also render inside Settings -> Plugins detail view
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
      }
    },
  })
})()
