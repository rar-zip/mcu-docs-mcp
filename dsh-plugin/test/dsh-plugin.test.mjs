import assert from 'node:assert/strict'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import { apply, compileParameters } from '../src/index.js'
import { mountHttpRoutes } from '../src/httpRoutes.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(HERE, '..')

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

// 1. Validate compileParameters produces strict JSON Schema (object root, properties, top-level required)
const sampleSchema = compileParameters({
  query: { type: 'string', required: true, description: 'q' },
  limit: { type: 'number', description: 'n' },
})
assert.equal(sampleSchema.type, 'object')
assert.deepEqual(sampleSchema.required, ['query'])
assert.equal('required' in sampleSchema.properties.query, false)
assert.equal(sampleSchema.properties.limit.type, 'number')

// 2. Mount plugin and verify all 10 tools + JSON Schema + Chinese presentCall cards + systemPrompt
const { bridge, tools } = apply(mockCtx, { language: 'zh', timeoutMs: 30_000 })
try {
  assert.equal(tools.length, 10)
  assert.equal(registered.size, 10)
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

  // 3. Live tool execution against Python mcu-docs-mcp backend
  const dtText = await registered.get('mcu_calc_peripheral_timing').execute(
    { mode: 'tim_deadtime', clk_mhz: 168, target_ns: 500, ckd_div: 1 },
    {},
  )
  const dt = JSON.parse(dtText)
  assert.equal(dt.dtg_hex, '0x54')

  const regText = await registered.get('mcu_lookup_register').execute({ query: '0x40010044' }, {})
  assert.ok(regText.includes('TIM1_BDTR'))

  const seqBefore = bridge.viewerSeq
  const openText = await registered.get('mcu_open_manual_viewer').execute({ query: 'TIMx_BDTR DTG' }, {})
  assert.ok(openText.includes('MCU 助手'))
  assert.ok(bridge.viewerSeq > seqBefore, 'open_manual_viewer should push viewer_state update')

  // 4. Live HTTP routes test (status, viewer, viewer-frame, poll, rpc allowlist & blocklist, quick-query)
  const server = http.createServer((req, res) => mountedRoute.handler(req, res))
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const port = server.address().port
  const baseUrl = `http://127.0.0.1:${port}`
  try {
    const stResp = await fetch(`${baseUrl}/dsh-mcu-docs/status`)
    const st = await stResp.json()
    assert.equal(st.ok, true)
    assert.equal(st.backendInstalled, true)
    assert.ok(Array.isArray(st.docs))

    const viewerHtml = await (await fetch(`${baseUrl}/dsh-mcu-docs/viewer?lang=zh`)).text()
    assert.ok(viewerHtml.includes('./viewer-frame'))

    const frameHtml = await (await fetch(`${baseUrl}/dsh-mcu-docs/viewer-frame`)).text()
    assert.ok(frameHtml.includes('<!DOCTYPE html>') || frameHtml.includes('<html'))

    const pollResp = await (await fetch(`${baseUrl}/dsh-mcu-docs/poll?since=0`)).json()
    assert.ok(pollResp.seq >= 1 && pollResp.viewer_state)

    // Allowlisted RPC works
    const rpcOk = await (await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'app_list_docs', arguments: {} } }),
    })).json()
    assert.ok(rpcOk.result && rpcOk.result.structuredContent)

    // Non-allowlisted tool rejected with 403
    const rpcDenied = await fetch(`${baseUrl}/dsh-mcu-docs/rpc`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'fetch_stm32_data', arguments: { part: 'STM32F4' } } }),
    })
    assert.equal(rpcDenied.status, 403)

    // Quick query works
    const qq = await (await fetch(`${baseUrl}/dsh-mcu-docs/quick-query`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: 'register', query: 'TIM1_BDTR' }),
    })).json()
    assert.equal(qq.ok, true)
    assert.ok(qq.text.includes('TIM1_BDTR'))
  } finally {
    await new Promise((resolve) => server.close(resolve))
  }

  // 5. Verify client.js loads cleanly in DSH's window.__ModuleLoader__ and registers left-sidebar + main page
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
    },
    document: { currentScript: null, body: { hasAttribute: () => false } },
    URL,
    console,
    setTimeout,
  }
  vm.runInNewContext(clientCode, sandbox, { filename: 'client.js' })
  assert.ok(loadedEntry && loadedEntry.id === 'dsh-mcu-docs')
  const fakeReact = {
    createElement: (...args) => args,
    Fragment: Symbol('Fragment'),
    useState: (v) => [v, () => {}],
    useEffect: () => {},
    useCallback: (fn) => fn,
    useMemo: (fn) => fn(),
  }
  const clientExports = loadedEntry.factory((id) => {
    if (id === 'react') return fakeReact
    throw new Error(`Unexpected client require: ${id}`)
  })
  assert.equal(clientExports.name, 'dsh-mcu-docs')
  const registeredSlots = []
  clientExports.apply({
    locale: {
      register: () => () => {},
      bind: () => (k) => (k === 'sidebar.label' ? 'MCU 助手' : k),
    },
    effect: () => {},
    slots: {
      inject: (_name, fn) => fn(),
      register: (opts, comp) => registeredSlots.push({ opts, comp }),
    },
  })
  const sidebarEntry = registeredSlots.find((s) => s.opts.name === 'sidebar.panellist')
  const mainEntry = registeredSlots.find((s) => s.opts.name === 'main')
  assert.ok(sidebarEntry, 'client.js must register sidebar.panellist')
  assert.equal(sidebarEntry.opts.id, 'dsh-mcu-docs')
  assert.equal(sidebarEntry.opts.label(), 'MCU 助手')
  assert.ok(mainEntry && mainEntry.opts.key === 'dsh-mcu-docs', 'client.js must register main panel')

  // 6. Verify locale/zh.json & locale/en.json exist and are valid JSON with Chinese meta
  const zhLocale = JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'locale', 'zh.json'), 'utf8'))
  const enLocale = JSON.parse(fs.readFileSync(path.join(PLUGIN_ROOT, 'locale', 'en.json'), 'utf8'))
  assert.ok(/[\u4e00-\u9fff]/.test(zhLocale.meta.title))
  assert.ok(/[\u4e00-\u9fff]/.test(zhLocale.meta.description))
  assert.ok(enLocale.meta.title.length > 0)

  console.log('dsh-plugin E2E PASS: 10 JSON-Schema tools, HTTP routes, embedded viewer bridge & left-sidebar Chinese UI verified!')
} finally {
  for (const d of disposers) {
    try { d() } catch {}
  }
  bridge.dispose()
}
