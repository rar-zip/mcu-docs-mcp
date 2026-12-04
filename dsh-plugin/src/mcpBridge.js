import { spawn, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const REPO_GIT_URL = 'git+https://github.com/rar-zip/mcu-docs-mcp.git'
export const INSTALL_BACKEND_CMD = `pip install ${REPO_GIT_URL}`

function commandWorks(cmd, args, env) {
  try {
    const res = spawnSync(cmd, args, {
      env,
      stdio: 'ignore',
      timeout: 6000,
      windowsHide: true,
    })
    return res.status === 0
  } catch {
    return false
  }
}

/**
 * Resolve the best available command to launch the local mcu-docs-mcp Python MCP backend.
 * Priority: explicit config > sibling repo Python source > installed binary/module > uvx.
 */
export function resolveBackendCommand(config = {}) {
  const baseEnv = { ...process.env, PYTHONUTF8: '1' }
  const lang = config.language && config.language !== 'auto' ? String(config.language) : ''
  if (lang) baseEnv.MCU_DOCS_LANG = lang

  const extraArgs = []
  if (config.workspace) extraArgs.push('--workspace', String(config.workspace))
  if (config.docsDir) extraArgs.push('--docs-dir', String(config.docsDir))
  if (lang) extraArgs.push('--lang', lang)

  if (config.command) {
    const cfgArgs = Array.isArray(config.args) ? config.args.map(String) : []
    return { command: String(config.command), args: [...cfgArgs, ...extraArgs], env: baseEnv, source: 'config' }
  }

  const pyCandidates = []
  if (config.pythonPath) pyCandidates.push(String(config.pythonPath))
  pyCandidates.push('python', 'python3', 'py')

  // 1. Sibling monorepo source checkout (development / linked install)
  const siblingSrc = path.resolve(PACKAGE_ROOT, '..', 'src')
  if (fs.existsSync(path.join(siblingSrc, 'mcu_docs_mcp', 'mcp_server.py'))) {
    const devEnv = {
      ...baseEnv,
      PYTHONPATH: baseEnv.PYTHONPATH ? `${siblingSrc}${path.delimiter}${baseEnv.PYTHONPATH}` : siblingSrc,
    }
    for (const py of pyCandidates) {
      if (commandWorks(py, ['-c', 'import mcu_docs_mcp'], devEnv)) {
        return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: devEnv, source: 'repo-source' }
      }
    }
  }

  // 2. Globally/venv/user installed mcu-docs-mcp binary or python module
  if (commandWorks('mcu-docs-mcp', ['--help'], baseEnv)) {
    return { command: 'mcu-docs-mcp', args: extraArgs, env: baseEnv, source: 'cli-binary' }
  }
  for (const py of pyCandidates) {
    if (commandWorks(py, ['-c', 'import mcu_docs_mcp'], baseEnv)) {
      return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: baseEnv, source: 'python-module' }
    }
  }

  // 3. Zero-install fallback via uvx
  if (commandWorks('uvx', ['--version'], baseEnv)) {
    const entry = lang === 'zh' ? 'mcu-docs-mcp-zh' : 'mcu-docs-mcp'
    return {
      command: 'uvx',
      args: ['--from', 'git+https://github.com/rar-zip/mcu-docs-mcp', entry, ...extraArgs],
      env: baseEnv,
      source: 'uvx',
    }
  }

  throw new Error(
    `未检测到本机 mcu-docs-mcp Python 引擎。请在终端运行：${INSTALL_BACKEND_CMD}（或安装 uv/uvx），安装完成后无需重启即可直接使用。\n`
    + `Unable to locate mcu-docs-mcp Python backend. Install it with: ${INSTALL_BACKEND_CMD}`
  )
}

export function detectBackend(config = {}) {
  try {
    const resolved = resolveBackendCommand(config)
    return {
      ok: true,
      command: resolved.command,
      args: resolved.args,
      source: resolved.source,
      installCommand: INSTALL_BACKEND_CMD,
    }
  } catch (err) {
    return {
      ok: false,
      error: err?.message ?? String(err),
      installCommand: INSTALL_BACKEND_CMD,
    }
  }
}

/**
 * Pick an installer command (`python -m pip` or `uv tool install`) for automatic background setup.
 */
