"""Fetch official STM32CubeMX pin XML and CMSIS-SVD files from ST/community open-data repositories."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from typing import Callable
import urllib.error
import urllib.request


PIN_DATA_LISTING_API = "https://api.github.com/repos/STMicroelectronics/STM32_open_pin_data/contents/mcu"
PIN_DATA_TREE_API = "https://api.github.com/repos/STMicroelectronics/STM32_open_pin_data/git/trees/master?recursive=1"
PIN_DATA_RAW_BASE = "https://raw.githubusercontent.com/STMicroelectronics/STM32_open_pin_data/master/mcu"

SVD_LISTING_API = "https://api.github.com/repos/cmsis-svd/cmsis-svd-data/contents/data/STMicro"
SVD_TREE_API = "https://api.github.com/repos/cmsis-svd/cmsis-svd-data/git/trees/main?recursive=1"
SVD_RAW_BASE = "https://raw.githubusercontent.com/cmsis-svd/cmsis-svd-data/main/data/STMicro"

_CATALOG_TTL_SECONDS = 7 * 24 * 3600


def _default_http_get(url: str, timeout: float = 20.0) -> bytes:
    headers = {
        "User-Agent": "mcu-docs-mcp/0.3.0",
        "Accept": "application/vnd.github+json, application/octet-stream, */*",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token.strip()}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _normalize_query(part: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", part.upper())


def _pick_best_filename(filenames: list[str], query: str, ext: str) -> str | None:
    q = _normalize_query(query)
    if not q:
        return None
    candidates = [fn for fn in filenames if fn.lower().endswith(ext.lower())]
    for fn in candidates:
        if _normalize_query(Path(fn).stem) == q:
            return fn
    scored: list[tuple[int, str]] = []
    for fn in candidates:
        stem_norm = _normalize_query(Path(fn).stem)
        if q in stem_norm or (len(q) >= 9 and stem_norm.startswith(q[:9])):
            scored.append((len(stem_norm), fn))
        elif len(q) >= 7 and stem_norm.startswith(q[:7]):
            scored.append((1000 + len(stem_norm), fn))
    if not scored:
        return None
    scored.sort()
    return scored[0][1]


def _load_catalog_cache(cache_path: Path) -> dict:
    if not cache_path.exists():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_catalog_cache(cache_path: Path, data: dict) -> None:
    try:
        cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _list_repo_filenames(
    cache_key: str,
    cache_path: Path,
    tree_api_url: str,
    tree_prefix: str,
    contents_api_url: str,
    ext: str,
    getter: Callable[[str], bytes],
    use_git_trees: bool,
) -> list[str]:
    now = time.time()
    cache = _load_catalog_cache(cache_path)
    entry = cache.get(cache_key)
    if (
        isinstance(entry, dict)
        and isinstance(entry.get("names"), list)
        and (now - float(entry.get("ts", 0))) < _CATALOG_TTL_SECONDS
    ):
        return [str(n) for n in entry["names"]]

    names: list[str] = []
    if use_git_trees:
        raw_tree = getter(tree_api_url)
        payload = json.loads(raw_tree.decode("utf-8"))
        for item in payload.get("tree", []):
            p = str(item.get("path", ""))
            if p.startswith(tree_prefix) and p.lower().endswith(ext.lower()):
                rel = p[len(tree_prefix) :]
                if "/" not in rel:
                    names.append(rel)
    else:
        raw_list = getter(contents_api_url)
        entries = json.loads(raw_list.decode("utf-8"))
        names = [e["name"] for e in entries if isinstance(e, dict) and "name" in e]

    if names:
        cache[cache_key] = {"ts": now, "names": sorted(set(names))}
        _save_catalog_cache(cache_path, cache)
    return names


def fetch_stm32_open_data(
    mcu_query: str,
    dest_dir: str | Path,
    http_get: Callable[[str], bytes] | None = None,
    use_git_trees: bool | None = None,
) -> dict:
    """Download matching STM32_open_pin_data XML and CMSIS-SVD file for `mcu_query` (e.g. STM32F407VGTx).

    Uses direct raw URL probing + GitHub Git Trees API (avoiding /contents/ 1,000-file truncation)
    and caches repository catalogs locally for 7 days.
    """
    getter = http_get or _default_http_get
    # Default to Git Trees API on live network calls; keep /contents/ compatibility when custom mock http_get is passed unless opted in.
    trees_mode = (http_get is None) if use_git_trees is None else use_git_trees

    base = Path(dest_dir)
    svd_dir = base / "svd"
    pin_dir = base / "pin_db"
    svd_dir.mkdir(parents=True, exist_ok=True)
    pin_dir.mkdir(parents=True, exist_ok=True)
    cache_path = base / "catalog_cache.json"

    result: dict = {
        "query": mcu_query,
        "pin_xml": None,
        "svd_file": None,
        "errors": [],
    }

    q_clean = re.sub(r"[^A-Za-z0-9_-]", "", mcu_query.strip())

    # 1. Fetch Pin XML from STM32_open_pin_data
    try:
        # Zero-API-quota direct raw probe when exact part filename is given (live mode)
        direct_hit = False
        if trees_mode and http_get is None and len(q_clean) >= 9:
            for cand_name in (f"{q_clean}.xml", f"{q_clean.upper()}.xml"):
                try:
                    xml_bytes = getter(f"{PIN_DATA_RAW_BASE}/{cand_name}")
                    if xml_bytes.lstrip().startswith(b"<"):
                        out_xml = pin_dir / cand_name
                        out_xml.write_bytes(xml_bytes)
                        result["pin_xml"] = str(out_xml)
                        direct_hit = True
                        break
                except (urllib.error.URLError, TimeoutError, OSError):
                    continue

        if not direct_hit:
            names = _list_repo_filenames(
                cache_key="stm32_pin_xml",
                cache_path=cache_path,
                tree_api_url=PIN_DATA_TREE_API,
                tree_prefix="mcu/",
                contents_api_url=PIN_DATA_LISTING_API,
                ext=".xml",
                getter=getter,
                use_git_trees=trees_mode,
            )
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
        direct_svd_hit = False
        if trees_mode and http_get is None and len(q_clean) >= 7:
            prefix9 = q_clean[:9].upper()
            for cand_svd in (f"{prefix9}.svd", f"{prefix9}xx.svd", f"{q_clean.upper()}.svd"):
                try:
                    svd_bytes = getter(f"{SVD_RAW_BASE}/{cand_svd}")
                    if svd_bytes.lstrip().startswith(b"<"):
                        out_svd = svd_dir / cand_svd
                        out_svd.write_bytes(svd_bytes)
                        result["svd_file"] = str(out_svd)
                        direct_svd_hit = True
                        break
                except (urllib.error.URLError, TimeoutError, OSError):
                    continue

        if not direct_svd_hit:
            svd_names = _list_repo_filenames(
                cache_key="cmsis_svd_stm32",
                cache_path=cache_path,
                tree_api_url=SVD_TREE_API,
                tree_prefix="data/STMicro/",
                contents_api_url=SVD_LISTING_API,
                ext=".svd",
                getter=getter,
                use_git_trees=trees_mode,
            )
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
