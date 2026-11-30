"""STM32CubeMX .ioc parser producing deterministic structured JSON."""

from __future__ import annotations

from pathlib import Path
import re


def _unescape_ioc(text: str) -> str:
    return (
        text.replace("\\:", ":")
        .replace("\\=", "=")
        .replace("\\ ", " ")
        .replace("\\\\", "\\")
    )


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def parse_ioc_file(path: str | Path) -> dict:
    """Parse an STM32CubeMX .ioc file into normalized, deterministic JSON."""
    ioc_path = Path(path)
    raw_props: dict[str, str] = {}
    with ioc_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            raw_props[_unescape_ioc(key.strip())] = _unescape_ioc(val.strip())

    mcu = {
        "name": raw_props.get("Mcu.Name", ""),
        "user_name": raw_props.get("Mcu.UserName", ""),
        "family": raw_props.get("Mcu.Family", ""),
        "package": raw_props.get("Mcu.Package", ""),
        "project_name": raw_props.get("ProjectManager.ProjectName", ioc_path.stem),
        "toolchain": raw_props.get("ProjectManager.TargetToolchain", ""),
        "hal_version": raw_props.get("MxCube.Version", ""),
    }

    # Extract physical pins (exclude virtual pins VP_*), supporting CubeMX suffixes like PA13 (JTMS-SWDIO), PH0 - OSC_IN
    pin_map: dict[str, dict] = {}
    pin_pattern = re.compile(r"^(P[A-K]\d+(?:[\s_-][A-Za-z0-9_ /()-]+)?)\.([A-Za-z0-9_]+)$")
    for k, v in sorted(raw_props.items()):
        m = pin_pattern.match(k)
        if not m:
            continue
        pin_name, attr = m.group(1).strip(), m.group(2)
        entry = pin_map.setdefault(pin_name, {"pin": pin_name, "signal": "", "label": "", "mode": "", "pull": "", "speed": ""})
        if attr == "Signal":
            entry["signal"] = v
        elif attr == "GPIO_Label":
            entry["label"] = v
        elif attr == "GPIO_Mode":
            entry["mode"] = v
        elif attr == "GPIO_PuPd":
            entry["pull"] = v
        elif attr == "GPIO_Speed":
            entry["speed"] = v
        elif attr == "Locked":
            entry["locked"] = v.lower() == "true"

    # Extract RCC clock frequencies (normalized to MHz + raw Hz), including H7/G4 aliases
    clock_keys: dict[str, tuple[str, ...]] = {
        "hse_hz": ("RCC.HSE_VALUE",),
        "hsi_hz": ("RCC.HSI_VALUE",),
        "sysclk_hz": ("RCC.SYSCLKFreq_VALUE", "RCC.SYSCLKFreq_Value"),
        "hclk_hz": ("RCC.HCLKFreq_VALUE", "RCC.HCLKFreq_Value"),
        "apb1_hz": ("RCC.PCLK1Freq_VALUE", "RCC.APB1Freq_Value"),
        "apb2_hz": ("RCC.PCLK2Freq_VALUE", "RCC.APB2Freq_Value"),
        "apb1_tim_hz": ("RCC.APB1TimFreq_Value", "RCC.TIMG1Freq_Value"),
        "apb2_tim_hz": ("RCC.APB2TimFreq_Value", "RCC.TIMG2Freq_Value"),
        "fdcan_hz": (
            "RCC.FDCANFreq_Value",
            "RCC.FDCAN1Freq_Value",
            "RCC.FDCAN2Freq_Value",
            "Pcc.FDCAN1_CLK",
            "Pcc.FDCAN2_CLK",
        ),
        "pll_m": ("RCC.PLLM",),
        "pll_n": ("RCC.PLLN",),
        "pll_p": ("RCC.PLLP",),
        "pll_q": ("RCC.PLLQ",),
        "ahb_div": ("RCC.AHBCLKDivider",),
        "apb1_div": ("RCC.APB1CLKDivider", "RCC.D2PPRE1"),
        "apb2_div": ("RCC.APB2CLKDivider", "RCC.D2PPRE2"),
    }
    clocks: dict[str, float | str] = {}
    for out_key, ioc_keys in clock_keys.items():
        raw_val = next((raw_props[ik] for ik in ioc_keys if ik in raw_props), None)
        if raw_val is not None:
            num = _parse_float(raw_val)
            clocks[out_key] = num if num is not None else raw_val
            if out_key.endswith("_hz") and num is not None:
                clocks[out_key[:-3] + "_mhz"] = round(num / 1_000_000.0, 4)

    # Extract DMA requests
    dma_requests: dict[str, dict] = {}
    dma_pattern = re.compile(r"^Dma\.([A-Za-z0-9_]+)\.(\d+)\.([A-Za-z0-9_]+)$")
    for k, v in sorted(raw_props.items()):
        m = dma_pattern.match(k)
        if m:
            req_name, idx, attr = m.group(1), m.group(2), m.group(3)
            d_key = f"{req_name}#{idx}"
            item = dma_requests.setdefault(d_key, {"request": req_name, "index": int(idx)})
            item[attr] = v

    # Extract NVIC interrupts
    nvic: dict[str, dict] = {}
    nvic_pattern = re.compile(r"^NVIC\.([A-Za-z0-9_]+)$")
    for k, v in sorted(raw_props.items()):
        m = nvic_pattern.match(k)
        if m and k != "NVIC.PriorityGroup":
            irq = m.group(1)
            parts = v.split(":")
            nvic[irq] = {
                "enabled": parts[0].lower() == "true",
                "preempt_priority": int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None,
                "sub_priority": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None,
                "raw": v,
            }

    # Extract active peripheral IPs & their parameters (excluding RCC, NVIC, Mcu, ProjectManager, Dma)
    ignored_prefixes = {"Mcu", "ProjectManager", "MxCube", "File", "KeepUserPlacement", "PCC", "RCC", "NVIC", "Dma", "VP"}
    peripherals: dict[str, dict[str, str]] = {}
    for k, v in sorted(raw_props.items()):
        if "." not in k:
            continue
        prefix, rest = k.split(".", 1)
        if prefix in ignored_prefixes or pin_pattern.match(k):
            continue
        if prefix.startswith("VP_"):
            continue
        peripherals.setdefault(prefix, {})[rest] = v

    return {
        "source_file": str(ioc_path),
        "mcu": mcu,
        "clocks": clocks,
        "pins": dict(sorted(pin_map.items())),
        "peripherals": dict(sorted(peripherals.items())),
        "dma": dict(sorted(dma_requests.items())),
        "nvic": dict(sorted(nvic.items())),
    }
