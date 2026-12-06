"""Project discovery and dual-source (.ioc + .uvprojx) pairing for mcu-docs-mcp."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from .uvprojx_parser import infer_uvprojx_project_root

_IGNORED_DIR_NAMES = frozenset(
    {
        "objects",
        "listings",
        "rte",
        ".git",
        ".svn",
        ".hg",
        "__pycache__",
        "node_modules",
        "debugconfig",
        "build",
        "cmake-build-debug",
        "cmake-build-release",
        ".vscode",
        ".idea",
        "backup",
        "backups",
        "bak",
    }
)

_CUBEMX_SUBDIRS = frozenset(
    {"mdk-arm", "mdk_arm", "mdk", "project", "proj", "user", "ewarm", "keil", "uvision"}
)

_BACKUP_NAME_RE = re.compile(
    r"(?i)(?:(?<![a-z0-9])(?:copy|backup|bak|old)(?![a-z0-9])|副本|拷贝|备份|\(×\)|\(\d+\)\s*$|\s-\s*copy)"
)

_SUPPORTED_EXTENSIONS = frozenset({".ioc", ".uvprojx"})
_MAX_SCAN_DEPTH = 4


def _rel_display(path_str: str, base_dir: Path) -> str:
    p = Path(path_str)
    try:
        return p.resolve().relative_to(base_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return p.as_posix()


class AmbiguousProjectError(ValueError):
    """Raised when a directory contains multiple candidate .ioc or .uvprojx projects."""

    def __init__(
        self,
        directory: str | Path,
        *,
        uvprojx_candidates: list[str] | None = None,
        ioc_candidates: list[str] | None = None,
        ignored_copies: list[str] | None = None,
    ) -> None:
        self.directory = str(directory)
        base_dir = Path(directory)
        self.uvprojx_candidates = list(uvprojx_candidates or [])
        self.ioc_candidates = list(ioc_candidates or [])
        self.ignored_copies = list(ignored_copies or [])
        self.ignored_count = len(self.ignored_copies)

        entries: list[dict] = []
        for c in self.ioc_candidates:
            entries.append({"kind": "ioc", "rel_path": _rel_display(c, base_dir), "abs_path": str(c)})
        for c in self.uvprojx_candidates:
            entries.append({"kind": "uvprojx", "rel_path": _rel_display(c, base_dir), "abs_path": str(c)})
        entries.sort(key=lambda item: (item["rel_path"], item["kind"]))

        self.candidate_entries: list[dict] = entries
        self.candidates: list[str] = [e["rel_path"] for e in entries]

        shown = self.candidates[:10]
        extra_n = len(self.candidates) - len(shown)
        lines = [
            f"Multiple MCU project files found under '{self.directory}' "
            f"({len(self.ioc_candidates)} .ioc, {len(self.uvprojx_candidates)} .uvprojx). "
            "Specify an explicit project file or subdirectory:"
        ]
        for rel in shown:
            lines.append(f"  - {rel}")
        if extra_n > 0:
            lines.append(f"  ... and {extra_n} more candidate(s)")
        if self.ignored_count > 0:
            lines.append(f"  ({self.ignored_count} backup/copy file(s) ignored; pass include_backups=True to include)")
        super().__init__("\n".join(lines))

    def to_dict(self) -> dict:
        return {
            "error": "AMBIGUOUS_PROJECT",
            "directory": self.directory,
            "candidates": list(self.candidates),
            "candidate_entries": list(self.candidate_entries),
            "ioc_candidates": list(self.ioc_candidates),
            "uvprojx_candidates": list(self.uvprojx_candidates),
            "ignored_copies": list(self.ignored_copies),
            "ignored_count": self.ignored_count,
            "message": str(self),
        }


@dataclass(frozen=True)
class DiscoveryResult:
    project_root: Path
    ioc_path: Path | None
    uvprojx_path: Path | None
    mode: str  # "dual" | "ioc_only" | "uv_only"
    pairing_tier: str  # "explicit" | "same_dir" | "cubemx_subdir" | "same_stem" | "unique_single"
    ignored_copies: list[str] = field(default_factory=list)


def _is_backup_or_copy(rel_path: Path) -> bool:
    """Return True if filename stem or any intermediate directory looks like a copy/backup."""
    if _BACKUP_NAME_RE.search(rel_path.stem):
        return True
    for part in rel_path.parts[:-1]:
        if _BACKUP_NAME_RE.search(part):
            return True
    return False


def _compute_project_root(ioc_path: Path | None, uvprojx_path: Path | None) -> Path:
    if ioc_path is not None and uvprojx_path is not None:
        ioc_dir = ioc_path.resolve().parent
        uv_dir = uvprojx_path.resolve().parent
        try:
            uv_dir.relative_to(ioc_dir)
            return ioc_dir
        except ValueError:
            pass
        try:
            ioc_dir.relative_to(uv_dir)
            return uv_dir
        except ValueError:
            pass
        return infer_uvprojx_project_root(uvprojx_path)
    if uvprojx_path is not None:
        return infer_uvprojx_project_root(uvprojx_path)
    assert ioc_path is not None
    return ioc_path.resolve().parent


def _classify_pair_tier(ioc_path: Path, uvprojx_path: Path) -> str:
    ioc_dir = ioc_path.resolve().parent
    uv_dir = uvprojx_path.resolve().parent
    if ioc_dir == uv_dir:
        return "same_dir"
    try:
        rel = uv_dir.relative_to(ioc_dir)
        if 1 <= len(rel.parts) <= 2 and any(p.lower() in _CUBEMX_SUBDIRS for p in rel.parts):
            return "cubemx_subdir"
    except ValueError:
        pass
    if ioc_path.stem.lower() == uvprojx_path.stem.lower():
        return "same_stem"
    return "unique_single"


def _scan_directory(
    root_dir: Path,
    *,
    include_backups: bool = False,
    max_depth: int = _MAX_SCAN_DEPTH,
) -> tuple[list[Path], list[Path], list[str]]:
    iocs: list[Path] = []
    uvs: list[Path] = []
    ignored_copies: list[str] = []
    root_resolved = root_dir.resolve()

    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        cur = Path(dirpath)
        try:
            rel_dir = cur.relative_to(root_resolved)
            depth = len(rel_dir.parts)
        except ValueError:
            dirnames[:] = []
            continue

        # Prune build artifacts, VCS dirs, and symlinked subdirectories
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            d_path = cur / d
            if d.lower() in _IGNORED_DIR_NAMES or d_path.is_symlink():
                continue
            if depth < max_depth:
                kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fn in sorted(filenames):
            ext = Path(fn).suffix.lower()
            if ext not in _SUPPORTED_EXTENSIONS:
                continue
            full_path = cur / fn
            if not full_path.is_file():
                continue
            rel_file = full_path.relative_to(root_resolved)
            if not include_backups and _is_backup_or_copy(rel_file):
                ignored_copies.append(str(full_path))
                continue
            if ext == ".ioc":
                iocs.append(full_path)
            elif ext == ".uvprojx":
                uvs.append(full_path)

    return iocs, uvs, ignored_copies


def discover_project(
    path: str | Path | None = None,
    *,
    ioc_path: str | Path | None = None,
    uvprojx_path: str | Path | None = None,
    include_backups: bool = False,
) -> DiscoveryResult:
    """Resolve explicit or directory-based MCU project inputs into a DiscoveryResult.

    Rules:
    - Explicit ``ioc_path`` / ``uvprojx_path`` take precedence and validate file-vs-directory strictly.
    - Single-file ``path`` validates extension strictly (only ``.ioc`` or ``.uvprojx``).
    - Directory ``path`` discovers and pairs via 4 tiers:
      P1 same dir > P2 CubeMX subdir (MDK-ARM/Project/USER, depth <= 2) > P3 same stem > P4 unique single-source.
    - Multiple active candidates raise ``AmbiguousProjectError`` with transparent ``ignored_copies``.
    """
    if path is None and ioc_path is None and uvprojx_path is None:
        raise ValueError("At least one of path, ioc_path, or uvprojx_path must be provided.")

    for arg_name, raw_val in (("path", path), ("ioc_path", ioc_path), ("uvprojx_path", uvprojx_path)):
        if isinstance(raw_val, str) and not raw_val.strip():
            raise ValueError(f"Argument '{arg_name}' must not be an empty or whitespace-only string.")

    explicit_ioc: Path | None = Path(ioc_path) if ioc_path is not None else None
    explicit_uv: Path | None = Path(uvprojx_path) if uvprojx_path is not None else None

    if explicit_ioc is not None:
        if explicit_ioc.is_dir():
            raise IsADirectoryError(f"Expected a CubeMX .ioc file, but got a directory: {explicit_ioc}")
        if not explicit_ioc.exists():
            raise FileNotFoundError(f"CubeMX .ioc file not found: {explicit_ioc}")

    if explicit_uv is not None:
        if explicit_uv.is_dir():
            raise IsADirectoryError(f"Expected a Keil .uvprojx file, but got a directory: {explicit_uv}")
        if not explicit_uv.exists() and explicit_ioc is None:
            raise FileNotFoundError(f"Keil .uvprojx file not found: {explicit_uv}")

    if explicit_ioc is not None or explicit_uv is not None:
        # If `path` is also supplied as a directory, treat it as a hint only when one source is missing?
        # Keep explicit arguments clean and predictable: use what was explicitly given.
        mode = "dual" if (explicit_ioc and explicit_uv) else ("ioc_only" if explicit_ioc else "uv_only")
        root = _compute_project_root(explicit_ioc, explicit_uv)
        return DiscoveryResult(
            project_root=root,
            ioc_path=explicit_ioc,
            uvprojx_path=explicit_uv,
            mode=mode,
            pairing_tier="explicit",
            ignored_copies=[],
        )

    assert path is not None
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Project path not found: {p}")

    if p.is_file():
        ext = p.suffix.lower()
        if ext == ".ioc":
            return DiscoveryResult(
                project_root=p.resolve().parent,
                ioc_path=p,
                uvprojx_path=None,
                mode="ioc_only",
                pairing_tier="explicit",
                ignored_copies=[],
            )
        if ext == ".uvprojx":
            return DiscoveryResult(
                project_root=infer_uvprojx_project_root(p),
                ioc_path=None,
                uvprojx_path=p,
                mode="uv_only",
                pairing_tier="explicit",
                ignored_copies=[],
            )
        raise ValueError(
            f"Unsupported project file '{p.name}' (extension '{p.suffix}'): "
            "expected a CubeMX .ioc file, a Keil .uvprojx file, or a project directory."
        )

    # Directory discovery
    iocs, uvs, ignored_copies = _scan_directory(p, include_backups=include_backups)
    if not iocs and not uvs:
        extra = f" ({len(ignored_copies)} backup/copy file(s) ignored)" if ignored_copies else ""
        raise FileNotFoundError(f"No CubeMX .ioc or Keil .uvprojx project found in directory: {p}{extra}")

    if len(iocs) <= 1 and len(uvs) <= 1:
        ioc_one = iocs[0] if iocs else None
        uv_one = uvs[0] if uvs else None
        if ioc_one and uv_one:
            tier = _classify_pair_tier(ioc_one, uv_one)
            mode = "dual"
        elif ioc_one:
            tier = "unique_single"
            mode = "ioc_only"
        else:
            tier = "unique_single"
            mode = "uv_only"
        return DiscoveryResult(
            project_root=_compute_project_root(ioc_one, uv_one),
            ioc_path=ioc_one,
            uvprojx_path=uv_one,
            mode=mode,
            pairing_tier=tier,
            ignored_copies=ignored_copies,
        )

    raise AmbiguousProjectError(
        p,
        uvprojx_candidates=[str(u) for u in uvs],
        ioc_candidates=[str(i) for i in iocs],
        ignored_copies=ignored_copies,
    )
