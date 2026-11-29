import assert from 'node:assert/strict'
import { apply } from '../src/index.js'

const registered = []
let disposeCb = null

const mockCtx = {
  tools: {
    register(def) {
      registered.push(def)
    },
  },
  on(event, cb) {
    if (event === 'dispose') disposeCb = cb
  },
}

const { bridge } = apply(mockCtx, {
  pythonPath: process.env.PYTHON_EXE || 'python',
  language: 'zh',
})

try {
  assert.equal(registered.length, 10, `Expected 10 tools, got ${registered.length}`)
  const byName = Object.fromEntries(registered.map((t) => [t.name, t]))

  // 1. Live roundtrip: deterministic TIM1_BDTR.DTG dead-time solver
  const calcOut = await byName.mcu_calc_peripheral_timing.execute({
    mode: 'tim_deadtime',
    clk_mhz: 168,
    target_ns: 200,
  })
  assert.ok(calcOut.includes('0x22'), `Expected 0x22 in calc output: ${calcOut}`)

  // 2. Live roundtrip: Cortex-M HardFault decoder + SVD address reverse lookup
  const faultOut = await byName.mcu_decode_fault_registers.execute({
    cfsr: '0x00008200',
    bfar: '0x40010044',
    lang: 'zh',
  })
  assert.ok(faultOut.includes('TIM1_BDTR'), `Expected TIM1_BDTR in fault output: ${faultOut}`)

  // 3. Live roundtrip: Chinese PDF manual line-level search
  const searchOut = await byName.mcu_search_manual.execute({
    query: '死区时间 DTG',
    lang: 'zh',
  })
  assert.ok(searchOut.includes('RM0090_STM32F407_ZH_Excerpt'), `Expected ZH manual hit: ${searchOut}`)

  console.log(`dsh-plugin E2E PASS: ${registered.length} tools registered and verified live!`)
} finally {
  if (disposeCb) disposeCb()
  else bridge.dispose()
}
