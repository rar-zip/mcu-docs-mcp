"""Workspace and demo dataset registry for indexed PDFs, CMSIS-SVD files, and CubeMX Pin XMLs."""

from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

from .manual_catalog import download_pdf_from_url, seed_starter_manuals
from .pdf_index import (
    MAX_DIR_DEPTH,
    MAX_DIR_FILES,
    MAX_DIR_SCAN_DIRS,
    ManualIndex,
    is_protected_system_path,
)
from .pin_af import PinDatabase
from .svd_index import SvdDatabase

MAX_UPLOAD_PDF_BYTES = 150 * 1024 * 1024  # 150 MB safety cap for single uploaded PDF


def _sanitize_pdf_filename(filename: str) -> str:
    base = Path(filename.strip()).name or "manual.pdf"
    stem = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", Path(base).stem).strip("._") or "manual"
    return f"{stem}.pdf"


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


def _match_best_path(paths: list[Path], mcu_name: str | None) -> Path | None:
    if not paths:
        return None
    if not mcu_name:
        return paths[0]
    norm = re.sub(r"[^A-Z0-9]", "", mcu_name.upper())
    best: tuple[int, Path] | None = None
    for p in paths:
        stem = re.sub(r"[^A-Z0-9]", "", p.stem.upper())
        # Compute common prefix length
        prefix_len = 0
        for a, b in zip(norm, stem):
            if a == b:
                prefix_len += 1
            else:
                break
        score = prefix_len * 10 + (100 if norm in stem or stem in norm else 0)
        cand = (-score, p)
        if best is None or cand < best:
            best = cand
    return best[1] if best is not None else paths[0]


