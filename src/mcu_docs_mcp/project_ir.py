"""Unified multi-target ProjectIR (Fact / Conflict / TargetIR) for dual-source MCU auditing."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .parsing import parse_mcu_int

ORIGIN_RANK: dict[str, int] = {
    "source": 3,
    "ioc": 2,
    "uvprojx": 1,
}


def _origin_rank(origin: str) -> int:
    return ORIGIN_RANK.get(origin, 0)


def _parse_define_map(defines: list[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for d in defines:
        if "=" in d:
            k, v = d.split("=", 1)
            out[k.strip()] = v.strip()
        else:
            out[d.strip()] = None
    return out


def _parse_define_int(raw: str | None) -> int | None:
    if not raw:
        return None
    cleaned = raw.strip().strip("()")
    # Handle C integer suffixes like 8000000U / 8000000UL / ((uint32_t)8000000)
    if ")" in cleaned:
        cleaned = cleaned.rsplit(")", 1)[-1].strip()
    cleaned_no_u = cleaned.rstrip("uUlL")
    parsed = parse_mcu_int(cleaned_no_u, default=None)
    if parsed is not None:
        return parsed
    try:
        f = float(cleaned_no_u)
        if f > 0 and f == int(f):
            return int(f)
    except ValueError:
        pass
    return None


@dataclass
class Fact:
    """Single hardware/build fact with strict origin authority tracking."""

    key: str
    value: Any
    origin: str
    origins: tuple[str, ...]
    locator: str
    status: str = "ok"  # "ok" | "confirmed" | "conflict"
    confidence: float = 1.0
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "value": self.value,
            "origin": self.origin,
            "origins": list(self.origins),
            "locator": self.locator,
            "status": self.status,
            "confidence": self.confidence,
            "note": self.note,
        }


@dataclass
class Conflict:
    """Recorded discrepancy between two sources for the same logical fact."""

    key: str
    facts: list[dict]
    summary: str

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "facts": self.facts,
            "summary": self.summary,
        }


@dataclass
class TargetIR:
    """Normalized representation of one Keil .uvprojx build target."""

    name: str
    device: str
    defines: list[str]
    define_map: dict[str, str | None]
    include_paths: list[str]
    resolved_include_paths: list[str]
    files: list[str]
    resolved_files: list[str]
    excluded_files: list[str]
    missing_files: list[str]
    missing_include_paths: list[str]
    startup_files: list[str]
    cpu: dict
    on_chip_memories: dict
    c99: bool
    ac6: bool
    microlib: bool
    compiler: str
    misc_controls: str
    scatter_file: str
    unsafe_paths: list[str]
    output_name: str = ""
    output_directory: str = ""
    listing_path: str = ""
    resolved_output_directory: str = ""
    resolved_listing_path: str = ""
    optimization: str = ""
    fpu_mode: str = ""
    groups: dict[str, list[str]] = field(default_factory=dict)
    unresolved_var_paths: list[dict] = field(default_factory=list)
    source_index: Any | None = None
    clocks: dict[str, Fact] = field(default_factory=dict)
    debug: dict[str, Fact] = field(default_factory=dict)

    @classmethod
    def from_uv_target(cls, tgt: dict) -> "TargetIR":
        defines = list(tgt.get("defines", []))
        return cls(
            name=str(tgt.get("target_name", "") or "Target 1"),
            device=str(tgt.get("device", "") or ""),
            defines=defines,
            define_map=_parse_define_map(defines),
            include_paths=list(tgt.get("include_paths", [])),
            resolved_include_paths=list(tgt.get("resolved_include_paths", [])),
            files=list(tgt.get("files", [])),
            resolved_files=list(tgt.get("resolved_files", [])),
            excluded_files=list(tgt.get("excluded_files", [])),
            missing_files=list(tgt.get("missing_files", [])),
            missing_include_paths=list(tgt.get("missing_include_paths", [])),
            startup_files=list(tgt.get("startup_files", [])),
            cpu=dict(tgt.get("cpu", {})),
            on_chip_memories=dict(tgt.get("on_chip_memories", {})),
            c99=bool(tgt.get("c99", False)),
            ac6=bool(tgt.get("ac6", False)),
            microlib=bool(tgt.get("microlib", False)),
            compiler=str(tgt.get("compiler", "") or ""),
            misc_controls=str(tgt.get("misc_controls", "") or ""),
            scatter_file=str(tgt.get("scatter_file", "") or ""),
            unsafe_paths=list(tgt.get("unsafe_paths", [])),
            output_name=str(tgt.get("output_name", "") or ""),
            output_directory=str(tgt.get("output_directory", "") or ""),
            listing_path=str(tgt.get("listing_path", "") or ""),
            resolved_output_directory=str(tgt.get("resolved_output_directory", "") or ""),
            resolved_listing_path=str(tgt.get("resolved_listing_path", "") or ""),
            optimization=str(tgt.get("optimization", "") or ""),
            fpu_mode=str(tgt.get("fpu_mode", "") or ""),
            groups=dict(tgt.get("groups", {})),
            unresolved_var_paths=list(tgt.get("unresolved_var_paths", [])),
        )


@dataclass
class ProjectIR:
    """Unified cross-source intermediate representation for audit rules."""

    project_root: Path
    mode: str  # "dual" | "ioc_only" | "uv_only"
    ioc_file: str | None = None
    uvprojx_file: str | None = None
    ioc: dict | None = None
    uv: dict | None = None
    targets: list[TargetIR] = field(default_factory=list)
    mcu: dict[str, Any] = field(default_factory=dict)
    clocks: dict[str, Fact] = field(default_factory=dict)
    debug: dict[str, Fact] = field(default_factory=dict)
    conflicts: list[Conflict] = field(default_factory=list)
    diagnostics: list[dict] = field(default_factory=list)
    ignored_copies: list[str] = field(default_factory=list)
    pairing_tier: str = "explicit"

    def put(
        self,
        slot: dict[str, Fact],
        key: str,
        value: Any,
        *,
        origin: str,
        locator: str,
        confidence: float = 1.0,
        note: str = "",
    ) -> Fact:
        """Insert or merge a Fact into ``slot`` respecting ORIGIN_RANK authority order."""
        existing = slot.get(key)
        if existing is None:
            fact = Fact(
                key=key,
                value=value,
                origin=origin,
                origins=(origin,),
                locator=locator,
                status="ok",
                confidence=confidence,
                note=note,
            )
            slot[key] = fact
            return fact

        merged_origins = tuple(
            sorted(set(existing.origins) | {origin}, key=lambda o: (-_origin_rank(o), o))
        )
        winner_origin = merged_origins[0]

        if existing.value == value:
            existing.origins = merged_origins
            existing.origin = winner_origin
            if len(merged_origins) > 1:
                existing.status = "confirmed"
            return existing

        new_fact = Fact(
            key=key,
            value=value,
            origin=origin,
            origins=(origin,),
            locator=locator,
            status="conflict",
            confidence=confidence,
            note=note,
        )
        self.conflicts.append(
            Conflict(
                key=key,
                facts=[existing.to_dict(), new_fact.to_dict()],
                summary=f"Conflict on '{key}': {existing.origin}={existing.value!r} vs {origin}={value!r}",
            )
        )
        if _origin_rank(origin) > _origin_rank(existing.origin):
            winner = Fact(
                key=key,
                value=value,
                origin=origin,
                origins=merged_origins,
                locator=locator,
                status="conflict",
                confidence=confidence,
                note=note or existing.note,
            )
            slot[key] = winner
            return winner
        existing.origins = merged_origins
        existing.status = "conflict"
        return existing

    @property
    def has_ioc(self) -> bool:
        return self.ioc is not None

    @property
    def has_uvprojx(self) -> bool:
        return self.uv is not None and len(self.targets) > 0

    @property
    def has_source_index(self) -> bool:
        return any(t.source_index is not None for t in self.targets)

    @property
    def mcu_name(self) -> str:
        return str(
            self.mcu.get("user_name")
            or self.mcu.get("name")
            or self.mcu.get("device")
            or ""
        )

    def sources_summary(self) -> dict:
        scanned_files = sum(
            getattr(t.source_index, "scanned_file_count", 0)
            for t in self.targets
            if t.source_index is not None
        )
        return {
            "mode": self.mode,
            "pairing_tier": self.pairing_tier,
            "project_root": str(self.project_root),
            "ioc": self.ioc_file,
            "uvprojx": self.uvprojx_file,
            "targets": [t.name for t in self.targets],
            "source_files_scanned": scanned_files,
            "ignored_copies": list(self.ignored_copies),
        }


def build_project_ir(
    *,
    project_root: Path,
    mode: str,
    ioc: dict | None = None,
    uv: dict | None = None,
    ioc_file: str | None = None,
    uvprojx_file: str | None = None,
    target_name: str | None = None,
    pairing_tier: str = "explicit",
    ignored_copies: list[str] | None = None,
) -> ProjectIR:
    """Populate a ProjectIR from parsed .ioc and/or .uvprojx dicts."""
    ir = ProjectIR(
        project_root=project_root,
        mode=mode,
        ioc_file=ioc_file,
        uvprojx_file=uvprojx_file,
        ioc=ioc,
        uv=uv,
        pairing_tier=pairing_tier,
        ignored_copies=list(ignored_copies or []),
    )

    if ioc is not None:
        ir.mcu = dict(ioc.get("mcu", {}))
        ir.diagnostics.extend(ioc.get("diagnostics", []))
        ioc_clocks = ioc.get("clocks", {})
        if isinstance(ioc_clocks.get("hse_hz"), (int, float)):
            ir.put(
                ir.clocks,
                "hse_hz",
                int(ioc_clocks["hse_hz"]),
                origin="ioc",
                locator=f"{ioc_file}:RCC.HSE_VALUE",
            )
        for ck in ("sysclk_mhz", "apb1_mhz", "apb2_mhz", "hclk_mhz", "fdcan_mhz"):
            if isinstance(ioc_clocks.get(ck), (int, float)):
                ir.put(
                    ir.clocks,
                    ck,
                    float(ioc_clocks[ck]),
                    origin="ioc",
                    locator=f"{ioc_file}:{ck}",
                )

    if uv is not None:
        raw_targets = list(uv.get("targets", []))
        if target_name:
            matched = [t for t in raw_targets if str(t.get("target_name", "")).lower() == target_name.lower()]
            if not matched:
                avail = [str(t.get("target_name", "")) for t in raw_targets]
                raise ValueError(
                    f"Target '{target_name}' not found in '{uvprojx_file}'. Available targets: {avail}"
                )
            raw_targets = matched

        for raw_t in raw_targets:
            t_ir = TargetIR.from_uv_target(raw_t)
            # Separate Keil <Cpu>CLOCK() (debug timebase) from runtime HSE_VALUE!
            cpu_clk = t_ir.cpu.get("clock_hz")
            if isinstance(cpu_clk, int) and cpu_clk > 0:
                ir.put(
                    t_ir.debug,
                    "keil_xtal_hz",
                    cpu_clk,
                    origin="uvprojx",
                    locator=f"{uvprojx_file}:{t_ir.name}:Cpu.CLOCK",
                )
                if "keil_xtal_hz" not in ir.debug:
                    ir.put(
                        ir.debug,
                        "keil_xtal_hz",
                        cpu_clk,
                        origin="uvprojx",
                        locator=f"{uvprojx_file}:{t_ir.name}:Cpu.CLOCK",
                    )

            # Keil preprocessor -DHSE_VALUE=... is a runtime clock fact
            if "HSE_VALUE" in t_ir.define_map:
                hse_val = _parse_define_int(t_ir.define_map["HSE_VALUE"])
                if hse_val is not None and hse_val > 0:
                    ir.put(
                        t_ir.clocks,
                        "hse_hz",
                        hse_val,
                        origin="uvprojx",
                        locator=f"{uvprojx_file}:{t_ir.name}:Define.HSE_VALUE",
                    )
                    ir.put(
                        ir.clocks,
                        "hse_hz",
                        hse_val,
                        origin="uvprojx",
                        locator=f"{uvprojx_file}:{t_ir.name}:Define.HSE_VALUE",
                    )

            if t_ir.unresolved_var_paths:
                ir.diagnostics.append(
                    {
                        "code": "UV_UNRESOLVED_KEIL_VAR",
                        "severity": "INFO",
                        "target": t_ir.name,
                        "count": len(t_ir.unresolved_var_paths),
                        "paths": t_ir.unresolved_var_paths,
                        "detail": (
                            f"Target '{t_ir.name}' contains {len(t_ir.unresolved_var_paths)} path(s) with "
                            "unresolved toolchain/environment Keil variable(s); skipped offline existence checks."
                        ),
                    }
                )

            ir.targets.append(t_ir)

        # If uv-only (no .ioc), populate ir.mcu from first target's <Device>
        if not ir.mcu.get("user_name") and not ir.mcu.get("name") and ir.targets:
            dev = ir.targets[0].device
            ir.mcu = {
                "name": dev,
                "user_name": dev,
                "device": dev,
                "vendor": str(uv["targets"][0].get("vendor", "")) if uv.get("targets") else "",
                "project_name": Path(uvprojx_file).stem if uvprojx_file else "",
                "toolchain": "MDK-ARM",
            }

    return ir
