"""Privacy-safe project fingerprinting, AI Agent GitHub search kit & optional GitHub repository lookup."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

from .project_ir import ProjectIR

_CACHE_TTL_SECONDS = 86_400  # 24 hours
_HTTP_TIMEOUT_SECONDS = 10

# Strictly curated open-source MCU hardware module whitelist (NEVER emits private filenames or paths!)
_OPEN_HW_DICTIONARY: dict[str, tuple[str, ...]] = {
    "OLED": ("oled", "ssd1306", "sh1106"),
    "SSD1306": ("ssd1306",),
    "MPU6050": ("mpu6050", "mpu6500"),
    "MPU9250": ("mpu9250",),
    "ICM20602": ("icm20602", "icm42688"),
    "BMP280": ("bmp280", "bme280"),
    "DHT11": ("dht11", "dht22"),
    "DS18B20": ("ds18b20",),
    "PID": ("pid",),
    "Encoder": ("encoder", "qei"),
    "Motor": ("motor", "tb6612", "l298n", "drv8301"),
    "BLDC": ("bldc",),
    "FOC": ("foc", "svpwm"),
    "Servo": ("servo", "sg90"),
    "PWM": ("pwm",),
    "RobotCar": ("robot", "car", "chassis", "mecanum", "ackermann"),
    "NRF24L01": ("nrf24",),
    "ESP8266": ("esp8266", "esp32"),
    "Bluetooth": ("hc05", "hc06", "bluetooth", "ble"),
    "LoRa": ("lora", "sx1278"),
    "CANopen": ("canopen",),
    "Modbus": ("modbus",),
    "LCD": ("lcd", "st7789", "ili9341", "tft"),
    "W25Q64": ("w25q", "spiflash"),
    "EEPROM": ("eeprom", "at24c"),
    "SDCard": ("sdcard", "fatfs"),
    "Ultrasonic": ("ultrasonic", "hcsr04", "sr04"),
    "Camera": ("ov7670", "ov2640", "camera"),
    "USB": ("usb", "hid", "cdc"),
    "Bootloader": ("bootloader", "iap"),
}

_ALLOWED_FRAMEWORKS = frozenset({"HAL", "LL", "SPL", "FreeRTOS", "FatFS", "LwIP", "LVGL", "CMSIS"})
_ALLOWED_PERIPHERALS = frozenset({"TIM_PWM", "TIM", "USART", "I2C", "SPI", "CAN", "FDCAN", "ADC", "DAC", "DMA", "RTC"})
_RE_SAFE_MCU_FAMILY = re.compile(r"(?i)^(STM32[A-Z]\d{3}|GD32[A-Z]\d{3}|ESP32[A-Z0-9]*|RP2040|NRF52\d{3}|CH32[A-Z]\d{3})")


def sanitize_mcu_family(raw_mcu: str | None) -> str:
    """Extract ONLY a public, generic MCU family identifier (e.g. 'STM32F103'), never private labels."""
    if not raw_mcu:
        return ""
    m = _RE_SAFE_MCU_FAMILY.match(raw_mcu.strip())
    return m.group(1).upper() if m else ""


def extract_sanitized_fingerprint(
    ir: ProjectIR,
    audit_report: dict | None = None,
    *,
    detected_libraries: list[str] | None = None,
) -> dict:
    """Build a zero-PII, whitelist-only engineering fingerprint from ProjectIR + SourceIndex.

    Guaranteed NEVER to include:
    - local directory names, usernames, Chinese team/project names, absolute paths
    - raw C comments or arbitrary unknown filenames
    """
    mcu_family = sanitize_mcu_family(ir.mcu_name)

    frameworks: list[str] = []
    if detected_libraries:
        for lib in detected_libraries:
            if lib in _ALLOWED_FRAMEWORKS and lib not in frameworks:
                frameworks.append(lib)
    for tgt in ir.targets:
        defs = set(tgt.define_map.keys())
        if "USE_HAL_DRIVER" in defs and "HAL" not in frameworks:
            frameworks.append("HAL")
        if "USE_FULL_LL_DRIVER" in defs and "LL" not in frameworks:
            frameworks.append("LL")
        if "USE_STDPERIPH_DRIVER" in defs and "SPL" not in frameworks:
            frameworks.append("SPL")

    toolchains: list[str] = []
    if ir.has_uvprojx:
        toolchains.append("Keil")
    if ir.has_ioc:
        toolchains.append("STM32CubeMX")

    # Collect peripheral categories strictly from curated set
    periph_cats: set[str] = set()
    raw_periphs: set[str] = set()
    if ir.ioc is not None:
        raw_periphs.update(ir.ioc.get("peripherals", {}).keys())
        for p_info in ir.ioc.get("pins", {}).values():
            sig = str(p_info.get("signal", "")).upper()
            if "_CH" in sig and sig.startswith("TIM"):
                periph_cats.add("TIM_PWM")
    for tgt in ir.targets:
        if tgt.source_index is not None:
            raw_periphs.update(tgt.source_index.detected_peripherals)
            if tgt.source_index.tim_oc_inits:
                periph_cats.add("TIM_PWM")
            if tgt.source_index.has_dma_calls:
                periph_cats.add("DMA")

    for rp in raw_periphs:
        up = rp.upper()
        if up.startswith("FDCAN"):
            periph_cats.add("FDCAN")
        elif up.startswith("CAN"):
            periph_cats.add("CAN")
        elif up.startswith(("USART", "UART", "LPUART")):
            periph_cats.add("USART")
        elif up.startswith("I2C"):
            periph_cats.add("I2C")
        elif up.startswith("SPI"):
            periph_cats.add("SPI")
        elif up.startswith("ADC"):
            periph_cats.add("ADC")
        elif up.startswith("DAC"):
            periph_cats.add("DAC")
        elif up.startswith("DMA"):
            periph_cats.add("DMA")
        elif up.startswith("RTC"):
            periph_cats.add("RTC")
        elif up.startswith("TIM") and "TIM_PWM" not in periph_cats:
            periph_cats.add("TIM")

    # Match ONLY curated open-source hardware module tags against basenames & included headers
    candidate_tokens: set[str] = set()
    for tgt in ir.targets:
        for fp in tgt.files:
            candidate_tokens.add(Path(fp).stem.lower())
        if tgt.source_index is not None:
            for hdr in tgt.source_index.included_headers:
                candidate_tokens.add(Path(hdr).stem.lower())
            for untracked in tgt.source_index.untracked_user_c_files:
                candidate_tokens.add(Path(untracked["name"]).stem.lower())

    modules: list[str] = []
    for canonical, keywords in _OPEN_HW_DICTIONARY.items():
        if any(any(kw in tok for kw in keywords) for tok in candidate_tokens):
            modules.append(canonical)

    # Critical / High issue categories (strictly from rule codes, never raw file paths!)
    top_issue_codes: list[str] = []
    if audit_report:
        for f in audit_report.get("findings", []):
            if f.get("severity") in ("CRITICAL", "HIGH") and f.get("code") not in top_issue_codes:
                top_issue_codes.append(str(f["code"]))

    return {
        "mcu_family": mcu_family or "STM32",
        "frameworks": frameworks,
        "toolchains": toolchains,
        "peripherals": sorted(p for p in periph_cats if p in _ALLOWED_PERIPHERALS),
        "modules": modules[:6],
        "top_issue_codes": top_issue_codes[:3],
    }


def build_github_search_kit(
    fingerprint: dict,
    *,
    zh: bool = True,
) -> dict:
    """Generate 3-tier sanitized GitHub queries and host AI Agent collaboration instructions."""
    mcu = fingerprint.get("mcu_family") or "STM32"
    frameworks = fingerprint.get("frameworks", [])
    periphs = fingerprint.get("peripherals", [])
    modules = fingerprint.get("modules", [])
    issue_codes = fingerprint.get("top_issue_codes", [])

    fw_tok = frameworks[0] if frameworks else "HAL"
    top_mods = [m for m in modules if m not in ("PWM", "Key", "LED")][:2] or modules[:2]
    top_periphs = [p.replace("TIM_PWM", "PWM") for p in periphs[:2]]

    # 1. Exact match query
    exact_parts = [mcu] + top_mods + top_periphs
    if fw_tok in ("HAL", "SPL", "FreeRTOS", "LL"):
        exact_parts.append(fw_tok)
    exact_q = " ".join(dict.fromkeys(exact_parts)) + " language:C"

    # 2. Architecture upgrade query (benchmark against higher-star HAL/DMA/RTOS implementations)
    upgrade_mods = top_mods[:1] + (["DMA"] if "DMA" not in periphs else ["FreeRTOS"])
    upgrade_q = f"{mcu} HAL " + " ".join(dict.fromkeys(upgrade_mods)) + " language:C stars:>20"

    queries: list[dict] = [
        {
            "tier": "exact_match",
            "purpose": "查找同芯片、同外设与同模块的开源同类参考工程" if zh else "Find closely matching open-source reference projects for this MCU and modules",
            "query": exact_q,
        },
        {
            "tier": "architecture_upgrade",
            "purpose": "对标高星开源工程的 HAL/DMA/RTOS 架构与驱动封装" if zh else "Benchmark against high-star HAL/DMA/RTOS open-source reference architectures",
            "query": upgrade_q,
        },
    ]

    # 3. Issue-specific reference query when CRITICAL/HIGH findings exist
    _ISSUE_QUERY_MAP = {
        "TIM_SHOOT_THROUGH_ZERO_DEADTIME": "TIM1 BDTR deadtime complementary PWM",
        "X_PIN_DRIVEN_BY_PERIPH_AND_GPIO": "TIM PWM I2C OLED pin remap",
        "HSE_VALUE_MISMATCH": "HSE_VALUE SystemClock_Config",
        "UV_MICROLIB_PRINTF": "retarget printf __use_no_semihosting",
        "UV_AC6_MIGRATION_RISK": "Keil AC6 armclang migration",
        "CAN_BITRATE_DRIFT": "bxCAN bit timing filter",
        "FDCAN_BITRATE_DRIFT": "FDCAN nominal data bit timing",
    }
    for code in issue_codes:
        hint = _ISSUE_QUERY_MAP.get(code)
        if hint:
            queries.append(
                {
                    "tier": "issue_reference",
                    "purpose": (
                        f"针对当前高危问题 `{code}` 检索成熟排障与修复示例"
                        if zh
                        else f"Reference open-source implementations addressing `{code}`"
                    ),
                    "query": f"{mcu} {hint} language:C",
                }
            )
            break

    agent_guidance = (
        {
            "workflow": [
                "1. 使用下方脱敏后的 `queries[]`，调用 `search_similar_github_projects` 工具（或宿主自带的联网/GitHub 检索能力）查找 3~5 个高星开源同类仓库。",
                "2. 从【目录分层、外设/DMA 驱动写法、引脚分配策略、防卡死/异常处理、Keil/CubeMX 编译配置】5 个维度对照当前工程与开源标杆，输出具体可落地的改进清单。",
                "3. 隐私红线：严禁将用户的本地目录路径、队伍/个人名称、注释或未脱敏私有源码拼入外部搜索请求。",
            ],
            "privacy_guarantee": "所有查询词均严格来自公开芯片/外设/通用模块白名单，零本地路径与私有文件名泄露。",
        }
        if zh
        else {
            "workflow": [
                "1. Use the sanitized `queries[]` below with `search_similar_github_projects` (or your host web/GitHub search tool) to retrieve 3-5 high-star reference repositories.",
                "2. Compare the user's project against those references across 5 dimensions: module layering, peripheral/DMA drivers, pin allocation, fault/hang protection, and compiler flags.",
                "3. Privacy boundary: NEVER include local file paths, user/team names, comments, or unsanitized private code in any external search query.",
            ],
            "privacy_guarantee": "All queries are constructed strictly from a public MCU/peripheral/hardware-module whitelist with zero local paths or private identifiers.",
        }
    )

    return {
        "fingerprint": fingerprint,
        "queries": queries,
        "agent_guidance": agent_guidance,
    }


def _default_github_http_get(url: str) -> bytes:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "mcu-docs-mcp/0.9.0",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT_SECONDS) as resp:
        return resp.read()


def _load_cache(cache_path: Path | None) -> dict:
    if cache_path is None or not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(cache_path: Path | None, cache: dict) -> None:
    if cache_path is None:
        return
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        # Keep cache bounded to 100 most recent keys
        if len(cache) > 100:
            sorted_keys = sorted(cache.keys(), key=lambda k: cache[k].get("ts", 0), reverse=True)[:80]
            cache = {k: cache[k] for k in sorted_keys}
        cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _score_repo(item: dict, expected_tokens: set[str]) -> tuple[float, list[str]]:
    text = " ".join(
        [
            str(item.get("full_name", "")),
            str(item.get("description", "") or ""),
            " ".join(str(t) for t in (item.get("topics") or [])),
        ]
    ).lower()
    matched = sorted(tok for tok in expected_tokens if tok.lower() in text)
    stars = max(0, int(item.get("stargazers_count", 0) or 0))
    lang = str(item.get("language", "") or "")
    pushed = str(item.get("pushed_at", "") or "")

    score = len(matched) * 4.0 + math.log1p(stars) * 1.5
    if lang.lower() in ("c", "c++"):
        score += 2.0
    if pushed >= "2023-01-01":
        score += 1.5
    return round(score, 2), matched


def search_similar_github_projects(
    *,
    query: str | None = None,
    mcu: str | None = None,
    peripherals: list[str] | None = None,
    modules: list[str] | None = None,
    github_search_kit: dict | None = None,
    min_stars: int = 10,
    limit: int = 5,
    cache_dir: str | Path | None = None,
    http_get: Callable[[str], bytes] | None = None,
    lang: str | None = None,
) -> dict:
    """Search GitHub for similar open-source MCU projects with 24h cache & graceful offline/403 fallback."""
    zh = (lang or "zh").lower().startswith("zh")
    eff_limit = max(1, min(10, int(limit or 5)))
    eff_stars = max(0, int(min_stars if min_stars is not None else 10))

    if github_search_kit is None:
        clean_mcu = sanitize_mcu_family(mcu) or ("STM32" if not query else "")
        clean_periphs = [p.upper() for p in (peripherals or []) if p.upper() in _ALLOWED_PERIPHERALS]
        clean_mods = [m for m in (modules or []) if m in _OPEN_HW_DICTIONARY]
        fp = {
            "mcu_family": clean_mcu or "STM32",
            "frameworks": [],
            "toolchains": [],
            "peripherals": clean_periphs,
            "modules": clean_mods,
            "top_issue_codes": [],
        }
        github_search_kit = build_github_search_kit(fp, zh=zh)

    if query and query.strip():
        eff_query = query.strip()
        if "stars:" not in eff_query and eff_stars > 0:
            eff_query = f"{eff_query} stars:>={eff_stars}"
    else:
        base_q = github_search_kit["queries"][0]["query"]
        eff_query = f"{base_q} stars:>={eff_stars}" if (eff_stars > 0 and "stars:" not in base_q) else base_q

    cache_path = (Path(cache_dir) / "github_similar_cache.json") if cache_dir else None
    cache_key = f"{eff_query}|{eff_limit}"
    cache = _load_cache(cache_path)
    now = time.time()
    cached_entry = cache.get(cache_key)
    if isinstance(cached_entry, dict) and (now - float(cached_entry.get("ts", 0))) < _CACHE_TTL_SECONDS:
        return {
            "query": eff_query,
            "cached": True,
            "degraded": False,
            "degrade_reason": None,
            "repositories": cached_entry.get("repositories", [])[:eff_limit],
            "github_search_kit": github_search_kit,
        }

    fetcher = http_get or _default_github_http_get
    encoded_q = urllib.parse.quote(eff_query, safe="")
    url = f"https://api.github.com/search/repositories?q={encoded_q}&sort=stars&order=desc&per_page={min(20, eff_limit * 2)}"

    try:
        raw_bytes = fetcher(url)
        data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        raw_items = data.get("items") if isinstance(data, dict) else []
        items = raw_items if isinstance(raw_items, list) else []
    except urllib.error.HTTPError as err:
        reason = (
            f"GitHub API HTTP {err.code} ({'rate limit exceeded; set GITHUB_TOKEN or let host AI Agent search using github_search_kit' if err.code == 403 else err.reason})"
        )
        return {
            "query": eff_query,
            "cached": False,
            "degraded": True,
            "degrade_reason": reason,
            "repositories": [],
            "github_search_kit": github_search_kit,
        }
    except Exception as err:
        return {
            "query": eff_query,
            "cached": False,
            "degraded": True,
            "degrade_reason": f"Network/GitHub search unavailable ({type(err).__name__}: {err}); use github_search_kit with host AI Agent.",
            "repositories": [],
            "github_search_kit": github_search_kit,
        }

    fp = github_search_kit.get("fingerprint", {})
    expected_tokens = set(
        [fp.get("mcu_family", "")]
        + list(fp.get("peripherals", []))
        + list(fp.get("modules", []))
        + list(fp.get("frameworks", []))
    )
    expected_tokens.discard("")

    ranked: list[tuple[float, dict]] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("full_name"):
            continue
        score, matched = _score_repo(item, expected_tokens)
        ranked.append(
            (
                score,
                {
                    "full_name": str(item["full_name"]),
                    "html_url": str(item.get("html_url", "")),
                    "stars": int(item.get("stargazers_count", 0) or 0),
                    "pushed_at": str(item.get("pushed_at", "") or ""),
                    "language": str(item.get("language", "") or ""),
                    "description": str(item.get("description", "") or "")[:200],
                    "topics": list(item.get("topics") or [])[:8],
                    "relevance_tags": matched,
                    "relevance_score": score,
                },
            )
        )
    ranked.sort(key=lambda pair: (-pair[0], -pair[1]["stars"]))
    repos = [pair[1] for pair in ranked[:eff_limit]]

    cache[cache_key] = {"ts": now, "repositories": repos}
    _save_cache(cache_path, cache)

    return {
        "query": eff_query,
        "cached": False,
        "degraded": False,
        "degrade_reason": None,
        "repositories": repos,
        "github_search_kit": github_search_kit,
    }
