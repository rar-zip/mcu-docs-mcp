"""Bilingual (zh-CN / en) language resolution and CJK detection helpers."""

from __future__ import annotations

import ctypes
import locale
import os
import re
from typing import Literal

Lang = Literal["zh", "en"]

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def has_cjk(text: str | None) -> bool:
    """Return True if text contains any CJK Unified Ideograph character."""
    return bool(text and _CJK_RE.search(text))


def _detect_system_lang() -> Lang:
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key, "").lower()
        if val.startswith("zh"):
            return "zh"
    try:
        loc = locale.getlocale()[0] or ""
        if str(loc).lower().startswith(("zh", "chinese")):
            return "zh"
    except Exception:
        pass
    if os.name == "nt":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # 0x0804 = zh-CN, 0x0404 = zh-TW, 0x0C04 = zh-HK, 0x1004 = zh-SG
            if (lang_id & 0xFF) == 0x04:
                return "zh"
        except Exception:
            pass
    return "en"


def resolve_lang(explicit: str | None = None, query_hint: str | None = None) -> Lang:
    """Resolve output/UI language ('zh' or 'en') deterministically."""
    if explicit:
        norm = explicit.strip().lower()
        if norm.startswith("zh") or norm == "cn":
            return "zh"
        if norm.startswith("en"):
            return "en"
        if norm == "auto":
            if has_cjk(query_hint):
                return "zh"
            return _detect_system_lang()

    env_val = os.environ.get("MCU_DOCS_LANG", "").strip().lower()
    if env_val.startswith("zh") or env_val == "cn":
        return "zh"
    if env_val.startswith("en"):
        return "en"

    if has_cjk(query_hint):
        return "zh"

    if env_val == "auto":
        return _detect_system_lang()

    return "en"
