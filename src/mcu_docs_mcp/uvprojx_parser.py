"""Keil MDK .uvprojx XML parser producing deterministic structured JSON."""

from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .parsing import resolve_safe_path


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


def parse_uvprojx_file(path: str | Path) -> dict:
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
    proj_dir = proj_path.parent
    for t_elem in root.findall("./Targets/Target"):
        target_name = _find_text(t_elem, "TargetName")
        t_opt = t_elem.find("TargetOption")
        t_comm = t_opt.find("TargetCommonOption") if t_opt is not None else None
        cads = t_opt.find("./TargetArmAds/Cads") if t_opt is not None else None
        vc = cads.find("VariousControls") if cads is not None else None
        lads = t_opt.find("./TargetArmAds/LDads") if t_opt is not None else None

        defines = _split_defines(_find_text(vc, "Define"))
        include_paths = _split_semicolon_list(_find_text(vc, "IncludePath"))

        groups: dict[str, list[str]] = {}
        all_files: list[str] = []
        target_unsafe: list[str] = []
        for inc in include_paths:
            _resolved, reason = resolve_safe_path(proj_dir, inc)
            if reason is not None:
                target_unsafe.append(inc)
                all_unsafe_paths.append(inc)
                all_unsafe_details.append({"target": target_name, "kind": "include_path", "path": inc, "reason": reason})

        for g_elem in t_elem.findall("./Groups/Group"):
            g_name = _find_text(g_elem, "GroupName")
            g_files: list[str] = []
            for f_elem in g_elem.findall("./Files/File"):
                fp = _find_text(f_elem, "FilePath").replace("\\", "/")
                if fp:
                    g_files.append(fp)
                    all_files.append(fp)
                    _resolved, reason = resolve_safe_path(proj_dir, fp)
                    if reason is not None:
                        target_unsafe.append(fp)
                        all_unsafe_paths.append(fp)
                        all_unsafe_details.append({"target": target_name, "kind": "file_path", "path": fp, "reason": reason})
            groups[g_name] = sorted(g_files)

        targets.append(
            {
                "target_name": target_name,
                "device": _find_text(t_comm, "Device"),
                "vendor": _find_text(t_comm, "Vendor"),
                "output_name": _find_text(t_comm, "OutputName"),
                "optimization": _find_text(cads, "Optim"),
                "defines": sorted(defines),
                "include_paths": include_paths,
                "scatter_file": _find_text(lads, "ScatterFile").replace("\\", "/"),
                "groups": dict(sorted(groups.items())),
                "files": sorted(all_files),
                "unsafe_paths": sorted(set(target_unsafe)),
            }
        )

    return {
        "source_file": str(proj_path),
        "targets": targets,
        "unsafe_paths": sorted(set(all_unsafe_paths)),
        "unsafe_path_details": all_unsafe_details,
    }
