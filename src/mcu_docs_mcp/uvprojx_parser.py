"""Keil MDK .uvprojx XML parser producing deterministic structured JSON."""

from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .parsing import check_unresolved_var_path_security, expand_keil_path_vars, parse_mcu_int, resolve_safe_path

_CUBEMX_SUBDIR_NAMES = frozenset(
    {"mdk-arm", "mdk_arm", "mdk", "project", "proj", "user", "ewarm", "keil", "uvision"}
)
_PROJECT_ROOT_MARKERS = frozenset(
    {"core", "drivers", "src", "inc", "user", "hardware", "libraries", "start", "system", "bsp", "app"}
)

_RE_CPU_IROM = re.compile(
    r"\bIROM(\d*)\(\s*(0x[0-9A-Fa-f]+)\s*([,-])\s*(0x[0-9A-Fa-f]+)\s*\)"
)
_RE_CPU_IRAM = re.compile(
    r"\bIRAM(\d*)\(\s*(0x[0-9A-Fa-f]+)\s*([,-])\s*(0x[0-9A-Fa-f]+)\s*\)"
)
_RE_CPU_CLOCK = re.compile(r"\bCLOCK\(\s*(\d+)\s*\)")
_RE_CPU_TYPE = re.compile(r'\bCPUTYPE\(\s*"([^"]+)"\s*\)')


def _find_text(elem: ET.Element | None, path: str, default: str = "") -> str:
    if elem is None:
        return default
    node = elem.find(path)
    if node is None or node.text is None:
        return default
    return node.text.strip()


def _split_semicolon_list(raw: str) -> list[str]:
    if not raw:
        return []
    parts = [p.strip().replace("\\", "/") for p in raw.split(";")]
    return [p for p in parts if p]


def _split_defines(raw: str) -> list[str]:
    if not raw:
        return []
    # Keil MDK (AC5/AC6) allows comma, semicolon, or whitespace-separated defines.
    parts = [p.strip() for p in re.split(r"[,;\s]+", raw.strip())]
    return [p for p in parts if p]


def _parse_cpu_spec(raw: str) -> dict:
    """Order-independent parser for Keil <Cpu> strings.

    Handles both ``IRAM(base,size)`` / ``IROM(base,size)`` and ``IROM1(start-end)`` formats,
    multiple memory banks, ``CLOCK(Hz)``, and ``CPUTYPE("Cortex-M3")``.
    """
    irom: list[dict] = []
    iram: list[dict] = []
    if raw:
        for idx, start_hex, sep, second_hex in _RE_CPU_IROM.findall(raw):
            start = int(start_hex, 16)
            val2 = int(second_hex, 16)
            size = (val2 - start + 1) if (sep == "-" and val2 >= start) else val2
            if size > 0:
                irom.append({"name": f"IROM{idx or '1'}", "start": start, "size": size})
        for idx, start_hex, sep, second_hex in _RE_CPU_IRAM.findall(raw):
            start = int(start_hex, 16)
            val2 = int(second_hex, 16)
            size = (val2 - start + 1) if (sep == "-" and val2 >= start) else val2
            if size > 0:
                iram.append({"name": f"IRAM{idx or '1'}", "start": start, "size": size})
    m_clk = _RE_CPU_CLOCK.search(raw) if raw else None
    m_type = _RE_CPU_TYPE.search(raw) if raw else None
    return {
        "raw": raw,
        "cpu_type": m_type.group(1).strip() if m_type else "",
        "clock_hz": int(m_clk.group(1)) if m_clk else None,
        "irom": irom,
        "iram": iram,
    }


def _parse_on_chip_memories(arm_misc: ET.Element | None) -> dict:
    """Extract linker OnChipMemories (OCR_RVCT4/5 Flash, OCR_RVCT9/10 SRAM)."""
    irom: list[dict] = []
    iram: list[dict] = []
    if arm_misc is None:
        return {"irom": irom, "iram": iram}
    ocm = arm_misc.find("OnChipMemories")
    if ocm is None:
        return {"irom": irom, "iram": iram}
    for tag in ("OCR_RVCT4", "OCR_RVCT5"):
        node = ocm.find(tag)
        if node is None:
            continue
        start = parse_mcu_int(_find_text(node, "StartAddress"), default=None)
        size = parse_mcu_int(_find_text(node, "Size"), default=None)
        if start is not None and size is not None and size > 0:
            irom.append({"name": tag, "start": start, "size": size})
    for tag in ("OCR_RVCT9", "OCR_RVCT10"):
        node = ocm.find(tag)
        if node is None:
            continue
        start = parse_mcu_int(_find_text(node, "StartAddress"), default=None)
        size = parse_mcu_int(_find_text(node, "Size"), default=None)
        if start is not None and size is not None and size > 0:
            iram.append({"name": tag, "start": start, "size": size})
    return {"irom": irom, "iram": iram}


