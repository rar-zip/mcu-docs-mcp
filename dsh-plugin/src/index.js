import { McuMcpBridge } from './mcpBridge.js'

export const name = 'dsh-mcu-docs'
export const inject = ['tools']

const TEXT_OUTPUT = {
  schema: { type: 'string' },
  render: (_args, value) => [{ type: 'text', text: String(value ?? '') }],
}

const TOOL_SPECS = [
  {
    name: 'mcu_search_manual',
    mcpName: 'search_manual',
    description: 'Search indexed MCU/STM32/sensor PDF manuals (English & Chinese) down to exact [DocID §Section, P.Page, L.Line] citations.',
    parameters: {
      query: { type: 'string', required: true, description: 'Register, bitfield, peripheral, or errata keywords (e.g. "TIMx_BDTR DTG", "死区时间", "I2C1 BUSY").' },
      doc_id: { type: 'string', description: 'Optional indexed document ID filter.' },
      limit: { type: 'number', description: 'Max hits to return (default 5).' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_open_manual_viewer',
    mcpName: 'open_manual_viewer',
    description: 'Locate a specific manual document, page, line range, or query and return its exact rendered page citation metadata.',
    parameters: {
      doc_id: { type: 'string', description: 'Optional indexed document ID.' },
      page: { type: 'number', description: '1-based page number.' },
      line_start: { type: 'number', description: 'First line number to highlight.' },
      line_end: { type: 'number', description: 'Last line number to highlight.' },
      query: { type: 'string', description: 'Optional search query to jump directly to the best matching line.' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_index_pdf_manual',
    mcpName: 'index_pdf_manual',
    description: 'Index a local MCU reference manual, datasheet, errata PDF, or an entire folder of PDFs into SQLite FTS5.',
    parameters: {
      path: { type: 'string', required: true, description: 'Path to a local .pdf file or directory containing PDFs.' },
      doc_id: { type: 'string', description: 'Optional short document ID when indexing a single PDF.' },
      title: { type: 'string', description: 'Optional display title when indexing a single PDF.' },
    },
  },
  {
    name: 'mcu_lookup_register',
    mcpName: 'lookup_register',
    description: 'Look up CMSIS-SVD peripheral registers (multi-hop derivedFrom, <dim> arrays, <cluster>, hex address reverse lookup like 0x40010044) and optionally decode a 32-bit hex value.',
    parameters: {
      query: { type: 'string', required: true, description: 'Register name (TIM1_BDTR, SPI1_SR) or 32-bit hex address (0x40010044).' },
      peripheral: { type: 'string', description: 'Optional peripheral name filter.' },
      decode_hex: { type: 'string', description: 'Optional 32-bit hex value to decode bit-by-bit (e.g. 0x00008C22).' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_lookup_pin_af',
    mcpName: 'lookup_pin_af',
    description: 'Query official STM32_open_pin_data XML for valid GPIO alternate functions by pin (PA9) or signal (TIM1_CH1N, USART1_TX).',
    parameters: {
      query: { type: 'string', required: true, description: 'Pin name or peripheral signal.' },
    },
  },
  {
    name: 'mcu_calc_peripheral_timing',
    mcpName: 'calc_peripheral_timing',
    description: 'Deterministic silicon calculator for TIMx_BDTR.DTG[7:0] 4-range dead-time, PWM PSC/ARR/CCR, USART_BRR, bxCAN CAN_BTR, and FDCAN NBTP/DBTP.',
    parameters: {
      mode: { type: 'string', required: true, description: 'One of: tim_deadtime, tim_pwm, uart_baud, can_bittiming, fdcan_bittiming.' },
      clk_mhz: { type: 'number', required: true, description: 'Input peripheral/timer clock in MHz.' },
      target_ns: { type: 'number', description: 'Target dead-time in nanoseconds (tim_deadtime).' },
      ckd_div: { type: 'number', description: 'TIMx_CR1.CKD clock division: 1, 2, or 4.' },
      target_freq_hz: { type: 'number', description: 'Target PWM frequency in Hz (tim_pwm).' },
      duty_percent: { type: 'number', description: 'PWM duty cycle 0..100 (tim_pwm).' },
      baudrate: { type: 'number', description: 'Target UART baudrate (uart_baud).' },
      oversampling: { type: 'number', description: 'UART oversampling 16 or 8.' },
      bitrate_kbps: { type: 'number', description: 'Target CAN/FDCAN nominal bitrate in kbps.' },
      data_kbps: { type: 'number', description: 'Target FDCAN data-phase bitrate in kbps.' },
      sample_point_pct: { type: 'number', description: 'Target CAN sample point % (default 87.5).' },
      sjw: { type: 'number', description: 'bxCAN SJW 1..4 (enforced <= TS2).' },
    },
  },
  {
    name: 'mcu_decode_fault_registers',
    mcpName: 'decode_fault_registers',
    description: 'Decode ARM Cortex-M SCB->CFSR, HFSR, MMFAR, and BFAR HardFault registers and cross-resolve faulting peripheral addresses via SVD.',
    parameters: {
      cfsr: { type: 'string', description: 'SCB->CFSR 32-bit hex/int (e.g. 0x00008200).' },
      hfsr: { type: 'string', description: 'SCB->HFSR 32-bit hex/int (e.g. 0x40000000).' },
      bfar: { type: 'string', description: 'Optional SCB->BFAR faulting address (e.g. 0x40010044).' },
      mmfar: { type: 'string', description: 'Optional SCB->MMFAR faulting address.' },
      mcu: { type: 'string', description: 'Optional MCU part name to pick matching SVD.' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_diff_project_configs',
    mcpName: 'diff_project_configs',
    description: 'Compute semantic diff between before/after CubeMX .ioc and/or Keil .uvprojx files with derived CAN/FDCAN/UART drift and dropped-file alerts.',
    parameters: {
      ioc_before: { type: 'string', description: 'Path to baseline .ioc file.' },
      ioc_after: { type: 'string', description: 'Path to updated .ioc file.' },
      uvprojx_before: { type: 'string', description: 'Optional baseline .uvprojx file.' },
      uvprojx_after: { type: 'string', description: 'Optional updated .uvprojx file.' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_audit_project',
    mcpName: 'audit_project',
    description: 'Cross-audit an STM32 .ioc (and optional Keil .uvprojx) against silicon bus limits (F0..H7/U5), dead-time shoot-through, CAN/FDCAN timing, pins & Errata PDFs.',
    parameters: {
      ioc_path: { type: 'string', required: true, description: 'Path to CubeMX .ioc file.' },
      uvprojx_path: { type: 'string', description: 'Optional path to Keil .uvprojx file.' },
      lang: { type: 'string', description: 'Output language: auto, zh, or en.' },
    },
  },
  {
    name: 'mcu_fetch_stm32_data',
    mcpName: 'fetch_stm32_data',
    description: 'Download and load official STM32_open_pin_data XML and CMSIS-SVD files for an STM32 part (e.g. STM32G474RETx, STM32H743VITx).',
    parameters: {
      part: { type: 'string', required: true, description: 'STM32 part number or family prefix.' },
    },
  },
]

function cleanArgs(rawArgs, defaultLang) {
  const out = {}
  if (rawArgs && typeof rawArgs === 'object') {
    for (const [k, v] of Object.entries(rawArgs)) {
      if (v !== undefined && v !== null && v !== '') {
        out[k] = v
      }
    }
  }
  if (!out.lang && defaultLang && defaultLang !== 'auto') {
    out.lang = defaultLang
  }
  return out
}

export function buildToolDefinitions(bridge, config = {}) {
  const defaultLang = config.language || 'auto'
  return TOOL_SPECS.map((spec) => ({
    name: spec.name,
    description: spec.description,
    parameters: spec.parameters,
    output: TEXT_OUTPUT,
    async execute(args, exec) {
      const cwd = exec && typeof exec.cwd === 'string' ? exec.cwd : undefined
      return bridge.callTool(spec.mcpName, cleanArgs(args, defaultLang), cwd)
    },
  }))
}

export function apply(ctx, config = {}) {
  const bridge = new McuMcpBridge(config)
  const defs = buildToolDefinitions(bridge, config)

  if (ctx && ctx.tools && typeof ctx.tools.register === 'function') {
    for (const def of defs) {
      try {
        ctx.tools.register(def)
      } catch (err) {
        console.error(`[dsh-mcu-docs] failed to register tool "${def.name}": ${err?.message ?? err}`)
      }
    }
  }

  if (ctx && typeof ctx.on === 'function') {
    ctx.on('dispose', () => bridge.dispose())
  }

  return { bridge, tools: defs }
}
