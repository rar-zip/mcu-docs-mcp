import { spawn, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const PYPI_PACKAGE_NAME = 'mcu-docs-mcp'
export const REPO_GIT_URL = 'git+https://github.com/rar-zip/mcu-docs-mcp.git'
export const INSTALL_BACKEND_CMD = `pip install -U ${PYPI_PACKAGE_NAME}`
const GITHUB_LATEST_RELEASE_WEB = 'https://github.com/rar-zip/mcu-docs-mcp/releases/latest'
const GITHUB_RAW_PACKAGE_JSON = 'https://raw.githubusercontent.com/rar-zip/mcu-docs-mcp/main/dsh-plugin/package.json'
const PYPI_PACKAGE_JSON = 'https://pypi.org/pypi/mcu-docs-mcp/json'
const GITHUB_LATEST_RELEASE_API = 'https://api.github.com/repos/rar-zip/mcu-docs-mcp/releases/latest'
const UPDATE_CHECK_TTL_MS = 24 * 60 * 60 * 1000 // 24 hours
const UPDATE_ERROR_TTL_MS = 30 * 1000 // 30s short cooldown on transient errors

export function parseTagFromReleaseUrl(urlStr) {
  const m = String(urlStr || '').match(/\/releases\/tag\/(v?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(?:[/?#]|$)/i)
  return m ? m[1] : null
}

export function compareSemver(a, b) {
  const pa = String(a || '').replace(/^v/i, '').split(/[-+]/)[0].split('.').map((x) => parseInt(x, 10) || 0)
  const pb = String(b || '').replace(/^v/i, '').split(/[-+]/)[0].split('.').map((x) => parseInt(x, 10) || 0)
  for (let i = 0; i < Math.max(pa.length, pb.length, 3); i++) {
    const va = pa[i] || 0
    const vb = pb[i] || 0
    if (va !== vb) return va > vb ? 1 : -1
  }
  return 0
}

export function isSameMajorUpdate(currentVersion, latestVersion) {
  if (!currentVersion || !latestVersion) return false
  if (compareSemver(latestVersion, currentVersion) <= 0) return false
  const curMajor = parseInt(String(currentVersion).replace(/^v/i, '').split('.')[0], 10)
  const latMajor = parseInt(String(latestVersion).replace(/^v/i, '').split('.')[0], 10)
  return Number.isFinite(curMajor) && Number.isFinite(latMajor) && curMajor === latMajor
}

export function buildSpawnSpec(cmd, args = []) {
  const isWinBatch = process.platform === 'win32' && /\.(cmd|bat)$/i.test(String(cmd || '').trim())
  if (!isWinBatch) {
    return { command: cmd, args: [...args], windowsVerbatimArguments: false }
  }
  const quote = (a) => {
    const s = String(a)
    if (!s) return '""'
    if (/^[A-Za-z0-9_./:@\\=-]+$/.test(s)) return s
    return `"${s.replace(/"/g, '""')}"`
  }
  const line = [quote(cmd), ...args.map(quote)].join(' ')
  return {
    command: process.env.ComSpec || 'cmd.exe',
    args: ['/d', '/s', '/c', `"${line}"`],
    windowsVerbatimArguments: true,
  }
}

export function killChildProcess(child, { sync = false } = {}) {
  if (!child) return
  const pid = Number(child.pid)
  try {
    child.kill('SIGTERM')
  } catch {}
  try {
    child.kill('SIGKILL')
  } catch {}
  if (process.platform === 'win32' && Number.isInteger(pid) && pid > 0) {
    try {
      if (sync) {
        spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], {
          stdio: 'ignore',
          timeout: 3000,
          windowsHide: true,
        })
      } else {
        const killer = spawn('taskkill', ['/PID', String(pid), '/T', '/F'], {
          stdio: 'ignore',
          windowsHide: true,
          detached: true,
        })
        killer.on('error', () => {})
        killer.unref()
      }
    } catch {}
  }
}

function commandWorks(cmd, args, env) {
  try {
    const spec = buildSpawnSpec(cmd, args)
    const res = spawnSync(spec.command, spec.args, {
      env,
      stdio: 'ignore',
      timeout: 6000,
      windowsHide: true,
      windowsVerbatimArguments: spec.windowsVerbatimArguments,
    })
    return res.status === 0
  } catch {
    return false
  }
}

function commandWorksAsync(cmd, args, env, timeoutMs = 6000) {
  return new Promise((resolve) => {
    let settled = false
    const finish = (ok) => {
      if (settled) return
      settled = true
      resolve(ok)
    }
    try {
      const spec = buildSpawnSpec(cmd, args)
      const child = spawn(spec.command, spec.args, {
        env,
        stdio: 'ignore',
        windowsHide: true,
        windowsVerbatimArguments: spec.windowsVerbatimArguments,
      })
      const timer = setTimeout(() => {
        killChildProcess(child)
        finish(false)
      }, timeoutMs)
      child.on('error', () => {
        clearTimeout(timer)
        finish(false)
      })
      child.on('exit', (code) => {
        clearTimeout(timer)
        finish(code === 0)
      })
    } catch {
      finish(false)
    }
  })
}

export function proxyEnvForPackageManager(baseEnv = process.env) {
  const env = { ...baseEnv }
  const keys = Object.keys(env)
  const pick = (...names) => {
    for (const n of names) {
      const k = keys.find((x) => x.toLowerCase() === n.toLowerCase())
      if (k && String(env[k] || '').trim()) return String(env[k]).trim()
    }
    return ''
  }
  const has = (name) => keys.some((k) => k.toLowerCase() === name.toLowerCase() && String(env[k] || '').trim() !== '')
  const httpsProxy = pick('https_proxy', 'HTTPS_PROXY', 'http_proxy', 'HTTP_PROXY')
  const httpProxy = pick('http_proxy', 'HTTP_PROXY') || httpsProxy
  const noProxy = pick('no_proxy', 'NO_PROXY')
  if (httpsProxy && !has('npm_config_https_proxy')) env.npm_config_https_proxy = httpsProxy
  if (httpProxy && !has('npm_config_proxy')) env.npm_config_proxy = httpProxy
  if (noProxy && !has('npm_config_noproxy')) env.npm_config_noproxy = noProxy
  return env
}

export function findDshProfileDir(hostCtx = null, packageRoot = PACKAGE_ROOT) {
  try {
    const profileCtx = hostCtx && typeof hostCtx.get === 'function' ? hostCtx.get('profileContext') : null
    if (profileCtx && typeof profileCtx.dir === 'string' && profileCtx.dir.trim() && fs.existsSync(profileCtx.dir.trim())) {
      return path.resolve(profileCtx.dir.trim())
    }
  } catch {}
  try {
    const parent = path.dirname(packageRoot)
    if (path.basename(parent).toLowerCase() === 'node_modules') {
      const cand = path.dirname(parent)
      const pkgPath = path.join(cand, 'package.json')
      if (fs.existsSync(pkgPath)) {
        const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'))
        const deps = { ...(pkg?.dependencies || {}), ...(pkg?.optionalDependencies || {}) }
        if ('dsh-mcu-docs' in deps) {
          return cand
        }
      }
    }
  } catch {}
  return null
}

export function readInstalledDshPluginVersion(profileDir, packageRoot = PACKAGE_ROOT) {
  const candidates = []
  if (profileDir) {
    candidates.push(path.join(profileDir, 'node_modules', 'dsh-mcu-docs', 'package.json'))
  }
  candidates.push(path.join(packageRoot, 'package.json'))
  for (const p of candidates) {
    try {
      if (fs.existsSync(p)) {
        const pkg = JSON.parse(fs.readFileSync(p, 'utf8'))
        if (typeof pkg?.version === 'string' && pkg.version.trim()) {
          return pkg.version.trim()
        }
      }
    } catch {}
  }
  return null
}

export function resolveDshPluginUpdater(hostCtx = null, baseEnv = process.env, packageRoot = PACKAGE_ROOT) {
  const env = proxyEnvForPackageManager(baseEnv)
  const profileDir = findDshProfileDir(hostCtx, packageRoot)

  // Tier 1: Official DSH Desktop host-published package manager (bundled pnpm in profileContext)
  try {
    const profileCtx = hostCtx && typeof hostCtx.get === 'function' ? hostCtx.get('profileContext') : null
    const pm = profileCtx && profileCtx.packageManager
    if (profileDir && pm && typeof pm.command === 'string' && pm.command.trim() && Array.isArray(pm.args)) {
      const pmEnv = { ...env }
      if (pm.env && typeof pm.env === 'object') {
        for (const [k, v] of Object.entries(pm.env)) {
          if (typeof v === 'string') pmEnv[k] = v
        }
      }
      return {
        kind: 'host-pnpm',
        command: pm.command.trim(),
        buildArgs: (spec) => [...pm.args.map(String), 'add', spec],
        cwd: profileDir,
        env: pmEnv,
        profileDir,
      }
    }
  } catch {}

  // Tier 2: Direct pnpm on PATH (or alongside node executable) inside the active DSH profile directory
  if (profileDir) {
    const isWin = process.platform === 'win32'
    const pnpmBins = isWin ? ['pnpm.cmd', 'pnpm'] : ['pnpm']
    for (const bin of pnpmBins) {
      if (commandWorks(bin, ['--version'], env)) {
        return {
          kind: 'pnpm',
          command: bin,
          buildArgs: (spec) => ['add', spec],
          cwd: profileDir,
          env,
          profileDir,
        }
      }
    }
    // Tier 3: npm fallback if profile is not pnpm-locked
    if (!fs.existsSync(path.join(profileDir, 'pnpm-lock.yaml'))) {
      const npmBins = isWin ? ['npm.cmd', 'npm'] : ['npm']
      for (const bin of npmBins) {
        if (commandWorks(bin, ['--version'], env)) {
          return {
            kind: 'npm',
            command: bin,
            buildArgs: (spec) => ['install', '--no-audit', '--no-fund', spec],
            cwd: profileDir,
            env,
            profileDir,
          }
        }
      }
    }
  }

  // Tier 4: Standalone dsh CLI fallback (for CLI / web profiles where dsh is on PATH)
  const dshBins = process.platform === 'win32' ? ['dsh.cmd', 'dsh'] : ['dsh']
  for (const bin of dshBins) {
    if (commandWorks(bin, ['--version'], env)) {
      return {
        kind: 'dsh-cli',
        command: bin,
        buildArgs: (spec) => ['plugin', 'add', spec],
        cwd: profileDir || undefined,
        env,
        profileDir,
      }
    }
  }

  return null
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

  // 2. Installed Python module (preferred over stale global cli-binary so pip --user upgrades always take effect)
  for (const py of pyCandidates) {
    if (commandWorks(py, ['-c', 'import mcu_docs_mcp'], baseEnv)) {
      return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: baseEnv, source: 'python-module' }
    }
  }
  if (commandWorks('mcu-docs-mcp', ['--help'], baseEnv)) {
    return { command: 'mcu-docs-mcp', args: extraArgs, env: baseEnv, source: 'cli-binary' }
  }

  // 3. Zero-install fallback via uvx (PyPI package)
  if (commandWorks('uvx', ['--version'], baseEnv)) {
    const entry = lang === 'zh' ? 'mcu-docs-mcp-zh' : 'mcu-docs-mcp'
    return {
      command: 'uvx',
      args: [entry, ...extraArgs],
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

export async function resolveBackendCommandAsync(config = {}) {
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

  const siblingSrc = path.resolve(PACKAGE_ROOT, '..', 'src')
  if (fs.existsSync(path.join(siblingSrc, 'mcu_docs_mcp', 'mcp_server.py'))) {
    const devEnv = {
      ...baseEnv,
      PYTHONPATH: baseEnv.PYTHONPATH ? `${siblingSrc}${path.delimiter}${baseEnv.PYTHONPATH}` : siblingSrc,
    }
    for (const py of pyCandidates) {
      if (await commandWorksAsync(py, ['-c', 'import mcu_docs_mcp'], devEnv)) {
        return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: devEnv, source: 'repo-source' }
      }
    }
  }

  for (const py of pyCandidates) {
    if (await commandWorksAsync(py, ['-c', 'import mcu_docs_mcp'], baseEnv)) {
      return { command: py, args: ['-m', 'mcu_docs_mcp.mcp_server', ...extraArgs], env: baseEnv, source: 'python-module' }
    }
  }
  if (await commandWorksAsync('mcu-docs-mcp', ['--help'], baseEnv)) {
    return { command: 'mcu-docs-mcp', args: extraArgs, env: baseEnv, source: 'cli-binary' }
  }

  if (await commandWorksAsync('uvx', ['--version'], baseEnv)) {
    const entry = lang === 'zh' ? 'mcu-docs-mcp-zh' : 'mcu-docs-mcp'
    return {
      command: 'uvx',
      args: [entry, ...extraArgs],
      env: baseEnv,
      source: 'uvx',
    }
  }

  throw new Error(
    `未检测到本机 mcu-docs-mcp Python 引擎。请在终端运行：${INSTALL_BACKEND_CMD}（或安装 uv/uvx），安装完成后无需重启即可直接使用。\n`
    + `Unable to locate mcu-docs-mcp Python backend. Install it with: ${INSTALL_BACKEND_CMD}`
  )
}

export async function detectBackendAsync(config = {}) {
  try {
    const resolved = await resolveBackendCommandAsync(config)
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
        args: ['-m', 'pip', 'install', '--upgrade', '--user', PYPI_PACKAGE_NAME],
        env,
        method: `${py} -m pip`,
      }
    }
  }

  if (commandWorks('uv', ['--version'], env)) {
    return {
      command: 'uv',
      args: ['tool', 'install', '--upgrade', PYPI_PACKAGE_NAME],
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
  constructor(config = {}, hostCtx = null) {
    this.config = config
    this.hostCtx = hostCtx
    this.proc = null
    this.initialized = false
    this.startingPromise = null
    this.nextId = 1
    this.buffer = ''
    this.lastStderr = ''
    this.pending = new Map()
    this.viewerSeq = 0
    this.latestViewerState = null
    this.cachedViewerHtml = null
    this.lastWorkspace = config.workspace ? String(config.workspace) : undefined
    this._backendCache = null
    this._backendCacheAt = 0
    this._backendDetectPromise = null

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

    this.updateCache = null
    this.updateCheckPromise = null
    this.silentUpdateTimer = null
    this.updateProc = null
    this.updatePromise = null
    this.updateState = {
      status: 'idle', // 'idle' | 'updating' | 'updated' | 'failed'
      silent: false,
      targetVersion: null,
      startedAt: null,
      finishedAt: null,
      error: null,
      pluginUpdated: false,
      needsRestart: false,
      logs: [],
    }
  }

  invalidateBackendCache() {
    this._backendCache = null
    this._backendCacheAt = 0
  }

  async detectBackendCached({ force = false, ttlMs = 60_000 } = {}) {
    if (!force && this._backendCache && (Date.now() - this._backendCacheAt) < ttlMs) {
      return this._backendCache
    }
    if (this._backendDetectPromise) {
      return this._backendDetectPromise
    }
    this._backendDetectPromise = detectBackendAsync(this.config)
      .then((res) => {
        this._backendCache = res
        this._backendCacheAt = Date.now()
        return res
      })
      .finally(() => {
        this._backendDetectPromise = null
      })
    return this._backendDetectPromise
  }

  getUpdateStatus() {
    return {
      status: this.updateState.status,
      silent: Boolean(this.updateState.silent),
      targetVersion: this.updateState.targetVersion,
      startedAt: this.updateState.startedAt,
      finishedAt: this.updateState.finishedAt,
      error: this.updateState.error,
      pluginUpdated: this.updateState.pluginUpdated,
      needsRestart: this.updateState.needsRestart,
      logs: this.updateState.logs.slice(-20),
    }
  }

  _pushUpdateLog(chunk) {
    const lines = String(chunk || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
    for (const line of lines) {
      this.updateState.logs.push(line)
      if (this.updateState.logs.length > 40) {
        this.updateState.logs.shift()
      }
    }
  }

  getCachedUpdateInfo(currentPluginVersion) {
    if (!this.updateCache) {
      return {
        checked: false,
        currentVersion: currentPluginVersion,
        latestVersion: null,
        hasUpdate: false,
        releaseUrl: 'https://github.com/rar-zip/mcu-docs-mcp/releases',
        dshTgzUrl: null,
        updateCommand: null,
        checkedAt: null,
        error: null,
      }
    }
    const latest = this.updateCache.latestVersion
    const alreadyLanded = this.updateState.status === 'updated' && Boolean(this.updateState.pluginUpdated)
    return {
      ...this.updateCache,
      currentVersion: currentPluginVersion,
      hasUpdate: alreadyLanded ? false : Boolean(latest && compareSemver(latest, currentPluginVersion) > 0),
    }
  }

  async _fetchLatestReleaseMeta(currentPluginVersion) {
    const ua = `dsh-mcu-docs/${currentPluginVersion}`
    const errors = []

    const fetchWithTimeout = async (url, opts = {}, timeoutMs = 8000) => {
      const ctrl = new AbortController()
      const timer = setTimeout(() => ctrl.abort(), timeoutMs)
      try {
        return await fetch(url, { ...opts, signal: ctrl.signal })
      } finally {
        clearTimeout(timer)
      }
    }

    // Tier 1 (Primary, zero API rate limit): followless HEAD/GET to github.com/.../releases/latest
    try {
      const resp = await fetchWithTimeout(GITHUB_LATEST_RELEASE_WEB, {
        method: 'HEAD',
        redirect: 'manual',
        headers: { 'User-Agent': ua },
      })
      const loc = resp.headers?.get('location') || resp.url || ''
      const tagName = parseTagFromReleaseUrl(loc)
      if (tagName) {
        const latestVersion = tagName.replace(/^v/i, '')
        return {
          tagName,
          latestVersion,
          releaseName: tagName,
          releaseUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/tag/${tagName}`,
          dshTgzUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/download/${tagName}/dsh-mcu-docs-${latestVersion}.tgz`,
          publishedAt: null,
        }
      }
      errors.push(`Web redirect HTTP ${resp.status}`)
    } catch (err) {
      errors.push(`Web redirect: ${err?.message ?? String(err)}`)
    }

    // Tier 2 (Fallback, zero API rate limit): raw.githubusercontent.com/.../dsh-plugin/package.json
    try {
      const resp = await fetchWithTimeout(GITHUB_RAW_PACKAGE_JSON, {
        headers: { Accept: 'application/json', 'User-Agent': ua },
      })
      if (resp.ok) {
        const pkg = await resp.json()
        const latestVersion = String(pkg?.version || '').trim().replace(/^v/i, '')
        if (/^\d+\.\d+\.\d+/.test(latestVersion)) {
          const tagName = `v${latestVersion}`
          return {
            tagName,
            latestVersion,
            releaseName: tagName,
            releaseUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/tag/${tagName}`,
            dshTgzUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/download/${tagName}/dsh-mcu-docs-${latestVersion}.tgz`,
            publishedAt: null,
          }
        }
      }
      errors.push(`Raw manifest HTTP ${resp.status}`)
    } catch (err) {
      errors.push(`Raw manifest: ${err?.message ?? String(err)}`)
    }

    // Tier 3 (Fast China-friendly zero-rate-limit fallback): PyPI package JSON
    try {
      const resp = await fetchWithTimeout(PYPI_PACKAGE_JSON, {
        headers: { Accept: 'application/json', 'User-Agent': ua },
      })
      if (resp.ok) {
        const meta = await resp.json()
        const latestVersion = String(meta?.info?.version || '').trim().replace(/^v/i, '')
        if (/^\d+\.\d+\.\d+/.test(latestVersion)) {
          const tagName = `v${latestVersion}`
          return {
            tagName,
            latestVersion,
            releaseName: tagName,
            releaseUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/tag/${tagName}`,
            dshTgzUrl: `https://github.com/rar-zip/mcu-docs-mcp/releases/download/${tagName}/dsh-mcu-docs-${latestVersion}.tgz`,
            publishedAt: null,
          }
        }
      }
      errors.push(`PyPI HTTP ${resp.status}`)
    } catch (err) {
      errors.push(`PyPI: ${err?.message ?? String(err)}`)
    }

    // Tier 4 (Optional API fallback; uses GITHUB_TOKEN/GH_TOKEN if configured)
    try {
      const apiHeaders = {
        Accept: 'application/vnd.github+json',
        'User-Agent': ua,
      }
      const token = (process.env.GITHUB_TOKEN || process.env.GH_TOKEN || '').trim()
      if (token) {
        apiHeaders.Authorization = `Bearer ${token}`
      }
      const resp = await fetchWithTimeout(GITHUB_LATEST_RELEASE_API, { headers: apiHeaders })
      if (!resp.ok) {
        throw new Error(`GitHub API HTTP ${resp.status}`)
      }
      const rel = await resp.json()
      const tagName = String(rel.tag_name || '').trim()
      const latestVersion = tagName.replace(/^v/i, '')
      const assets = Array.isArray(rel.assets) ? rel.assets : []
      const tgzAsset = assets.find(
        (a) => a && typeof a.name === 'string' && a.name.startsWith('dsh-mcu-docs-') && a.name.endsWith('.tgz'),
      )
      const dshTgzUrl = tgzAsset?.browser_download_url
        || (latestVersion ? `https://github.com/rar-zip/mcu-docs-mcp/releases/download/v${latestVersion}/dsh-mcu-docs-${latestVersion}.tgz` : null)
      return {
        tagName,
        latestVersion,
        releaseName: String(rel.name || tagName),
        releaseUrl: String(rel.html_url || 'https://github.com/rar-zip/mcu-docs-mcp/releases'),
        dshTgzUrl,
        publishedAt: rel.published_at || null,
      }
    } catch (err) {
      errors.push(err?.message ?? String(err))
    }

    throw new Error(errors.join(' | '))
  }

  async checkForUpdates(currentPluginVersion, { force = false } = {}) {
    if (!force && this.updateCache) {
      const ttl = this.updateCache.error ? UPDATE_ERROR_TTL_MS : UPDATE_CHECK_TTL_MS
      if ((Date.now() - this.updateCache.checkedAt) < ttl) {
        return this.getCachedUpdateInfo(currentPluginVersion)
      }
    }
    if (this.updateCheckPromise) {
      return this.updateCheckPromise
    }
    this.updateCheckPromise = (async () => {
      try {
        const meta = await this._fetchLatestReleaseMeta(currentPluginVersion)
        this.updateCache = {
          checked: true,
          latestVersion: meta.latestVersion,
          tagName: meta.tagName,
          releaseName: meta.releaseName,
          releaseUrl: meta.releaseUrl,
          dshTgzUrl: meta.dshTgzUrl,
          updateCommand: meta.dshTgzUrl ? `dsh plugin add ${meta.dshTgzUrl}` : null,
          publishedAt: meta.publishedAt,
          checkedAt: Date.now(),
          error: null,
        }
      } catch (err) {
        const prev = this.updateCache
        this.updateCache = {
          checked: true,
          latestVersion: prev?.latestVersion || null,
          tagName: prev?.tagName || null,
          releaseName: prev?.releaseName || null,
          releaseUrl: prev?.releaseUrl || 'https://github.com/rar-zip/mcu-docs-mcp/releases',
          dshTgzUrl: prev?.dshTgzUrl || null,
          updateCommand: prev?.updateCommand || null,
          publishedAt: prev?.publishedAt || null,
          checkedAt: Date.now(),
          error: err?.message ?? String(err),
        }
      } finally {
        this.updateCheckPromise = null
      }
      return this.getCachedUpdateInfo(currentPluginVersion)
    })()
    return this.updateCheckPromise
  }

  _runSpawnStep(cmd, args, env, timeoutMs = 240_000, cwd = undefined) {
    return new Promise((resolve) => {
      let settled = false
      let combinedOut = ''
      const appendOut = (chunk) => {
        const s = String(chunk || '')
        combinedOut = (combinedOut + s).slice(-12_000)
        this._pushUpdateLog(s)
      }
      const done = (ok, code, errMsg = null) => {
        if (settled) return
        settled = true
        this.updateProc = null
        resolve({ ok, code, error: errMsg, output: combinedOut })
      }
      try {
        const spec = buildSpawnSpec(cmd, args)
        const spawnOpts = {
          env,
          stdio: ['ignore', 'pipe', 'pipe'],
          windowsHide: true,
          windowsVerbatimArguments: spec.windowsVerbatimArguments,
        }
        if (cwd) spawnOpts.cwd = cwd
        const child = spawn(spec.command, spec.args, spawnOpts)
        this.updateProc = child
        const timer = setTimeout(() => {
          killChildProcess(child)
          done(false, -1, '命令执行超时')
        }, timeoutMs)
        child.stdout.setEncoding('utf8')
        child.stderr.setEncoding('utf8')
        child.stdout.on('data', appendOut)
        child.stderr.on('data', appendOut)
        child.on('error', (e) => {
          clearTimeout(timer)
          done(false, -1, e?.message ?? String(e))
        })
        child.on('exit', (code) => {
          clearTimeout(timer)
          done(code === 0, code ?? -1, code === 0 ? null : `退出码 ${code}`)
        })
      } catch (e) {
        done(false, -1, e?.message ?? String(e))
      }
    })
  }

  /**
   * Non-blocking background silent updater (enabled by default; disable via config.autoSilentUpdate = false).
   * Delays check by `delayMs` (default 5s), reuses the 6h zero-rate-limit update cache, and silently
   * upgrades same-major patch/minor releases while the bridge is idle. Offline/network errors never pop alerts.
   */
  scheduleSilentUpdate(currentPluginVersion, { delayMs = 5000 } = {}) {
    if (this.config.autoSilentUpdate === false) return false
    if (this.silentUpdateTimer) {
      clearTimeout(this.silentUpdateTimer)
      this.silentUpdateTimer = null
    }
    const timer = setTimeout(() => {
      this.silentUpdateTimer = null
      void this.maybeRunSilentUpdate(currentPluginVersion)
    }, Math.max(0, Number(delayMs) || 0))
    if (typeof timer.unref === 'function') timer.unref()
    this.silentUpdateTimer = timer
    return true
  }

  async maybeRunSilentUpdate(currentPluginVersion) {
    if (this.config.autoSilentUpdate === false) {
      return { triggered: false, reason: 'disabled' }
    }
    if (this.updatePromise || this.installState.status === 'installing' || this.pending.size > 0) {
      return { triggered: false, reason: 'busy' }
    }
    try {
      const info = await this.checkForUpdates(currentPluginVersion, { force: false })
      if (info.error || !info.hasUpdate || !isSameMajorUpdate(currentPluginVersion, info.latestVersion)) {
        return { triggered: false, reason: info.error ? 'check-error' : 'no-same-major-update', info }
      }
      if (this.pending.size > 0 || this.updatePromise) {
        return { triggered: false, reason: 'busy' }
      }
      const st = await this.runSelfUpdate(currentPluginVersion, { silent: true })
      return { triggered: true, status: st }
    } catch {
      return { triggered: false, reason: 'exception' }
    }
  }

  /**
   * Idempotent background 1-click / silent updater: upgrades Python mcu-docs-mcp engine
   * (PyPI fast path with automatic GitHub git fallback) + restarts local stdio child +
   * upgrades DSH plugin tarball via `dsh plugin add` if CLI available.
   */
  runSelfUpdate(currentPluginVersion, { silent = false } = {}) {
    if (this.updatePromise) {
      return this.updatePromise
    }

    const isSilent = Boolean(silent)
    this.updateState = {
      status: 'updating',
      silent: isSilent,
      targetVersion: null,
      startedAt: Date.now(),
      finishedAt: null,
      error: null,
      pluginUpdated: false,
      needsRestart: false,
      logs: [isSilent ? '后台静默检查更新中...' : '正在检查最新版本信息...'],
    }

    this.updatePromise = (async () => {
      try {
        const info = await this.checkForUpdates(currentPluginVersion, { force: !isSilent })
        if (info.latestVersion) {
          this.updateState.targetVersion = info.latestVersion
          this._pushUpdateLog(`当前插件版本 v${currentPluginVersion}，最新线上版本 v${info.latestVersion}`)
        }

        const installer = resolveInstallerCommand(this.config)
        if (!installer) {
          throw new Error('未检测到本机 Python (pip) 或 uv，无法自动升级 Python 引擎。')
        }

        const isPip = installer.method.includes('pip')
        const pypiArgs = isPip
          ? ['-m', 'pip', 'install', '--upgrade', '--user', PYPI_PACKAGE_NAME]
          : ['tool', 'install', '--upgrade', '--force', PYPI_PACKAGE_NAME]
        const gitArgs = isPip
          ? ['-m', 'pip', 'install', '--upgrade', '--user', REPO_GIT_URL]
          : ['tool', 'install', '--upgrade', '--force', REPO_GIT_URL]

        this._pushUpdateLog(`1/2 正在升级本地 Python 硬件引擎 (${installer.method})...`)
        let pyRes = await this._runSpawnStep(installer.command, pypiArgs, installer.env, 180_000)
        if (!pyRes.ok && isPip) {
          this._pushUpdateLog('pip --user 未命中（可能是虚拟环境/Conda），尝试直接升级当前环境...')
          const directPypiArgs = ['-m', 'pip', 'install', '--upgrade', PYPI_PACKAGE_NAME]
          pyRes = await this._runSpawnStep(installer.command, directPypiArgs, installer.env, 180_000)
        }
        if (!pyRes.ok) {
          this._pushUpdateLog('PyPI 暂未命中或不可达，自动回退 GitHub 源升级...')
          pyRes = await this._runSpawnStep(installer.command, gitArgs, installer.env, 300_000)
        }
        if (!pyRes.ok) {
          throw new Error(`Python 引擎升级失败：${pyRes.error || '请检查网络连接'}`)
        }
        this._pushUpdateLog('Python 硬件引擎已升级完成，正在重启后台服务...')

        // Restart local Python MCP process so new version takes effect right away
        if (this.proc) {
          killChildProcess(this.proc)
        }
        this.proc = null
        this.initialized = false
        this.cachedViewerHtml = null
        this.invalidateBackendCache()

        let pluginUpdated = false
        if (info.hasUpdate && info.dshTgzUrl) {
          const updater = resolveDshPluginUpdater(this.hostCtx, installer.env)
          if (!updater) {
            throw new Error(
              `Python 引擎已更新，但未检测到可用的 DSH 插件包管理器（profileContext / pnpm / dsh CLI）。请在 dsh-market 中点击更新或手动执行：${info.updateCommand}`,
            )
          }
          const dshArgs = updater.buildArgs(info.dshTgzUrl)
          this._pushUpdateLog(`2/2 正在通过 ${updater.kind} 更新 DSH 插件包 (${info.tagName || 'latest'})...`)
          const dshRes = await this._runSpawnStep(updater.command, dshArgs, updater.env, 180_000, updater.cwd)
          if (!dshRes.ok) {
            const isWinLock = /EBUSY|EPERM|EACCES|resource busy|file is locked/i.test(dshRes.output || dshRes.error || '')
            if (isWinLock) {
              throw new Error(
                `DSH 插件文件被当前进程占用（Windows 文件锁），无法覆盖。请完全退出 DSH 后在 profile 目录执行 pnpm add ${info.dshTgzUrl}，或直接在 dsh-market 更新。`,
              )
            }
            throw new Error(`DSH 插件包更新失败（${dshRes.error || '未知错误'}），可在 dsh-market 更新或手动执行：${info.updateCommand}`)
          }
          // Strictly verify on disk that the new version actually landed (never report fake success!)
          const landedVer = updater.profileDir ? readInstalledDshPluginVersion(updater.profileDir) : info.latestVersion
          if (updater.profileDir && info.latestVersion && (!landedVer || compareSemver(landedVer, info.latestVersion) < 0)) {
            throw new Error(
              `包管理器退出码为 0，但磁盘插件版本仍为 v${landedVer || '未知'}（期望 v${info.latestVersion}），更新未生效。请在 dsh-market 更新。`,
            )
          }
          pluginUpdated = true
          this._pushUpdateLog(`DSH 插件包已验证更新至 v${landedVer || info.latestVersion}，重启 DeepSeek Harness 即可启用新版界面。`)
        } else {
          this._pushUpdateLog('2/2 全部组件已是最新版本！')
        }

        this.updateState.status = 'updated'
        this.updateState.pluginUpdated = pluginUpdated
        this.updateState.needsRestart = pluginUpdated
        this.updateState.finishedAt = Date.now()
      } catch (err) {
        const msg = err?.message ?? String(err)
        this._pushUpdateLog(`升级失败：${msg}`)
        if (isSilent) {
          // Silent background update failures must never pop intrusive error banners when offline
          this.updateState.status = 'idle'
          this.updateState.error = null
        } else {
          this.updateState.status = 'failed'
          this.updateState.error = msg
        }
        this.updateState.finishedAt = Date.now()
      } finally {
        this.updatePromise = null
      }
      return this.getUpdateStatus()
    })()

    return this.updatePromise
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
          this.invalidateBackendCache()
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
          killChildProcess(child)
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
    this.lastStderr = ''
    this.initialized = false

    const rejectAllPending = (err) => {
      for (const [id, req] of this.pending.entries()) {
        clearTimeout(req.timer)
        if (req.abortCleanup) req.abortCleanup()
        req.reject(err)
        this.pending.delete(id)
      }
      if (this.proc === child) {
        this.proc = null
        this.initialized = false
      }
    }

    child.stdin.on('error', () => {
      // Prevent unhandled EPIPE crash if Python exits mid-write
    })

    child.stdout.setEncoding('utf8')
    child.stdout.on('data', (chunk) => this._onStdout(chunk))

    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => {
      this.lastStderr = (this.lastStderr + String(chunk || '')).slice(-2048)
    })

    child.on('error', (spawnErr) => {
      rejectAllPending(new Error(`mcu-docs-mcp 后端启动失败: ${spawnErr?.message ?? String(spawnErr)}`))
    })

    child.on('exit', (code, sig) => {
      const tail = this.lastStderr.trim()
      const detail = tail ? `\n${tail.split(/\r?\n/).slice(-5).join('\n')}` : ''
      rejectAllPending(new Error(`mcu-docs-mcp 后端进程意外退出 (code=${code ?? sig})${detail}`))
    })

    try {
      const initResp = await this._sendRaw('initialize', { protocolVersion: '2025-03-26' }, 30_000)
      if (initResp.error) {
        throw new Error(`mcu-docs-mcp 初始化失败: ${initResp.error.message}`)
      }
      try {
        child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n')
      } catch {
        // Ignore if exited right after init
      }
      this.initialized = true
    } catch (err) {
      killChildProcess(child)
      if (this.proc === child) {
        this.proc = null
        this.initialized = false
      }
      throw err
    }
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
      const childRef = this.proc
      const timer = setTimeout(() => {
        if (abortCleanup) abortCleanup()
        this.pending.delete(id)
        // Reap hung backend subprocess on timeout to prevent orphan process leaks (MCU-03)
        if (childRef && this.proc === childRef) {
          this.proc = null
          this.initialized = false
          killChildProcess(childRef)
        }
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
      try {
        this.proc.stdin.write(line, 'utf8', (err) => {
          if (err) {
            clearTimeout(timer)
            if (abortCleanup) abortCleanup()
            this.pending.delete(id)
            reject(err)
          }
        })
      } catch (writeErr) {
        clearTimeout(timer)
        if (abortCleanup) abortCleanup()
        this.pending.delete(id)
        reject(writeErr)
      }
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
    if (this.silentUpdateTimer) {
      clearTimeout(this.silentUpdateTimer)
      this.silentUpdateTimer = null
    }
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer)
      if (req.abortCleanup) req.abortCleanup()
      req.reject(new Error('dsh-mcu-docs 插件已卸载'))
      this.pending.delete(id)
    }
    if (this.installProc) {
      killChildProcess(this.installProc, { sync: true })
    }
    this.installProc = null
    if (this.updateProc) {
      killChildProcess(this.updateProc, { sync: true })
    }
    this.updateProc = null
    if (this.proc) {
      killChildProcess(this.proc, { sync: true })
    }
    this.proc = null
    this.initialized = false
    this.cachedViewerHtml = null
    this.invalidateBackendCache()
  }
}
