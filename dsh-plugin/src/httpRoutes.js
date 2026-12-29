import { spawn } from 'node:child_process'
import { INSTALL_BACKEND_CMD } from './mcpBridge.js'

const ROUTE_PREFIX = '/dsh-mcu-docs'
const MAX_BODY_BYTES = 25 * 1024 * 1024
const MAX_QUERY_LEN = 512

export function isValidHttpUrl(rawUrl) {
  try {
    const u = new URL(String(rawUrl || '').trim())
    return u.protocol === 'http:' || u.protocol === 'https:'
  } catch {
    return false
  }
}

function openExternalBrowser(rawUrl) {
  if (!isValidHttpUrl(rawUrl)) return false
  const url = String(rawUrl).trim()
  try {
    let cmd
    let args
    if (process.platform === 'win32') {
      cmd = 'rundll32'
      args = ['url.dll,FileProtocolHandler', url]
    } else if (process.platform === 'darwin') {
      cmd = 'open'
      args = [url]
    } else {
      cmd = 'xdg-open'
      args = [url]
    }
    const child = spawn(cmd, args, {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
      shell: false,
    })
    child.on('error', () => {})
    child.unref()
    return true
  } catch {
    return false
  }
}

const ALLOWED_RPC_TOOLS = new Set([
  'app_list_docs',
  'app_render_page',
  'app_search_in_doc',
  'app_import_pdf_chunk',
  'app_import_path',
  'app_rescan_workspace',
  'app_delete_doc',
  'app_copy_to_clipboard',
  'app_workspace_status',
  'app_manual_catalog',
  'app_load_starter_pack',
  'app_import_url',
])

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]'])

export function isAllowedOrigin(origin, hostHeader = '', secFetchSite = '') {
  if (String(secFetchSite || '').trim().toLowerCase() === 'cross-site') {
    return false
  }
  if (origin === undefined || origin === null) return false
  const raw = String(origin).trim()
  if (!raw || raw.toLowerCase() === 'null') return false
  if (raw.startsWith('dsh-app://') || raw.startsWith('app://')) return true
  try {
    const u = new URL(raw)
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return false
    const hostStr = String(hostHeader || '').trim().toLowerCase()
    if (hostStr) {
      const hUrl = new URL(`http://${hostStr}`)
      if (u.host.toLowerCase() === hUrl.host.toLowerCase()) return true
      const uPort = u.port || (u.protocol === 'https:' ? '443' : '80')
      const hPort = hUrl.port || '80'
      const bothLoopback = LOOPBACK_HOSTS.has(u.hostname.toLowerCase()) && LOOPBACK_HOSTS.has(hUrl.hostname.toLowerCase())
      if (bothLoopback && (uPort === hPort || u.port === '')) return true
      return false
    }
    return LOOPBACK_HOSTS.has(u.hostname.toLowerCase())
  } catch {
    return false
  }
}

function isTrustedHostHeader(hostHeader) {
  if (hostHeader === undefined || hostHeader === null) return true
  const raw = String(hostHeader).trim().toLowerCase()
  if (!raw) return false
  try {
    const hUrl = new URL(`http://${raw}`)
    const hostname = hUrl.hostname.toLowerCase()
    if (LOOPBACK_HOSTS.has(hostname)) return true
    if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(hostname)) return true
    if (hostname.startsWith('[') && hostname.endsWith(']')) return true
    return false
  } catch {
    return false
  }
}

/**
 * Validate browser same-origin / DNS-rebinding policy for state-changing HTTP requests.
 * Matches DSH core (`@deepseek-ai/dsh-client-connection`) and `dshmarket` (#648, #1031):
 * - Explicit `Sec-Fetch-Site: cross-site` is always rejected.
 * - Non-loopback/non-IP `Host` headers are rejected (DNS rebinding defense).
 * - Absent `Origin` (`undefined`) is allowed because browsers attach `Origin` on every
 *   POST (including cross-site forms), whereas DSH Desktop's `dsh-app://app` proxy
 *   (`forwardWebRequest`) strips `origin` and `sec-fetch-site` after verifying them
 *   and injects the signed `dsh-auth-*` cookie.
 * - Present `Origin` (including `""` or `"null"`) must pass `isAllowedOrigin`.
 */
export function isSameOriginRequest(req) {
  const headers = (req && req.headers) || {}
  const secFetchSite = headers['sec-fetch-site']
  if (String(secFetchSite || '').trim().toLowerCase() === 'cross-site') {
    return false
  }
  if (!isTrustedHostHeader(headers.host)) {
    return false
  }
  const origin = headers.origin
  if (origin === undefined) {
    return true
  }
  return isAllowedOrigin(origin, headers.host, secFetchSite)
}

