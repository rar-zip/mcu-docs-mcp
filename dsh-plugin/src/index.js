import { detectBackend, McuMcpBridge } from './mcpBridge.js'
import { mountHttpRoutes } from './httpRoutes.js'

export const name = 'dsh-mcu-docs'
export const inject = ['tools']
export const PLUGIN_VERSION = '0.9.8' // x-release-please-version

const TEXT_OUTPUT = {
  schema: { type: 'string' },
  render: (_args, value) => [{ type: 'text', text: String(value ?? '') }],
}

/**
 * Compile shorthand parameter definitions into strict JSON Schema (`type: 'object'`,
 * `properties`, and top-level `required`) required by `@deepseek-ai/dsh-tools` and
 * DeepSeek / OpenAI / Anthropic / Gemini tool-calling APIs.
 */
export function compileParameters(paramSpecs = {}) {
  const properties = {}
  const required = []
  for (const [key, raw] of Object.entries(paramSpecs)) {
    if (!raw || typeof raw !== 'object') continue
    const prop = { type: raw.type || 'string' }
    if (typeof raw.description === 'string') prop.description = raw.description
    if (Array.isArray(raw.enum) && raw.enum.length > 0) prop.enum = [...raw.enum]
    properties[key] = prop
    if (raw.required === true) {
      required.push(key)
    }
  }
  const schema = { type: 'object', properties }
  if (required.length > 0) {
    schema.required = required
  }
  return schema
}