export function resolveInstallerCommand(config = {}) {
  const env = { ...process.env, PYTHONUTF8: '1', PIP_DISABLE_PIP_VERSION_CHECK: '1' }
  const pyCandidates = []
  if (config.pythonPath) pyCandidates.push(String(config.pythonPath))
  pyCandidates.push('python', 'python3', 'py')

  for (const py of pyCandidates) {
    if (commandWorks(py, ['-m', 'pip', '--version'], env)) {
      return {
        command: py,
        args: ['-m', 'pip', 'install', '--user', REPO_GIT_URL],
        env,
        method: `${py} -m pip`,
      }
    }
  }

  if (commandWorks('uv', ['--version'], env)) {
    return {
      command: 'uv',
      args: ['tool', 'install', '--upgrade', REPO_GIT_URL],
      env,
      method: 'uv tool',
    }
  }

  return null
}

/**
 * Persistent line-delimited JSON-RPC 2.0 stdio bridge to the local mcu-docs-mcp server.
 * Also manages idempotent background auto-installation of the Python engine and tracks
 * the latest viewer_state pushed by agent tool calls or UI clicks.
 */
export class McuMcpBridge {
  constructor(config = {}) {
    this.config = config
    this.proc = null
    this.initialized = false
    this.startingPromise = null
    this.nextId = 1
    this.buffer = ''
    this.pending = new Map()
    this.viewerSeq = 0
    this.latestViewerState = null
    this.cachedViewerHtml = null
    this.lastWorkspace = config.workspace ? String(config.workspace) : undefined

    this.installProc = null
    this.installPromise = null
    this.installState = {
      status: 'idle', // 'idle' | 'installing' | 'installed' | 'failed'
      method: null,
      startedAt: null,
      finishedAt: null,
      error: null,
      logs: [],
    }
  }

  getInstallStatus() {
    return {
      status: this.installState.status,
      method: this.installState.method,
      startedAt: this.installState.startedAt,
      finishedAt: this.installState.finishedAt,
      error: this.installState.error,
      logs: this.installState.logs.slice(-15),
    }
  }