function checkHostConnectionFence(hostCtxOrGetter, req) {
  if (!hostCtxOrGetter) return null
  try {
    const scope = typeof hostCtxOrGetter === 'function' ? hostCtxOrGetter() : hostCtxOrGetter
    if (!scope) return null
    const conn = typeof scope.get === 'function' ? scope.get('connection') : scope.connection
    if (!conn) return null
    if (typeof conn.requestRejection === 'function') {
      const code = conn.requestRejection(req)
      if (code === undefined || code === null || code === false) return null
      return typeof code === 'number' ? code : 403
    }
    if (typeof conn.admit === 'function') {
      const host = (req && req.headers && req.headers.host) || '127.0.0.1'
      const scheme = req && req.socket && req.socket.encrypted ? 'https' : 'http'
      let fullUrl = `${scheme}://${host}/`
      try {
        fullUrl = new URL((req && req.url) || '/', `${scheme}://${host}`).href
      } catch {}
      const answer = conn.admit({
        method: (req && req.method) || 'GET',
        headers: (req && req.headers) || {},
        socket: req && req.socket,
        url: fullUrl,
      })
      if (answer && typeof answer.rejection === 'number') return answer.rejection
      return answer === undefined ? 403 : null
    }
    return null
  } catch {
    // Fail-closed when host fence throws
    return 403
  }
}

function sendJson(res, status, data, extraHeaders = {}) {
  const body = Buffer.from(JSON.stringify(data), 'utf8')
  const headers = {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': String(body.length),
    'Cache-Control': 'no-store',
    ...extraHeaders,
  }
  if (status === 413) {
    headers.Connection = 'close'
  }
  res.writeHead(status, headers)
  res.end(body)
}

function sendHtml(res, status, html) {
  const body = Buffer.from(html, 'utf8')
  res.writeHead(status, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Length': String(body.length),
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  })
  res.end(body)
}

const MAX_DRAIN_BYTES = 100 * 1024 * 1024

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let total = 0
    let tooLarge = false
    let settled = false
    const chunks = []
    const contentLen = Number(req.headers['content-length'] || 0)
    if (Number.isFinite(contentLen) && contentLen > MAX_BODY_BYTES) {
      tooLarge = true
    }
    const rejectTooLarge = () => {
      if (settled) return
      settled = true
      reject(Object.assign(new Error('Request body too large'), { status: 413 }))
    }
    req.on('data', (chunk) => {
      if (settled) return
      total += chunk.length
      if (tooLarge || total > MAX_BODY_BYTES) {
        tooLarge = true
        chunks.length = 0
        // Discard remaining body bytes (up to MAX_DRAIN_BYTES) so TCP doesn't RST before client reads 413
        if (total > MAX_DRAIN_BYTES) {
          rejectTooLarge()
        }
        return
      }
      chunks.push(chunk)
    })
    req.on('end', () => {
      if (settled) return
      if (tooLarge) {
        rejectTooLarge()
        return
      }
      settled = true
      try {
        const text = Buffer.concat(chunks).toString('utf8').trim()
        resolve(text ? JSON.parse(text) : {})
      } catch (err) {
        reject(Object.assign(new Error(`Invalid JSON body: ${err.message}`), { status: 400 }))
      }
    })
    req.on('error', (err) => {
      if (settled) return
      settled = true
      reject(err)
    })
  })
}

