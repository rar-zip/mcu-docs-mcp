import assert from 'node:assert/strict'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import { apply, compileParameters } from '../src/index.js'
import { compareSemver, isSameMajorUpdate, McuMcpBridge, parseTagFromReleaseUrl } from '../src/mcpBridge.js'
import { isAllowedOrigin, isValidHttpUrl } from '../src/httpRoutes.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(HERE, '..')
const REPO_ROOT = path.resolve(PLUGIN_ROOT, '..')

// 0. Zero-emoji check across DSH plugin UI & backend code
const EMOJI_RE = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u
for (const rel of ['client.js', 'src/index.js', 'src/httpRoutes.js', 'src/mcpBridge.js']) {
  const src = fs.readFileSync(path.join(PLUGIN_ROOT, rel), 'utf8')
  assert.equal(EMOJI_RE.test(src), false, `${rel} must use vector SVG icons, not emojis`)
}

const registered = new Map()
const promptSections = []
const disposers = []
let mountedRoute = null

const mockCtx = {
  tools: {
    register(def) {
      registered.set(def.name, def)
    },
  },
  inject(services, cb) {
    if (services.includes('webServer')) {
      cb({
        webServer: {
          register(route) {
            mountedRoute = route
            return () => { mountedRoute = null }
          },
        },
        effect(fn) {
          const d = fn()
          if (typeof d === 'function') disposers.push(d)
        },
      })
    }
    if (services.includes('systemPrompt')) {
      cb({
        systemPrompt: {
          section(sec) {
            promptSections.push(sec)
            return () => {}
          },
        },
        effect(fn) {
          const d = fn()
          if (typeof d === 'function') disposers.push(d)
        },
      })
    }
  },
  effect(fn) {
    const d = fn()
    if (typeof d === 'function') disposers.push(d)
  },
}

// 1. Validate compileParameters produces strict JSON Schema
assert.equal(parseTagFromReleaseUrl('https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v0.9.0'), 'v0.9.0')
assert.equal(parseTagFromReleaseUrl('https://github.com/rar-zip/mcu-docs-mcp/releases'), null)
const sampleSchema = compileParameters({
  query: { type: 'string', required: true, description: 'q' },
  limit: { type: 'number', description: 'n' },
})
assert.equal(sampleSchema.type, 'object')
assert.deepEqual(sampleSchema.required, ['query'])
assert.equal('required' in sampleSchema.properties.query, false)
assert.equal(sampleSchema.properties.limit.type, 'number')

