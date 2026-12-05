"""Unified, hardened primitive parsers and safe path/file I/O for mcu-docs-mcp.

Eliminates duplicated ad-hoc parsing bugs across SVD, HardFault calculators,
STM32CubeMX .ioc files, and Keil .uvprojx XMLs (BUG-01, BUG-03, BUG-05,
BUG-10, BUG-12, BUG-13). Pure Python standard library, zero external deps.
"""

from __future__ import annotations

import math
from pathlib import Path
import re

_RE_HEX_BODY = re.compile(r"^[0-9a-f]+$")
_RE_DEC_BODY = re.compile(r"^[0-9]+$")
_RE_FREQ_UNIT = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(ghz|mhz|khz|hz)?\s*$",
    re.IGNORECASE,
)
_UNIT_MULT = {
    "": 1.0,
    "hz": 1.0,
    "khz": 1_000.0,
    "mhz": 1_000_000.0,
    "ghz": 1_000_000_000.0,
}

_SENSITIVE_SEGMENTS = {
    "windows",
    "system32",
    "syswow64",
    "win.ini",
    "boot.ini",
    "sam",
    "passwd",
    "shadow",
    ".ssh",
}
_SENSITIVE_SUBSTRINGS = (
    "/etc/passwd",
    "/etc/shadow",
    "/windows/",
    "/system32/",
    "/syswow64/",
)