export function buildViewerHostHtml(lang = 'zh', version = '0.6.0') {
  const locale = lang === 'en' ? 'en-US' : 'zh-CN'
  const title = lang === 'en' ? 'MCU Manual Viewer' : 'MCU 芯片手册高精度阅读器'
  return `<!DOCTYPE html>
<html lang="${locale}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${title}</title>
  <style>
    html, body { margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: #ffffff; color-scheme: light dark; }
    @media (prefers-color-scheme: dark) { html, body { background: #09090b; } }
    iframe { border: none; width: 100%; height: 100%; display: block; }
  </style>
</head>
<body>
  <iframe id="viewer-frame" title="${title}" allow="clipboard-write"></iframe>
  <script>
    (function () {
      const LOCALE = ${JSON.stringify(locale)};
      const VERSION = ${JSON.stringify(version)};
      const rawPath = window.location.pathname.endsWith("/")
        ? window.location.pathname.slice(0, -1)
        : window.location.pathname;
      const BASE_PATH = (rawPath.endsWith("/viewer") ? rawPath.slice(0, -7) : rawPath) || "/dsh-mcu-docs";
      const frame = document.getElementById("viewer-frame");
      let embedMode = "";
      try {
        embedMode = (new URLSearchParams(window.location.search)).get("embed") || "";
      } catch {}
      if (frame) frame.src = BASE_PATH + "/viewer-frame" + (embedMode ? ("?embed=" + encodeURIComponent(embedMode)) : "");
      let lastSeq = 0;
      let viewerReady = false;
      let currentTheme = detectTheme();
      let currentLocale = LOCALE;

      function themeVariables(theme) {
        if (theme === "dark") {
          return {
            "--color-background-primary": "#09090b",
            "--color-background-secondary": "#111113",
            "--color-background-tertiary": "#18181b",
            "--color-text-primary": "#fafafa",
            "--color-text-secondary": "#a1a1aa",
            "--color-border-primary": "rgba(255, 255, 255, 0.12)",
          };
        }
        return {
          "--color-background-primary": "#ffffff",
          "--color-background-secondary": "#fafafa",
          "--color-background-tertiary": "#f4f4f5",
          "--color-text-primary": "#09090b",
          "--color-text-secondary": "#52525b",
          "--color-border-primary": "rgba(9, 9, 11, 0.12)",
        };
      }

      function applyShellBg(theme) {
        const bg = theme === "dark" ? "#09090b" : "#ffffff";
        if (document.documentElement) document.documentElement.style.background = bg;
        if (document.body) document.body.style.background = bg;
      }
      applyShellBg(currentTheme);

      function postToFrame(msg) {
        if (!frame || !frame.contentWindow) return;
        const origin = window.location.origin;
        const safeOrigin = (origin && origin !== "null" && !origin.startsWith("file:")) ? origin : "*";
        try {
          frame.contentWindow.postMessage(msg, safeOrigin);
        } catch {
          try {
            frame.contentWindow.postMessage(msg, "*");
          } catch {}
        }
      }

      function detectTheme() {
        try {
          const sp = new URLSearchParams(window.location.search);
          const t = sp.get("theme");
          if (t === "dark" || t === "light") return t;
        } catch {}
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }

      function notifyTheme(theme) {
        if (theme !== "dark" && theme !== "light") return;
        currentTheme = theme;
        applyShellBg(currentTheme);
        if (!viewerReady) return;
        postToFrame({
          jsonrpc: "2.0",
          method: "ui/notifications/host-context-changed",
          params: { theme: currentTheme, styles: { variables: themeVariables(currentTheme) } },
        });
      }

      const darkMql = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
      if (darkMql && typeof darkMql.addEventListener === "function") {
        darkMql.addEventListener("change", (ev) => notifyTheme(ev.matches ? "dark" : "light"));
      }

      window.addEventListener("message", async (event) => {
        if (event.source === window.parent && event.data && event.data.type === "dsh-theme-change") {
          notifyTheme(event.data.theme);
          return;
        }
        if (event.source === window.parent && event.data && event.data.type === "dsh-lang-change") {
          const nextLoc = event.data.lang === "en" ? "en-US" : "zh-CN";
          currentLocale = nextLoc;
          if (viewerReady) {
            postToFrame({
              jsonrpc: "2.0",
              method: "ui/notifications/host-context-changed",
              params: { locale: currentLocale },
            });
          }
          return;
        }
        if (!frame || event.source !== frame.contentWindow) return;
        const msg = event.data;
        if (msg && msg.type === "mcu-viewer-lang-change" && (msg.lang === "zh" || msg.lang === "en")) {
          currentLocale = msg.lang === "en" ? "en-US" : "zh-CN";
          try { window.parent.postMessage({ type: "dsh-viewer-lang-change", lang: msg.lang }, "*"); } catch {}
          return;
        }
        if (msg && msg.type === "mcu-viewer-open-library") {
          try { window.parent.postMessage({ type: "dsh-viewer-open-library" }, "*"); } catch {}
          return;
        }
        if (!msg || msg.jsonrpc !== "2.0") return;

        if (msg.method === "ui/initialize") {
          postToFrame({
            jsonrpc: "2.0",
            id: msg.id,
            result: {
              protocolVersion: "2026-01-26",
              hostInfo: { name: "dsh-mcu-docs", version: VERSION },
              hostCapabilities: { message: {}, updateModelContext: {}, openLinks: {} },
              hostContext: {
                theme: currentTheme,
                locale: currentLocale,
                styles: { variables: themeVariables(currentTheme) },
              },
            },
          });
          return;
        }

        if (msg.method === "ui/notifications/initialized") {
          viewerReady = true;
          pollUpdates(true);
          return;
        }

        if (msg.method === "tools/call") {
          try {
            const resp = await fetch(BASE_PATH + "/rpc", {
              method: "POST",
              credentials: "same-origin",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(msg),
            });
            const data = await resp.json().catch(() => null);
            if (!resp.ok || !data || data.jsonrpc !== "2.0") {
              const errMsg = (data && data.error && (data.error.message || data.error)) || ("HTTP " + resp.status);
              postToFrame({
                jsonrpc: "2.0",
                id: msg.id,
                error: { code: -32603, message: String(errMsg) },
              });
            } else {
              postToFrame({ ...data, id: msg.id });
            }
          } catch (err) {
            postToFrame({
              jsonrpc: "2.0",
              id: msg.id,
              error: { code: -32603, message: String(err) },
            });
          }
          return;
        }

        if (msg.method === "ui/message") {
          const content = msg.params && msg.params.content;
          let prompt = "";
          if (Array.isArray(content)) {
            prompt = content
              .filter((b) => b && typeof b.text === "string")
              .map((b) => b.text)
              .join("\\n")
              .trim();
          } else if (content && typeof content.text === "string") {
            prompt = content.text.trim();
          }
          if (prompt) {
            try {
              window.parent.postMessage({ type: "dsh-viewer-send", text: prompt }, "*");
            } catch {}
          }
          if (msg.id !== undefined) {
            postToFrame({ jsonrpc: "2.0", id: msg.id, result: {} });
          }
          return;
        }

        if (msg.method === "ui/update-model-context") {
          const content = msg.params && msg.params.content;
          const blocks = Array.isArray(content) ? content : (content ? [content] : []);
          const first = blocks.find((b) => b && typeof b.text === "string") || {};
          const text = typeof first.text === "string" ? first.text.trim() : "";
          const uiMeta = (first._meta && first._meta["com.google.antigravity/ui"]) || {};
          const label = typeof uiMeta.label === "string" && uiMeta.label.trim() ? uiMeta.label.trim() : "MCU 手册引用";
          const description = typeof uiMeta.description === "string" && uiMeta.description.trim() ? uiMeta.description.trim() : text;
          if (text) {
            try {
              window.parent.postMessage({ type: "dsh-viewer-attach", text, label, description }, "*");
            } catch {}
          }
          if (msg.id !== undefined) {
            postToFrame({ jsonrpc: "2.0", id: msg.id, result: {} });
          }
          return;
        }

        if (msg.method === "ui/open-link") {
          const url = String((msg.params && msg.params.url) || "").trim();
          const lowerUrl = url.toLowerCase();
          let ok = false;
          if (lowerUrl.startsWith("http://") || lowerUrl.startsWith("https://")) {
            try {
              const resp = await fetch(BASE_PATH + "/open-external", {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ url }),
              });
              const data = await resp.json();
              ok = Boolean(data && data.ok);
            } catch {
              ok = false;
            }
          }
          if (msg.id !== undefined) {
            postToFrame({ jsonrpc: "2.0", id: msg.id, result: ok ? {} : { isError: true } });
          }
          return;
        }

        if (msg.id !== undefined) {
          postToFrame({ jsonrpc: "2.0", id: msg.id, result: {} });
        }
      });

      async function pollUpdates(forceInitial) {
        if (!viewerReady) return;
        try {
          const qs = forceInitial ? "?since=0" : ("?since=" + lastSeq);
          const resp = await fetch(BASE_PATH + "/poll" + qs, { cache: "no-store", credentials: "same-origin" });
          if (!resp.ok) return;
          const data = await resp.json();
          if (data && data.viewer_state && (forceInitial || data.seq > lastSeq)) {
            lastSeq = data.seq;
            postToFrame({
              jsonrpc: "2.0",
              method: "ui/notifications/tool-result",
              params: {
                content: [{ type: "text", text: "Synced from DSH" }],
                structuredContent: { viewer_state: data.viewer_state },
              },
            });
          }
        } catch {
          // Ignore transient poll errors
        }
      }

      setInterval(() => pollUpdates(false), 900);
    })();
  </script>
</body>
</html>`
}