// 2. Mount plugin and verify all 10 tools + JSON Schema + Chinese presentCall cards + systemPrompt
const { bridge, tools } = apply(mockCtx, {
  language: 'zh',
  timeoutMs: 30_000,
  workspace: path.join(REPO_ROOT, 'examples', 'stm32f407_motor_drive'),
})
try {
  assert.equal(tools.length, 12)
  assert.equal(registered.size, 12)
  assert.equal(promptSections.length, 1)
  assert.ok(promptSections[0].text.includes('MCU 助手'))
  assert.ok(mountedRoute && mountedRoute.path === '/dsh-mcu-docs')

  for (const [toolName, def] of registered.entries()) {
    assert.equal(def.parameters.type, 'object', `${toolName}: parameters.type must be "object"`)
    assert.equal(typeof def.parameters.properties, 'object', `${toolName}: parameters.properties must be object`)
    for (const [propName, prop] of Object.entries(def.parameters.properties)) {
      assert.equal('required' in prop, false, `${toolName}.${propName}: must not carry inline required boolean`)
      assert.ok(['string', 'number', 'integer', 'boolean', 'array', 'object'].includes(prop.type))
    }
    if (def.parameters.required !== undefined) {
      assert.ok(Array.isArray(def.parameters.required), `${toolName}: required must be string[]`)
      for (const reqKey of def.parameters.required) {
        assert.ok(reqKey in def.parameters.properties, `${toolName}: required "${reqKey}" missing from properties`)
      }
    }
    const card = def.presentCall({ query: 'TIM1_BDTR', mode: 'tim_deadtime', part: 'STM32F407VGTx' })
    assert.equal(card.card, 'generic')
    assert.ok(/[\u4e00-\u9fff]/.test(card.title), `${toolName}: presentCall title should contain Chinese`)
  }

  // 3. Live tool execution + AbortSignal check
  const dtText = await registered.get('mcu_calc_peripheral_timing').execute(
    { mode: 'tim_deadtime', clk_mhz: 168, target_ns: 500, ckd_div: 1 },
    {},
  )
  const dt = JSON.parse(dtText)
  assert.equal(dt.dtg_hex, '0x54')

  const regText = await registered.get('mcu_lookup_register').execute({ query: '0x40010044' }, {})
  assert.ok(regText.includes('TIM1_BDTR'))

  // v0.7.8: mcu_audit_project supports optional ioc_path, uv-only, and directory path
  const auditDef = registered.get('mcu_audit_project')
  assert.equal(auditDef.parameters.required, undefined)
  assert.ok('path' in auditDef.parameters.properties)
  assert.ok('target_name' in auditDef.parameters.properties)
  assert.ok('include_backups' in auditDef.parameters.properties)
  const uvOnlyOut = await auditDef.execute(
    { uvprojx_path: path.join(REPO_ROOT, 'examples', 'stm32f407_motor_drive', 'motor_ctrl_v1.uvprojx') },
    {},
  )
  assert.ok(uvOnlyOut.includes('uv_only') || uvOnlyOut.includes('审计报告'))

  // v0.9.0: mcu_analyze_project & mcu_search_similar_github_projects registered and executable
  const analyzeDef = registered.get('mcu_analyze_project')
  assert.ok(analyzeDef && 'goal' in analyzeDef.parameters.properties)
  const analyzeOut = await analyzeDef.execute(
    { path: path.join(REPO_ROOT, 'examples', 'stm32f407_motor_drive', 'motor_ctrl_v1.ioc'), goal: 'TIM1 死区' },
    {},
  )
  assert.ok(analyzeOut.includes('全景项目分析') || analyzeOut.includes('Panoramic'))
  assert.ok(registered.has('mcu_search_similar_github_projects'))

  const ac = new AbortController()
  ac.abort()
  await assert.rejects(
    () => registered.get('mcu_lookup_register').execute({ query: '0x40010044' }, { signal: ac.signal }),
    /aborted|取消/i,
  )

  const seqBefore = bridge.viewerSeq
  const openText = await registered.get('mcu_open_manual_viewer').execute({ query: 'TIMx_BDTR DTG' }, {})
  assert.ok(openText.includes('MCU 助手'))
  assert.ok(bridge.viewerSeq > seqBefore, 'open_manual_viewer should push viewer_state update')

  // 4. Violent concurrent HTTP & security stress test
  const server = http.createServer((req, res) => mountedRoute.handler(req, res))
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const port = server.address().port
  const baseUrl = `http://127.0.0.1:${port}`
  const sameOriginHeaders = { Origin: baseUrl }
  const sameOriginJsonHeaders = { 'Content-Type': 'application/json', Origin: baseUrl }
  try {
    const [st, viewerHtml, frameHtml, pollResp, installResp, rpcOk, rpcDenied, badOrigin, badJson, notFound, ...burst] =
      await Promise.all([
        fetch(`${baseUrl}/dsh-mcu-docs/status`).then((r) => r.json()),
        fetch(`${baseUrl}/dsh-mcu-docs/viewer?lang=zh`).then((r) => r.text()),
        fetch(`${baseUrl}/dsh-mcu-docs/viewer-frame`).then((r) => r.text()),
        fetch(`${baseUrl}/dsh-mcu-docs/poll?since=0`).then((r) => r.json()),
        fetch(`${baseUrl}/dsh-mcu-docs/install-backend`, { method: 'POST', headers: sameOriginHeaders }).then((r) => r.json()),
        fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
          method: 'POST',
          headers: sameOriginJsonHeaders,
          body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'app_list_docs', arguments: {} } }),
        }).then((r) => r.json()),
        fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
          method: 'POST',
          headers: sameOriginJsonHeaders,
          body: JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'fetch_stm32_data', arguments: { part: 'STM32F4' } } }),
        }),
        fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Origin: 'https://evil.example.com' },
          body: '{}',
        }),
        fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
          method: 'POST',
          headers: sameOriginJsonHeaders,
          body: '{broken-json',
        }),
        fetch(`${baseUrl}/dsh-mcu-docs/nonexistent`),
        ...Array.from({ length: 12 }, (_, idx) =>
          fetch(`${baseUrl}/dsh-mcu-docs/quick-query`, {
            method: 'POST',
            headers: sameOriginJsonHeaders,
            body: JSON.stringify({ mode: idx % 2 === 0 ? 'register' : 'manual', query: idx % 2 === 0 ? 'TIM1_BDTR' : 'DTG' }),
          }).then((r) => r.json()),
        ),
      ])

    assert.equal(st.ok, true)
    assert.equal(st.backendInstalled, true)
    assert.ok(st.installState && typeof st.installState.status === 'string')
    assert.ok(st.updateInfo && typeof st.updateInfo.hasUpdate === 'boolean')
    assert.ok(st.updateState && typeof st.updateState.status === 'string')

    // v0.7.5 catalog + starter pack + semver comparison checks
    assert.equal(compareSemver('0.8.0', '0.7.5'), 1)
    assert.equal(compareSemver('v0.7.5', '0.7.5'), 0)
    assert.equal(compareSemver('0.7.1', '0.7.5'), -1)
    const catResp = await (await fetch(`${baseUrl}/dsh-mcu-docs/catalog?q=RM0440`)).json()
    assert.equal(catResp.ok, true)
    assert.ok(catResp.catalog && catResp.catalog.items.some((x) => x.id === 'RM0440'))
    const starterResp = await (await fetch(`${baseUrl}/dsh-mcu-docs/load-starter`, { method: 'POST', headers: sameOriginHeaders })).json()
    assert.equal(starterResp.ok, true)
    assert.ok(starterResp.result && starterResp.result.viewer_state)
    assert.ok(viewerHtml.includes('/viewer-frame'))
    assert.ok(viewerHtml.includes('themeVariables'), 'DSH viewer host must inject host CSS style variables')
    assert.ok(viewerHtml.includes('safeOrigin'), 'DSH viewer host must guard postMessage targetOrigin for dsh-app://')
    assert.ok(viewerHtml.includes('updateModelContext'), 'DSH viewer host must advertise updateModelContext capability')
    assert.ok(viewerHtml.includes('dsh-viewer-send') && viewerHtml.includes('dsh-viewer-attach'), 'DSH viewer host must bridge direct send and pill attach')
    assert.equal(isAllowedOrigin('http://localhost:4321', '127.0.0.1:4321'), true, 'Same-port loopback alias must be allowed')
    assert.equal(isAllowedOrigin('http://localhost:9999', '127.0.0.1:4321'), false, 'Cross-port loopback must remain blocked')
    assert.equal(isAllowedOrigin('dsh-app://app', '127.0.0.1:4321'), true, 'DSH Desktop custom scheme origin must be allowed')
    assert.ok(frameHtml.includes('<!DOCTYPE html>') || frameHtml.includes('<html'))
    assert.ok(frameHtml.includes('pannable'), 'Built viewer.html must include drag-to-pan support')
    assert.ok(frameHtml.includes('border-left: 1px solid'), 'Built viewer.html must place TOC on the right')
    assert.ok(pollResp.seq >= 1 && pollResp.viewer_state)
    assert.equal(installResp.ok, true)
    assert.ok(rpcOk.result && rpcOk.result.structuredContent)
    assert.equal(rpcDenied.status, 403)
    assert.equal(badOrigin.status, 403)
    assert.equal(badJson.status, 400)
    assert.equal(notFound.status, 404)
    for (const item of burst) {
      assert.equal(item.ok, true, `Burst query failed: ${JSON.stringify(item)}`)
    }
    assert.equal(bridge.pending.size, 0, 'All pending JSON-RPC requests must drain cleanly')
  } finally {
    await new Promise((resolve) => server.close(resolve))
  }

  // 5. Verify client.js registers left-sidebar, right-sidebar docked PDF tab, main workbench, and zero emojis
  const clientCode = fs.readFileSync(path.join(PLUGIN_ROOT, 'client.js'), 'utf8')
  let loadedEntry = null
  const sandbox = {
    window: {
      __ModuleLoader__: {
        load(entry) {
          loadedEntry = entry
        },
      },
      location: { href: 'dsh-app://app/', origin: 'dsh-app://app' },
      matchMedia: () => ({ matches: true }),
    },
    document: { currentScript: null, body: { hasAttribute: (a) => a === 'data-ds-dark-theme' } },
    URL,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
  }
  vm.runInNewContext(clientCode, sandbox, { filename: 'client.js' })
  assert.ok(loadedEntry && loadedEntry.id === 'dsh-mcu-docs')

  const fakeReact = {
    createElement: (type, props, ...children) => ({ type, props, children }),
    Fragment: Symbol('Fragment'),
    useState: (v) => [typeof v === 'function' ? v() : v, () => {}],
    useEffect: () => {},
    useCallback: (fn) => fn,
    useMemo: (fn) => fn(),
  }
  const clientExports = loadedEntry.factory((id) => {
    if (id === 'react') return fakeReact
    throw new Error(`Unexpected client require: ${id}`)
  })
  assert.equal(clientExports.name, 'dsh-mcu-docs')
  assert.equal(typeof clientExports.RightSidebarViewerBody, 'function')

  const registeredSlots = []
  const registeredRightTabs = []
  const openedTabs = []
  const mockRightService = {
    mounted: { getSnapshot: () => 'session-1', subscribe: () => () => {} },
    openTab: (kind) => openedTabs.push(kind),
  }
  const mockLayoutService = {
    selectPanel: () => {},
  }
  clientExports.apply({
    locale: {
      register: () => () => {},
      bind: () => (k) => k,
    },
    effect: () => {},
    inject: (deps, cb) => {
      if (deps.includes('layout')) {
        cb({ layout: mockLayoutService, effect: () => {} })
      }
      if (deps.includes('sidebarRight')) {
        cb({
          sidebarRight: mockRightService,
          sidebarRightTabs: { register: (def) => registeredRightTabs.push(def) },
          slots: {
            inject: (_n, fn) => fn(),
            register: (opts, comp) => registeredSlots.push({ opts, comp }),
          },
          effect: (fn) => fn(),
        })
      }
    },
    slots: {
      inject: (_name, fn) => fn(),
      register: (opts, comp) => registeredSlots.push({ opts, comp }),
    },
  })

  const sidebarEntry = registeredSlots.find((s) => s.opts.name === 'sidebar.panellist')
  const mainEntry = registeredSlots.find((s) => s.opts.name === 'main')
  const rightTabBody = registeredSlots.find((s) => s.opts.name === 'sidebar.right.pane.tab')
  assert.ok(sidebarEntry && sidebarEntry.opts.id === 'dsh-mcu-docs')
  assert.equal(sidebarEntry.opts.label(), 'MCU 助手')
  assert.ok(mainEntry && mainEntry.opts.key === 'dsh-mcu-docs')
  assert.equal(registeredRightTabs.length, 1, 'Must register right-sidebar tab type')
  assert.equal(registeredRightTabs[0].kind, 'mcu-viewer')
  assert.equal(registeredRightTabs[0].title(), 'MCU 手册阅读器')
  assert.ok(rightTabBody && rightTabBody.opts.key === 'dsh-mcu-docs/viewer')

  // Render both React components in mock React to ensure zero runtime TypeErrors
  assert.equal(clientCode.includes('实时快查'), false, 'Deprecated 实时快查 tab must be removed from client.js')
  assert.ok(clientCode.includes('mcud-info-btn') && clientCode.includes('insertQuote'), 'client.js must provide info-icon modal and native insertQuote pill attach')
  const mainTree = clientExports.McuWorkbenchPage()
  const rightTree = clientExports.RightSidebarViewerBody()
  assert.ok(mainTree && rightTree)

  // 6. Verify locale files and v0.6.0 viewer backup exist
  const zhLocale = JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'locale', 'zh.json'), 'utf8'))
  const enLocale = JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'locale', 'en.json'), 'utf8'))
  assert.ok(/[\u4e00-\u9fff]/.test(zhLocale.meta.title))
  assert.ok(enLocale.meta.title.length > 0)
  assert.ok(fs.existsSync(path.join(REPO_ROOT, 'ui', 'backup_v060', 'viewer.ts')))
  assert.ok(fs.existsSync(path.join(REPO_ROOT, 'ui', 'backup_v060', 'styles.css')))
  assert.ok(fs.existsSync(path.join(REPO_ROOT, 'ui', 'backup_v060', 'viewer.html')))
  const dshReadme = fs.readFileSync(path.join(PLUGIN_ROOT, 'README.md'), 'utf8')
  assert.ok(dshReadme.slice(0, 260).includes('MCU 芯片手册与硬件审计助手'), 'dsh-plugin/README.md must lead with Chinese documentation')

  // 7. Verify 3-tier zero-rate-limit update checker fallback chain (web redirect -> raw manifest -> API)
  const origFetch = globalThis.fetch
  const updateBridge = new McuMcpBridge()
  try {
    // Tier 1: HEAD 302 redirect succeeds, never calls api.github.com
    let calls = []
    globalThis.fetch = async (url, opts) => {
      calls.push({ url: String(url), method: opts?.method || 'GET', redirect: opts?.redirect })
      if (String(url).includes('github.com/rar-zip/mcu-docs-mcp/releases/latest')) {
        return {
          ok: false,
          status: 302,
          url: '',
          headers: new Headers({ location: 'https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v0.9.5' }),
        }
      }
      throw new Error(`Unexpected fetch URL in Tier 1 test: ${url}`)
    }
    const r1 = await updateBridge.checkForUpdates('0.9.0', { force: true })
    assert.equal(r1.error, null)
    assert.equal(r1.latestVersion, '0.9.5')
    assert.equal(r1.hasUpdate, true)
    assert.equal(r1.dshTgzUrl, 'https://github.com/rar-zip/mcu-docs-mcp/releases/download/v0.9.5/dsh-mcu-docs-0.9.5.tgz')
    assert.equal(calls.length, 1)
    assert.equal(calls[0].method, 'HEAD')
    assert.equal(calls[0].redirect, 'manual')

    // Tier 2: Web redirect fails -> raw.githubusercontent.com succeeds (never touches rate-limited API)
    calls = []
    globalThis.fetch = async (url) => {
      calls.push(String(url))
      if (String(url).includes('github.com/rar-zip/mcu-docs-mcp/releases/latest')) {
        return { ok: false, status: 503, url: '', headers: new Headers() }
      }
      if (String(url).includes('raw.githubusercontent.com')) {
        return { ok: true, status: 200, json: async () => ({ version: '0.9.6' }) }
      }
      throw new Error(`Unexpected fetch URL in Tier 2 test: ${url}`)
    }
    const r2 = await updateBridge.checkForUpdates('0.9.0', { force: true })
    assert.equal(r2.error, null)
    assert.equal(r2.latestVersion, '0.9.6')
    assert.equal(r2.hasUpdate, true)
    assert.equal(calls.length, 2)

    // Tier 3: Web + Raw fail -> API succeeds
    calls = []
    globalThis.fetch = async (url) => {
      calls.push(String(url))
      if (String(url).includes('api.github.com')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            tag_name: 'v0.9.7',
            html_url: 'https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v0.9.7',
            assets: [
              { name: 'dsh-mcu-docs-0.9.7.tgz', browser_download_url: 'https://example.invalid/dsh-mcu-docs-0.9.7.tgz' },
            ],
          }),
        }
      }
      throw new Error('network down')
    }
    const r3 = await updateBridge.checkForUpdates('0.9.0', { force: true })
    assert.equal(r3.error, null)
    assert.equal(r3.latestVersion, '0.9.7')
    assert.equal(r3.dshTgzUrl, 'https://example.invalid/dsh-mcu-docs-0.9.7.tgz')
    assert.equal(calls.length, 4)

    // Tier 3 (PyPI JSON fallback) succeeds when GitHub web & raw fail
    globalThis.fetch = async (url) => {
      if (String(url).includes('pypi.org/pypi/mcu-docs-mcp/json')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ info: { version: '0.9.9' } }),
        }
      }
      throw new Error('github blocked')
    }
    const rPypi = await updateBridge.checkForUpdates('0.9.0', { force: true })
    assert.equal(rPypi.error, null)
    assert.equal(rPypi.latestVersion, '0.9.9')
    assert.equal(rPypi.hasUpdate, true)

    // All 4 fail -> returns combined error cleanly
    globalThis.fetch = async (url) => {
      if (String(url).includes('api.github.com')) {
        return { ok: false, status: 403, headers: new Headers() }
      }
      throw new Error('timeout')
    }
    const r4 = await updateBridge.checkForUpdates('0.9.0', { force: true })
    assert.ok(r4.error && r4.error.includes('403'))

    // 8. Silent update guards + URL scheme validation
    assert.equal(isSameMajorUpdate('0.9.0', '0.9.1'), true)
    assert.equal(isSameMajorUpdate('0.9.0', '0.9.5'), true)
    assert.equal(isSameMajorUpdate('0.9.0', '1.0.0'), false, 'must NOT silently cross major version boundary')
    assert.equal(isSameMajorUpdate('0.9.1', '0.9.1'), false)
    assert.equal(isValidHttpUrl('https://www.stmcu.com.cn/Search?keyword=RM0090'), true)
    assert.equal(isValidHttpUrl('http://localhost:8080/test'), true)
    assert.equal(isValidHttpUrl('javascript:alert(1)'), false)
    assert.equal(isValidHttpUrl('file:///C:/Windows/win.ini'), false)

    // Disabled config must skip silent update
    const disabledBridge = new McuMcpBridge({ autoSilentUpdate: false })
    assert.equal(disabledBridge.scheduleSilentUpdate('0.9.0', { delayMs: 10 }), false)
    const skipDisabled = await disabledBridge.maybeRunSilentUpdate('0.9.0')
    assert.equal(skipDisabled.triggered, false)
    assert.equal(skipDisabled.reason, 'disabled')
    disabledBridge.dispose()

    // Major bump must NOT trigger silent update
    const majorBridge = new McuMcpBridge({ autoSilentUpdate: true })
    globalThis.fetch = async (url) => {
      if (String(url).includes('releases/latest')) {
        return { ok: false, status: 302, url: '', headers: new Headers({ location: 'https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v1.0.0' }) }
      }
      throw new Error('unexpected')
    }
    const skipMajor = await majorBridge.maybeRunSilentUpdate('0.9.0')
    assert.equal(skipMajor.triggered, false)
    assert.equal(skipMajor.reason, 'no-same-major-update')
    majorBridge.dispose()

    // Same-major update triggers runSelfUpdate({ silent: true }) without popping error on failure
    const silentBridge = new McuMcpBridge({ autoSilentUpdate: true })
    globalThis.fetch = async (url) => {
      if (String(url).includes('releases/latest')) {
        return { ok: false, status: 302, url: '', headers: new Headers({ location: 'https://github.com/rar-zip/mcu-docs-mcp/releases/tag/v0.9.2' }) }
      }
      throw new Error('unexpected')
    }
    let spawnedCalls = []
    silentBridge._runSpawnStep = async (cmd, args) => {
      spawnedCalls.push({ cmd, args })
      return { ok: false, code: 1, error: 'offline' }
    }
    const silentFailRes = await silentBridge.maybeRunSilentUpdate('0.9.0')
    assert.equal(silentFailRes.triggered, true)
    assert.equal(silentBridge.getUpdateStatus().status, 'idle', 'silent offline failure must stay idle, not failed')
    assert.equal(silentBridge.getUpdateStatus().error, null)
    assert.ok(spawnedCalls.length >= 2 && spawnedCalls.length <= 3, 'must try PyPI (plus direct pip fallback if using pip) then fall back to GitHub git URL')
    assert.ok(spawnedCalls[0].args.includes('mcu-docs-mcp'))
    if (spawnedCalls.length === 3) {
      assert.ok(spawnedCalls[1].args.includes('mcu-docs-mcp') && !spawnedCalls[1].args.includes('--user'), 'second pip attempt must omit --user for Conda/venv')
    }
    assert.ok(spawnedCalls[spawnedCalls.length - 1].args.some((a) => a.includes('github.com')))
    silentBridge.dispose()
  } finally {
    globalThis.fetch = origFetch
    updateBridge.dispose()
  }

  console.log('dsh-plugin STRESS & E2E PASS: zero emojis, Chinese README, catalog/starter, 4-tier auto-updater, 12 JSON-Schema tools, 12x concurrent HTTP burst & right-sidebar PDF tab verified!')
} finally {
  for (const d of disposers) {
    try { d() } catch {}
  }
  bridge.dispose()
}