def parse_mcu_int(
    value: int | str | None,
    default: int | None = None,
    *,
    prefer_hex: bool = False,
    strict: bool = False,
) -> int | None:
    """Parse MCU/SVD/register integers robustly without crashing on leading-zero hex.

    Supports:
    - Python ``int`` (excluding ``bool``)
    - Prefixed literals: ``0x...``, ``0b...``, ``0o...``, CMSIS-SVD ``#10xx`` binary
    - Pure zero strings: ``"0"``, ``"00000000"`` -> ``0``
    - Unprefixed leading-zero hex (real ST SVD e.g. ``"00000010"`` -> ``0x10``,
      ``"00000020"`` -> ``0x20``)
    - Unprefixed hex containing ``a-f`` (e.g. ``"00008200"``, ``"deadbeef"``)
    - When ``prefer_hex=True`` (for 32-bit debugger register snapshots such as
      ``decode_cortex_m_fault(hfsr="40000000")``): 8-digit hex strings are parsed
      in base 16 (``"40000000"`` -> ``0x40000000``) instead of decimal.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        if strict:
            raise ValueError(f"Boolean is not a valid MCU integer: {value!r}")
        return default
    if isinstance(value, int):
        return value

    raw = str(value).strip()
    if not raw:
        return default

    sign = 1
    body = raw
    if body[0] in "+-":
        if body[0] == "-":
            sign = -1
        body = body[1:].strip()
        if not body:
            if strict:
                raise ValueError(f"Invalid MCU integer: {value!r}")
            return default

    low = body.lower().replace("_", "")

    try:
        if low.startswith("0x"):
            return sign * int(low[2:], 16)
        if low.startswith("0b"):
            return sign * int(low[2:], 2)
        if low.startswith("0o"):
            return sign * int(low[2:], 8)
        if low.startswith("#"):
            bits = low[1:].replace("x", "0")
            return sign * int(bits, 2)

        # Pure zeros (e.g. "0", "00000000")
        if all(ch == "0" for ch in low):
            return 0

        # Leading-zero unprefixed hex (e.g. ST SVD resetValue="00000010", CFSR="00008200")
        if low.startswith("0") and _RE_HEX_BODY.match(low):
            return sign * int(low, 16)

        # Prefer base-16 for 8-digit 32-bit register dumps (e.g. HFSR="40000000")
        if prefer_hex and len(low) == 8 and _RE_HEX_BODY.match(low):
            return sign * int(low, 16)

        # Plain decimal integer
        if _RE_DEC_BODY.match(low):
            return sign * int(low, 10)

        # Unprefixed hex containing a-f (e.g. "deadbeef", "8a00")
        if _RE_HEX_BODY.match(low):
            return sign * int(low, 16)

        return sign * int(low, 0)
    except ValueError:
        if strict:
            raise ValueError(f"Invalid MCU integer: {value!r}") from None
        return default


def parse_freq_hz(raw: str | float | int | None) -> tuple[float | None, str | None]:
    """Parse an MCU clock frequency into Hz and return ``(hz_value, diagnostic_code)``.

    Diagnostic codes:
    - ``None``: clean canonical positive numeric Hz
    - ``"NORMALIZED_FORMAT"``: parsed after normalizing commas (``8,000,000``) or
      unit suffixes (``72MHz``, ``500kHz``, ``8 MHz``)
    - ``"EMPTY_CLOCK"``: empty or ``None`` input
    - ``"NON_POSITIVE_CLOCK"``: zero or negative frequency (rejected, returns ``None``)
    - ``"INVALID_NUMERIC"``: unparseable, ``NaN``, or ``Inf``
    """
    if raw is None:
        return None, "EMPTY_CLOCK"
    if isinstance(raw, bool):
        return None, "INVALID_NUMERIC"
    if isinstance(raw, (int, float)):
        val = float(raw)
        if not math.isfinite(val):
            return None, "INVALID_NUMERIC"
        if val <= 0.0:
            return None, "NON_POSITIVE_CLOCK"
        return val, None

    text = str(raw).strip()
    if not text:
        return None, "EMPTY_CLOCK"

    m = _RE_FREQ_UNIT.match(text)
    if not m:
        return None, "INVALID_NUMERIC"

    num_str, unit_raw = m.group(1), (m.group(2) or "").lower()
    had_comma = "," in num_str
    clean_num = num_str.replace(",", "")
    try:
        val = float(clean_num)
    except ValueError:
        return None, "INVALID_NUMERIC"

    if not math.isfinite(val):
        return None, "INVALID_NUMERIC"
    if val <= 0.0:
        return None, "NON_POSITIVE_CLOCK"

    hz = val * _UNIT_MULT[unit_raw]
    if not math.isfinite(hz) or hz <= 0.0:
        return None, "INVALID_NUMERIC"

    diag = "NORMALIZED_FORMAT" if (had_comma or bool(unit_raw)) else None
    return hz, diag


def resolve_safe_path(
    base_dir: Path,
    rel_path: str,
    *,
    max_parent_hops: int = 4,
) -> tuple[Path | None, str | None]:
    """Validate and resolve a project-referenced relative path against traversal attacks.

    Returns ``(resolved_path, violation_reason)`` where ``violation_reason`` is ``None``
    if the path is safe to read, or a descriptive machine-readable reason string if rejected.
    """
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None, "EMPTY_PATH"
    if "\x00" in rel_path or any(ord(ch) < 32 for ch in rel_path):
        return None, "CONTROL_CHAR_IN_PATH"

    norm = rel_path.strip().replace("\\", "/")

    # Reject UNC paths or root-relative paths escaping base_dir
    if norm.startswith("//"):
        return None, "UNC_PATH_REJECTED"

    base_resolved = Path(base_dir).resolve()

    # Check Windows drive letter or POSIX absolute path
    is_win_abs = bool(re.match(r"^[A-Za-z]:/", norm)) or bool(re.match(r"^[A-Za-z]:$", norm))
    is_win_drive_rel = bool(re.match(r"^[A-Za-z]:[^/]", norm))
    is_posix_abs = norm.startswith("/")

    if is_win_drive_rel:
        return None, "WINDOWS_DRIVE_RELATIVE_PATH_REJECTED"

    # Reject Windows Alternate Data Streams (e.g. "main.c:evil_stream") or stray colons outside leading drive prefix
    colon_check = norm[2:] if is_win_abs else norm
    if ":" in colon_check:
        return None, "WINDOWS_ADS_OR_COLON_IN_PATH"

    low_norm = norm.lower()
    for sub in _SENSITIVE_SUBSTRINGS:
        if sub in low_norm:
            return None, "PATH_TRAVERSAL_SENSITIVE_TARGET"

    parts = [p for p in norm.split("/") if p and p != "."]
    for seg in parts:
        seg_clean = seg.lower().rstrip(". ")
        if seg_clean in _SENSITIVE_SEGMENTS:
            return None, "PATH_TRAVERSAL_SENSITIVE_TARGET"

    if is_win_abs or is_posix_abs:
        try:
            cand = Path(norm).resolve()
        except OSError:
            return None, "INVALID_PATH"
        # Allow absolute path only if it stays inside base_dir
        try:
            cand.relative_to(base_resolved)
            return cand, None
        except ValueError:
            return None, "ABSOLUTE_PATH_OUTSIDE_PROJECT"

    # Track maximum upward depth relative to base_dir
    depth = 0
    max_up = 0
    for seg in parts:
        if seg == "..":
            depth -= 1
            if -depth > max_up:
                max_up = -depth
        else:
            depth += 1

    if max_up > max_parent_hops:
        return None, f"PATH_TRAVERSAL_EXCESS_PARENT_HOPS ({max_up} > {max_parent_hops})"

    try:
        candidate = (base_resolved / norm).resolve()
    except OSError:
        return None, "INVALID_PATH"

    # Cross-drive escape check (Windows)
    if base_resolved.drive and candidate.drive and candidate.drive.lower() != base_resolved.drive.lower():
        return None, "PATH_TRAVERSAL_CROSS_DRIVE"

    # Guard against escaping all the way to filesystem root (e.g. C:\win.ini or /etc/passwd)
    if len(candidate.parts) <= 2 and max_up > 0:
        return None, "PATH_TRAVERSAL_FILESYSTEM_ROOT"

    # Re-check resolved path segments against sensitive OS directories
    for seg in candidate.parts:
        if seg.lower() in _SENSITIVE_SEGMENTS:
            return None, "PATH_TRAVERSAL_SENSITIVE_TARGET"

    return candidate, None


def read_text_safe(path: str | Path, *, max_bytes: int = 1_048_576) -> tuple[str, str]:
    """Safely read a text file with directory check, size cap, and UTF-8 -> GB18030 fallback."""
    p = Path(path)
    if p.is_dir():
        raise IsADirectoryError(f"Expected a file, but got a directory: {p}")
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")

    with p.open("rb") as fh:
        raw = fh.read(max_bytes + 1)

    if len(raw) > max_bytes:
        raw = raw[:max_bytes]

    # Try UTF-8 (handling UTF-8 BOM cleanly)
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace"), "gb18030"
