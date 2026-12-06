"""Cross-project MCU hardware auditor combining .ioc, .uvprojx, C sources, SVD, Pin XML, and PDF Errata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .discovery import AmbiguousProjectError, discover_project
from .i18n import resolve_lang
from .ioc_parser import parse_ioc_file
from .pdf_index import ManualIndex
from .pin_af import PinDatabase
from .project_ir import ProjectIR, build_project_ir
from .rules_cross import (
    rule_hse_value_mismatch,
    rule_ioc_periph_not_compiled,
    rule_pin_driven_by_periph_and_gpio,
)
from .rules_ioc import (
    rule_bxcan_timing,
    rule_clock_limits,
    rule_errata,
    rule_fdcan_timing,
    rule_ioc_diagnostics,
    rule_pin_af_and_duplicate,
    rule_tim_deadtime,
    rule_uart_baud,
)
from .rules_uv import (
    rule_source_file_truncated,
    rule_uv_ac6_migration_risk,
    rule_uv_broken_file_ref,
    rule_uv_c99_required,
    rule_uv_define_conflict,
    rule_uv_device_memory_mismatch,
    rule_uv_microlib_printf,
    rule_uv_source_not_compiled,
    rule_uv_startup_mismatch,
    rule_uv_unsafe_paths,
    rule_uv_xtal_clock_inconsistent,
)
from .silicon_profiles import resolve_silicon_profile
from .source_scanner import scan_target_sources
from .svd_index import SvdDatabase
from .uvprojx_parser import parse_uvprojx_file

VALID_SEVERITIES = frozenset({"CRITICAL", "HIGH", "WARN", "INFO"})


@dataclass(frozen=True)
class RuleSpec:
    code: str
    category: str  # "clock" | "memory" | "compile" | "pin" | "path" | "errata" | "config"
    requires: frozenset[str]
    fn: Callable[[dict[str, Any]], list[dict]]
    default_confidence: float = 0.99


RULE_REGISTRY: tuple[RuleSpec, ...] = (
    # --- IOC rules (19 rule codes across 8 modular runners) ---
    RuleSpec("IOC_DIAGNOSTICS", "config", frozenset({"ioc"}), rule_ioc_diagnostics, 0.99),
    RuleSpec("CLOCK_LIMITS", "clock", frozenset({"ioc"}), rule_clock_limits, 0.99),
    RuleSpec("PIN_AF_AND_DUPLICATE", "pin", frozenset({"ioc"}), rule_pin_af_and_duplicate, 0.99),
    RuleSpec("TIM_SHOOT_THROUGH_ZERO_DEADTIME", "clock", frozenset({"ioc"}), rule_tim_deadtime, 0.99),
    RuleSpec("BXCAN_TIMING", "clock", frozenset({"ioc"}), rule_bxcan_timing, 0.99),
    RuleSpec("FDCAN_TIMING", "clock", frozenset({"ioc"}), rule_fdcan_timing, 0.99),
    RuleSpec("UART_BAUD_ERROR", "clock", frozenset({"ioc"}), rule_uart_baud, 0.99),
    RuleSpec("SILICON_ERRATA", "errata", frozenset({"ioc", "manual"}), rule_errata, 0.95),
    # --- Keil .uvprojx rules (10 runners covering 9 UV_* + path security) ---
    RuleSpec("UV_UNSAFE_PATH_TRAVERSAL", "path", frozenset({"uvprojx"}), rule_uv_unsafe_paths, 0.99),
    RuleSpec("UV_DEVICE_MEMORY_MISMATCH", "memory", frozenset({"uvprojx"}), rule_uv_device_memory_mismatch, 0.99),
    RuleSpec("UV_XTAL_CLOCK_INCONSISTENT", "clock", frozenset({"uvprojx"}), rule_uv_xtal_clock_inconsistent, 0.95),
    RuleSpec("UV_STARTUP_MISMATCH", "compile", frozenset({"uvprojx"}), rule_uv_startup_mismatch, 0.99),
    RuleSpec("UV_C99_REQUIRED", "compile", frozenset({"uvprojx", "source"}), rule_uv_c99_required, 0.85),
    RuleSpec("UV_AC6_MIGRATION_RISK", "compile", frozenset({"uvprojx", "source"}), rule_uv_ac6_migration_risk, 0.85),
    RuleSpec("UV_MICROLIB_PRINTF", "compile", frozenset({"uvprojx", "source"}), rule_uv_microlib_printf, 0.85),
    RuleSpec("UV_BROKEN_FILE_REF", "path", frozenset({"uvprojx"}), rule_uv_broken_file_ref, 0.99),
    RuleSpec("UV_SOURCE_NOT_COMPILED", "compile", frozenset({"uvprojx", "source"}), rule_uv_source_not_compiled, 0.85),
    RuleSpec("SOURCE_FILE_TRUNCATED", "compile", frozenset({"uvprojx", "source"}), rule_source_file_truncated, 0.99),
    RuleSpec("UV_DEFINE_CONFLICT", "compile", frozenset({"uvprojx"}), rule_uv_define_conflict, 0.99),
    # --- Cross-source rules (BUG-06 / BUG-07 / driver completeness) ---
    RuleSpec("HSE_VALUE_MISMATCH", "clock", frozenset({"ioc", "uvprojx"}), rule_hse_value_mismatch, 0.99),
    RuleSpec("X_PIN_DRIVEN_BY_PERIPH_AND_GPIO", "pin", frozenset({"uvprojx", "source"}), rule_pin_driven_by_periph_and_gpio, 0.85),
    RuleSpec("X_IOC_PERIPH_NOT_COMPILED", "compile", frozenset({"ioc", "uvprojx"}), rule_ioc_periph_not_compiled, 0.95),
)

_SKIP_REASON_MAP = {
    "ioc": "SKIPPED_NEEDS_IOC",
    "uvprojx": "SKIPPED_NEEDS_UVPROJX",
    "source": "SKIPPED_NEEDS_SOURCE",
    "manual": "SKIPPED_NEEDS_MANUAL",
    "svd": "SKIPPED_NEEDS_SVD",
    "pin_db": "SKIPPED_NEEDS_PIN_DB",
}


def _normalize_severity(sev: str) -> str:
    up = (sev or "INFO").upper()
    if up == "WARNING":
        return "WARN"
    return up if up in VALID_SEVERITIES else "WARN"


def _run_audit_pipeline(
    ioc_path: str | Path | None = None,
    uvprojx_path: str | Path | None = None,
    svd_db: SvdDatabase | None = None,
    pin_db: PinDatabase | None = None,
    manual_index: ManualIndex | None = None,
    lang: str | None = None,
    *,
    path: str | Path | None = None,
    target_name: str | None = None,
    svd_resolver: Callable[[str | None], SvdDatabase | None] | None = None,
    pin_db_resolver: Callable[[str | None], PinDatabase | None] | None = None,
    include_backups: bool = False,
) -> tuple[dict, ProjectIR, Any, SvdDatabase | None, PinDatabase | None]:
    """Internal single-pass audit pipeline shared by audit_project() and analyze_project()."""
    zh = resolve_lang(lang) == "zh"

    disc = discover_project(
        path=path,
        ioc_path=ioc_path,
        uvprojx_path=uvprojx_path,
        include_backups=include_backups,
    )

    findings: list[dict] = []
    ioc: dict | None = None
    uv: dict | None = None

    if disc.ioc_path is not None:
        ioc = parse_ioc_file(disc.ioc_path)

    if disc.uvprojx_path is not None:
        try:
            uv = parse_uvprojx_file(disc.uvprojx_path, project_root=disc.project_root)
        except Exception as err:
            findings.append(
                {
                    "severity": "CRITICAL",
                    "code": "UVPROJX_PARSE_ERROR",
                    "category": "config",
                    "confidence": 0.99,
                    "title": (
                        f"Keil 工程文件解析失败: {disc.uvprojx_path.name}"
                        if zh
                        else f"Failed to parse Keil project: {disc.uvprojx_path.name}"
                    ),
                    "detail": (
                        f"无法解析 .uvprojx XML（请核查文件是否损坏或存在 Git 合并冲突标记）: {err}"
                        if zh
                        else f"Could not parse .uvprojx XML (check file integrity or Git merge conflict markers): {err}"
                    ),
                    "citation": None,
                }
            )

    ir = build_project_ir(
        project_root=disc.project_root,
        mode=disc.mode,
        ioc=ioc,
        uv=uv,
        ioc_file=str(disc.ioc_path) if disc.ioc_path else None,
        uvprojx_file=str(disc.uvprojx_path) if disc.uvprojx_path else None,
        target_name=target_name,
        pairing_tier=disc.pairing_tier,
        ignored_copies=disc.ignored_copies,
    )
    if disc.diagnostics:
        ir.diagnostics.extend(disc.diagnostics)

    # Single-pass C source scan for each Keil target (bounded inside project_root)
    for tgt in ir.targets:
        tgt.source_index = scan_target_sources(tgt, ir.project_root)
        if tgt.source_index.truncated_files:
            for t_item in tgt.source_index.truncated_files:
                ir.diagnostics.append(
                    {
                        "code": "SOURCE_FILE_TRUNCATED",
                        "severity": "WARN",
                        "target": tgt.name,
                        "file": t_item["rel_path"],
                        "total_bytes": t_item["total_bytes"],
                        "read_bytes": t_item["read_bytes"],
                        "limit_bytes": t_item["limit_bytes"],
                    }
                )
        hse_def = tgt.source_index.effective_hse_define()
        if hse_def is not None:
            ir.put(
                tgt.clocks,
                "hse_hz",
                hse_def.value_hz,
                origin="source",
                locator=f"{hse_def.file}:{hse_def.line}",
                note="conditional_default" if hse_def.is_conditional_default else "unconditional",
            )
            if "hse_hz" not in ir.clocks or not hse_def.is_conditional_default:
                ir.put(
                    ir.clocks,
                    "hse_hz",
                    hse_def.value_hz,
                    origin="source",
                    locator=f"{hse_def.file}:{hse_def.line}",
                    note="conditional_default" if hse_def.is_conditional_default else "unconditional",
                )

    mcu_name = ir.mcu_name or None
    profile = resolve_silicon_profile(mcu_name)

    # Lazy SVD / PinDB resolution after ProjectIR identifies the MCU
    eff_svd = svd_db if svd_db is not None else (svd_resolver(mcu_name) if svd_resolver else None)
    eff_pin = pin_db if pin_db is not None else (pin_db_resolver(mcu_name) if pin_db_resolver else None)

    available_caps: set[str] = set()
    if ir.has_ioc:
        available_caps.add("ioc")
    if ir.has_uvprojx:
        available_caps.add("uvprojx")
    if ir.has_source_index:
        available_caps.add("source")
    if eff_svd is not None:
        available_caps.add("svd")
    if eff_pin is not None:
        available_caps.add("pin_db")
    if manual_index is not None:
        available_caps.add("manual")

    ctx: dict[str, Any] = {
        "ir": ir,
        "profile": profile,
        "svd_db": eff_svd,
        "pin_db": eff_pin,
        "manual_index": manual_index,
        "zh": zh,
    }

    skipped_groups: dict[str, list[str]] = {}
    for spec in RULE_REGISTRY:
        missing = sorted(spec.requires - available_caps)
        if missing:
            primary_missing = "ioc" if "ioc" in missing else missing[0]
            skipped_groups.setdefault(primary_missing, []).append(spec.code)
            continue
        rule_findings = spec.fn(ctx)
        for item in rule_findings:
            item["severity"] = _normalize_severity(str(item.get("severity", "INFO")))
            item.setdefault("category", spec.category)
            item.setdefault("confidence", spec.default_confidence)
            findings.append(item)

    skipped: list[dict] = [
        {
            "reason": _SKIP_REASON_MAP.get(miss_key, f"SKIPPED_NEEDS_{miss_key.upper()}"),
            "missing": miss_key,
            "count": len(rule_codes),
            "rules": rule_codes,
        }
        for miss_key, rule_codes in sorted(skipped_groups.items())
    ]

    severity_rank = {"CRITICAL": 0, "HIGH": 1, "WARN": 2, "INFO": 3}
    findings.sort(key=lambda f: severity_rank.get(f["severity"], 9))

    # Build backwards-compatible clocks dict
    clocks_out: dict[str, Any] = dict(ioc.get("clocks", {})) if ioc is not None else {}
    if "hse_hz" not in clocks_out and "hse_hz" in ir.clocks:
        clocks_out["hse_hz"] = ir.clocks["hse_hz"].value
        clocks_out["hse_mhz"] = round(float(ir.clocks["hse_hz"].value) / 1_000_000.0, 4)
    if "keil_xtal_hz" in ir.debug:
        clocks_out["keil_xtal_hz"] = ir.debug["keil_xtal_hz"].value

    primary_citation = next((f["citation"] for f in findings if f.get("citation") is not None), None)
    report = {
        "mode": ir.mode,
        "ioc_file": ir.ioc_file,
        "uvprojx_file": ir.uvprojx_file,
        "mcu": ir.mcu,
        "silicon_profile": profile.to_dict(),
        "clocks": clocks_out,
        "finding_count": len(findings),
        "critical_count": sum(1 for f in findings if f["severity"] == "CRITICAL"),
        "findings": findings,
        "diagnostics": ir.diagnostics,
        "skipped": skipped,
        "conflicts": [c.to_dict() for c in ir.conflicts],
        "sources": ir.sources_summary(),
        "primary_citation": primary_citation,
    }
    return report, ir, profile, eff_svd, eff_pin


def audit_project(
    ioc_path: str | Path | None = None,
    uvprojx_path: str | Path | None = None,
    svd_db: SvdDatabase | None = None,
    pin_db: PinDatabase | None = None,
    manual_index: ManualIndex | None = None,
    lang: str | None = None,
    *,
    path: str | Path | None = None,
    target_name: str | None = None,
    svd_resolver: Callable[[str | None], SvdDatabase | None] | None = None,
    pin_db_resolver: Callable[[str | None], PinDatabase | None] | None = None,
    include_backups: bool = False,
) -> dict:
    """Audit an STM32 project across CubeMX .ioc, Keil .uvprojx, C sources, SVD, Pin XML, and Errata.

    Supports three modes seamlessly:
    - ``dual``: both ``.ioc`` and ``.uvprojx`` (explicit or auto-paired from ``path``)
    - ``ioc_only``: CubeMX ``.ioc`` alone
    - ``uv_only``: Keil ``.uvprojx`` alone (with single-pass C source scanning)
    """
    report, _ir, _profile, _svd, _pin = _run_audit_pipeline(
        ioc_path=ioc_path,
        uvprojx_path=uvprojx_path,
        svd_db=svd_db,
        pin_db=pin_db,
        manual_index=manual_index,
        lang=lang,
        path=path,
        target_name=target_name,
        svd_resolver=svd_resolver,
        pin_db_resolver=pin_db_resolver,
        include_backups=include_backups,
    )
    return report


__all__ = ["AmbiguousProjectError", "RULE_REGISTRY", "RuleSpec", "_run_audit_pipeline", "audit_project"]
