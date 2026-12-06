"""Cross-source audit rules combining .ioc, .uvprojx, and compiled C source (BUG-06 / BUG-07)."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .project_ir import ProjectIR, _parse_define_int

# Mapping from CubeMX .ioc peripheral prefix -> HAL/SPL driver filename stem token
_PERIPH_DRIVER_TOKENS: list[tuple[str, tuple[str, ...]]] = [
    ("USART", ("usart", "uart")),
    ("UART", ("uart", "usart")),
    ("LPUART", ("uart",)),
    ("FDCAN", ("fdcan",)),
    ("CAN", ("can",)),
    ("TIM", ("tim",)),
    ("I2C", ("i2c",)),
    ("SPI", ("spi",)),
    ("ADC", ("adc",)),
    ("DAC", ("dac",)),
    ("DMA", ("dma",)),
    ("RTC", ("rtc",)),
    ("IWDG", ("iwdg",)),
    ("WWDG", ("wwdg",)),
]

_RE_DRIVER_C = re.compile(
    r"(?i)^stm32[a-z0-9]+(?:_hal|_ll)?_([a-z0-9]+)\.c$"
)
_RE_PIN_BASE = re.compile(r"^(P[A-K]\d+)")


def _norm_pin(pin_key: str) -> str:
    m = _RE_PIN_BASE.match((pin_key or "").strip().upper())
    return m.group(1) if m else (pin_key or "").strip().upper()


def rule_hse_value_mismatch(ctx: dict[str, Any]) -> list[dict]:
    """HSE_VALUE_MISMATCH (BUG-06 upgraded): .ioc HSE_VALUE vs Keil -DHSE_VALUE vs source #define HSE_VALUE."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    if ir.ioc is None or not ir.targets:
        return []
    ioc_clocks = ir.ioc.get("clocks", {})
    if not isinstance(ioc_clocks.get("hse_hz"), (int, float)):
        return []
    ioc_hse = int(ioc_clocks["hse_hz"])
    findings: list[dict] = []

    for tgt in ir.targets:
        # 1. Compare .ioc HSE_VALUE vs Keil preprocessor define -DHSE_VALUE=...
        keil_hse: int | None = None
        if "HSE_VALUE" in tgt.define_map:
            keil_hse = _parse_define_int(tgt.define_map["HSE_VALUE"])
            if keil_hse is not None and keil_hse != ioc_hse:
                findings.append(
                    {
                        "severity": "CRITICAL",
                        "code": "HSE_VALUE_MISMATCH",
                        "title": (
                            f"晶振宏定义 HSE_VALUE 不一致（.ioc={ioc_hse} Hz vs Keil '{tgt.name}' HSE_VALUE={tgt.define_map['HSE_VALUE']}）"
                            if zh
                            else f"HSE_VALUE mismatch (.ioc={ioc_hse} Hz vs Keil '{tgt.name}' HSE_VALUE={tgt.define_map['HSE_VALUE']})"
                        ),
                        "detail": (
                            "HAL/SPL 库的串口/CAN/SysTick 时基宏依赖 Keil 中的 HSE_VALUE 宏，但 CubeMX PLL 分频按 .ioc 的晶振频率生成，会导致所有外设时序整体错频！"
                            if zh
                            else "HAL/SPL UART/CAN/SysTick timing macros use Keil's HSE_VALUE define, while CubeMX PLL dividers assume .ioc HSE_VALUE. All peripherals will run at the wrong frequency!"
                        ),
                        "citation": None,
                    }
                )

        # 2. Compare .ioc HSE_VALUE vs compiled source effective #define HSE_VALUE
        # (fires when Keil does not override HSE_VALUE with a matching define, or when source unconditionally redefines HSE_VALUE!)
        if tgt.source_index is not None:
            hse_def = tgt.source_index.effective_hse_define()
            if hse_def is not None and hse_def.value_hz != ioc_hse:
                if keil_hse is None or (not hse_def.is_conditional_default):
                    src_loc = f"{Path(hse_def.file).name}:{hse_def.line}"
                    cpu_note = ""
                    cpu_clk = tgt.cpu.get("clock_hz")
                    if isinstance(cpu_clk, int) and cpu_clk > 0 and cpu_clk != ioc_hse:
                        cpu_note = (
                            f"（同时 Keil <Cpu>CLOCK={cpu_clk} Hz 亦不一致）"
                            if zh
                            else f" (Keil <Cpu>CLOCK={cpu_clk} Hz also differs)"
                        )
                    findings.append(
                        {
                            "severity": "CRITICAL",
                            "code": "HSE_VALUE_MISMATCH",
                            "title": (
                                f"晶振频率 HSE_VALUE 跨源冲突（.ioc={ioc_hse} Hz vs 源码 {src_loc}={hse_def.value_hz} Hz）"
                                if zh
                                else f"HSE_VALUE mismatch (.ioc={ioc_hse} Hz vs source {src_loc}={hse_def.value_hz} Hz)"
                            ),
                            "detail": (
                                f"CubeMX .ioc 配置外部晶振为 {ioc_hse / 1e6:g} MHz，但 Keil '{tgt.name}' 实际编译头文件 {src_loc} 中的有效 `#define HSE_VALUE` 为 {hse_def.value_hz / 1e6:g} MHz{cpu_note}，且 Keil 预编译宏未覆盖为 {ioc_hse} Hz，将导致所有外设波特率与 SysTick 时基整体错频！"
                                if zh
                                else f"CubeMX .ioc specifies HSE={ioc_hse / 1e6:g} MHz, while compiled header {src_loc} in Keil '{tgt.name}' defines effective HSE_VALUE={hse_def.value_hz / 1e6:g} MHz{cpu_note} with no matching -DHSE_VALUE override. All peripheral clocks and baudrates will be wrong!"
                            ),
                            "citation": None,
                        }
                    )
    return findings