def infer_uvprojx_project_root(proj_path: Path) -> Path:
    """Infer the trusted project root for a Keil .uvprojx file.

    For standard CubeMX/IDE layouts like ``<root>/MDK-ARM/<proj>.uvprojx`` where ``<root>``
    holds an ``.ioc`` file or sibling code folders (``Core/``, ``Drivers/``, ``Src/``, ``Inc/``),
    returns ``<root>`` so relative paths like ``../Core/Src/main.c`` stay inside the trusted
    boundary while escapes like ``../../OtherProject/secret.c`` are still blocked.
    Otherwise returns ``proj_path.parent``.
    """
    proj_dir = proj_path.resolve().parent
    parent = proj_dir.parent
    if parent == proj_dir:
        return proj_dir
    if proj_dir.name.lower() in _CUBEMX_SUBDIR_NAMES:
        try:
            has_ioc = any(p.suffix.lower() == ".ioc" and p.is_file() for p in parent.iterdir())
            has_sibling_code = any(
                p.is_dir() and p.name.lower() in _PROJECT_ROOT_MARKERS for p in parent.iterdir()
            )
            if has_ioc or has_sibling_code:
                return parent
        except OSError:
            pass
    return proj_dir


def parse_uvprojx_file(path: str | Path, *, project_root: str | Path | None = None) -> dict:
    """Parse a Keil uVision5 .uvprojx project XML into deterministic structured JSON.

    Robust against Git merge conflicts, truncated XML, and file permission errors.
    """
    proj_path = Path(path)
    if proj_path.is_dir():
        raise IsADirectoryError(f"Expected a Keil .uvprojx file, but got a directory: {proj_path}")
    if not proj_path.is_file():
        raise FileNotFoundError(f"Keil project file not found: {proj_path}")

    try:
        tree = ET.parse(str(proj_path))
        root = tree.getroot()
    except ET.ParseError as err:
        raise ValueError(f"Corrupted or invalid Keil .uvprojx XML file '{proj_path}': {err}") from err
    except OSError as err:
        raise FileNotFoundError(f"Failed to read Keil .uvprojx file '{proj_path}': {err}") from err

    targets = []
    all_unsafe_paths: list[str] = []
    all_unsafe_details: list[dict] = []
    proj_dir = proj_path.resolve().parent
    boundary_root = Path(project_root).resolve() if project_root is not None else infer_uvprojx_project_root(proj_path)
    verified_dirs: set[Path] = {proj_dir, boundary_root}

    for t_elem in root.findall("./Targets/Target"):
        target_name = _find_text(t_elem, "TargetName")
        t_opt = t_elem.find("TargetOption")
        t_comm = t_opt.find("TargetCommonOption") if t_opt is not None else None
        arm_ads = t_opt.find("TargetArmAds") if t_opt is not None else None
        arm_misc = arm_ads.find("ArmAdsMisc") if arm_ads is not None else None
        cads = arm_ads.find("Cads") if arm_ads is not None else None
        vc = cads.find("VariousControls") if cads is not None else None
        lads = arm_ads.find("LDads") if arm_ads is not None else None

        defines = _split_defines(_find_text(vc, "Define"))
        include_paths = _split_semicolon_list(_find_text(vc, "IncludePath"))
        misc_controls = _find_text(vc, "MiscControls")

        cpu_info = _parse_cpu_spec(_find_text(t_comm, "Cpu"))
        on_chip_mem = _parse_on_chip_memories(arm_misc)

        c99_raw = _find_text(cads, "uC99") or _find_text(t_opt, ".//uC99")
        ac6_raw = _find_text(t_comm, "uAC6") or _find_text(t_opt, ".//uAC6")
        microlib_raw = _find_text(arm_misc, "useUlib") or _find_text(t_opt, ".//useUlib")
        fpu_raw = _find_text(arm_misc, "nArmFpu") or _find_text(arm_misc, "useFPU") or _find_text(t_opt, ".//nArmFpu")
        compiler = _find_text(t_comm, "pCCUsed") or _find_text(t_opt, ".//pCCUsed")

        groups: dict[str, list[str]] = {}
        all_files: list[str] = []
        resolved_files: list[str] = []
        excluded_files: list[str] = []
        missing_files: list[str] = []
        resolved_include_paths: list[str] = []
        missing_include_paths: list[str] = []
        startup_files: list[str] = []
        target_unsafe: list[str] = []
        unresolved_var_paths: list[dict] = []

        scatter_raw = _find_text(lads, "ScatterFile").replace("\\", "/")
        output_dir_raw = _find_text(t_comm, "OutputDirectory").replace("\\", "/")
        listing_path_raw = _find_text(t_comm, "ListingPath").replace("\\", "/")
        resolved_output_dir = ""
        resolved_listing_path = ""
        for kind_name, raw_dir in (("output_directory", output_dir_raw), ("listing_path", listing_path_raw)):
            if not raw_dir:
                continue
            exp_dir, unres_dir = expand_keil_path_vars(raw_dir, target_name=target_name)
            if unres_dir:
                sec_reason = check_unresolved_var_path_security(exp_dir)
                if sec_reason is not None:
                    target_unsafe.append(raw_dir)
                    all_unsafe_paths.append(raw_dir)
                    all_unsafe_details.append(
                        {"target": target_name, "kind": kind_name, "path": raw_dir, "reason": sec_reason.value}
                    )
                else:
                    unresolved_var_paths.append(
                        {"kind": kind_name, "raw_path": raw_dir, "tokens": unres_dir}
                    )
                continue
            res_dir, dir_reason = resolve_safe_path(
                proj_dir,
                exp_dir,
                root_dir=boundary_root,
                allow_root=True,
                _pre_resolved_roots=True,
                _verified_dirs=verified_dirs,
            )
            if dir_reason is not None:
                target_unsafe.append(raw_dir)
                all_unsafe_paths.append(raw_dir)
                all_unsafe_details.append(
                    {"target": target_name, "kind": kind_name, "path": raw_dir, "reason": dir_reason.value}
                )
            elif res_dir is not None:
                if kind_name == "output_directory":
                    resolved_output_dir = str(res_dir)
                else:
                    resolved_listing_path = str(res_dir)

        if scatter_raw:
            exp_scatter, unres_scatter = expand_keil_path_vars(scatter_raw, target_name=target_name)
            if unres_scatter:
                sec_reason = check_unresolved_var_path_security(exp_scatter)
                if sec_reason is not None:
                    target_unsafe.append(scatter_raw)
                    all_unsafe_paths.append(scatter_raw)
                    all_unsafe_details.append(
                        {"target": target_name, "kind": "scatter_file", "path": scatter_raw, "reason": sec_reason.value}
                    )
                else:
                    unresolved_var_paths.append(
                        {"kind": "scatter_file", "raw_path": scatter_raw, "tokens": unres_scatter}
                    )
            else:
                _s_res, s_reason = resolve_safe_path(
                    proj_dir,
                    exp_scatter,
                    root_dir=boundary_root,
                    allow_root=False,
                    _pre_resolved_roots=True,
                    _verified_dirs=verified_dirs,
                )
                if s_reason is not None:
                    target_unsafe.append(scatter_raw)
                    all_unsafe_paths.append(scatter_raw)
                    all_unsafe_details.append(
                        {"target": target_name, "kind": "scatter_file", "path": scatter_raw, "reason": s_reason.value}
                    )

        for inc in include_paths:
            exp_inc, unres_tokens = expand_keil_path_vars(inc, target_name=target_name)
            if unres_tokens:
                sec_reason = check_unresolved_var_path_security(exp_inc)
                if sec_reason is not None:
                    target_unsafe.append(inc)
                    all_unsafe_paths.append(inc)
                    all_unsafe_details.append(
                        {"target": target_name, "kind": "include_path", "path": inc, "reason": sec_reason.value}
                    )
                else:
                    unresolved_var_paths.append(
                        {"kind": "include_path", "raw_path": inc, "tokens": unres_tokens}
                    )
                continue
            resolved, reason = resolve_safe_path(
                proj_dir,
                exp_inc,
                root_dir=boundary_root,
                allow_root=True,
                _pre_resolved_roots=True,
                _verified_dirs=verified_dirs,
            )
            if reason is not None:
                target_unsafe.append(inc)
                all_unsafe_paths.append(inc)
                all_unsafe_details.append(
                    {"target": target_name, "kind": "include_path", "path": inc, "reason": reason.value}
                )
            elif resolved is not None:
                resolved_include_paths.append(str(resolved))
                if not resolved.exists():
                    missing_include_paths.append(inc)

        for g_elem in t_elem.findall("./Groups/Group"):
            g_name = _find_text(g_elem, "GroupName")
            g_include_flag = _find_text(g_elem, "./GroupOption/GroupCommonOption/IncludeInBuild")
            group_excluded = g_include_flag == "0"
            g_files: list[str] = []
            for f_elem in g_elem.findall("./Files/File"):
                fp = _find_text(f_elem, "FilePath").replace("\\", "/")
                if not fp:
                    continue
                f_include_flag = _find_text(f_elem, "./FileOption/CommonProperty/IncludeInBuild")
                file_excluded = group_excluded or (f_include_flag == "0")
                g_files.append(fp)
                all_files.append(fp)
                if file_excluded:
                    excluded_files.append(fp)
                exp_fp, unres_tokens = expand_keil_path_vars(fp, target_name=target_name)
                if unres_tokens:
                    sec_reason = check_unresolved_var_path_security(exp_fp)
                    if sec_reason is not None:
                        target_unsafe.append(fp)
                        all_unsafe_paths.append(fp)
                        all_unsafe_details.append(
                            {"target": target_name, "kind": "file_path", "path": fp, "reason": sec_reason.value}
                        )
                    else:
                        unresolved_var_paths.append(
                            {"kind": "file_path", "raw_path": fp, "tokens": unres_tokens}
                        )
                    continue
                resolved, reason = resolve_safe_path(
                    proj_dir,
                    exp_fp,
                    root_dir=boundary_root,
                    allow_root=False,
                    _pre_resolved_roots=True,
                    _verified_dirs=verified_dirs,
                )
                if reason is not None:
                    target_unsafe.append(fp)
                    all_unsafe_paths.append(fp)
                    all_unsafe_details.append(
                        {"target": target_name, "kind": "file_path", "path": fp, "reason": reason.value}
                    )
                elif resolved is not None:
                    if not file_excluded:
                        resolved_files.append(str(resolved))
                        if not resolved.is_file():
                            missing_files.append(fp)
                        if Path(exp_fp).name.lower().startswith("startup_") and Path(exp_fp).suffix.lower() in (".s", ".asm"):
                            startup_files.append(fp)
            groups[g_name] = sorted(g_files)

        targets.append(
            {
                "target_name": target_name,
                "device": _find_text(t_comm, "Device"),
                "vendor": _find_text(t_comm, "Vendor"),
                "output_name": _find_text(t_comm, "OutputName"),
                "output_directory": output_dir_raw,
                "listing_path": listing_path_raw,
                "resolved_output_directory": resolved_output_dir,
                "resolved_listing_path": resolved_listing_path,
                "optimization": _find_text(cads, "Optim"),
                "defines": sorted(defines),
                "include_paths": include_paths,
                "misc_controls": misc_controls,
                "scatter_file": scatter_raw,
                "groups": dict(sorted(groups.items())),
                "files": sorted(all_files),
                "excluded_files": sorted(set(excluded_files)),
                "resolved_files": resolved_files,
                "resolved_include_paths": resolved_include_paths,
                "missing_files": sorted(set(missing_files)),
                "missing_include_paths": sorted(set(missing_include_paths)),
                "startup_files": sorted(set(startup_files)),
                "cpu": cpu_info,
                "on_chip_memories": on_chip_mem,
                "c99": c99_raw == "1",
                "ac6": ac6_raw == "1",
                "microlib": microlib_raw == "1",
                "fpu_mode": fpu_raw,
                "compiler": compiler,
                "unsafe_paths": sorted(set(target_unsafe)),
                "unresolved_var_paths": unresolved_var_paths,
            }
        )

    return {
        "source_file": str(proj_path),
        "project_root": str(boundary_root),
        "targets": targets,
        "unsafe_paths": sorted(set(all_unsafe_paths)),
        "unsafe_path_details": all_unsafe_details,
    }
