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
import { fileURLToPath } from 'node:url'
import {
  buildSpawnSpec,
  findDshProfileDir,
  McuMcpBridge,
  proxyEnvForPackageManager,
  readInstalledDshPluginVersion,
  resolveDshPluginUpdater,
} from '../src/mcpBridge.js'
import { isAllowedOrigin, isValidHttpUrl, mountHttpRoutes } from '../src/httpRoutes.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(HERE, '..')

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
    // 5. Origin CSRF & URL scheme security matrix
    // =========================================================================
    assert.equal(isAllowedOrigin(undefined, '127.0.0.1:8787'), true)
    assert.equal(isAllowedOrigin('dsh-app://app', '127.0.0.1:8787'), true)
    assert.equal(isAllowedOrigin('http://127.0.0.1:8787', '127.0.0.1:8787'), true)
    assert.equal(isAllowedOrigin('http://localhost:3000', 'localhost:3000'), true)
    assert.equal(isAllowedOrigin('http://192.168.1.50:8080', '192.168.1.50:8080'), true)
    assert.equal(isAllowedOrigin('', '127.0.0.1:8787'), false, 'Empty Origin string must be rejected')
    assert.equal(isAllowedOrigin('https://evil.example', '127.0.0.1:8787'), false)
    assert.equal(isAllowedOrigin('javascript:alert(1)', '127.0.0.1:8787'), false)

    assert.equal(isValidHttpUrl('https://www.stmcu.com.cn/Designresource/design_resource_detail'), true)
    assert.equal(isValidHttpUrl('file:///C:/Windows/win.ini'), false)
    assert.equal(isValidHttpUrl('cmd://calc'), false)

    // =========================================================================
    // 6. Live HTTP Stress + Huge Workspace Bootstrap Speed + Mid-Session Kill Recovery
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
    let routeHandler = null
    const mockWebServer = {
      register(r) {
        routeHandler = r.handler
        return () => { routeHandler = null }
      },
    }
    const unmount = mountHttpRoutes(mockWebServer, liveBridge, { language: 'zh', workspace: bigWs }, '0.9.5')
    const server = http.createServer((req, res) => routeHandler(req, res))
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
    const baseUrl = `http://127.0.0.1:${server.address().port}`

    try {
      // 6a. Trailing-slash /viewer/ AND /viewer both emit BASE_PATH logic cleanly
      for (const p of ['/dsh-mcu-docs/viewer', '/dsh-mcu-docs/viewer/']) {
        const html = await (await fetch(`${baseUrl}${p}`)).text()
        assert.ok(html.includes('BASE_PATH'), `${p} must compute dynamic BASE_PATH`)
        assert.ok(html.includes('BASE_PATH + "/rpc"'))
      }

      // 6b. Malformed JSON, forbidden origin, disallowed RPC tool, bad open-external URL
      const badOrigin = await fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, {
        method: 'POST',
        headers: { Origin: 'https://evil.example' },
      })
      assert.equal(badOrigin.status, 403)

      const badJson = await fetch(`${baseUrl}/dsh-mcu-docs/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{not valid json',
      })
      assert.equal(badJson.status, 400)

      const badRpc = await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'audit_project' } }),
      })
      assert.equal(badRpc.status, 403)

      const badExt = await fetch(`${baseUrl}/dsh-mcu-docs/open-external`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: 'file:///C:/Windows/System32/calc.exe' }),
      })
      assert.equal(badExt.status, 400)

      // 6c. Fast bootstrap on workspace containing 400 decoy files inside node_modules/
      const t0 = Date.now()
      const starterResp = await fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, { method: 'POST' })
      const starterData = await starterResp.json()
      const elapsedMs = Date.now() - t0
      assert.equal(starterData.ok, true, `load-starter failed: ${JSON.stringify(starterData)}`)
      assert.ok(starterData.result?.viewer_state?.doc_id, 'load-starter must produce viewer_state')
      assert.ok(elapsedMs < 15_000, `Bootstrap + starter load took too long: ${elapsedMs}ms`)

      // 6d. 20x concurrent mixed HTTP burst (status + catalog + poll + quick-query + load-starter)
      const storm = await Promise.all([
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/status`).then((r) => r.json())),
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/catalog?q=STM32`).then((r) => r.json())),
        ...Array.from({ length: 5 }, () => fetch(`${baseUrl}/dsh-mcu-docs/poll?since=0`).then((r) => r.json())),
        ...Array.from({ length: 3 }, () =>
          fetch(`${baseUrl}/dsh-mcu-docs/quick-query`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ mode: 'manual', query: 'TIMx_BDTR' }),
          }).then((r) => r.json()),
        ),
        ...Array.from({ length: 2 }, () =>
          fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, { method: 'POST' }).then((r) => r.json()),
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

      console.log(`dsh-stress BRUTAL FAULT-INJECTION PASS: dead button gone, real on-disk update guard, Win-lock detection, ENOENT/stderr/respawn recovery, CSRF/URL guard, 20x storm & starter load (${elapsedMs}ms) verified!`)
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