def rule_pin_driven_by_periph_and_gpio(ctx: dict[str, Any]) -> list[dict]:
    """X_PIN_DRIVEN_BY_PERIPH_AND_GPIO (BUG-07): detect pins simultaneously driven by peripheral AF & GPIO."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    if not ir.targets:
        return []

    # Normalize .ioc pin table if present
    ioc_pin_signals: dict[str, str] = {}
    if ir.ioc is not None:
        for raw_pin, p_info in ir.ioc.get("pins", {}).items():
            sig = str(p_info.get("signal", "") or "").strip()
            if sig:
                ioc_pin_signals[_norm_pin(raw_pin)] = sig

    findings: list[dict] = []
    for tgt in ir.targets:
        sidx = tgt.source_index
        if sidx is None:
            continue

        writes_by_pin: dict[str, list] = {}
        for w in sidx.gpio_pin_writes:
            writes_by_pin.setdefault(w.pin, []).append(w)

        afs_by_pin: dict[str, list] = {}
        for af in sidx.gpio_af_inits:
            afs_by_pin.setdefault(af.pin, []).append(af)

        reported_pins: set[str] = set()

        # Path A: .ioc assigns pin to peripheral signal AND compiled user code performs GPIO write on same pin
        for pin, sig in sorted(ioc_pin_signals.items()):
            if sig.startswith(("GPIO_", "RCC_", "SYS_")):
                continue
            if pin in writes_by_pin:
                w0 = writes_by_pin[pin][0]
                loc = f"{Path(w0.file).name}:{w0.line}"
                reported_pins.add(pin)
                findings.append(
                    {
                        "severity": "HIGH",
                        "code": "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO",
                        "title": (
                            f"[{tgt.name}] 引脚 {pin} 存在外设与 GPIO 双驱动冲突（.ioc={sig} vs 源码 {w0.api} @ {loc}）"
                            if zh
                            else f"[{tgt.name}] Pin {pin} conflict: .ioc peripheral signal {sig} vs GPIO write {w0.api} at {loc}"
                        ),
                        "detail": (
                            f".ioc 已将 {pin} 分配为外设信号 {sig}，但已编译源码 {loc} 仍对该引脚执行 GPIO 写操作（{w0.api}），会造成引脚电平竞争或外设输出被覆盖。"
                            if zh
                            else f".ioc maps {pin} to peripheral signal {sig}, while compiled source at {loc} writes it as GPIO ({w0.api}), causing pin contention."
                        ),
                        "citation": None,
                    }
                )

        # Path B: .ioc assigns pin to GPIO_Output/Input AND compiled user code initializes same pin in AF mode (e.g. TIM4 PWM!)
        for pin, sig in sorted(ioc_pin_signals.items()):
            if pin in reported_pins:
                continue
            if not sig.startswith("GPIO_"):
                continue
            if pin in afs_by_pin:
                af0 = afs_by_pin[pin][0]
                loc = f"{Path(af0.file).name}:{af0.line}"
                tim_hint = ""
                if sidx.tim_oc_inits:
                    tim_list = sorted({h.token for h in sidx.tim_oc_inits[:6]})
                    tim_hint = f"（源码已启用 {', '.join(tim_list)}）" if zh else f" (source enables {', '.join(tim_list)})"
                reported_pins.add(pin)
                findings.append(
                    {
                        "severity": "HIGH",
                        "code": "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO",
                        "title": (
                            f"[{tgt.name}] 引脚 {pin} 存在外设复用与 GPIO 双驱动冲突（.ioc={sig} vs 源码 {af0.api} @ {loc}）"
                            if zh
                            else f"[{tgt.name}] Pin {pin} conflict: .ioc {sig} vs source AF init {af0.api} at {loc}"
                        ),
                        "detail": (
                            f".ioc 将 {pin} 配置为普通引脚 {sig}，但 Keil 已编译源码 {loc} 将同一引脚初始化为外设复用模式（{af0.api}）{tim_hint}，两者存在硬件功能冲突！"
                            if zh
                            else f".ioc configures {pin} as {sig}, whereas compiled Keil source at {loc} initializes {pin} in Alternate Function mode ({af0.api}){tim_hint}."
                        ),
                        "citation": None,
                    }
                )

        # Path C: Within compiled user source itself, same pin is BOTH configured as AF mode AND written as GPIO
        for pin in sorted(set(afs_by_pin.keys()) & set(writes_by_pin.keys())):
            if pin in reported_pins:
                continue
            af0 = afs_by_pin[pin][0]
            w0 = writes_by_pin[pin][0]
            af_loc = f"{Path(af0.file).name}:{af0.line}"
            w_loc = f"{Path(w0.file).name}:{w0.line}"
            reported_pins.add(pin)
            findings.append(
                {
                    "severity": "HIGH",
                    "code": "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO",
                    "title": (
                        f"[{tgt.name}] 引脚 {pin} 在源码中同时被外设复用与 GPIO 驱动（{af0.api} @ {af_loc} vs {w0.api} @ {w_loc}）"
                        if zh
                        else f"[{tgt.name}] Pin {pin} driven by both AF peripheral ({af0.api} @ {af_loc}) and GPIO ({w0.api} @ {w_loc})"
                    ),
                    "detail": (
                        f"已编译源码同时在 {af_loc} 将 {pin} 设为复用功能（{af0.api}），又在 {w_loc} 对其执行 GPIO 写操作（{w0.api}），存在引脚复用与软件模拟双驱动冲突。"
                        if zh
                        else f"Compiled source both initializes {pin} as AF ({af0.api} at {af_loc}) and writes it via GPIO ({w0.api} at {w_loc})."
                    ),
                    "citation": None,
                }
            )

    return findings


def rule_ioc_periph_not_compiled(ctx: dict[str, Any]) -> list[dict]:
    """X_IOC_PERIPH_NOT_COMPILED: enabled .ioc peripheral missing its HAL/SPL driver .c in Keil <Files>."""
    ir: ProjectIR = ctx["ir"]
    zh: bool = ctx["zh"]
    if ir.ioc is None or not ir.targets:
        return []
    periphs = ir.ioc.get("peripherals", {})
    if not periphs:
        return []

    findings: list[dict] = []
    for tgt in ir.targets:
        # Collect compiled HAL/SPL driver module tokens (e.g. "tim", "usart", "i2c", "gpio", "rcc")
        compiled_driver_tokens: set[str] = set()
        for fp in tgt.files:
            if fp in tgt.excluded_files:
                continue
            m = _RE_DRIVER_C.match(Path(fp).name)
            if m:
                compiled_driver_tokens.add(m.group(1).lower())

        # Skip LL header-only or pure register projects (no HAL/SPL driver .c files at all)
        if not compiled_driver_tokens:
            continue
        if "USE_FULL_LL_DRIVER" in tgt.define_map and len(compiled_driver_tokens) <= 2:
            continue

        missing_periphs: list[str] = []
        for p_name in sorted(periphs.keys()):
            p_up = p_name.upper()
            for prefix, expected_tokens in _PERIPH_DRIVER_TOKENS:
                if p_up.startswith(prefix) and (len(p_up) == len(prefix) or p_up[len(prefix)].isdigit()):
                    if not any(tok in compiled_driver_tokens for tok in expected_tokens):
                        missing_periphs.append(f"{p_name} ({'/'.join(expected_tokens)})")
                    break

        if missing_periphs:
            findings.append(
                {
                    "severity": "WARN",
                    "code": "X_IOC_PERIPH_NOT_COMPILED",
                    "title": (
                        f"[{tgt.name}] .ioc 已启用外设但 Keil 未编译对应固件库驱动（{len(missing_periphs)} 项）"
                        if zh
                        else f"[{tgt.name}] {len(missing_periphs)} .ioc peripheral(s) lack corresponding HAL/SPL driver .c in Keil"
                    ),
                    "detail": (
                        f"缺失驱动外设：{', '.join(missing_periphs[:6])}。请确认是否在 Keil 中将对应 stm32*_hal_*.c / stm32*_*.c 加入编译组（若使用 LL 纯头文件驱动可忽略）。"
                        if zh
                        else f"Missing drivers for: {', '.join(missing_periphs[:6])}. Add the corresponding HAL/SPL driver .c files to Keil <Files> (unless using header-only LL drivers)."
                    ),
                    "citation": None,
                }
            )
    return findings
