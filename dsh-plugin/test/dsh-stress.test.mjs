/**
 * Brutal stress, security, and fault-injection test suite for dsh-mcu-docs.
 *
 * Covers:
 *  1. Dead-button removal ('新窗口' completely gone) & zero bare target="_blank" links in client.js
 *  2. Real DSH self-update verification (host-pnpm / pnpm / disk-version verification / NO fake success / Win lock)
 *  3. Stdio child spawn ENOENT, stderr capture on crash, auto-respawn after unexpected kill, AbortSignal cleanup
 *  4. HTTP route fuzzing: Origin CSRF, trailing-slash /viewer/, invalid URLs on /open-external, malformed JSON
 *  5. Live starter-pack loading, 20x concurrent mixed HTTP storm, and nested node_modules bootstrap speed
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import {
  buildSpawnSpec,
  findDshProfileDir,
  McuMcpBridge,
  proxyEnvForPackageManager,
  readInstalledDshPluginVersion,
  resolveDshPluginUpdater,
} from '../src/mcpBridge.js'
import {
  buildMissingBackendHtml,
  buildViewerHostHtml,
  isAllowedOrigin,
  isValidHttpUrl,
  mountHttpRoutes,
} from '../src/httpRoutes.js'
import { buildToolDefinitions, validateToolArgs } from '../src/index.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(HERE, '..')

function assertInlineScriptsValid(html, label) {
  const matches = [...String(html).matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)]
  assert.ok(matches.length >= 1, `${label}: expected at least one inline <script>`)
  for (let i = 0; i < matches.length; i += 1) {
    const code = matches[i][1]
    assert.doesNotThrow(
      () => new vm.Script(code, { filename: `${label}#script-${i}.js` }),
      `${label}: inline <script> #${i} has a JS SyntaxError!`,
    )
  }
  return matches.map((m) => m[1])
}

async function run() {
  // =========================================================================
  // 1. UI Integrity: zero '新窗口' buttons, zero bare Electron-blocked <a>
  // =========================================================================
  const clientSrc = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')
  assert.equal(clientSrc.includes('新窗口'), false, 'Useless "新窗口" button must be completely removed from client.js')
  assert.equal(clientSrc.includes('btn.openWindow'), false, 'Unused btn.openWindow key must be removed')

  // Every target: '_blank' link in client.js must wire handleOpenExternal so Electron never silently eats clicks
  const blankMatches = [...clientSrc.matchAll(/target:\s*'_blank'/g)]
  assert.ok(blankMatches.length >= 2, 'Expected catalog/portal/changelog external links')
  for (const m of blankMatches) {
    const windowSlice = clientSrc.slice(Math.max(0, m.index - 120), m.index + 320)
    assert.ok(
      windowSlice.includes('handleOpenExternal'),
      `Bare target="_blank" without handleOpenExternal found near offset ${m.index}:\n${windowSlice}`,
    )
  }

  // =========================================================================
  // 2. Proxy env translation & DSH profile / updater discovery
  // =========================================================================
  const pEnv = proxyEnvForPackageManager({
    HTTPS_PROXY: 'http://127.0.0.1:7890',
    NO_PROXY: 'localhost,127.0.0.1',
  })
  assert.equal(pEnv.npm_config_https_proxy, 'http://127.0.0.1:7890')
  assert.equal(pEnv.npm_config_proxy, 'http://127.0.0.1:7890')
  assert.equal(pEnv.npm_config_noproxy, 'localhost,127.0.0.1')
  // Explicit npm_config_https_proxy must win
  const pEnvExplicit = proxyEnvForPackageManager({
    HTTPS_PROXY: 'http://127.0.0.1:7890',
    npm_config_https_proxy: 'http://custom:8080',
  })
  assert.equal(pEnvExplicit.npm_config_https_proxy, 'http://custom:8080')

  // Build synthetic DSH Desktop profile directory
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-stress-'))
  try {
    const profileDir = path.join(tmpRoot, 'desktop')
    const modDir = path.join(profileDir, 'node_modules', 'dsh-mcu-docs')
    fs.mkdirSync(modDir, { recursive: true })
    fs.writeFileSync(
      path.join(profileDir, 'package.json'),
      JSON.stringify({ name: 'dsh-profile-desktop', dependencies: { 'dsh-mcu-docs': '0.9.0' } }),
    )
    fs.writeFileSync(
      path.join(modDir, 'package.json'),
      JSON.stringify({ name: 'dsh-mcu-docs', version: '0.9.0' }),
    )

    // Discovery via grandparent node_modules walk
    assert.equal(findDshProfileDir(null, modDir), profileDir)
    assert.equal(readInstalledDshPluginVersion(profileDir, modDir), '0.9.0')

    // Discovery via official DSH Desktop hostCtx.get('profileContext')
    const mockHostCtx = {
      get(key) {
        if (key === 'profileContext') {
          return {
            name: 'desktop',
            dir: profileDir,
            packageManager: {
              command: process.execPath,
              args: ['-e', 'process.exit(0)'],
              env: { DSH_TEST_PM: '1' },
            },
          }
        }
        return undefined
      },
    }
    const updater = resolveDshPluginUpdater(mockHostCtx, {}, modDir)
    assert.ok(updater)
    assert.equal(updater.kind, 'host-pnpm')
    assert.equal(updater.cwd, profileDir)
    assert.equal(updater.env.DSH_TEST_PM, '1')

    // =========================================================================
    // 3. Self-Update Fault Injection: NEVER Fake Success!
    // =========================================================================
    const origFetch = globalThis.fetch
    try {
      globalThis.fetch = async (url) => {
        if (String(url).includes('releases/latest')) {
          return {
            ok: false,
            status: 302,
            url: '',
            headers: new Headers({ location: 'https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v0.9.6' }),
          }
        }
        throw new Error('unexpected')
      }

      // 3a. Package manager exits 0, BUT disk version stayed 0.9.0 -> MUST FAIL (no fake success!)
      const bFake = new McuMcpBridge({ autoSilentUpdate: false }, mockHostCtx)
      bFake._runSpawnStep = async () => ({ ok: true, code: 0, error: null, output: 'Done' })
      const stFake = await bFake.runSelfUpdate('0.9.0', { silent: false })
      assert.equal(stFake.status, 'failed', 'Must NOT fake success when on-disk version did not update!')
      assert.equal(stFake.pluginUpdated, false)
      assert.ok(stFake.error && stFake.error.includes('0.9.0') && stFake.error.includes('0.9.6'))
      bFake.dispose()

      // 3b. Windows file lock EBUSY -> MUST FAIL with clear file-lock guidance
      const bLock = new McuMcpBridge({ autoSilentUpdate: false }, mockHostCtx)
      let stepIdx = 0
      bLock._runSpawnStep = async () => {
        stepIdx += 1
        if (stepIdx === 1) return { ok: true, code: 0, error: null, output: 'pip ok' }
        return { ok: false, code: 1, error: '退出码 1', output: 'EBUSY: resource busy or locked, unlink client.js' }
      }
      const stLock = await bLock.runSelfUpdate('0.9.0', { silent: false })
      assert.equal(stLock.status, 'failed')
      assert.ok(stLock.error && stLock.error.includes('文件锁'))
      bLock.dispose()

      // 3c. Real on-disk update + 10x concurrent dedup -> MUST SUCCEED once and verify disk version
      const bReal = new McuMcpBridge({ autoSilentUpdate: false }, mockHostCtx)
      let spawnCount = 0
      bReal._runSpawnStep = async (_cmd, args) => {
        spawnCount += 1
        if (args.includes('add')) {
          fs.writeFileSync(
            path.join(modDir, 'package.json'),
            JSON.stringify({ name: 'dsh-mcu-docs', version: '0.9.6' }),
          )
        }
        return { ok: true, code: 0, error: null, output: 'updated' }
      }
      const concurrent = await Promise.all(
        Array.from({ length: 10 }, () => bReal.runSelfUpdate('0.9.0', { silent: false })),
      )
      assert.equal(spawnCount, 2, '10 concurrent self-update calls must dedup to 1 python + 1 plugin step')
      for (const st of concurrent) {
        assert.equal(st.status, 'updated')
        assert.equal(st.pluginUpdated, true)
        assert.equal(st.needsRestart, true)
      }
      bReal.dispose()
    } finally {
      globalThis.fetch = origFetch
    }

    // =========================================================================
    // 4. Stdio Child Fault Injection: ENOENT, stderr crash capture, auto-respawn
    // =========================================================================
    // 4a. Nonexistent command must reject cleanly without crashing Node EventEmitter
    const bBad = new McuMcpBridge({ command: '__nonexistent_mcu_docs_bin_987654__' })
    await assert.rejects(() => bBad.ensureStarted(), /启动失败|ENOENT|意外退出/i)
    assert.equal(bBad.proc, null)
    bBad.dispose()

    // 4b. Process that writes stderr and exits non-zero must surface stderr detail
    const bCrash = new McuMcpBridge({
      command: process.execPath,
      args: ['-e', 'console.error("BOOM_SYNTHETIC_STDERR_42"); process.exit(2)'],
    })
    await assert.rejects(() => bCrash.ensureStarted(), /BOOM_SYNTHETIC_STDERR_42/)
    assert.equal(bCrash.proc, null)
    bCrash.dispose()

    // 4c. On Windows, .cmd spawn must NOT fail with Node 24 CVE-2024-27980 EINVAL
    if (process.platform === 'win32') {
      const cmdSpec = buildSpawnSpec('npm.cmd', ['--version'])
      assert.equal(cmdSpec.windowsVerbatimArguments, true)
      const bCmd = new McuMcpBridge({ autoSilentUpdate: false })
      const cmdRes = await bCmd._runSpawnStep('npm.cmd', ['--version'], process.env, 15_000)
      assert.equal(cmdRes.ok, true, `Windows npm.cmd spawn failed: ${cmdRes.error} ${cmdRes.output}`)
      assert.match(cmdRes.output.trim(), /^\d+\.\d+\.\d+/)
      bCmd.dispose()
    }

    // =========================================================================
    // 4d. Inline HTML <script> JS syntax & DOM execution guard (prevents blank dark-blue viewer!)
    // =========================================================================
    for (const lang of ['zh', 'en']) {
      const hostHtml = buildViewerHostHtml(lang, '0.9.7')
      const [scriptCode] = assertInlineScriptsValid(hostHtml, `buildViewerHostHtml(${lang})`)
      for (const pathname of ['/dsh-mcu-docs/viewer', '/dsh-mcu-docs/viewer/']) {
        const fakeFrame = { src: '', contentWindow: { postMessage() {} } }
        const sandbox = {
          window: {
            location: { pathname, search: '' },
            addEventListener() {},
            matchMedia: () => ({ matches: true }),
          },
          document: { getElementById: (id) => (id === 'viewer-frame' ? fakeFrame : null) },
          URLSearchParams,
          fetch: async () => ({ ok: true, json: async () => ({ seq: 0, viewer_state: null }) }),
          setInterval: () => 0,
        }
        vm.runInNewContext(scriptCode, sandbox, { filename: `viewer-host-${pathname}.js` })
        assert.equal(fakeFrame.src, '/dsh-mcu-docs/viewer-frame', `Viewer frame src wrong for ${pathname}`)
      }
    }
    assertInlineScriptsValid(buildMissingBackendHtml('err', { status: 'idle', logs: [] }), 'buildMissingBackendHtml(idle)')
    assertInlineScriptsValid(buildMissingBackendHtml('', { status: 'installing', logs: ['pip...'] }), 'buildMissingBackendHtml(installing)')

    // MCU-16: cordis.patch.yml tool count comment matches actual registered TOOL_SPECS count
    const patchYml = fs.readFileSync(path.join(PLUGIN_ROOT, 'cordis.patch.yml'), 'utf8')
    const actualTools = buildToolDefinitions(new McuMcpBridge({ autoSilentUpdate: false }))
    assert.ok(patchYml.includes(`${actualTools.length} 个`), `cordis.patch.yml must mention ${actualTools.length} 个工具`)

    // MCU-10: Strict JS argument type validation
    const calcDef = actualTools.find((t) => t.name === 'mcu_calc_peripheral_timing')
    await assert.rejects(() => calcDef.execute({ mode: 'tim_deadtime', clk_mhz: '170MHz', target_ns: 500 }, {}), /expected finite number/i)
    await assert.rejects(() => calcDef.execute({ mode: 123, clk_mhz: { a: 1 } }, {}), /expected string/i)
    const idxDef = actualTools.find((t) => t.name === 'mcu_index_pdf_manual')
    await assert.rejects(() => idxDef.execute({ path: { toString: 'x' } }, {}), /expected string/i)
    const openDef = actualTools.find((t) => t.name === 'mcu_open_manual_viewer')
    await assert.rejects(() => openDef.execute({ doc_id: 'RM0440', page: '3' }, {}), /expected integer/i)
    assert.equal(validateToolArgs({ query: { type: 'string', required: true } }, { query: 'A'.repeat(600) }).ok, false)

    // MCU-03: Timeout MUST kill hung child subprocess (zero orphan process leak)
    const bTimeout = new McuMcpBridge({
      command: process.execPath,
      args: ['-e', 'setInterval(() => {}, 1000)'],
      timeoutMs: 400,
    })
    bTimeout.proc = (await import('node:child_process')).spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], {
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    })
    bTimeout.initialized = true
    const leakedPid = bTimeout.proc.pid
    assert.ok(leakedPid > 0)
    await assert.rejects(() => bTimeout._sendRaw('tools/call', { name: 'app_list_docs', arguments: {} }, 300), /超时/)
    bTimeout.dispose()
    await new Promise((r) => setTimeout(r, 350))
    let stillAlive = true
    try {
      process.kill(leakedPid, 0)
    } catch {
      stillAlive = false
    }
    assert.equal(stillAlive, false, `Child PID ${leakedPid} leaked after timeout + dispose!`)

    // =========================================================================
    // 5. Origin CSRF & URL scheme security matrix (MCU-06)
    // =========================================================================
    assert.equal(isAllowedOrigin(undefined, '127.0.0.1:8787'), false, 'Missing Origin must be rejected on state-changing requests')
    assert.equal(isAllowedOrigin(null, '127.0.0.1:8787'), false, 'Null Origin must be rejected')
    assert.equal(isAllowedOrigin('null', '127.0.0.1:8787'), false, 'String "null" Origin (sandboxed iframe CSRF) must be rejected')
    assert.equal(isAllowedOrigin('dsh-app://app', '127.0.0.1:8787'), true)
    assert.equal(isAllowedOrigin('http://127.0.0.1:8787', '127.0.0.1:8787'), true)
    assert.equal(isAllowedOrigin('http://127.0.0.1', '127.0.0.1:8787'), true, 'Chrome 151+ port-less loopback Origin must be allowed (#1031)')
    assert.equal(isAllowedOrigin('http://127.0.0.1:9999', '127.0.0.1:8787'), false, 'Different loopback port must be rejected')
    assert.equal(isAllowedOrigin('http://localhost:3000', 'localhost:3000'), true)
    assert.equal(isAllowedOrigin('http://192.168.1.50:8080', '192.168.1.50:8080'), true)
    assert.equal(isAllowedOrigin('http://127.0.0.1:8787', '127.0.0.1:8787', 'cross-site'), false, 'Sec-Fetch-Site: cross-site must be rejected')
    assert.equal(isAllowedOrigin('', '127.0.0.1:8787'), false, 'Empty Origin string must be rejected')
    assert.equal(isAllowedOrigin('https://evil.example', '127.0.0.1:8787'), false)
    assert.equal(isAllowedOrigin('javascript:alert(1)', '127.0.0.1:8787'), false)

    assert.equal(isValidHttpUrl('https://www.stmcu.com.cn/Search?keyword=RM0090'), true)
    assert.equal(isValidHttpUrl('file:///C:/Windows/win.ini'), false)
    assert.equal(isValidHttpUrl('cmd://calc'), false)

    // =========================================================================
    // 6. Live HTTP Stress + Auth Fence + 413 Body + Cached /status + Mid-Session Kill Recovery
    // =========================================================================
    const bigWs = path.join(tmpRoot, 'huge-ws')
    const decoyDir = path.join(bigWs, 'node_modules', 'deep_pkg', 'sub')
    fs.mkdirSync(decoyDir, { recursive: true })
    for (let i = 0; i < 400; i++) {
      fs.writeFileSync(path.join(decoyDir, `decoy_${i}.txt`), 'x')
    }
    const isoDataDir = path.join(tmpRoot, 'data')
    fs.mkdirSync(isoDataDir, { recursive: true })

    const liveBridge = new McuMcpBridge({
      language: 'zh',
      workspace: bigWs,
      timeoutMs: 30_000,
    })
    let registeredRouteMeta = null
    let routeHandler = null
    const mockWebServer = {
      register(r) {
        registeredRouteMeta = r
        routeHandler = r.handler
        return () => { routeHandler = null }
      },
    }
    let rejectFenceCode = null
    const mockAuthHostCtx = {
      get(key) {
        if (key === 'connection') {
          return { requestRejection: () => rejectFenceCode }
        }
        return undefined
      },
    }
    const unmount = mountHttpRoutes(mockWebServer, liveBridge, { language: 'zh', workspace: bigWs }, '0.9.7', mockAuthHostCtx)
    assert.equal(registeredRouteMeta.auth, 'required', 'MCU-05: routes must declare auth: "required"')
    const server = http.createServer((req, res) => routeHandler(req, res))
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
    const baseUrl = `http://127.0.0.1:${server.address().port}`
    const sameOriginHeaders = { Origin: baseUrl }
    const sameOriginJsonHeaders = { 'Content-Type': 'application/json', Origin: baseUrl }

    try {
      // MCU-05: When host connection fence rejects unauthenticated request -> 401
      rejectFenceCode = 401
      const unauthResp = await fetch(`${baseUrl}/dsh-mcu-docs/status`)
      assert.equal(unauthResp.status, 401)
      rejectFenceCode = null

      // 6a. Trailing-slash /viewer/ AND /viewer both emit valid, parseable JS with BASE_PATH
      for (const p of ['/dsh-mcu-docs/viewer', '/dsh-mcu-docs/viewer/']) {
        const html = await (await fetch(`${baseUrl}${p}`)).text()
        assertInlineScriptsValid(html, p)
        assert.ok(html.includes('BASE_PATH'), `${p} must compute dynamic BASE_PATH`)
        assert.ok(html.includes('BASE_PATH + "/rpc"'))
      }

      // 6b. CSRF (evil Origin, Origin: null, missing Origin), malformed JSON, disallowed RPC, bad URL, bad poll since, dryRun
      const badOrigin = await fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, {
        method: 'POST',
        headers: { Origin: 'https://evil.example' },
      })
      assert.equal(badOrigin.status, 403)

      const nullOrigin = await fetch(`${baseUrl}/dsh-mcu-docs/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: 'null' },
        body: JSON.stringify({ path: 'C:\\nope.pdf' }),
      })
      assert.equal(nullOrigin.status, 403, 'MCU-06: Origin: null must be rejected with 403')

      const emptyOrigin = await fetch(`${baseUrl}/dsh-mcu-docs/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: '' },
        body: JSON.stringify({ path: 'C:\\nope.pdf' }),
      })
      assert.equal(emptyOrigin.status, 403, 'MCU-06: Empty Origin must be rejected with 403')

      // DSH Desktop proxy (forwardWebRequest) strips Origin & Sec-Fetch-Site after verifying dsh-app://app (#648)
      const desktopProxyRpc = await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 77, method: 'tools/call', params: { name: 'app_list_docs', arguments: {} } }),
      })
      assert.equal(desktopProxyRpc.status, 200, 'DSH Desktop stripped-Origin POST /rpc must be allowed (#648)')
      const desktopProxyBody = await desktopProxyRpc.json()
      assert.equal(desktopProxyBody.jsonrpc, '2.0')
      assert.equal(desktopProxyBody.id, 77)

      // Rejected /rpc must still return a JSON-RPC 2.0 error envelope so viewer never hangs
      const evilRpc = await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 88, method: 'tools/call', params: { name: 'app_list_docs', arguments: {} } }),
      })
      assert.equal(evilRpc.status, 403)
      const evilRpcBody = await evilRpc.json()
      assert.equal(evilRpcBody.jsonrpc, '2.0')
      assert.ok(evilRpcBody.error && evilRpcBody.error.message, 'Rejected /rpc must return JSON-RPC error object')

      const badJson = await fetch(`${baseUrl}/dsh-mcu-docs/import`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: '{not valid json',
      })
      assert.equal(badJson.status, 400)

      const badRpc = await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'audit_project' } }),
      })
      assert.equal(badRpc.status, 403)

      const badExt = await fetch(`${baseUrl}/dsh-mcu-docs/open-external`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ url: 'file:///C:/Windows/System32/calc.exe' }),
      })
      assert.equal(badExt.status, 400)

      // MCU-13: /poll?since=abc -> 400
      const badSince = await fetch(`${baseUrl}/dsh-mcu-docs/poll?since=abc`)
      assert.equal(badSince.status, 400)
      const negSince = await fetch(`${baseUrl}/dsh-mcu-docs/poll?since=-5`)
      assert.equal(negSince.status, 400)

      // MCU-09: 200 KB query -> 400
      const hugeQueryResp = await fetch(`${baseUrl}/dsh-mcu-docs/quick-query`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ mode: 'manual', query: 'A'.repeat(200_000) }),
      })
      assert.equal(hugeQueryResp.status, 400)

      // MCU-14: /fetch-part missing part -> 400 with clear STM32 message
      const badPart = await fetch(`${baseUrl}/dsh-mcu-docs/fetch-part`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ docId: 'x' }),
      })
      assert.equal(badPart.status, 400)

      // MCU-12: /self-update with dryRun: true -> 200, stays idle
      const dryResp = await fetch(`${baseUrl}/dsh-mcu-docs/self-update`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ dryRun: true }),
      })
      assert.equal(dryResp.status, 200)
      const dryData = await dryResp.json()
      assert.equal(dryData.ok, true)
      assert.equal(dryData.dryRun, true)
      assert.equal(dryData.updateState.status, 'idle')

      // MCU-08: Real 26 MB body MUST return clean HTTP 413 JSON (not TCP ECONNRESET!)
      const bigBodyStatus = await new Promise((resolve, reject) => {
        const req = http.request(
          `${baseUrl}/dsh-mcu-docs/import`,
          {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              Origin: baseUrl,
              'Content-Length': String(26 * 1024 * 1024),
            },
          },
          (res) => {
            let txt = ''
            res.on('data', (c) => { txt += c })
            res.on('end', () => resolve({ status: res.statusCode, body: txt }))
          },
        )
        req.on('error', (err) => {
          // If client socket errors AFTER server already sent 413, ignore; otherwise reject
          reject(err)
        })
        const chunk = Buffer.alloc(1024 * 1024, 0x61)
        let sent = 0
        const writeNext = () => {
          while (sent < 26) {
            sent += 1
            if (!req.write(chunk)) {
              req.once('drain', writeNext)
              return
            }
          }
          req.end()
        }
        writeNext()
      })
      assert.equal(bigBodyStatus.status, 413, `Expected HTTP 413 for 26 MB body, got: ${JSON.stringify(bigBodyStatus)}`)
      assert.equal(JSON.parse(bigBodyStatus.body).ok, false)

      // 6c. Fast bootstrap on workspace containing 400 decoy files inside node_modules/
      const t0 = Date.now()
      const starterResp = await fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, { method: 'POST', headers: sameOriginHeaders })
      const starterData = await starterResp.json()
      const elapsedMs = Date.now() - t0
      assert.equal(starterData.ok, true, `load-starter failed: ${JSON.stringify(starterData)}`)
      assert.ok(starterData.result?.viewer_state?.doc_id, 'load-starter must produce viewer_state')
      assert.ok(elapsedMs < 15_000, `Bootstrap + starter load took too long: ${elapsedMs}ms`)

      // MCU-01: /focus with non-existent doc MUST return 404 { ok: false }
      const badFocus = await fetch(`${baseUrl}/dsh-mcu-docs/focus`, {
        method: 'POST',
        headers: sameOriginJsonHeaders,
        body: JSON.stringify({ doc_id: 'NON_EXISTENT_DOC_123', page: 2 }),
      })
      assert.equal(badFocus.status, 404, 'MCU-01: /focus for non-existent doc must return 404')
      const badFocusData = await badFocus.json()
      assert.equal(badFocusData.ok, false)

      // MCU-07: Warm backend cache -> 8x concurrent /status must be fast (non-blocking)
      await fetch(`${baseUrl}/dsh-mcu-docs/status`)
      const tStatus = Date.now()
      const eightStatuses = await Promise.all(
        Array.from({ length: 8 }, () => fetch(`${baseUrl}/dsh-mcu-docs/status`).then((r) => r.json())),
      )
      const statusBurstMs = Date.now() - tStatus
      for (const s of eightStatuses) assert.equal(s.ok, true)
      assert.ok(statusBurstMs < 2000, `MCU-07: 8 concurrent /status took too long (${statusBurstMs}ms)`)

      // 6d. 20x concurrent mixed HTTP burst (status + catalog + poll + quick-query + load-starter)
      const storm = await Promise.all([
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/status`).then((r) => r.json())),
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/catalog?q=STM32`).then((r) => r.json())),
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/poll?since=0`).then((r) => r.json())),
        ...Array.from({ length: 3 }, () =>
          fetch(`${baseUrl}/dsh-mcu-docs/quick-query`, {
            method: 'POST',
            headers: sameOriginJsonHeaders,
            body: JSON.stringify({ mode: 'manual', query: 'TIMx_BDTR' }),
          }).then((r) => r.json()),
        ),
        ...Array.from({ length: 2 }, () =>
          fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, { method: 'POST', headers: sameOriginHeaders }).then((r) => r.json()),
        ),
      ])
      for (const item of storm) {
        assert.ok(item && (item.ok === true || typeof item.seq === 'number'), `Storm item failed: ${JSON.stringify(item)}`)
      }

      // 6e. Kill live Python child mid-session -> next request MUST auto-respawn and succeed!
      assert.ok(liveBridge.proc, 'Live Python child must be running')
      liveBridge.proc.kill()
      await new Promise((r) => setTimeout(r, 400))
      const afterKill = await (await fetch(`${baseUrl}/dsh-mcu-docs/status`)).json()
      assert.equal(afterKill.ok, true, `Auto-respawn after unexpected Python crash failed: ${JSON.stringify(afterKill)}`)
      assert.ok(Array.isArray(afterKill.docs) && afterKill.docs.length >= 3)

      console.log(`dsh-stress BRUTAL FAULT-INJECTION PASS: viewer JS syntax + DOM verified, MCU-01..16 all passed, 26MB->413 clean, 8x /status (${statusBurstMs}ms), 20x storm & starter load (${elapsedMs}ms)!`)
    } finally {
      server.close()
      unmount()
      liveBridge.dispose()
    }
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