class WorkspaceRegistry:
    """Manages local SQLite manual index plus multi-MCU SVD and Pin AF databases."""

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
        self.manuals_dir = self.data_dir / "manuals"
        self.state_file = self.data_dir / "registry_state.json"
        self.svd_files: list[Path] = []
        self.pin_files: list[Path] = []
        self._svd_cache: dict[Path, SvdDatabase] = {}
        self._pin_cache: dict[Path, PinDatabase] = {}
        self.svd_db: SvdDatabase | None = None
        self.pin_db: PinDatabase | None = None
        self._bootstrapped = False

    def close(self) -> None:
        self.index.close()

    def _resolve_user_path(self, raw_path: str | Path) -> Path:
        cleaned = str(raw_path).strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
            cleaned = cleaned[1:-1].strip()
        if not cleaned:
            raise ValueError("Empty path provided.")
        p = Path(cleaned).expanduser()
        if not p.is_absolute() and self.workspace_dir is not None:
            cand = (self.workspace_dir / p).resolve()
            if cand.exists():
                return cand
        return p.resolve()

    def import_path(
        self,
        raw_path: str | Path,
        doc_id: str | None = None,
        title: str | None = None,
        force: bool = False,
    ) -> dict:
        """Import and index a local PDF file or an entire folder of PDF manuals."""
        target = self._resolve_user_path(raw_path)
        if is_protected_system_path(target):
            raise ValueError("Access to filesystem root or protected system path is not allowed.")
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {target}")
        if target.is_dir():
            res = self.index.index_directory(target, recursive=True, force=force)
            all_docs = res["indexed"] + res["cached"]
            return {
                "mode": "directory",
                "path": str(target),
                "imported": res["indexed"],
                "cached": res["cached"],
                "errors": res["errors"],
                "truncated": res.get("truncated", False),
                "skipped_count": res.get("skipped_count", 0),
                "primary_doc_id": all_docs[0]["doc_id"] if all_docs else None,
                "total_processed": len(all_docs),
            }
        if target.suffix.lower() != ".pdf":
            raise ValueError(f"Expected a .pdf file or directory, got: {target.name}")
        res = self.index.index_pdf(target, doc_id=doc_id, title=title, force=force)
        return {
            "mode": "file",
            "path": str(target),
            "imported": [res] if res.get("status") != "cached" else [],
            "cached": [res] if res.get("status") == "cached" else [],
            "errors": [],
            "primary_doc_id": res["doc_id"],
            "total_processed": 1,
            **res,
        }

    def import_pdf_chunk(
        self,
        filename: str,
        chunk_b64: str,
        chunk_index: int = 0,
        total_chunks: int = 1,
        upload_id: str | None = None,
        doc_id: str | None = None,
        title: str | None = None,
    ) -> dict:
        """Receive a base64 PDF upload (single or multi-chunk), save to manuals/, and index on final chunk."""
        if total_chunks < 1 or chunk_index < 0 or chunk_index >= total_chunks:
            raise ValueError(f"Invalid chunk indices: chunk_index={chunk_index}, total_chunks={total_chunks}")
        try:
            raw = base64.b64decode(chunk_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"Invalid base64 PDF payload: {exc}") from exc

        self.manuals_dir.mkdir(parents=True, exist_ok=True)
        # Sweep stale orphan upload temp files (>1 hour old)
        now = time.time()
        for stale in self.manuals_dir.glob(".upload_*.part"):
            try:
                if now - stale.stat().st_mtime > 3600:
                    stale.unlink(missing_ok=True)
            except OSError:
                pass

        safe_name = _sanitize_pdf_filename(filename)
        uid = re.sub(r"[^A-Za-z0-9_-]", "", str(upload_id or "")) or uuid.uuid4().hex[:12]
        part_path = self.manuals_dir / f".upload_{uid}.part"

        if chunk_index == 0:
            if len(raw) > MAX_UPLOAD_PDF_BYTES:
                raise ValueError(f"Uploaded PDF exceeds maximum allowed size ({MAX_UPLOAD_PDF_BYTES // (1024 * 1024)} MB).")
            if not raw.startswith(b"%PDF-"):
                raise ValueError(f"'{safe_name}' is not a valid PDF file (missing %PDF- header).")
            part_path.write_bytes(raw)
        else:
            if not part_path.exists():
                raise ValueError(f"Upload session '{uid}' not initialized (missing chunk 0).")
            new_size = part_path.stat().st_size + len(raw)
            if new_size > MAX_UPLOAD_PDF_BYTES:
                part_path.unlink(missing_ok=True)
                raise ValueError(f"Uploaded PDF exceeds maximum allowed size ({MAX_UPLOAD_PDF_BYTES // (1024 * 1024)} MB).")
            with part_path.open("ab") as fh:
                fh.write(raw)

        if chunk_index < total_chunks - 1:
            return {
                "status": "chunk_ok",
                "upload_id": uid,
                "chunk_index": chunk_index,
                "total_chunks": total_chunks,
                "bytes_received": part_path.stat().st_size,
            }

        final_path = self.manuals_dir / safe_name
        part_path.replace(final_path)
        try:
            res = self.index.index_pdf(final_path, doc_id=doc_id, title=title, force=True)
        except Exception:
            final_path.unlink(missing_ok=True)
            raise
        return {
            "status": "indexed",
            "upload_id": uid,
            "saved_path": str(final_path),
            **res,
        }

    def rescan_manuals(self) -> dict:
        """Incrementally discover and index any new/updated PDFs in workspace, docs_dir, and manuals_dir."""
        roots: list[Path] = []
        for cand in (self.docs_dir, self.workspace_dir, self.manuals_dir):
            if cand and cand.exists() and not is_protected_system_path(cand):
                roots.append(cand)
        indexed: list[dict] = []
        cached: list[dict] = []
        errors: list[dict] = []
        seen: set[Path] = set()
        skip_lower = {
            ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__",
            ".dsh", ".vscode", ".idea", "dist", "build", "appdata", "$recycle.bin",
            "system volume information",
        }
        for root in roots:
            try:
                root_res = root.resolve()
            except OSError:
                continue
            visited_dirs = 0
            for dirpath, dirnames, filenames in os.walk(root_res):
                visited_dirs += 1
                if visited_dirs > MAX_DIR_SCAN_DIRS or len(seen) >= MAX_DIR_FILES:
                    dirnames[:] = []
                    break
                cur_dir = Path(dirpath)
                try:
                    depth = len(cur_dir.relative_to(root_res).parts)
                except ValueError:
                    depth = 0
                if depth >= MAX_DIR_DEPTH:
                    dirnames[:] = []
                else:
                    dirnames[:] = sorted(
                        d for d in dirnames
                        if d.lower() not in skip_lower and not d.startswith(".")
                    )
                for fname in sorted(filenames):
                    if not fname.lower().endswith(".pdf"):
                        continue
                    if len(seen) >= MAX_DIR_FILES:
                        break
                    p = cur_dir / fname
                    try:
                        if not p.is_file():
                            continue
                        rp = p.resolve()
                    except OSError:
                        continue
                    if rp in seen:
                        continue
                    seen.add(rp)
                    try:
                        r = self.index.index_pdf(rp)
                        if r.get("status") == "cached":
                            cached.append(r)
                        else:
                            indexed.append(r)
                    except Exception as exc:
                        errors.append({"path": str(rp), "error": str(exc)})
        return {
            "indexed": indexed,
            "cached": cached,
            "errors": errors,
            "total_docs": len(self.index.list_document_summaries()),
        }

    def import_url(
        self,
        url: str,
        filename: str | None = None,
        doc_id: str | None = None,
        title: str | None = None,
    ) -> dict:
        self.ensure_bootstrapped()
        saved_path = download_pdf_from_url(url, self.manuals_dir, filename=filename)
        meta = self.index.index_pdf(saved_path, doc_id=doc_id, title=title)
        return {
            "status": "indexed",
            "url": url,
            "path": str(saved_path),
            "doc_id": meta["doc_id"],
            "title": meta.get("title") or meta["doc_id"],
            "page_count": meta.get("page_count"),
        }

    def load_starter_pack(self) -> dict:
        self.ensure_bootstrapped()
        seeded = seed_starter_manuals(self.index, self.data_dir, force=True)
        return {
            "status": "loaded",
            "seeded": seeded,
            "total_docs": len(self.index.list_document_summaries()),
        }

    def remove_document(self, doc_id: str, delete_managed_file: bool = False) -> bool:
        doc = self.index.get_document(doc_id)
        if doc is None:
            return False
        removed = self.index.delete_document(doc_id)
        if removed and delete_managed_file:
            try:
                fp = Path(doc["file_path"]).resolve()
                if self.manuals_dir.exists() and self.manuals_dir.resolve() in fp.parents:
                    fp.unlink(missing_ok=True)
            except OSError:
                pass
        return removed

    def _save_registry_state(self) -> None:
        try:
            payload = {
                "svd_files": [str(p) for p in self.svd_files if p.is_file()],
                "pin_files": [str(p) for p in self.pin_files if p.is_file()],
            }
            self.state_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _load_registry_state(self) -> tuple[list[Path], list[Path]]:
        if not self.state_file.is_file():
            return [], []
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return [], []
            svds = [Path(s).resolve() for s in data.get("svd_files", []) if isinstance(s, str) and Path(s).is_file()]
            pins = [Path(p).resolve() for p in data.get("pin_files", []) if isinstance(p, str) and Path(p).is_file()]
            return svds, pins
        except (OSError, json.JSONDecodeError):
            return [], []

    def register_svd(self, svd_path: str | Path) -> SvdDatabase:
        p = Path(svd_path).resolve()
        db = SvdDatabase.from_file(p)
        if p in self.svd_files:
            self.svd_files.remove(p)
        self.svd_files.insert(0, p)
        self._svd_cache[p] = db
        self.svd_db = db
        self._save_registry_state()
        return db

    def register_pin_xml(self, xml_path: str | Path) -> PinDatabase:
        p = Path(xml_path).resolve()
        db = PinDatabase.from_xml(p)
        if p in self.pin_files:
            self.pin_files.remove(p)
        self.pin_files.insert(0, p)
        self._pin_cache[p] = db
        self.pin_db = db
        self._save_registry_state()
        return db

    def get_svd_for_mcu(self, mcu_name: str | None = None) -> SvdDatabase | None:
        self.ensure_bootstrapped()
        if not self.svd_files:
            return self.svd_db
        chosen = _match_best_path(self.svd_files, mcu_name)
        if chosen is None:
            return self.svd_db
        if chosen not in self._svd_cache:
            try:
                self._svd_cache[chosen] = SvdDatabase.from_file(chosen)
            except Exception:
                return self.svd_db
        return self._svd_cache[chosen]

    def get_pin_db_for_mcu(self, mcu_name: str | None = None) -> PinDatabase | None:
        self.ensure_bootstrapped()
        if not self.pin_files:
            return self.pin_db
        chosen = _match_best_path(self.pin_files, mcu_name)
        if chosen is None:
            return self.pin_db
        if chosen not in self._pin_cache:
            try:
                self._pin_cache[chosen] = PinDatabase.from_xml(chosen)
            except Exception:
                return self.pin_db
        return self._pin_cache[chosen]

    def ensure_bootstrapped(self) -> None:
        if self._bootstrapped:
            return
        self._bootstrapped = True

        search_roots: list[Path] = []
        if self.docs_dir and self.docs_dir.exists():
            search_roots.append(self.docs_dir)
        if self.workspace_dir and self.workspace_dir.exists():
            search_roots.append(self.workspace_dir)
        # Also discover previously fetched SVD/Pin files and user-imported manuals inside data_dir
        for sub in (self.data_dir / "svd", self.data_dir / "pin_db", self.manuals_dir):
            if sub.exists():
                search_roots.append(sub)

        pdf_files: list[Path] = []
        svd_files: list[Path] = []
        pin_files: list[Path] = []

        skip_dirs = {
            ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__",
            ".mypy_cache", ".pytest_cache", ".dsh", ".vscode", ".idea", "dist", "build",
            "AppData", "Application Data", "Library", "$RECYCLE.BIN", "System Volume Information",
        }
        max_depth = 4
        max_dirs_per_root = 250

        for root in search_roots:
            visited_dirs = 0
            try:
                root_res = root.resolve()
            except OSError:
                continue
            for dirpath, dirnames, filenames in os.walk(root_res):
                visited_dirs += 1
                if visited_dirs > max_dirs_per_root:
                    dirnames[:] = []
                    break
                cur_dir = Path(dirpath)
                try:
                    depth = len(cur_dir.relative_to(root_res).parts)
                except ValueError:
                    depth = 0
                if depth >= max_depth:
                    dirnames[:] = []
                else:
                    dirnames[:] = [
                        d for d in dirnames
                        if d not in skip_dirs and not d.startswith(".")
                    ]
                for fname in filenames:
                    low = fname.lower()
                    if not (low.endswith(".pdf") or low.endswith(".svd") or (low.endswith(".xml") and ("pin" in low or "stm32" in low))):
                        continue
                    p = cur_dir / fname
                    try:
                        rp = p.resolve()
                    except OSError:
                        continue
                    if low.endswith(".pdf"):
                        pdf_files.append(rp)
                    elif low.endswith(".svd"):
                        svd_files.append(rp)
                    else:
                        pin_files.append(rp)

        if self.demo_dir and self.demo_dir.exists():
            if not pdf_files and not self.index.list_documents():
                pdf_files.extend(sorted(p.resolve() for p in (self.demo_dir / "docs").glob("*.pdf")))
            if not svd_files:
                svd_files.extend(sorted(p.resolve() for p in (self.demo_dir / "svd").glob("*.svd")))
            if not pin_files:
                pin_files.extend(sorted(p.resolve() for p in (self.demo_dir / "pin_db").glob("*.xml")))

        for pdf_path in sorted(set(pdf_files)):
            try:
                self.index.index_pdf(pdf_path)
            except Exception:
                pass

        # For pip/uvx-installed users outside the git repo, auto-seed built-in starter manuals once
        # so first-time users immediately have RM0440 (STM32G4) + RM0090 ZH + ES0182 ready to browse.
        if not self.index.list_documents():
            seed_starter_manuals(self.index, self.data_dir, force=False)

        # Restore previously registered SVD & Pin XML paths persisted in registry_state.json
        persisted_svds, persisted_pins = self._load_registry_state()
        ordered_svds: list[Path] = []
        for p in [*persisted_svds, *sorted(set(svd_files))]:
            if p not in ordered_svds:
                ordered_svds.append(p)
        ordered_pins: list[Path] = []
        for p in [*persisted_pins, *sorted(set(pin_files))]:
            if p not in ordered_pins:
                ordered_pins.append(p)

        self.svd_files = ordered_svds
        self.pin_files = ordered_pins

        for svd_path in self.svd_files:
            try:
                self.svd_db = SvdDatabase.from_file(svd_path)
                self._svd_cache[svd_path] = self.svd_db
                break
            except Exception:
                pass

        for pin_path in self.pin_files:
            try:
                self.pin_db = PinDatabase.from_xml(pin_path)
                self._pin_cache[pin_path] = self.pin_db
                break
            except Exception:
                pass
