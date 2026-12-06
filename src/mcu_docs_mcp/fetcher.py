"""Fetch official STM32CubeMX pin XML and CMSIS-SVD files from ST/community open-data repositories.

Hardened in v0.7.6 (BUG-02):
- Bundled offline static Pin XML index (`static/stm32_pin_xml_index.json`, 2,282 official ST files)
  resolves bracketed ST filenames such as `STM32F103C(8-B)Tx.xml` with ZERO GitHub API quota.
- Separate `q_raw` (preserving parentheses) vs `q_flat`, ST real Flash density-code expansion
  `("4","6","8","B","C","D","E","F","G","H","I")` (1-step & 2-step ranges) and `T6 -> Tx` normalization.
- Supports local offline overrides (`pin_xml_path`, `svd_path`) with zero network calls.
- Supports `GITHUB_TOKEN` / `GH_TOKEN`, single 403 backoff retry, and 7-day `catalog_cache.json`.
"""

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
_STATIC_PIN_INDEX_PATH = Path(__file__).resolve().parent / "static" / "stm32_pin_xml_index.json"
_STATIC_PIN_INDEX_CACHE: list[str] | None = None

# Official ST Flash density code progression (16KB -> 2MB+)
ST_DENSITY_ORDER: tuple[str, ...] = ("4", "6", "8", "B", "C", "D", "E", "F", "G", "H", "I")


def _default_http_get(url: str, timeout: float = 20.0) -> bytes:
    headers = {
        "User-Agent": "mcu-docs-mcp/0.9.0",
        "Accept": "application/vnd.github+json, application/octet-stream, */*",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token.strip()}"

    last_err: Exception | None = None
    for attempt in range(2):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            # Single gentle backoff retry on transient 403/429 secondary rate limit
            if exc.code in (403, 429) and attempt == 0:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait_s = min(2.0, float(retry_after)) if (retry_after and retry_after.isdigit()) else 0.6
                time.sleep(wait_s)
                continue
            raise
    if last_err is not None:
        raise last_err
    raise OSError(f"Failed to fetch URL: {url}")