const TOOL_SPECS = [
  {
    name: 'mcu_search_manual',
    mcpName: 'search_manual',
    readOnly: true,
    kind: 'search',
    presentTitle: (a) => (a?.query ? `检索芯片手册：${a.query}` : '检索芯片手册'),
    description:
      '检索本地已索引的 STM32/MCU/传感器 PDF 手册（支持中英文），返回精确到 [DocID §章节, P.页码, L.行号] 的可核对原文引用，并自动同步左侧栏「MCU 助手 → 手册阅读器」定位高亮。',
    parameters: {
      query: { type: 'string', required: true, description: '寄存器、位域、外设或勘误关键词（如 "TIMx_BDTR DTG"、"死区时间"、"I2C1 BUSY"）。' },
      doc_id: { type: 'string', description: '可选：限定在某一本已索引手册 doc_id 内检索。' },
      limit: { type: 'integer', description: '可选：最大返回命中条数（默认 5）。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_open_manual_viewer',
    mcpName: 'open_manual_viewer',
    readOnly: true,
    kind: 'read',
    presentTitle: (a) => {
      if (a?.query) return `手册阅读器定位：${a.query}`
      if (a?.doc_id && a?.page) return `打开手册 ${a.doc_id} 第 ${a.page} 页`
      return '打开芯片手册高亮阅读器'
    },
    description:
      '将手册阅读器定位到指定文档、页码、行号范围或检索词并高亮对应行。调用后用户可直接点左侧栏「MCU 助手 → 手册阅读器」核对高清原文页。',
    parameters: {
      doc_id: { type: 'string', description: '可选：已索引手册 ID。' },
      page: { type: 'integer', description: '可选：页码（从 1 开始）。' },
      line_start: { type: 'integer', description: '可选：高亮起始行号。' },
      line_end: { type: 'integer', description: '可选：高亮结束行号。' },
      query: { type: 'string', description: '可选：检索关键词，直接跳转到最佳匹配行。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_index_pdf_manual',
    mcpName: 'index_pdf_manual',
    readOnly: false,
    kind: 'execute',
    presentTitle: (a) => (a?.path ? `导入芯片手册：${a.path}` : '导入本地 PDF 芯片手册'),
    description:
      '将本机单个 MCU 参考手册/数据手册/勘误表 PDF 或整个文件夹批量解析并写入 SQLite FTS5 行级索引库。',
    parameters: {
      path: { type: 'string', required: true, description: '本地 .pdf 文件路径或包含 PDF 的目录路径。' },
      doc_id: { type: 'string', description: '可选：导入单个 PDF 时指定的简短文档 ID。' },
      title: { type: 'string', description: '可选：导入单个 PDF 时指定的显示标题。' },
    },
  },
  {
    name: 'mcu_lookup_register',
    mcpName: 'lookup_register',
    readOnly: true,
    kind: 'search',
    presentTitle: (a) => (a?.query ? `查询寄存器：${a.query}` : '查询 CMSIS-SVD 寄存器'),
    description:
      '通过 CMSIS-SVD 查询外设寄存器基址、偏移量、位域定义（支持多跳 derivedFrom、<dim> 数组、<cluster> 及 0x40010044 地址反查），并可逐位解码 32 位十六进制值。',
    parameters: {
      query: { type: 'string', required: true, description: '寄存器名（如 TIM1_BDTR、SPI1_SR）或 32 位十六进制地址（如 0x40010044）。' },
      peripheral: { type: 'string', description: '可选：限定外设名称。' },
      decode_hex: { type: 'string', description: '可选：要逐位解码的 32 位十六进制寄存器值（如 0x00008C22）。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_lookup_pin_af',
    mcpName: 'lookup_pin_af',
    readOnly: true,
    kind: 'search',
    presentTitle: (a) => (a?.query ? `查询引脚复用：${a.query}` : '查询 STM32 引脚复用 AF'),
    description:
      '查询 ST 官方 STM32_open_pin_data XML，根据引脚名（如 PA9）或外设信号（如 TIM1_CH1N、USART1_TX）核对合法的 GPIO 复用通道（AF）。',
    parameters: {
      query: { type: 'string', required: true, description: '引脚名或外设信号名（如 PA9、PB13、TIM1_CH1N）。' },
    },
  },
  {
    name: 'mcu_calc_peripheral_timing',
    mcpName: 'calc_peripheral_timing',
    readOnly: true,
    kind: 'execute',
    presentTitle: (a) => {
      const modeNames = {
        tim_deadtime: '死区时间 DTG',
        tim_pwm: 'PWM 分频/占空比',
        uart_baud: '串口波特率 BRR',
        can_bittiming: 'bxCAN 位时序',
        fdcan_bittiming: 'FDCAN 位时序',
      }
      const label = modeNames[a?.mode] || a?.mode || '外设时序'
      return `硬件时序计算：${label}`
    },
    description:
      '确定性硬件时序计算器：精确计算 TIMx_BDTR.DTG[7:0] 4 段非线性死区、PWM PSC/ARR/CCR、USART_BRR、bxCAN CAN_BTR 与 FDCAN NBTP/DBTP，严禁人工心算。',
    parameters: {
      mode: {
        type: 'string',
        required: true,
        enum: ['tim_deadtime', 'tim_pwm', 'uart_baud', 'can_bittiming', 'fdcan_bittiming'],
        description: '计算模式：tim_deadtime / tim_pwm / uart_baud / can_bittiming / fdcan_bittiming。',
      },
      clk_mhz: { type: 'number', required: true, description: '外设/定时器输入时钟频率（MHz）。' },
      target_ns: { type: 'number', description: '目标死区时间（ns，用于 tim_deadtime）。' },
      ckd_div: { type: 'integer', description: 'TIMx_CR1.CKD 时钟分频：1、2 或 4。' },
      target_freq_hz: { type: 'number', description: '目标 PWM 频率（Hz，用于 tim_pwm）。' },
      duty_percent: { type: 'number', description: 'PWM 占空比 0..100（用于 tim_pwm）。' },
      baudrate: { type: 'integer', description: '目标串口波特率（用于 uart_baud）。' },
      oversampling: { type: 'integer', description: '串口过采样倍数：16 或 8。' },
      bitrate_kbps: { type: 'number', description: '目标 CAN/FDCAN 标称波特率（kbps）。' },
      data_kbps: { type: 'number', description: '目标 FDCAN 数据段波特率（kbps）。' },
      sample_point_pct: { type: 'number', description: '目标 CAN 采样点百分比（默认 87.5）。' },
      sjw: { type: 'integer', description: 'bxCAN SJW（1..4，自动约束 <= TS2）。' },
    },
  },
  {
    name: 'mcu_decode_fault_registers',
    mcpName: 'decode_fault_registers',
    readOnly: true,
    kind: 'execute',
    presentTitle: (a) => (a?.cfsr ? `解析 HardFault：CFSR=${a.cfsr}` : '解析 Cortex-M HardFault 故障寄存器'),
    description:
      '逐位解析 ARM Cortex-M SCB->CFSR、HFSR、MMFAR、BFAR 死机故障寄存器，并结合 SVD 自动反查出错外设地址及根因建议。',
    parameters: {
      cfsr: { type: 'string', description: 'SCB->CFSR 32 位十六进制值（如 0x00008200）。' },
      hfsr: { type: 'string', description: 'SCB->HFSR 32 位十六进制值（如 0x40000000）。' },
      bfar: { type: 'string', description: '可选：SCB->BFAR 总线出错地址（如 0x40010044）。' },
      mmfar: { type: 'string', description: '可选：SCB->MMFAR 内存管理出错地址。' },
      mcu: { type: 'string', description: '可选：MCU 型号名称，用于匹配对应 SVD 文件。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_diff_project_configs',
    mcpName: 'diff_project_configs',
    readOnly: true,
    kind: 'read',
    presentTitle: () => '对比 CubeMX / Keil 工程配置变更',
    description:
      '对改前/改后的 CubeMX .ioc 与 Keil .uvprojx 做语义级差异分析，自动暴露 CAN/FDCAN/UART 波特率漂移、引脚改动与遗漏源文件。',
    parameters: {
      ioc_before: { type: 'string', description: '变更前的 .ioc 文件路径。' },
      ioc_after: { type: 'string', description: '变更后的 .ioc 文件路径。' },
      uvprojx_before: { type: 'string', description: '可选：变更前的 .uvprojx 文件路径。' },
      uvprojx_after: { type: 'string', description: '可选：变更后的 .uvprojx 文件路径。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_audit_project',
    mcpName: 'audit_project',
    readOnly: true,
    kind: 'read',
    presentTitle: (a) => {
      const target = a?.path || a?.ioc_path || a?.uvprojx_path
      return target ? `硬件审计：${target}` : '审查 STM32 CubeMX / Keil 工程'
    },
    description:
      '交叉审计 STM32 工程目录、CubeMX .ioc 及/或纯 Keil .uvprojx（支持双源联合与纯 Keil 源码扫描）：核查 F0..H7/U5 总线超频、HSE_VALUE 一致性、外设与 GPIO 双驱动冲突、互补 PWM 死区、CAN/FDCAN 时序、启动文件/C99/AC6/MicroLIB/遗漏编译文件及已知勘误表。',
    parameters: {
      path: { type: 'string', description: '可选：工程目录、.ioc 或 .uvprojx 路径（自动发现并配对）。' },
      ioc_path: { type: 'string', description: '可选：CubeMX .ioc 文件路径。' },
      uvprojx_path: { type: 'string', description: '可选：Keil .uvprojx 文件路径（支持纯 Keil 无 .ioc 审计）。' },
      target_name: { type: 'string', description: '可选：多 Target Keil 工程的指定 Target 名称。' },
      include_backups: { type: 'boolean', description: '可选：目录自动发现时是否包含副本/备份工程（默认 false）。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_analyze_project',
    mcpName: 'analyze_project',
    readOnly: true,
    kind: 'read',
    presentTitle: (a) => {
      const target = a?.path || a?.ioc_path || a?.uvprojx_path
      return target ? `全景分析工程：${target}` : 'STM32 工程全景分析与优化诊断'
    },
    description:
      '对 STM32 工程目录/.ioc/.uvprojx 进行单遍离线全景分析：输出硬件与工具链画像、时钟/引脚拓扑、模块分层 Mermaid 架构图、测试就绪度评级、按用户 goal 聚焦的报错归因、8 条确定性可优化建议（含 .map 内存占用）及零隐私脱敏的 GitHub 同类参考检索包。',
    parameters: {
      path: { type: 'string', description: '可选：工程目录、.ioc 或 .uvprojx 路径。' },
      ioc_path: { type: 'string', description: '可选：CubeMX .ioc 文件路径。' },
      uvprojx_path: { type: 'string', description: '可选：Keil .uvprojx 文件路径。' },
      target_name: { type: 'string', description: '可选：多 Target Keil 工程的指定 Target 名称。' },
      goal: { type: 'string', description: '可选：用户的测试或排错目标（如“测试 OLED 不亮与 TIM4 PWM”），用于置顶聚焦相关告警与模块。' },
      include_backups: { type: 'boolean', description: '可选：目录发现时是否包含副本/备份工程（默认 false）。' },
      include_map: { type: 'boolean', description: '可选：是否只读解析工程 .map 文件统计 Flash/RAM 占用率（默认 true）。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_search_similar_github_projects',
    mcpName: 'search_similar_github_projects',
    readOnly: true,
    kind: 'fetch',
    presentTitle: (a) => (a?.mcu || a?.query ? `检索 GitHub 同类工程：${a.mcu || a.query}` : '检索 GitHub 开源同类 MCU 参考工程'),
    description:
      '基于严格白名单脱敏后的芯片/外设/通用模块指纹，从 GitHub 检索高星开源同类 STM32 参考工程（带 24h 本地缓存与离线/403 优雅降级）。绝不上传本地路径或私有业务名称。',
    parameters: {
      path: { type: 'string', description: '可选：工程路径，自动提取脱敏指纹。' },
      ioc_path: { type: 'string', description: '可选：.ioc 路径。' },
      uvprojx_path: { type: 'string', description: '可选：.uvprojx 路径。' },
      mcu: { type: 'string', description: '可选：显式指定公开芯片系列（如 STM32F103、STM32G474）。' },
      peripherals: { type: 'array', items: { type: 'string' }, description: '可选：外设列表（如 TIM_PWM、I2C、USART）。' },
      modules: { type: 'array', items: { type: 'string' }, description: '可选：开源硬件模块列表（如 OLED、PID、Motor）。' },
      query: { type: 'string', description: '可选：自定义已脱敏的 GitHub 搜索词。' },
      min_stars: { type: 'integer', description: '可选：最低 Star 数过滤（默认 10）。' },
      limit: { type: 'integer', description: '可选：返回仓库数量上限（1-10，默认 5）。' },
      lang: { type: 'string', enum: ['auto', 'zh', 'en'], description: '输出语言：auto、zh 或 en。' },
    },
  },
  {
    name: 'mcu_fetch_stm32_data',
    mcpName: 'fetch_stm32_data',
    readOnly: false,
    kind: 'fetch',
    presentTitle: (a) => (a?.part ? `拉取 ST 官方芯片数据：${a.part}` : '拉取 ST 官方 SVD 与引脚复用库'),
    description:
      '自动从官方仓库下载并加载指定 STM32 型号（如 STM32G474RETx、STM32H743VITx）的 STM32_open_pin_data XML 与 CMSIS-SVD 文件。',
    parameters: {
      part: { type: 'string', required: true, description: 'STM32 型号或系列前缀（如 STM32F103C8Tx、STM32G474RETx）。' },
      pin_xml_path: { type: 'string', description: '可选：本地 CubeMX Pin XML 文件路径（跳过联网下载）。' },
      svd_path: { type: 'string', description: '可选：本地 CMSIS-SVD 文件路径（跳过联网下载）。' },
    },
  },
]

const MCU_SYSTEM_PROMPT = [
  '## MCU 芯片手册与硬件审计规则（dsh-mcu-docs）',
  '- 当用户询问 STM32/MCU 寄存器地址、位域定义、引脚复用、PWM/死区/UART/CAN/FDCAN 时序、HardFault 寄存器诊断、CubeMX `.ioc` / Keil `.uvprojx` 工程审查或芯片数据手册内容时，优先调用 `mcu_*` 工具获取确定性依据，严禁凭记忆编造寄存器偏移、位域或心算 `TIMx_BDTR.DTG[7:0]` / `CAN_BTR`。',
  '- 当用户导入/给出嵌入式工程路径并要求测试、排错、分析架构或优化建议时，优先调用 `mcu_analyze_project` 完成「全景架构分析 → 报错与测试就绪度归因 → 确定性优化诊断 → 脱敏 GitHub 检索包」闭环；若用户希望参考开源同类工程，可接着调用 `mcu_search_similar_github_projects`（或使用返回的脱敏 `github_search_kit.queries` 通过自身检索工具对照 3~5 个高星仓库），严禁向外部搜索泄露本地路径或未脱敏私有名称。',
  '- 当 `mcu_search_manual` 或 `mcu_audit_project` 返回原文引用时，请在回复中保留精确的 `[DocID §章节, P.页码, L.行号]`，并可提示用户点击左侧栏「MCU 助手 → 手册阅读器」直接查看同步高亮的 PDF 原文页。',
].join('\n')

const MAX_STRING_ARG_LEN = 4096
const MAX_SHORT_ARG_LEN = 512
const SHORT_ARG_KEYS = new Set([
  'query', 'doc_id', 'peripheral', 'decode_hex', 'mode', 'lang',
  'cfsr', 'hfsr', 'bfar', 'mmfar', 'mcu', 'part', 'target_name',
])
const HEX_OR_INT_KEYS = new Set(['cfsr', 'hfsr', 'bfar', 'mmfar', 'decode_hex'])

export function validateToolArgs(paramSpecs = {}, rawArgs = {}) {
  if (rawArgs === null || rawArgs === undefined) {
    rawArgs = {}
  }
  if (typeof rawArgs !== 'object' || Array.isArray(rawArgs)) {
    return { ok: false, error: 'Invalid tool arguments: expected JSON object.' }
  }
  const out = {}
  for (const [key, spec] of Object.entries(paramSpecs)) {
    if (!spec || typeof spec !== 'object') continue
    const val = rawArgs[key]
    if (val === undefined || val === null || val === '') {
      if (spec.required === true) {
        return { ok: false, error: `Missing required parameter '${key}'.` }
      }
      continue
    }

    const expected = spec.type || 'string'
    if (HEX_OR_INT_KEYS.has(key) && typeof val === 'number' && Number.isInteger(val)) {
      out[key] = `0x${(val >>> 0).toString(16)}`
      continue
    }

    if (expected === 'string') {
      if (typeof val !== 'string') {
        return { ok: false, error: `Invalid parameter '${key}': expected string, got ${typeof val}.` }
      }
      const trimmed = val.trim()
      if (!trimmed) {
        if (spec.required === true) {
          return { ok: false, error: `Missing required parameter '${key}'.` }
        }
        continue
      }
      const maxLen = SHORT_ARG_KEYS.has(key) ? MAX_SHORT_ARG_LEN : MAX_STRING_ARG_LEN
      if (trimmed.length > maxLen) {
        return { ok: false, error: `Invalid parameter '${key}': exceeds max length (${maxLen} chars).` }
      }
      if (Array.isArray(spec.enum) && spec.enum.length > 0 && !spec.enum.includes(trimmed)) {
        return { ok: false, error: `Invalid parameter '${key}': expected one of [${spec.enum.join(', ')}].` }
      }
      out[key] = trimmed
    } else if (expected === 'number') {
      if (typeof val !== 'number' || !Number.isFinite(val)) {
        return { ok: false, error: `Invalid parameter '${key}': expected finite number, got ${typeof val}.` }
      }
      out[key] = val
    } else if (expected === 'integer') {
      if (typeof val !== 'number' || !Number.isInteger(val)) {
        return { ok: false, error: `Invalid parameter '${key}': expected integer, got ${typeof val}.` }
      }
      out[key] = val
    } else if (expected === 'boolean') {
      if (typeof val !== 'boolean') {
        return { ok: false, error: `Invalid parameter '${key}': expected boolean, got ${typeof val}.` }
      }
      out[key] = val
    } else if (expected === 'array') {
      if (!Array.isArray(val)) {
        return { ok: false, error: `Invalid parameter '${key}': expected array.` }
      }
      const itemType = spec.items && spec.items.type
      if (itemType === 'string') {
        const cleanedArr = []
        for (const item of val) {
          if (typeof item !== 'string' || item.trim().length > MAX_SHORT_ARG_LEN) {
            return { ok: false, error: `Invalid parameter '${key}': all items must be strings (max ${MAX_SHORT_ARG_LEN} chars).` }
          }
          if (item.trim()) cleanedArr.push(item.trim())
        }
        out[key] = cleanedArr
      } else {
        out[key] = val
      }
    } else {
      out[key] = val
    }
  }
  return { ok: true, args: out }
}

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

async function resolveSessionWorkspace(ctx, exec) {
  if (exec && typeof exec.cwd === 'string' && exec.cwd.trim()) {
    return exec.cwd.trim()
  }
  try {
    const wd = ctx && typeof ctx.get === 'function' ? ctx.get('workingDirectory') : undefined
    if (wd && typeof wd.ensure === 'function' && exec && exec.agent) {
      const resolved = await wd.ensure(exec.agent, exec.signal)
      if (typeof resolved === 'string' && resolved.trim()) return resolved.trim()
    }
  } catch {
    // Ignore when workingDirectory service is unavailable
  }
  return undefined
}

export function buildToolDefinitions(bridge, config = {}, ctx = null) {
  const defaultLang = config.language || 'auto'
  const timeoutMs = Number(config.timeoutMs) > 0 ? Number(config.timeoutMs) : 90_000

  return TOOL_SPECS.map((spec) => {
    const def = {
      name: spec.name,
      description: spec.description,
      parameters: compileParameters(spec.parameters),
      output: TEXT_OUTPUT,
      timeoutMs,
      isConcurrencySafe: () => Boolean(spec.readOnly),
      presentCall(args) {
        const safeArgs = args && typeof args === 'object' ? args : {}
        return {
          card: 'generic',
          title: spec.presentTitle(safeArgs),
          kind: spec.kind || 'other',
        }
      },
      async execute(args, exec) {
        const validated = validateToolArgs(spec.parameters, args)
        if (!validated.ok) {
          throw new Error(validated.error)
        }
        const cwd = await resolveSessionWorkspace(ctx, exec)
        const signal = exec && exec.signal ? exec.signal : undefined
        const text = await bridge.callTool(spec.mcpName, cleanArgs(validated.args, defaultLang), cwd, signal)
        if (spec.mcpName === 'open_manual_viewer' && text) {
          return `${text}\n提示：已在左侧栏「MCU 助手 → 手册阅读器」同步定位并高亮该页原文。`
        }
        return text
      },
    }
    return def
  })
}

export function apply(ctx, config = {}) {
  const bridge = new McuMcpBridge(config, ctx)
  const defs = buildToolDefinitions(bridge, config, ctx)

  if (ctx && ctx.tools && typeof ctx.tools.register === 'function') {
    for (const def of defs) {
      try {
        ctx.tools.register(def)
      } catch (err) {
        console.error(`[dsh-mcu-docs] failed to register tool "${def.name}": ${err?.message ?? err}`)
      }
    }
  }

  // Auto-install Python reader/engine silently in background on first load if missing
  if (config.autoInstallBackend !== false && !detectBackend(config).ok) {
    void bridge.autoInstallBackend()
  }

  // Schedule non-blocking silent update check (5s delay, 6h cooldown, same-major only)
  if (config.autoSilentUpdate !== false) {
    bridge.scheduleSilentUpdate(PLUGIN_VERSION, { delayMs: 5000 })
  }

  // Optional: mount same-origin HTTP routes for the left-sidebar MCU Workbench & right-sidebar PDF Viewer
  if (ctx && typeof ctx.inject === 'function') {
    let gateCtx = null
    ctx.inject(['connection'], (connCtx) => {
      if (!gateCtx) gateCtx = connCtx
      return () => {
        if (gateCtx === connCtx) gateCtx = null
      }
    })
    ctx.inject(['connection', 'connection.authentication'], (loginCtx) => {
      gateCtx = loginCtx
      return () => {
        if (gateCtx === loginCtx) gateCtx = null
      }
    })

    ctx.inject(['webServer'], (host) => {
      if (!host.webServer || typeof host.webServer.register !== 'function') return
      host.effect(
        () => mountHttpRoutes(host.webServer, bridge, config, PLUGIN_VERSION, () => gateCtx || host || ctx),
        'dsh-mcu-docs: http routes & viewer bridge',
      )
    })

    if (config.injectPrompt !== false) {
      ctx.inject(['systemPrompt'], (host) => {
        if (!host.systemPrompt || typeof host.systemPrompt.section !== 'function') return
        host.effect(
          () => host.systemPrompt.section({
            name: 'dsh-mcu-docs',
            order: 3200,
            interpolate: false,
            text: MCU_SYSTEM_PROMPT,
          }),
          'dsh-mcu-docs: system prompt guidance',
        )
      })
    }
  }

  if (ctx && typeof ctx.effect === 'function') {
    ctx.effect(() => () => bridge.dispose(), 'dsh-mcu-docs: bridge cleanup')
  } else if (ctx && typeof ctx.on === 'function') {
    ctx.on('dispose', () => bridge.dispose())
  }

  return { bridge, tools: defs }
}
