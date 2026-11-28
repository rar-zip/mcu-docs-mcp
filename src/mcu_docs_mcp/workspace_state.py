"""Workspace and demo dataset registry for indexed PDFs, CMSIS-SVD files, and CubeMX Pin XMLs."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile

from .pdf_index import ManualIndex
from .pin_af import PinDatabase
from .svd_index import SvdDatabase


def _resolve_writable_data_dir(explicit: str | Path | None, workspace_dir: Path | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    elif os.environ.get("MCU_DOCS_DATA_DIR"):
        candidates.append(Path(os.environ["MCU_DOCS_DATA_DIR"]))
    else:
        if workspace_dir:
            candidates.append(workspace_dir / ".mcu-docs")
        candidates.append(Path.home() / ".mcu-docs")
        candidates.append(Path(tempfile.gettempdir()) / "mcu-docs-mcp")

    for cand in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return cand
        except OSError:
            continue
    fallback = Path(tempfile.gettempdir()) / "mcu-docs-mcp"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


class WorkspaceRegistry:
    """Manages local SQLite manual index plus SVD and Pin AF databases."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        workspace_dir: str | Path | None = None,
        docs_dir: str | Path | None = None,
        demo_dir: str | Path | None = None,
    ) -> None:
        self.workspace_dir = Path(workspace_dir) if workspace_dir else None
        self.data_dir = _resolve_writable_data_dir(data_dir, self.workspace_dir)
        self.docs_dir = Path(docs_dir) if docs_dir else None

        if demo_dir:
            self.demo_dir: Path | None = Path(demo_dir)
        elif os.environ.get("MCU_DOCS_DEMO_DIR"):
            self.demo_dir = Path(os.environ["MCU_DOCS_DEMO_DIR"])
        else:
            candidate = Path(__file__).resolve().parents[2] / "examples" / "stm32f407_motor_drive"
            self.demo_dir = candidate if candidate.exists() else None

        self.index = ManualIndex(self.data_dir / "manual_index.sqlite")
        self.svd_db: SvdDatabase | None = None
        self.pin_db: PinDatabase | None = None
        self._bootstrapped = False

    def close(self) -> None:
        self.index.close()

    def ensure_bootstrapped(self) -> None:
        if self._bootstrapped:
            return
        self._bootstrapped = True

        search_roots: list[Path] = []
        if self.docs_dir and self.docs_dir.exists():
            search_roots.append(self.docs_dir)
        if self.workspace_dir and self.workspace_dir.exists():
            search_roots.append(self.workspace_dir)

        pdf_files: list[Path] = []
        svd_files: list[Path] = []
        pin_files: list[Path] = []

        for root in search_roots:
            for p in root.rglob("*"):
                if any(part in {".git", "node_modules", ".venv", "venv", "__pycache__"} for part in p.parts):
                    continue
                if not p.is_file():
                    continue
                suf = p.suffix.lower()
                if suf == ".pdf":
                    pdf_files.append(p)
                elif suf == ".svd":
                    svd_files.append(p)
                elif suf == ".xml" and ("pin" in p.name.lower() or "stm32" in p.name.lower()):
                    pin_files.append(p)

        if self.demo_dir and self.demo_dir.exists():
            if not pdf_files and not self.index.list_documents():
                pdf_files.extend(sorted((self.demo_dir / "docs").glob("*.pdf")))
            if not svd_files:
                svd_files.extend(sorted((self.demo_dir / "svd").glob("*.svd")))
            if not pin_files:
                pin_files.extend(sorted((self.demo_dir / "pin_db").glob("*.xml")))

        for pdf_path in sorted(set(pdf_files)):
            try:
                self.index.index_pdf(pdf_path)
            except Exception:
                pass

        for svd_path in sorted(set(svd_files)):
            try:
                self.svd_db = SvdDatabase.from_file(svd_path)
                break
            except Exception:
                pass

        for pin_path in sorted(set(pin_files)):
            try:
                self.pin_db = PinDatabase.from_xml(pin_path)
                break
            except Exception:
                pass