def _load_static_pin_index() -> list[str]:
    global _STATIC_PIN_INDEX_CACHE
    if _STATIC_PIN_INDEX_CACHE is not None:
        return _STATIC_PIN_INDEX_CACHE
    try:
        if _STATIC_PIN_INDEX_PATH.is_file():
            data = json.loads(_STATIC_PIN_INDEX_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                _STATIC_PIN_INDEX_CACHE = [str(x) for x in data if isinstance(x, str)]
                return _STATIC_PIN_INDEX_CACHE
    except (OSError, json.JSONDecodeError):
        pass
    _STATIC_PIN_INDEX_CACHE = []
    return _STATIC_PIN_INDEX_CACHE


def _normalize_query(part: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", part.upper())


def _normalize_st_part_tail(part_flat: str) -> str:
    """Normalize temperature-grade suffix like STM32F103C8T6 -> STM32F103C8Tx."""
    u = part_flat.upper()
    m = re.match(r"^(STM32[A-Z0-9]{4,7}[A-Z])(\d)$", u)
    if m:
        return f"{m.group(1)}x"
    return part_flat


def _expand_st_pattern_to_regex(stem: str) -> re.Pattern[str] | None:
    """Compile an ST bracketed MCU filename stem like `STM32F103C(8-B)Tx` into a matcher regex."""
    if "(" not in stem:
        return None
    parts: list[str] = []
    idx = 0
    for m in re.finditer(r"\(([^)]+)\)", stem):
        parts.append(re.escape(stem[idx : m.start()]))
        opts = [o.strip() for o in m.group(1).split("-") if o.strip()]
        if opts:
            parts.append("(?:" + "|".join(re.escape(o) for o in opts) + ")")
        else:
            parts.append(re.escape(m.group(0)))
        idx = m.end()
    parts.append(re.escape(stem[idx:]))
    pattern = "^" + "".join(parts) + "$"
    # Allow 'x' wildcard in ST package/temp suffix (e.g. Tx matches T6, Tx, etc.)
    pattern = re.sub(r"x(?=\$)", "[0-9A-Z]", pattern)
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error:
        return None


def _generate_pin_xml_candidates(mcu_query: str) -> list[str]:
    """Build ordered candidate ST Pin XML filenames (preserving brackets + ST density ranges)."""
    q_raw = mcu_query.strip()
    if not q_raw:
        return []
    q_raw_no_ext = re.sub(r"\.xml$", "", q_raw, flags=re.IGNORECASE)
    q_flat = re.sub(r"[^A-Za-z0-9_-]", "", q_raw_no_ext)

    cands: list[str] = []

    def _add(name: str) -> None:
        fn = name if name.lower().endswith(".xml") else f"{name}.xml"
        if fn not in cands:
            cands.append(fn)

    # 1. Exact raw query (supports caller passing STM32F103C(8-B)Tx directly!)
    if "(" in q_raw_no_ext and ")" in q_raw_no_ext:
        _add(q_raw_no_ext)

    # 2. Direct flat & tail-normalized (T6 -> Tx)
    if q_flat:
        _add(q_flat)
        q_tail = _normalize_st_part_tail(q_flat)
        _add(q_tail)
        # Preserve lowercase 'x' in suffix (ST uses 'Tx', 'Vx', 'Ux', 'Yx')
        m_tail = re.match(r"^(STM32[A-Z0-9]+?)([A-Z])([X0-9])$", q_flat.upper())
        if m_tail:
            _add(f"{m_tail.group(1)}{m_tail.group(2)}x")

        # 3. Expand ST Flash density character at position 10 (e.g. STM32F103C [8] Tx)
        #    Pattern: STM32 + family(2) + line(2) + pinCount(1) + flashDensity(1) + pkg(1) + temp(1)
        m_st = re.match(r"^(STM32[A-Z][0-9A-Z]{3}[A-Z])([468BCDEFGHI])([A-Z])([0-9X])?$", q_flat.upper())
        if m_st:
            prefix, density, pkg, temp = m_st.group(1), m_st.group(2), m_st.group(3), (m_st.group(4) or "x")
            suffix = f"{pkg}x" if temp in ("X", "x") or temp.isdigit() else f"{pkg}{temp}"
            try:
                pos = ST_DENSITY_ORDER.index(density)
            except ValueError:
                pos = -1
            if pos >= 0:
                # 1-step bracketed pairs containing `density`: (prev-cur), (cur-next)
                if pos + 1 < len(ST_DENSITY_ORDER):
                    _add(f"{prefix}({density}-{ST_DENSITY_ORDER[pos + 1]}){suffix}")
                if pos - 1 >= 0:
                    _add(f"{prefix}({ST_DENSITY_ORDER[pos - 1]}-{density}){suffix}")
                # 2-step bracketed triples containing `density`: (cur-n1-n2), (p1-cur-n1), (p2-p1-cur)
                if pos + 2 < len(ST_DENSITY_ORDER):
                    _add(f"{prefix}({density}-{ST_DENSITY_ORDER[pos + 1]}-{ST_DENSITY_ORDER[pos + 2]}){suffix}")
                if pos - 1 >= 0 and pos + 1 < len(ST_DENSITY_ORDER):
                    _add(f"{prefix}({ST_DENSITY_ORDER[pos - 1]}-{density}-{ST_DENSITY_ORDER[pos + 1]}){suffix}")
                if pos - 2 >= 0:
                    _add(f"{prefix}({ST_DENSITY_ORDER[pos - 2]}-{ST_DENSITY_ORDER[pos - 1]}-{density}){suffix}")

    return cands


def _pick_best_filename(filenames: list[str], query: str, ext: str) -> str | None:
    q_raw = query.strip()
    q_raw_no_ext = re.sub(rf"{re.escape(ext)}$", "", q_raw, flags=re.IGNORECASE)
    q_flat = _normalize_query(q_raw_no_ext)
    if not q_flat:
        return None
    q_tail_norm = _normalize_query(_normalize_st_part_tail(q_flat))
    candidates = [fn for fn in filenames if fn.lower().endswith(ext.lower())]

    # 1. Exact stem match preserving parentheses (e.g. STM32F103C(8-B)Tx)
    for fn in candidates:
        if Path(fn).stem.upper() == q_raw_no_ext.upper():
            return fn

    # 2. Exact normalized match
    for fn in candidates:
        stem_norm = _normalize_query(Path(fn).stem)
        if stem_norm == q_flat or stem_norm == q_tail_norm:
            return fn

    # 3. Exact ST bracket-pattern match (e.g. STM32F103C8Tx / STM32F103C8T6 -> STM32F103C(8-B)Tx.xml)
    if ext.lower() == ".xml":
        prefix7 = q_flat[:7]
        bracket_hits: list[tuple[int, str]] = []
        for fn in candidates:
            stem = Path(fn).stem
            if "(" not in stem or not stem.upper().startswith(prefix7):
                continue
            rx = _expand_st_pattern_to_regex(stem)
            if rx is not None and (rx.match(q_flat) or rx.match(q_tail_norm)):
                bracket_hits.append((len(stem), fn))
        if bracket_hits:
            bracket_hits.sort()
            return bracket_hits[0][1]

    # 4. Prefix / substring fallback scoring
    scored: list[tuple[int, str]] = []
    for fn in candidates:
        stem_norm = _normalize_query(Path(fn).stem)
        if q_flat in stem_norm or (len(q_flat) >= 9 and stem_norm.startswith(q_flat[:9])):
            scored.append((len(stem_norm), fn))
        elif len(q_flat) >= 7 and stem_norm.startswith(q_flat[:7]):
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
    *,
    pin_xml_path: str | Path | None = None,
    svd_path: str | Path | None = None,
) -> dict:
    """Download or load local STM32_open_pin_data XML and CMSIS-SVD for `mcu_query`.

    Resolution priority for Pin XML (zero GitHub API quota in normal use):
    1. Explicit local `pin_xml_path` (0 network calls).
    2. Bundled offline static index (`stm32_pin_xml_index.json`, 2,282 official ST files) -> direct raw download.
    3. Direct raw URL probing with ST Flash density bracket expansion (`(8-B)`, `(C-E)`, `T6 -> Tx`).
    4. 7-day local `catalog_cache.json` or GitHub API fallback (with `GITHUB_TOKEN` + 403 backoff).
    """
    getter = http_get or _default_http_get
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

    q_raw = (mcu_query or "").strip()
    q_clean = re.sub(r"[^A-Za-z0-9_-]", "", q_raw)

    # T-04 (N-05): short-circuit empty/invalid/unsafe queries with 0 HTTP requests
    if not q_raw and pin_xml_path is None and svd_path is None:
        result["errors"].append(
            "mcu_query is empty; provide an STM32 part number (e.g. 'STM32F103C8Tx') or local pin_xml_path/svd_path."
        )
        return result
    if (
        pin_xml_path is None
        and svd_path is None
        and (
            not q_clean
            or len(q_clean) > 64
            or any(tok in q_raw for tok in ("..", "/", "\\", "://", "\x00"))
        )
    ):
        result["errors"].append(
            f"mcu_query '{q_raw[:40]}' is not a valid STM32 part number; skipping remote lookup."
        )
        return result

    # 1. Pin XML: local override OR offline static index -> direct raw -> API fallback
    if pin_xml_path is not None:
        local_pin = Path(pin_xml_path).expanduser()
        if local_pin.is_dir():
            result["errors"].append(f"pin_xml_path points to a directory, expected an XML file: {local_pin}")
        elif not local_pin.is_file():
            result["errors"].append(f"Local pin_xml_path not found: {local_pin}")
        else:
            result["pin_xml"] = str(local_pin.resolve())
    else:
        try:
            direct_hit = False
            # Fast zero-API-quota path via bundled static index + ST density-range candidates
            if trees_mode and http_get is None and len(q_clean) >= 7:
                probe_list: list[str] = []
                static_names = _load_static_pin_index()
                if static_names:
                    static_match = _pick_best_filename(static_names, q_raw, ".xml")
                    if static_match:
                        probe_list.append(static_match)
                for cand_name in _generate_pin_xml_candidates(q_raw):
                    if cand_name not in probe_list:
                        probe_list.append(cand_name)

                for cand_name in probe_list:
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
                match_xml = _pick_best_filename(names, q_raw, ".xml")
                if match_xml:
                    xml_bytes = getter(f"{PIN_DATA_RAW_BASE}/{match_xml}")
                    out_xml = pin_dir / match_xml
                    out_xml.write_bytes(xml_bytes)
                    result["pin_xml"] = str(out_xml)
                else:
                    result["errors"].append(
                        f"No matching MCU XML found in STM32_open_pin_data for '{mcu_query}'. "
                        "You can pass a local CubeMX XML via pin_xml_path."
                    )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            hint = (
                " (Set GITHUB_TOKEN/GH_TOKEN to raise API quota, or pass a local pin_xml_path.)"
                if "403" in str(exc) or "rate limit" in str(exc).lower()
                else " (Check network connectivity or pass a local pin_xml_path.)"
            )
            result["errors"].append(f"Pin XML fetch failed: {exc}{hint}")

    # 2. CMSIS-SVD: local override OR direct raw -> API fallback
    if svd_path is not None:
        local_svd = Path(svd_path).expanduser()
        if local_svd.is_dir():
            result["errors"].append(f"svd_path points to a directory, expected an SVD file: {local_svd}")
        elif not local_svd.is_file():
            result["errors"].append(f"Local svd_path not found: {local_svd}")
        else:
            result["svd_file"] = str(local_svd.resolve())
    else:
        try:
            direct_svd_hit = False
            if trees_mode and http_get is None and len(q_clean) >= 7:
                prefix9 = q_clean[:9].upper()
                prefix7 = q_clean[:7].upper()
                svd_cands: list[str] = []
                for c in (f"{prefix9}.svd", f"{prefix9}xx.svd", f"{q_clean.upper()}.svd", f"{prefix7}xx.svd"):
                    if c not in svd_cands:
                        svd_cands.append(c)
                for cand_svd in svd_cands:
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
                match_svd = _pick_best_filename(svd_names, q_raw, ".svd")
                if match_svd:
                    svd_bytes = getter(f"{SVD_RAW_BASE}/{match_svd}")
                    out_svd = svd_dir / match_svd
                    out_svd.write_bytes(svd_bytes)
                    result["svd_file"] = str(out_svd)
                else:
                    result["errors"].append(
                        f"No matching SVD found in cmsis-svd-data for '{mcu_query}'. "
                        "You can pass a local CMSIS-SVD file via svd_path."
                    )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            hint = (
                " (Set GITHUB_TOKEN/GH_TOKEN to raise API quota, or pass a local svd_path.)"
                if "403" in str(exc) or "rate limit" in str(exc).lower()
                else " (Check network connectivity or pass a local svd_path.)"
            )
            result["errors"].append(f"SVD fetch failed: {exc}{hint}")

    return result
