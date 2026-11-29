import { spawn, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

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
 * Priority: explicit config > sibling repo Python source > installed python module > mcu-docs-mcp binary > uvx.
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
    return { command: String(config.command), args: [...cfgArgs, ...extraArgs], env: baseEnv }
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
        return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: devEnv }
      }
    }
  }

  // 2. Globally/venv installed mcu-docs-mcp binary or python module
  if (commandWorks('mcu-docs-mcp', ['--help'], baseEnv)) {
    return { command: 'mcu-docs-mcp', args: extraArgs, env: baseEnv }
  }
  for (const py of pyCandidates) {
    if (commandWorks(py, ['-c', 'import mcu_docs_mcp'], baseEnv)) {
      return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: baseEnv }
    }
  }

  // 3. Zero-install fallback via uvx
  if (commandWorks('uvx', ['--version'], baseEnv)) {
    const entry = lang === 'zh' ? 'mcu-docs-mcp-zh' : 'mcu-docs-mcp'
    return {
      command: 'uvx',
      args: ['--from', 'git+https://github.com/rar-zip/mcu-docs-mcp', entry, ...extraArgs],
      env: baseEnv,
    }
  }

  throw new Error(
    'Unable to locate mcu-docs-mcp Python backend. Install it with: pip install git+https://github.com/rar-zip/mcu-docs-mcp.git (or install uv/uvx).'
  )
}

/**
 * Persistent line-delimited JSON-RPC 2.0 stdio bridge to the local mcu-docs-mcp server.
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
  }

  async ensureStarted(workspaceOverride) {
    if (this.proc && !this.proc.killed && this.initialized) {
      return
    }
    if (this.startingPromise) {
      return this.startingPromise
    }
    this.startingPromise = this._start(workspaceOverride).finally(() => {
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
      // Keep stderr drained so subprocess pipe never blocks
    })

    child.on('exit', (code) => {
      const err = new Error(`mcu-docs-mcp backend exited unexpectedly (code=${code})`)
      for (const [id, req] of this.pending.entries()) {
        clearTimeout(req.timer)
        req.reject(err)
        this.pending.delete(id)
      }
      this.proc = null
      this.initialized = false
    })

    const initResp = await this._sendRaw('initialize', { protocolVersion: '2025-03-26' }, 30_000)
    if (initResp.error) {
      throw new Error(`mcu-docs-mcp initialize failed: ${initResp.error.message}`)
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

  _sendRaw(method, params, timeoutMs) {
    if (!this.proc || this.proc.killed) {
      return Promise.reject(new Error('mcu-docs-mcp backend is not running.'))
    }
    const id = this.nextId++
    const line = JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n'
    const ms = timeoutMs || Number(this.config.timeoutMs) || 90_000

    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id)
        reject(new Error(`mcu-docs-mcp '${method}' timed out after ${ms}ms`))
      }, ms)
      this.pending.set(id, { resolve, reject, timer })
      this.proc.stdin.write(line, 'utf8', (err) => {
        if (err) {
          clearTimeout(timer)
          this.pending.delete(id)
          reject(err)
        }
      })
    })
  }

  async callTool(toolName, args = {}, workspaceOverride) {
    await this.ensureStarted(workspaceOverride)
    const resp = await this._sendRaw('tools/call', { name: toolName, arguments: args })
    if (resp.error) {
      throw new Error(resp.error.message || 'MCP error')
    }
    const result = resp.result || {}
    const parts = Array.isArray(result.content)
      ? result.content.filter((c) => c && c.type === 'text' && c.text).map((c) => c.text)
      : []
    const text = parts.join('\n').trim() || JSON.stringify(result.structuredContent ?? result, null, 2)
    if (result.isError) {
      throw new Error(text)
    }
    return text
  }

  dispose() {
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer)
      req.reject(new Error('dsh-mcu-docs plugin disposed'))
      this.pending.delete(id)
    }
    if (this.proc && !this.proc.killed) {
      this.proc.kill()
    }
    this.proc = null
    this.initialized = false
  }
}