  _pushInstallLog(chunk) {
    const lines = String(chunk || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
    for (const line of lines) {
      this.installState.logs.push(line)
      if (this.installState.logs.length > 30) {
        this.installState.logs.shift()
      }
    }
  }

  /**
   * Idempotent non-blocking background auto-installer for mcu-docs-mcp Python engine.
   * Safe to invoke on plugin activation or via HTTP POST /dsh-mcu-docs/install-backend.
   */
  autoInstallBackend() {
    if (this.installPromise) {
      return this.installPromise
    }
    if (detectBackend(this.config).ok) {
      this.installState = {
        status: 'installed',
        method: 'already-present',
        startedAt: this.installState.startedAt || Date.now(),
        finishedAt: Date.now(),
        error: null,
        logs: ['Python 引擎已就绪，无需重复安装。'],
      }
      return Promise.resolve(this.getInstallStatus())
    }

    const installer = resolveInstallerCommand(this.config)
    if (!installer) {
      this.installState = {
        status: 'failed',
        method: null,
        startedAt: Date.now(),
        finishedAt: Date.now(),
        error: '未在本机 PATH 中检测到 Python (pip) 或 uv。请先安装 Python 3.10+ 或 uv，再点击重试自动安装。',
        logs: [],
      }
      return Promise.resolve(this.getInstallStatus())
    }

    this.installState = {
      status: 'installing',
      method: installer.method,
      startedAt: Date.now(),
      finishedAt: null,
      error: null,
      logs: [`正在自动安装 Python 阅读器与硬件引擎 (${installer.method})...`],
    }

    this.installPromise = new Promise((resolve) => {
      let settled = false
      const finish = (status, error = null) => {
        if (settled) return
        settled = true
        this.installProc = null
        this.installPromise = null
        this.installState.status = status
        this.installState.finishedAt = Date.now()
        this.installState.error = error
        if (status === 'installed') {
          this.cachedViewerHtml = null
        }
        resolve(this.getInstallStatus())
      }

      try {
        const child = spawn(installer.command, installer.args, {
          env: installer.env,
          stdio: ['ignore', 'pipe', 'pipe'],
          windowsHide: true,
        })
        this.installProc = child

        const timeout = setTimeout(() => {
          try { child.kill() } catch {}
          finish('failed', '自动安装超时（超过 5 分钟），请检查网络或代理后重试。')
        }, 300_000)

        child.stdout.setEncoding('utf8')
        child.stdout.on('data', (d) => this._pushInstallLog(d))
        child.stderr.setEncoding('utf8')
        child.stderr.on('data', (d) => this._pushInstallLog(d))

        child.on('error', (err) => {
          clearTimeout(timeout)
          finish('failed', err?.message ?? String(err))
        })

        child.on('exit', (code) => {
          clearTimeout(timeout)
          if (code === 0 && detectBackend(this.config).ok) {
            this._pushInstallLog('mcu-docs-mcp Python 引擎自动安装完成。')
            finish('installed', null)
          } else {
            const tail = this.installState.logs.slice(-4).join('\n')
            finish('failed', `自动安装失败 (exit=${code})${tail ? `\n${tail}` : ''}`)
          }
        })
      } catch (err) {
        finish('failed', err?.message ?? String(err))
      }
    })

    return this.installPromise
  }

  recordViewerState(viewerState) {
    if (viewerState && typeof viewerState === 'object') {
      this.viewerSeq += 1
      this.latestViewerState = viewerState
    }
    return this.viewerSeq
  }

  getViewerUpdate(since = 0) {
    const n = Number(since) || 0
    if (this.viewerSeq > n && this.latestViewerState) {
      return { seq: this.viewerSeq, viewer_state: this.latestViewerState }
    }
    return { seq: this.viewerSeq, viewer_state: null }
  }

  async ensureStarted(workspaceOverride) {
    if (workspaceOverride) {
      this.lastWorkspace = String(workspaceOverride)
    }
    if (this.proc && !this.proc.killed && this.initialized) {
      return
    }
    if (this.installPromise) {
      await this.installPromise
    }
    if (this.startingPromise) {
      return this.startingPromise
    }
    this.startingPromise = this._start(workspaceOverride || this.lastWorkspace).finally(() => {
      this.startingPromise = null
    })
    return this.startingPromise
  }

  async _start(workspaceOverride) {
    const effectiveConfig = {
      ...this.config,
      workspace: this.config.workspace || workspaceOverride || undefined,
    }
    const { command, args, env } = resolveBackendCommand(effectiveConfig)
    const child = spawn(command, args, {
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    })
    this.proc = child
    this.buffer = ''
    this.initialized = false

    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk) => this._onStdout(chunk))

    child.stderr.setEncoding('utf8')
    child.stderr.on('data', () => {
      // Drain stderr so subprocess pipe never blocks
    })

    child.on('exit', (code) => {
      const err = new Error(`mcu-docs-mcp 后端进程意外退出 (code=${code})`)
      for (const [id, req] of this.pending.entries()) {
        clearTimeout(req.timer)
        if (req.abortCleanup) req.abortCleanup()
        req.reject(err)
        this.pending.delete(id)
      }
      this.proc = null
      this.initialized = false
    })