export function buildMissingBackendHtml(errorText, installState) {
  const safeErr = String(errorText || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
  const isInstalling = installState && installState.status === 'installing'
  const logs = installState && Array.isArray(installState.logs) ? installState.logs.join('\n') : ''
  const safeLogs = logs.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <title>${isInstalling ? '正在自动安装阅读器引擎...' : '需要安装 mcu-docs-mcp 引擎'}</title>
  <style>
    body { margin: 0; padding: 28px; font-family: system-ui, -apple-system, "Microsoft YaHei UI", sans-serif; background: #0a0a0b; color: #f4f4f5; line-height: 1.65; }
    .card { max-width: 620px; margin: 20px auto; padding: 22px; border-radius: 10px; border: 1px solid rgba(255,255,255,0.14); background: #111113; }
    h2 { margin: 0 0 10px; font-size: 16px; font-weight: 600; color: #ffffff; }
    p { margin: 0 0 12px; font-size: 13px; color: #a1a1aa; }
    pre { padding: 11px 13px; border-radius: 7px; background: #09090b; border: 1px solid rgba(255,255,255,0.12); overflow-x: auto; font-size: 12px; color: #e4e4e7; white-space: pre-wrap; word-break: break-word; }
    .btn { display: inline-block; padding: 7px 14px; border-radius: 7px; border: 1px solid #fafafa; background: #fafafa; color: #09090b; font-size: 13px; font-weight: 600; cursor: pointer; }
  </style>
</head>
<body>
  <div class="card">
    <h2>${isInstalling ? '正在后台自动安装 Python 阅读器与硬件引擎...' : '尚未检测到本机 mcu-docs-mcp Python 引擎'}</h2>
    <p>${isInstalling ? '首次启用会自动下载安装，完成后页面将自动刷新显示 PDF 手册阅读器，请稍候。' : '点击下方按钮自动安装，或在终端运行以下命令：'}</p>
    ${isInstalling ? `<pre>${safeLogs || '正在拉取依赖...'}</pre>` : `<pre>${INSTALL_BACKEND_CMD}</pre><button class="btn" id="auto-btn">一键自动安装引擎</button>`}
    ${!isInstalling && safeErr ? `<pre style="margin-top:12px;color:#a1a1aa;">${safeErr}</pre>` : ''}
  </div>
  <script>
    const btn = document.getElementById("auto-btn");
    if (btn) {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "正在启动自动安装...";
        await fetch("./install-backend", { method: "POST", credentials: "same-origin" }).catch(() => {});
        location.reload();
      });
    }
    if (${JSON.stringify(Boolean(isInstalling))}) {
      setTimeout(() => location.reload(), 3500);
    }
  </script>
</body>
</html>`
}

/**
 * Mount same-origin HTTP routes under `/dsh-mcu-docs` on DSH's `webServer` service.
 * Returns a disposer function.
 */
export function mountHttpRoutes(webServer, bridge, config = {}, version = '0.9.0', hostCtx = null) {
  const defaultLang = config.language === 'en' ? 'en' : 'zh'

  return webServer.register({
    kind: 'prefix',
    path: ROUTE_PREFIX,
    auth: 'required',
    async handler(req, res) {
      let isRpc = false
      try {
        const method = String(req.method || 'GET').toUpperCase()
        const parsed = new URL(req.url || '/', 'http://127.0.0.1')
        const subPath = parsed.pathname.slice(ROUTE_PREFIX.length) || '/'
        isRpc = subPath === '/rpc'

        const rejectReq = (status, message, rpcCode = -32603) => {
          if (isRpc) {
            return sendJson(res, status, {
              jsonrpc: '2.0',
              id: null,
              error: { code: rpcCode, message },
            })
          }
          return sendJson(res, status, { ok: false, error: message })
        }

        const fenceReject = checkHostConnectionFence(hostCtx, req)
        if (fenceReject !== null) {
          return rejectReq(fenceReject, fenceReject === 401 ? 'Unauthorized' : 'Forbidden')
        }

        if (method !== 'GET' && method !== 'HEAD') {
          if (!isSameOriginRequest(req)) {
            return rejectReq(403, 'Forbidden origin')
          }
        } else if (String(req.headers['sec-fetch-site'] || '').toLowerCase() === 'cross-site') {
          return rejectReq(403, 'Forbidden cross-site request')
        }

        // 1. GET /dsh-mcu-docs/status
        if (method === 'GET' && subPath === '/status') {
          const forceProbe = parsed.searchParams.get('force') === '1'
          const backend = await bridge.detectBackendCached({ force: forceProbe })
          const installState = bridge.getInstallStatus()
          const updateState = bridge.getUpdateStatus()
          // Non-blocking background update check (returns cached info immediately)
          const updateInfo = bridge.getCachedUpdateInfo(version)
          if (!updateInfo.checked) {
            bridge.checkForUpdates(version).catch(() => {})
          }
          if (!backend.ok) {
            return sendJson(res, 200, {
              ok: false,
              pluginVersion: version,
              backendInstalled: false,
              backendError: backend.error,
              installCommand: INSTALL_BACKEND_CMD,
              installState,
              updateInfo,
              updateState,
              docs: [],
              svds: [],
              pin_files: [],
              discovered: { ioc_files: [], unique_mcus: [], uvprojx_files: [], pdf_files: [] },
            })
          }
          const wsParam = parsed.searchParams.get('workspace') || undefined
          try {
            const out = await bridge.callToolRaw('app_workspace_status', wsParam ? { workspace: wsParam } : {}, wsParam)
            const payload = out.structuredContent || {}
            return sendJson(res, 200, {
              ok: true,
              pluginVersion: version,
              backendInstalled: true,
              backendSource: backend.source,
              backendCommand: backend.command,
              installCommand: INSTALL_BACKEND_CMD,
              installState,
              updateInfo,
              updateState,
              viewerSeq: bridge.viewerSeq,
              ...payload,
            })
          } catch (err) {
            return sendJson(res, 200, {
              ok: false,
              pluginVersion: version,
              backendInstalled: false,
              backendError: err?.message ?? String(err),
              installCommand: INSTALL_BACKEND_CMD,
              installState,
              updateInfo,
              updateState,
              docs: [],
              svds: [],
              pin_files: [],
              discovered: { ioc_files: [], unique_mcus: [], uvprojx_files: [], pdf_files: [] },
            })
          }
        }

        // 1b. GET /dsh-mcu-docs/update-check (?force=1)
        if (method === 'GET' && subPath === '/update-check') {
          const force = parsed.searchParams.get('force') === '1'
          const updateInfo = await bridge.checkForUpdates(version, { force })
          return sendJson(res, 200, {
            ok: true,
            updateInfo,
            updateState: bridge.getUpdateStatus(),
          })
        }

        // 1c. POST /dsh-mcu-docs/self-update (trigger 1-click background engine + plugin upgrade; supports {dryRun: true})
        if (method === 'POST' && subPath === '/self-update') {
          const body = await readJsonBody(req)
          if (body && body.dryRun === true) {
            const updateInfo = await bridge.checkForUpdates(version, { force: Boolean(body.force) })
            return sendJson(res, 200, {
              ok: true,
              dryRun: true,
              updateInfo,
              updateState: bridge.getUpdateStatus(),
            })
          }
          bridge.runSelfUpdate(version).catch(() => {})
          return sendJson(res, 200, {
            ok: true,
            updateState: bridge.getUpdateStatus(),
          })
        }

        // 1d. GET /dsh-mcu-docs/catalog (?q=&vendor=)
        if (method === 'GET' && subPath === '/catalog') {
          const q = parsed.searchParams.get('q') || ''
          const vendor = parsed.searchParams.get('vendor') || ''
          const out = await bridge.callToolRaw('app_manual_catalog', { query: q, vendor })
          return sendJson(res, 200, {
            ok: !out.isError,
            catalog: out.structuredContent || { items: [], portals: [], vendors: [] },
          })
        }

        // 1e. POST /dsh-mcu-docs/load-starter (load built-in RM0440 + RM0090 ZH starter pack)
        if (method === 'POST' && subPath === '/load-starter') {
          const out = await bridge.callToolRaw('app_load_starter_pack', { lang: defaultLang })
          const sc = out.structuredContent || null
          const starter = sc && sc.starter_result ? sc.starter_result : null
          const seededList = starter && Array.isArray(starter.seeded) ? starter.seeded : []
          const okCount = seededList.filter((item) => item && item.status !== 'error').length
          const totalDocs = (starter && Number(starter.total_docs)) || (sc && Array.isArray(sc.docs) ? sc.docs.length : 0)
          if (out.isError || (okCount === 0 && totalDocs === 0)) {
            const firstErr = seededList.find((item) => item && item.error)?.error
            return sendJson(res, 200, {
              ok: false,
              error: firstErr || out.text || '未找到内置示例手册 PDF，请先升级本地 mcu-docs-mcp Python 引擎。',
              result: sc,
              viewerSeq: bridge.viewerSeq,
            })
          }
          return sendJson(res, 200, {
            ok: true,
            result: sc,
            viewerSeq: bridge.viewerSeq,
          })
        }

        // 1h. POST /dsh-mcu-docs/delete-doc (remove an indexed document from SQLite index)
        if (method === 'POST' && subPath === '/delete-doc') {
          const body = await readJsonBody(req)
          const docId = String(body.doc_id || '').trim()
          if (!docId) {
            return sendJson(res, 400, { ok: false, error: 'Missing doc_id' })
          }
          const delArgs = { doc_id: docId, lang: defaultLang }
          if (typeof body.active_doc_id === 'string' && body.active_doc_id.trim()) {
            delArgs.active_doc_id = body.active_doc_id.trim()
          }
          if (typeof body.active_page === 'number' && Number.isInteger(body.active_page) && body.active_page >= 1) {
            delArgs.active_page = body.active_page
          }
          const out = await bridge.callToolRaw('app_delete_doc', delArgs)
          return sendJson(res, 200, {
            ok: !out.isError,
            error: out.isError ? out.text : undefined,
            result: out.structuredContent || null,
            viewerSeq: bridge.viewerSeq,
          })
        }

        // 1f. POST /dsh-mcu-docs/import-url (download & index direct-link PDF URL)
        if (method === 'POST' && subPath === '/import-url') {
          const body = await readJsonBody(req)
          const targetUrl = String(body.url || '').trim()
          if (!targetUrl) {
            return sendJson(res, 400, { ok: false, error: '请输入 PDF 直链地址（http:// 或 https://）。' })
          }
          const out = await bridge.callToolRaw('app_import_url', {
            url: targetUrl,
            filename: body.filename || undefined,
            doc_id: body.doc_id || undefined,
            lang: defaultLang,
          })
          return sendJson(res, 200, {
            ok: !out.isError,
            text: out.text,
            result: out.structuredContent || null,
            viewerSeq: bridge.viewerSeq,
          })
        }

        // 1g. POST /dsh-mcu-docs/open-external (open verified http/https URL in OS browser)
        if (method === 'POST' && subPath === '/open-external') {
          const body = await readJsonBody(req)
          const targetUrl = String(body.url || '').trim()
          if (!isValidHttpUrl(targetUrl)) {
            return sendJson(res, 400, { ok: false, error: '仅允许打开 http:// 或 https:// 外部链接。' })
          }
          const opened = openExternalBrowser(targetUrl)
          return sendJson(res, 200, { ok: opened })
        }

        // 1b. POST /dsh-mcu-docs/install-backend (trigger/retry background Python engine auto-install)
        if (method === 'POST' && subPath === '/install-backend') {
          void bridge.autoInstallBackend()
          return sendJson(res, 202, { ok: true, installState: bridge.getInstallStatus() })
        }

        // 2. GET /dsh-mcu-docs/viewer
        if (method === 'GET' && (subPath === '/viewer' || subPath === '/viewer/')) {
          const langParam = parsed.searchParams.get('lang') || defaultLang
          return sendHtml(res, 200, buildViewerHostHtml(langParam, version))
        }

        // 3. GET /dsh-mcu-docs/viewer-frame
        if (method === 'GET' && subPath === '/viewer-frame') {
          try {
            const html = await bridge.readViewerHtml()
            return sendHtml(res, 200, html)
          } catch (err) {
            return sendHtml(res, 200, buildMissingBackendHtml(err?.message ?? String(err), bridge.getInstallStatus()))
          }
        }

        // 4. GET /dsh-mcu-docs/poll
        if (method === 'GET' && subPath === '/poll') {
          const rawSince = parsed.searchParams.get('since')
          if (rawSince !== null && !/^\d+$/.test(rawSince.trim())) {
            return sendJson(res, 400, { ok: false, error: "Invalid 'since' parameter: expected non-negative integer." })
          }
          const since = rawSince ? Number(rawSince.trim()) : 0
          return sendJson(res, 200, bridge.getViewerUpdate(since))
        }

        // 5. POST /dsh-mcu-docs/rpc (allowlisted SEP-1865 app_* tool calls)
        if (method === 'POST' && subPath === '/rpc') {
          const body = await readJsonBody(req)
          const reqId = body.id ?? null
          if (body.method !== 'tools/call' || !body.params || typeof body.params.name !== 'string') {
            return sendJson(res, 400, {
              jsonrpc: '2.0',
              id: reqId,
              error: { code: -32600, message: 'Only allowlisted tools/call requests are accepted.' },
            })
          }
          const toolName = body.params.name
          if (!ALLOWED_RPC_TOOLS.has(toolName)) {
            return sendJson(res, 403, {
              jsonrpc: '2.0',
              id: reqId,
              error: { code: -32601, message: `Tool '${toolName}' is not allowed on /rpc.` },
            })
          }
          const out = await bridge.callToolRaw(toolName, body.params.arguments || {})
          return sendJson(res, 200, {
            jsonrpc: '2.0',
            id: reqId,
            result: out.raw && out.raw.result ? out.raw.result : {
              content: [{ type: 'text', text: out.text }],
              structuredContent: out.structuredContent,
              isError: out.isError,
            },
          })
        }

        // 6. POST /dsh-mcu-docs/focus (jump embedded viewer to a doc/page/lines)
        if (method === 'POST' && subPath === '/focus') {
          const body = await readJsonBody(req)
          const docId = String(body.doc_id || '').trim()
          const rawPage = body.page === undefined ? 1 : body.page
          const page = typeof rawPage === 'number' && Number.isInteger(rawPage) && rawPage >= 1 ? rawPage : Number.NaN
          if (!docId || docId.length > MAX_QUERY_LEN) {
            return sendJson(res, 400, { ok: false, error: 'Missing or invalid doc_id' })
          }
          if (!Number.isInteger(page)) {
            return sendJson(res, 400, { ok: false, error: 'Invalid page: expected positive integer.' })
          }
          const hl = Array.isArray(body.highlight_lines)
            ? body.highlight_lines.filter((x) => typeof x === 'number' && Number.isInteger(x) && x >= 1)
            : []
          const out = await bridge.callToolRaw('app_render_page', {
            doc_id: docId,
            page,
            highlight_lines: hl,
            include_toc: true,
          })
          if (out.isError) {
            const isNotFound = /not found|未找到/i.test(out.text || '')
            return sendJson(res, isNotFound ? 404 : 400, { ok: false, error: out.text })
          }
          return sendJson(res, 200, { ok: true, seq: bridge.viewerSeq, text: out.text })
        }

        // 7. POST /dsh-mcu-docs/import (import local PDF file or directory)
        if (method === 'POST' && subPath === '/import') {
          const body = await readJsonBody(req)
          const targetPath = String(body.path || '').trim()
          if (!targetPath) {
            return sendJson(res, 400, { ok: false, error: '请输入本地 PDF 文件或目录路径。' })
          }
          const out = await bridge.callToolRaw('app_import_path', { path: targetPath })
          return sendJson(res, 200, {
            ok: !out.isError,
            error: out.isError ? out.text : undefined,
            text: out.text,
            result: out.structuredContent || null,
            viewerSeq: bridge.viewerSeq,
          })
        }

        // 8. POST /dsh-mcu-docs/rescan
        if (method === 'POST' && subPath === '/rescan') {
          const out = await bridge.callToolRaw('app_rescan_workspace', {})
          return sendJson(res, 200, {
            ok: !out.isError,
            error: out.isError ? out.text : undefined,
            result: out.structuredContent || null,
          })
        }

        // 9. POST /dsh-mcu-docs/fetch-part (fetch official STM32 chip SVD & Pin AF data by part number)
        if (method === 'POST' && subPath === '/fetch-part') {
          const body = await readJsonBody(req)
          const part = typeof body.part === 'string' ? body.part.trim() : ''
          if (!part || part.length > 64) {
            return sendJson(res, 400, { ok: false, error: '缺少或无效的芯片型号参数 part（用于拉取 STM32 官方 SVD 与引脚复用数据，例如 STM32G474RETx）。' })
          }
          const out = await bridge.callToolRaw('fetch_stm32_data', { part })
          return sendJson(res, 200, {
            ok: !out.isError,
            error: out.isError ? out.text : undefined,
            text: out.text,
            result: out.structuredContent || null,
          })
        }

        // 10. POST /dsh-mcu-docs/quick-query
        if (method === 'POST' && subPath === '/quick-query') {
          const body = await readJsonBody(req)
          const mode = typeof body.mode === 'string' ? body.mode.trim() : 'manual'
          const query = typeof body.query === 'string' ? body.query.trim() : ''
          if (!query) {
            return sendJson(res, 400, { ok: false, error: '请输入查询关键词。' })
          }
          if (query.length > MAX_QUERY_LEN) {
            return sendJson(res, 400, { ok: false, error: `查询词过长（上限 ${MAX_QUERY_LEN} 字符）。` })
          }
          let out
          if (mode === 'register') {
            out = await bridge.callToolRaw('lookup_register', { query, lang: defaultLang })
          } else if (mode === 'pin') {
            out = await bridge.callToolRaw('lookup_pin_af', { query })
          } else {
            out = await bridge.callToolRaw('search_manual', { query, limit: 6, lang: defaultLang })
          }
          return sendJson(res, 200, {
            ok: !out.isError,
            error: out.isError ? out.text : undefined,
            text: out.text,
            result: out.structuredContent || null,
            viewerSeq: bridge.viewerSeq,
          })
        }

        return sendJson(res, 404, { ok: false, error: `Unknown route: ${subPath}` })
      } catch (err) {
        const status = Number(err?.status) || 500
        const msg = err?.message ?? String(err)
        if (isRpc) {
          return sendJson(res, status, {
            jsonrpc: '2.0',
            id: null,
            error: { code: -32603, message: msg },
          })
        }
        return sendJson(res, status, { ok: false, error: msg })
      }
    },
  })
}
