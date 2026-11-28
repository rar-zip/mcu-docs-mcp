"""Fetch official STM32CubeMX pin XML and CMSIS-SVD files from ST/community open-data repositories."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Callable
import urllib.error
import urllib.request


PIN_DATA_LISTING_API = "https://api.github.com/repos/STMicroelectronics/STM32_open_pin_data/contents/mcu"
PIN_DATA_RAW_BASE = "https://raw.githubusercontent.com/STMicroelectronics/STM32_open_pin_data/master/mcu"
SVD_LISTING_API = "https://api.github.com/repos/cmsis-svd/cmsis-svd-data/contents/data/STMicro"
SVD_RAW_BASE = "https://raw.githubusercontent.com/cmsis-svd/cmsis-svd-data/main/data/STMicro"


def _default_http_get(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "mcu-docs-mcp/0.1.0",
            "Accept": "application/vnd.github+json, application/octet-stream, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _normalize_query(part: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", part.upper())


def _pick_best_filename(filenames: list[str], query: str, ext: str) -> str | None:
    q = _normalize_query(query)
    if not q:
        return None
    candidates = [fn for fn in filenames if fn.lower().endswith(ext.lower())]
    # Exact stem match
    for fn in candidates:
        if _normalize_query(Path(fn).stem) == q:
            return fn
    # Prefix / substring match scored by overlap length
    scored: list[tuple[int, str]] = []
    for fn in candidates:
        stem_norm = _normalize_query(Path(fn).stem)
        if q in stem_norm or stem_norm.startswith(q[:9]):
            scored.append((len(stem_norm), fn))
        elif len(q) >= 7 and stem_norm.startswith(q[:7]):
            scored.append((1000 + len(stem_norm), fn))
    if not scored:
        return None
    scored.sort()
    return scored[0][1]


def fetch_stm32_open_data(
    mcu_query: str,
    dest_dir: str | Path,
    http_get: Callable[[str], bytes] | None = None,
) -> dict:
    """Download matching STM32_open_pin_data XML and CMSIS-SVD file for `mcu_query` (e.g. STM32F407VGTx)."""
    getter = http_get or _default_http_get
    base = Path(dest_dir)
    svd_dir = base / "svd"
    pin_dir = base / "pin_db"
    svd_dir.mkdir(parents=True, exist_ok=True)
    pin_dir.mkdir(parents=True, exist_ok=True)

    result: dict = {
        "query": mcu_query,
        "pin_xml": None,
        "svd_file": None,
        "errors": [],
    }

    # 1. Fetch Pin XML from STM32_open_pin_data
    try:
        listing_bytes = getter(PIN_DATA_LISTING_API)
        entries = json.loads(listing_bytes.decode("utf-8"))
        names = [e["name"] for e in entries if isinstance(e, dict) and "name" in e]
        match_xml = _pick_best_filename(names, mcu_query, ".xml")
        if match_xml:
            xml_bytes = getter(f"{PIN_DATA_RAW_BASE}/{match_xml}")
            out_xml = pin_dir / match_xml
            out_xml.write_bytes(xml_bytes)
            result["pin_xml"] = str(out_xml)
        else:
            result["errors"].append(f"No matching MCU XML found in STM32_open_pin_data for '{mcu_query}'.")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        result["errors"].append(f"Pin XML fetch failed: {exc}")

    # 2. Fetch CMSIS-SVD from cmsis-svd-data
    try:
        svd_listing = getter(SVD_LISTING_API)
        svd_entries = json.loads(svd_listing.decode("utf-8"))
        svd_names = [e["name"] for e in svd_entries if isinstance(e, dict) and "name" in e]
        match_svd = _pick_best_filename(svd_names, mcu_query, ".svd")
        if match_svd:
            svd_bytes = getter(f"{SVD_RAW_BASE}/{match_svd}")
            out_svd = svd_dir / match_svd
            out_svd.write_bytes(svd_bytes)
            result["svd_file"] = str(out_svd)
        else:
            result["errors"].append(f"No matching SVD found in cmsis-svd-data for '{mcu_query}'.")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        result["errors"].append(f"SVD fetch failed: {exc}")

    return result