    const initResp = await this._sendRaw('initialize', { protocolVersion: '2025-03-26' }, 30_000)
    if (initResp.error) {
      throw new Error(`mcu-docs-mcp 初始化失败: ${initResp.error.message}`)
    }
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n')
    this.initialized = true
  }

  _onStdout(chunk) {
    this.buffer += chunk
    let nl = this.buffer.indexOf('\n')
    while (nl !== -1) {
      const line = this.buffer.slice(0, nl).trim()
      this.buffer = this.buffer.slice(nl + 1)
      if (line) {
        try {
          const msg = JSON.parse(line)
          if (typeof msg.id === 'number' && this.pending.has(msg.id)) {
            const req = this.pending.get(msg.id)
            clearTimeout(req.timer)
            if (req.abortCleanup) req.abortCleanup()
            this.pending.delete(msg.id)
            req.resolve(msg)
          }
        } catch {
          // Ignore malformed lines
        }
      }
      nl = this.buffer.indexOf('\n')
    }
  }

  _sendRaw(method, params, timeoutMs, signal) {
    if (!this.proc || this.proc.killed) {
      return Promise.reject(new Error('mcu-docs-mcp 后端未运行。'))
    }
    if (signal && signal.aborted) {
      return Promise.reject(new Error('请求已取消 (aborted)'))
    }
    const id = this.nextId++
    const line = JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n'
    const ms = timeoutMs || Number(this.config.timeoutMs) || 90_000

    return new Promise((resolve, reject) => {
      let abortCleanup = null
      const timer = setTimeout(() => {
        if (abortCleanup) abortCleanup()
        this.pending.delete(id)
        reject(new Error(`mcu-docs-mcp '${method}' 超时 (${ms}ms)`))
      }, ms)

      if (signal && typeof signal.addEventListener === 'function') {
        const onAbort = () => {
          clearTimeout(timer)
          this.pending.delete(id)
          reject(new Error(`mcu-docs-mcp '${method}' 已取消`))
        }
        signal.addEventListener('abort', onAbort, { once: true })
        abortCleanup = () => signal.removeEventListener('abort', onAbort)
      }

      this.pending.set(id, { resolve, reject, timer, abortCleanup })
      this.proc.stdin.write(line, 'utf8', (err) => {
        if (err) {
          clearTimeout(timer)
          if (abortCleanup) abortCleanup()
          this.pending.delete(id)
          reject(err)
        }
      })
    })
  }

  async callToolRaw(toolName, args = {}, workspaceOverride, signal) {
    await this.ensureStarted(workspaceOverride)
    const resp = await this._sendRaw('tools/call', { name: toolName, arguments: args }, undefined, signal)
    if (resp.error) {
      throw new Error(resp.error.message || 'MCP error')
    }
    const result = resp.result || {}
    const structured = result.structuredContent
    if (structured && typeof structured === 'object' && structured.viewer_state) {
      this.recordViewerState(structured.viewer_state)
    }
    const parts = Array.isArray(result.content)
      ? result.content.filter((c) => c && c.type === 'text' && c.text).map((c) => c.text)
      : []
    const text = parts.join('\n').trim() || JSON.stringify(structured ?? result, null, 2)
    return { text, structuredContent: structured, isError: Boolean(result.isError), raw: resp }
  }

  async callTool(toolName, args = {}, workspaceOverride, signal) {
    const out = await this.callToolRaw(toolName, args, workspaceOverride, signal)
    if (out.isError) {
      throw new Error(out.text)
    }
    return out.text
  }

  async readViewerHtml(workspaceOverride) {
    if (this.cachedViewerHtml) return this.cachedViewerHtml
    await this.ensureStarted(workspaceOverride)
    let resp = await this._sendRaw('resources/read', { uri: 'ui://mcu-docs/viewer.html' }, 30_000)
    if (resp.error) {
      // Fallback: dynamically discover viewer resource URI via resources/list
      const listed = await this._sendRaw('resources/list', {}, 15_000)
      const resources = listed && listed.result && Array.isArray(listed.result.resources) ? listed.result.resources : []
      const match = resources.find((r) => r && typeof r.uri === 'string' && r.uri.endsWith('viewer.html'))
      if (match) {
        resp = await this._sendRaw('resources/read', { uri: match.uri }, 30_000)
      }
    }
    if (resp.error) {
      throw new Error(resp.error.message || 'Failed to read viewer.html resource')
    }
    const contents = resp.result && Array.isArray(resp.result.contents) ? resp.result.contents : []
    const html = contents[0] && typeof contents[0].text === 'string' ? contents[0].text : ''
    if (!html) {
      throw new Error('viewer.html resource is empty')
    }
    this.cachedViewerHtml = html
    return html
  }

  dispose() {
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer)
      if (req.abortCleanup) req.abortCleanup()
      req.reject(new Error('dsh-mcu-docs 插件已卸载'))
      this.pending.delete(id)
    }
    if (this.installProc && !this.installProc.killed) {
      try { this.installProc.kill() } catch {}
    }
    this.installProc = null
    if (this.proc && !this.proc.killed) {
      try { this.proc.kill() } catch {}
    }
    this.proc = null
    this.initialized = false
    this.cachedViewerHtml = null
  }
}
