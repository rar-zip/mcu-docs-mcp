"""PyMuPDF + SQLite FTS5 line-level & bounding-box MCU manual index and fast page renderer."""

from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading

import pymupdf

# Prevent MuPDF C-level stderr/stdout warnings from corrupting MCP stdio JSON-RPC streams.
pymupdf.TOOLS.mupdf_display_errors(False)

MAX_QUERY_LEN = 512
MAX_DIR_DEPTH = 4
MAX_DIR_FILES = 100
MAX_DIR_SCAN_DIRS = 300
MAX_PDF_BYTES = 150 * 1024 * 1024

_DIR_SKIP_NAMES = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".dsh", ".vscode", ".idea", "dist", "build",
    "AppData", "Application Data", "Library", "$RECYCLE.BIN", "$Recycle.Bin",
    "System Volume Information", "Windows", "Program Files", "Program Files (x86)",
    "ProgramData", "Recovery", "PerfLogs",
}

_WIN_PROTECTED_ROOT_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "system volume information", "$recycle.bin", "recovery", "perflogs",
}

_POSIX_PROTECTED_PREFIXES = (
    "/etc", "/proc", "/sys", "/dev", "/boot", "/root", "/var", "/usr", "/bin", "/sbin",
)

_SENSITIVE_CREDENTIAL_DIRS = frozenset({".ssh", ".aws", ".gnupg", ".kube"})


def is_protected_system_path(path: str | Path) -> bool:
    """Return True if path is a filesystem root, OS-protected system directory, or credential dir."""
    try:
        p = Path(path).expanduser().resolve()
    except OSError:
        p = Path(path)

    # Reject filesystem roots such as C:\, D:\, /
    if p == p.parent:
        return True

    parts = p.parts
    for seg in parts:
        if seg.lower() in _SENSITIVE_CREDENTIAL_DIRS:
            return True
    if os.name == "nt":
        # parts[0] is drive anchor like 'C:\\', parts[1] is top-level directory
        if len(parts) <= 1:
            return True
        top = parts[1].lower()
        if top in _WIN_PROTECTED_ROOT_DIRS:
            return True
    else:
        norm = str(p).rstrip("/") or "/"
        for prefix in _POSIX_PROTECTED_PREFIXES:
            if norm == prefix or norm.startswith(prefix + "/"):
                return True
    return False

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "and", "or", "with", "how", "what", "why", "when", "where", "which",
    "can", "do", "does", "set", "use", "using", "register", "manual", "datasheet",
    "怎么", "如何", "什么", "为什么", "请问", "一下", "哪个", "哪些",
}

_RE_CJK = re.compile(r"([\u4e00-\u9fff])")
_RE_WS = re.compile(r"\s+")
_RE_SEC_SPLIT = re.compile(r"^(\d+(?:\.\d+)*)\s+(.+)$")
_RE_FALLBACK_HEADING = re.compile(r"^(\d+(?:\.\d+)+)\s+([A-Z\u4e00-\u9fff][^\n]{2,})$")
_RE_TOKEN = re.compile(r"[A-Za-z0-9_.\u4e00-\u9fff]+")
_RE_CJK_SUB = re.compile(r"[A-Za-z0-9_.]+|[\u4e00-\u9fff]")


def _fts_cjk_segment(text: str) -> str:
    """Insert spaces around CJK ideographs so SQLite unicode61 FTS5 indexes every Chinese character."""
    return _RE_CJK.sub(r" \1 ", text)


def _split_section(title: str) -> tuple[str, str]:
    clean = _RE_WS.sub(" ", title).strip()
    m = _RE_SEC_SPLIT.match(clean)
    if m:
        return m.group(1), m.group(2).strip()
    return "", clean


def _extract_dest_y(dest_obj: object) -> float:
    if isinstance(dest_obj, dict):
        to = dest_obj.get("to")
        if to is not None:
            if hasattr(to, "y"):
                return float(to.y)
            if isinstance(to, (tuple, list)) and len(to) >= 2:
                return float(to[1])
        if "y" in dest_obj:
            return float(dest_obj["y"])
    return 0.0


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ManualHit:
    doc_id: str
    doc_title: str
    page: int
    line_no: int
    line_end: int
    section_num: str
    section_title: str
    breadcrumb: str
    text: str
    context_lines: list[dict]
    bbox: dict[str, float]
    score: float

    @property
    def citation(self) -> str:
        sec = f"§{self.section_num}" if self.section_num else self.section_title
        line_part = f"L.{self.line_no}" if self.line_end == self.line_no else f"L.{self.line_no}-{self.line_end}"
        return f"[{self.doc_id} {sec}, P.{self.page}, {line_part}]"

    def to_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "doc_title": self.doc_title,
            "page": self.page,
            "line_no": self.line_no,
            "line_end": self.line_end,
            "section_num": self.section_num,
            "section_title": self.section_title,
            "breadcrumb": self.breadcrumb,
            "citation": self.citation,
            "text": self.text,
            "context_lines": self.context_lines,
            "bbox": self.bbox,
            "score": round(self.score, 4),
        }


def _locked(fn):
    @wraps(fn)
    def _wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return _wrapper


class ManualIndex:
    """SQLite FTS5 index mapping PDF manuals down to section, page, visual line number, and bbox."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout = 10000;")
        self._open_docs: OrderedDict[str, pymupdf.Document] = OrderedDict()
        self._page_img_cache: OrderedDict[tuple[str, int, int], tuple[str, int, int, float, float]] = OrderedDict()
        self._page_lines_cache: OrderedDict[tuple[str, int], list[dict]] = OrderedDict()
        self._init_schema()

    @_locked
    def close(self) -> None:
        for doc in self._open_docs.values():
            try:
                doc.close()
            except Exception:
                pass
        self._open_docs.clear()
        self._page_img_cache.clear()
        self._page_lines_cache.clear()
        self._conn.close()

    @_locked
    def _get_open_doc(self, doc_id: str, file_path: str) -> pymupdf.Document:
        doc = self._open_docs.get(doc_id)
        if doc is not None:
            self._open_docs.move_to_end(doc_id)
            return doc
        if not Path(file_path).exists():
            raise FileNotFoundError(f"Indexed PDF file no longer exists on disk: {file_path}")
        doc = pymupdf.open(file_path)
        self._open_docs[doc_id] = doc
        while len(self._open_docs) > 6:
            _, evicted = self._open_docs.popitem(last=False)
            try:
                evicted.close()
            except Exception:
                pass
        return doc

    @_locked
    def _invalidate_doc_cache(self, doc_id: str) -> None:
        old = self._open_docs.pop(doc_id, None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        for key in [k for k in self._page_img_cache if k[0] == doc_id]:
            del self._page_img_cache[key]
        for key in [k for k in self._page_lines_cache if k[0] == doc_id]:
            del self._page_lines_cache[key]

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        ver = cur.execute("PRAGMA user_version").fetchone()[0]
        if ver < 3:
            cur.executescript(
                """
                DROP TABLE IF EXISTS lines_fts;
                DROP TABLE IF EXISTS lines;
                DROP TABLE IF EXISTS documents;
                PRAGMA user_version = 3;
                """
            )
        cur.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            PRAGMA temp_store=MEMORY;
            PRAGMA cache_size=-16000;
            CREATE TABLE IF NOT EXISTS documents (
                doc_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                toc_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id TEXT NOT NULL,
                page INTEGER NOT NULL,
                line_no INTEGER NOT NULL,
                section_num TEXT NOT NULL,
                section_title TEXT NOT NULL,
                breadcrumb TEXT NOT NULL,
                x0 REAL NOT NULL,
                y0 REAL NOT NULL,
                x1 REAL NOT NULL,
                y1 REAL NOT NULL,
                page_w REAL NOT NULL,
                page_h REAL NOT NULL,
                text TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_lines_doc_page ON lines(doc_id, page, line_no);
            CREATE VIRTUAL TABLE IF NOT EXISTS lines_fts USING fts5(
                doc_id UNINDEXED,
                section_title,
                text,
                tokenize='unicode61 tokenchars ''_-.'''
            );
            """
        )
        self._conn.commit()

    @_locked
    def list_document_summaries(self) -> list[dict]:
        """Fast lightweight listing skipping TOC JSON deserialization."""
        rows = self._conn.execute(
            "SELECT doc_id, title, file_path, page_count FROM documents ORDER BY doc_id"
        ).fetchall()
        return [
            {
                "doc_id": r["doc_id"],
                "title": r["title"],
                "file_path": r["file_path"],
                "page_count": int(r["page_count"]),
            }
            for r in rows
        ]

    @_locked
    def list_documents(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT doc_id, title, file_path, page_count, toc_json FROM documents ORDER BY doc_id"
        ).fetchall()
        docs = []
        for r in rows:
            docs.append(
                {
                    "doc_id": r["doc_id"],
                    "title": r["title"],
                    "file_path": r["file_path"],
                    "page_count": r["page_count"],
                    "toc": json.loads(r["toc_json"]),
                }
            )
        return docs

    @_locked
    def delete_document(self, doc_id: str) -> bool:
        """Remove an indexed manual from SQLite + FTS5 and evict its in-memory caches."""
        existing = self._conn.execute(
            "SELECT 1 FROM documents WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        if existing is None:
            return False
        self._invalidate_doc_cache(doc_id)
        with self._conn:
            self._conn.execute("DELETE FROM lines_fts WHERE doc_id = ?", (doc_id,))
            self._conn.execute("DELETE FROM lines WHERE doc_id = ?", (doc_id,))
            self._conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        return True

    def index_directory(
        self,
        dir_path: str | Path,
        recursive: bool = True,
        force: bool = False,
        max_depth: int = MAX_DIR_DEPTH,
        max_files: int = MAX_DIR_FILES,
        max_dirs: int = MAX_DIR_SCAN_DIRS,
        max_file_bytes: int = MAX_PDF_BYTES,
    ) -> dict:
        """Batch-index PDF manuals inside a directory with strict depth, count, and size caps."""
        root = Path(dir_path).expanduser().resolve()
        if is_protected_system_path(root):
            raise ValueError(f"Indexing filesystem root or protected OS directory is not allowed: {root}")
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Directory not found: {root}")

        pdfs: list[Path] = []
        skipped_count = 0
        truncated = False
        visited_dirs = 0
        skip_lower = {s.lower() for s in _DIR_SKIP_NAMES}

        for dirpath, dirnames, filenames in os.walk(root):
            visited_dirs += 1
            if visited_dirs > max_dirs:
                dirnames[:] = []
                truncated = True
                break
            cur_dir = Path(dirpath)
            try:
                depth = len(cur_dir.relative_to(root).parts)
            except ValueError:
                depth = 0
            if not recursive or depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = sorted(
                    d for d in dirnames
                    if d.lower() not in skip_lower and not d.startswith(".")
                )
            for fname in sorted(filenames):
                if not fname.lower().endswith(".pdf"):
                    continue
                cand = cur_dir / fname
                try:
                    if not cand.is_file():
                        continue
                    if cand.stat().st_size > max_file_bytes:
                        skipped_count += 1
                        continue
                    rp = cand.resolve()
                except OSError:
                    skipped_count += 1
                    continue
                if len(pdfs) >= max_files:
                    truncated = True
                    break
                pdfs.append(rp)
            if truncated:
                break

        indexed: list[dict] = []
        cached: list[dict] = []
        errors: list[dict] = []
        for p in pdfs:
            try:
                res = self.index_pdf(p, force=force)
                if res.get("status") == "cached":
                    cached.append(res)
                else:
                    indexed.append(res)
            except Exception as exc:
                errors.append({"path": str(p), "error": str(exc)})
        return {
            "directory": str(root),
            "found_count": len(pdfs),
            "indexed": indexed,
            "cached": cached,
            "errors": errors,
            "truncated": truncated,
            "skipped_count": skipped_count,
            "limits": {"max_depth": max_depth, "max_files": max_files, "max_dirs": max_dirs},
        }

    @_locked
    def get_document(self, doc_id: str) -> dict | None:
        r = self._conn.execute(
            "SELECT doc_id, title, file_path, page_count, toc_json FROM documents WHERE doc_id = ?",
            (doc_id,),
        ).fetchone()
        if r is None:
            return None
        return {
            "doc_id": r["doc_id"],
            "title": r["title"],
            "file_path": r["file_path"],
            "page_count": r["page_count"],
            "toc": json.loads(r["toc_json"]),
        }

    @_locked
    def index_pdf(
        self,
        pdf_path: str | Path,
        doc_id: str | None = None,
        title: str | None = None,
        force: bool = False,
    ) -> dict:
        path = Path(pdf_path).expanduser().resolve()
        if is_protected_system_path(path):
            raise ValueError("Access to protected system path is not allowed.")
        if path.is_dir():
            raise IsADirectoryError(f"Expected a PDF file, got a directory (use index_directory instead): {path}")
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")
        if path.stat().st_size > MAX_PDF_BYTES:
            raise ValueError(f"PDF '{path.name}' exceeds maximum allowed size ({MAX_PDF_BYTES // (1024 * 1024)} MB).")

        resolved_id = (doc_id or path.stem).strip()
        file_hash = _sha256_file(path)

        existing = self._conn.execute(
            "SELECT sha256, page_count, title, file_path FROM documents WHERE doc_id = ?",
            (resolved_id,),
        ).fetchone()
        if not force and existing is not None and existing["sha256"] == file_hash:
            if existing["file_path"] != str(path):
                with self._conn:
                    self._conn.execute(
                        "UPDATE documents SET file_path = ? WHERE doc_id = ?",
                        (str(path), resolved_id),
                    )
                self._invalidate_doc_cache(resolved_id)
            line_count = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM lines WHERE doc_id = ?",
                (resolved_id,),
            ).fetchone()["cnt"]
            return {
                "doc_id": resolved_id,
                "title": existing["title"],
                "page_count": existing["page_count"],
                "line_count": line_count,
                "status": "cached",
            }

        doc = pymupdf.open(str(path))
        try:
            if doc.is_encrypted and not doc.authenticate(""):
                raise ValueError(f"PDF '{path.name}' is password-protected / encrypted and cannot be indexed.")
            if len(doc) == 0:
                raise ValueError(f"PDF '{path.name}' has 0 pages.")
            raw_toc = doc.get_toc(simple=False)
            toc_entries: list[dict] = []
            stack: dict[int, str] = {}
            for item in raw_toc:
                lvl = int(item[0])
                raw_title = str(item[1]).strip()
                page_num = max(1, int(item[2]))
                dest_y = _extract_dest_y(item[3]) if len(item) > 3 else 0.0
                sec_num, sec_title = _split_section(raw_title)
                stack[lvl] = raw_title
                for k in list(stack.keys()):
                    if k > lvl:
                        del stack[k]
                breadcrumb = " > ".join(stack[k] for k in sorted(stack.keys()))
                toc_entries.append(
                    {
                        "level": lvl,
                        "title": raw_title,
                        "section_num": sec_num,
                        "section_title": sec_title,
                        "breadcrumb": breadcrumb,
                        "page": page_num,
                        "y": round(dest_y, 2),
                    }
                )

            resolved_title = (title or doc.metadata.get("title") or path.stem).strip() or resolved_id

            # Build quick page -> TOC entries lookup
            toc_by_page: dict[int, list[dict]] = {}
            for entry in toc_entries:
                toc_by_page.setdefault(entry["page"], []).append(entry)
            for p_entries in toc_by_page.values():
                p_entries.sort(key=lambda e: e["y"])

            # Clear previous caches; DB cleanup happens atomically inside the insert transaction below
            self._invalidate_doc_cache(resolved_id)
            old_ids = bool(
                self._conn.execute("SELECT 1 FROM documents WHERE doc_id = ?", (resolved_id,)).fetchone()
            )

            # Fallback default TOC entry if PDF has no outline bookmarks
            active_sec = {
                "section_num": "",
                "section_title": resolved_title,
                "breadcrumb": resolved_title,
            }

            line_rows: list[tuple] = []
            for p_idx in range(len(doc)):
                page_num = p_idx + 1
                page = doc[p_idx]
                pw, ph = float(page.rect.width), float(page.rect.height)
                text_dict = page.get_text("dict", sort=True)

                raw_lines: list[tuple[float, float, float, float, str]] = []
                for blk in text_dict.get("blocks", []):
                    if blk.get("type") != 0:
                        continue
                    for ln in blk.get("lines", []):
                        txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
                        txt = _RE_WS.sub(" ", txt).strip()
                        if not txt:
                            continue
                        x0, y0, x1, y1 = [float(v) for v in ln["bbox"]]
                        # Exclude repeating running headers and page footers on standard-height pages
                        if ph >= 400.0 and (y1 <= 44.0 or y0 >= ph - 42.0):
                            continue
                        raw_lines.append((x0, y0, x1, y1, txt))

                # Sort visually top-to-bottom, left-to-right and merge segments on same baseline row
                raw_lines.sort(key=lambda r: (round(r[1], 1), round(r[0], 1)))
                merged_lines: list[list] = []
                for x0, y0, x1, y1, txt in raw_lines:
                    if merged_lines and abs(y0 - merged_lines[-1][1]) <= 2.2 and (x0 - merged_lines[-1][2]) < 120.0:
                        prev = merged_lines[-1]
                        sep = "  " if (x0 - prev[2]) > 8.0 else " "
                        prev[0] = min(prev[0], x0)
                        prev[1] = min(prev[1], y0)
                        prev[2] = max(prev[2], x1)
                        prev[3] = max(prev[3], y1)
                        prev[4] = f"{prev[4]}{sep}{txt}"
                    else:
                        merged_lines.append([x0, y0, x1, y1, txt])

                page_toc = toc_by_page.get(page_num, [])
                toc_cursor = 0
                # Advance to sections at y==0 immediately if page begins a chapter
                while toc_cursor < len(page_toc) and page_toc[toc_cursor]["y"] <= 1.0:
                    active_sec = page_toc[toc_cursor]
                    toc_cursor += 1

                for l_idx, (x0, y0, x1, y1, txt) in enumerate(merged_lines, start=1):
                    while toc_cursor < len(page_toc) and y0 >= (page_toc[toc_cursor]["y"] - 8.0):
                        active_sec = page_toc[toc_cursor]
                        toc_cursor += 1

                    # Fallback heading heuristic if PDF lacked bookmarks (supports EN & ZH headings)
                    if not toc_entries:
                        sec_m = _RE_FALLBACK_HEADING.match(txt)
                        if sec_m:
                            active_sec = {
                                "section_num": sec_m.group(1),
                                "section_title": sec_m.group(2).strip(),
                                "breadcrumb": txt,
                            }

                    line_rows.append(
                        (
                            resolved_id,
                            page_num,
                            l_idx,
                            active_sec["section_num"],
                            active_sec["section_title"],
                            active_sec["breadcrumb"],
                            round(x0, 2),
                            round(y0, 2),
                            round(x1, 2),
                            round(y1, 2),
                            round(pw, 2),
                            round(ph, 2),
                            txt,
                        )
                    )

            with self._conn:
                cur = self._conn.cursor()
                if old_ids:
                    cur.execute("DELETE FROM lines_fts WHERE doc_id = ?", (resolved_id,))
                    cur.execute("DELETE FROM lines WHERE doc_id = ?", (resolved_id,))
                    cur.execute("DELETE FROM documents WHERE doc_id = ?", (resolved_id,))
                cur.execute(
                    "INSERT INTO documents(doc_id, title, file_path, page_count, sha256, toc_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (resolved_id, resolved_title, str(path), len(doc), file_hash, json.dumps(toc_entries)),
                )
                cur.executemany(
                    """
                    INSERT INTO lines(
                        doc_id, page, line_no, section_num, section_title, breadcrumb,
                        x0, y0, x1, y1, page_w, page_h, text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    line_rows,
                )
                inserted_rows = cur.execute(
                    "SELECT id, doc_id, section_title, text FROM lines WHERE doc_id = ?",
                    (resolved_id,),
                ).fetchall()
                cur.executemany(
                    "INSERT INTO lines_fts(rowid, doc_id, section_title, text) VALUES (?, ?, ?, ?)",
                    [
                        (
                            r["id"],
                            r["doc_id"],
                            _fts_cjk_segment(r["section_title"]),
                            _fts_cjk_segment(r["text"]),
                        )
                        for r in inserted_rows
                    ],
                )
            return {
                "doc_id": resolved_id,
                "title": resolved_title,
                "page_count": len(doc),
                "line_count": len(line_rows),
                "toc_count": len(toc_entries),
                "status": "indexed",
            }
        finally:
            doc.close()

    @staticmethod
    def _extract_query_terms(query: str) -> tuple[list[str], list[str]]:
        raw_tokens = _RE_TOKEN.findall(query)
        fts_tokens: list[str] = []
        boost_phrases: list[str] = []
        seen_fts: set[str] = set()
        seen_phrase: set[str] = set()

        for tok in raw_tokens:
            if tok.lower() in _STOPWORDS:
                continue
            if _RE_CJK.search(tok):
                # Keep full CJK phrase for re-ranking, segment CJK chars + ASCII chunks for FTS5
                if len(tok) >= 2 and tok not in seen_phrase:
                    seen_phrase.add(tok)
                    boost_phrases.append(tok)
                for sub in _RE_CJK_SUB.findall(tok):
                    if sub.lower() in _STOPWORDS:
                        continue
                    sl = sub.lower()
                    if sl not in seen_fts:
                        seen_fts.add(sl)
                        fts_tokens.append(sub)
            else:
                if len(tok) >= 2:
                    tl = tok.lower()
                    if tl not in seen_fts:
                        seen_fts.add(tl)
                        fts_tokens.append(tok)
                    if tl not in seen_phrase:
                        seen_phrase.add(tl)
                        boost_phrases.append(tok)

        if not fts_tokens and raw_tokens:
            for tok in raw_tokens:
                for sub in _RE_CJK_SUB.findall(tok):
                    sl = sub.lower()
                    if sl not in seen_fts:
                        seen_fts.add(sl)
                        fts_tokens.append(sub)
        return fts_tokens, boost_phrases

    @staticmethod
    def _tokenize_query(query: str) -> list[str]:
        tokens, _ = ManualIndex._extract_query_terms(query)
        return tokens

    @_locked
    def search(self, query: str, doc_id: str | None = None, limit: int = 6) -> list[ManualHit]:
        clean_query = str(query or "").strip()
        if len(clean_query) > MAX_QUERY_LEN:
            raise ValueError(f"Search query too long ({len(clean_query)} chars; max {MAX_QUERY_LEN}).")
        limit = max(1, min(50, int(limit or 6)))
        tokens, boost_phrases = self._extract_query_terms(clean_query)
        if not tokens:
            return []
        tokens = tokens[:24]
        boost_phrases = boost_phrases[:16]

        quoted = [f'"{tok.replace(chr(34), "")}"' for tok in tokens]
        and_expr = " AND ".join(quoted)
        or_expr = " OR ".join(quoted)

        rows = self._run_fts(and_expr, doc_id=doc_id, limit=limit * 3)
        if not rows and len(quoted) > 1:
            rows = self._run_fts(or_expr, doc_id=doc_id, limit=limit * 4)

        # Fallback substring search if FTS finds nothing (e.g. partial register suffix)
        if not rows:
            like_terms = (boost_phrases or tokens)[:12]
            like_clauses = " OR ".join(["text LIKE ?"] * len(like_terms))
            params: list = [f"%{t}%" for t in like_terms]
            sql = f"""
                SELECT l.*, d.title AS doc_title, 0.0 AS rank
                FROM lines l
                JOIN documents d ON d.doc_id = l.doc_id
                WHERE ({like_clauses})
            """
            if doc_id:
                sql += " AND l.doc_id = ?"
                params.append(doc_id)
            sql += " LIMIT ?"
            params.append(limit * 3)
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                rows = []

        # Re-rank prioritizing substantive body-text hits over section titles & penalizing labels/headers
        lower_tokens = [t.lower() for t in tokens]
        lower_phrases = [p.lower() for p in boost_phrases]
        query_lower = query.strip().lower()
        scored_rows = []
        for r in rows:
            text_raw = str(r["text"]).strip()
            text_lower = text_raw.lower()
            sec_lower = str(r["section_title"]).lower()

            text_phrase_hits = sum(1 for p in lower_phrases if p in text_lower)
            sec_phrase_hits = sum(1 for p in lower_phrases if p in sec_lower)
            text_tok_hits = sum(1 for t in lower_tokens if t in text_lower)
            sec_tok_hits = sum(1 for t in lower_tokens if t in sec_lower)

            exact_in_text = 15.0 if query_lower and query_lower in text_lower else 0.0
            bm25_bonus = min(12.0, max(0.0, -float(r["rank"])))

            penalty = 0.0
            if text_tok_hits == 0 and text_phrase_hits == 0:
                penalty -= 30.0
            if text_raw.endswith(":") and len(text_raw) <= 22:
                penalty -= 18.0
            if len(text_raw) <= 8:
                penalty -= 16.0

            total_score = (
                text_phrase_hits * 32.0
                + text_tok_hits * 10.0
                + sec_phrase_hits * 5.0
                + sec_tok_hits * 2.0
                + exact_in_text
                + bm25_bonus
                + penalty
            )
            scored_rows.append((total_score, r))
        scored_rows.sort(key=lambda item: (-item[0], item[1]["doc_id"], item[1]["page"], item[1]["line_no"]))

        hits: list[ManualHit] = []
        seen_anchors: set[tuple[str, int, int]] = set()
        for score, r in scored_rows:
            bucket = (r["doc_id"], int(r["page"]), int(r["line_no"]) // 3)
            if bucket in seen_anchors:
                continue
            seen_anchors.add(bucket)

            base_line = int(r["line_no"])
            ctx_rows = self._conn.execute(
                """
                SELECT line_no, x0, y0, x1, y1, page_w, page_h, text
                FROM lines
                WHERE doc_id = ? AND page = ? AND line_no BETWEEN ? AND ?
                ORDER BY line_no
                """,
                (r["doc_id"], r["page"], max(1, base_line - 1), base_line + 3),
            ).fetchall()

            # Expand multi-line highlight span across consecutive matching lines (e.g. Range 0..3 formulas)
            line_end = base_line
            ux0, uy0, ux1, uy1 = float(r["x0"]), float(r["y0"]), float(r["x1"]), float(r["y1"])
            for c in ctx_rows:
                cln = int(c["line_no"])
                if cln == line_end + 1 and cln <= base_line + 2:
                    c_lower = str(c["text"]).lower()
                    c_matches = sum(1 for t in lower_tokens if t in c_lower)
                    c_phrases = sum(1 for p in lower_phrases if p in c_lower)
                    if c_phrases >= 1 or c_matches >= 2:
                        line_end = cln
                        ux0 = min(ux0, float(c["x0"]))
                        uy0 = min(uy0, float(c["y0"]))
                        ux1 = max(ux1, float(c["x1"]))
                        uy1 = max(uy1, float(c["y1"]))
                    else:
                        break

            context_lines = [
                {
                    "line_no": int(c["line_no"]),
                    "text": c["text"],
                    "is_hit": base_line <= int(c["line_no"]) <= line_end,
                }
                for c in ctx_rows
            ]
            pw = float(r["page_w"]) or 1.0
            ph = float(r["page_h"]) or 1.0
            hits.append(
                ManualHit(
                    doc_id=r["doc_id"],
                    doc_title=r["doc_title"],
                    page=int(r["page"]),
                    line_no=base_line,
                    line_end=line_end,
                    section_num=r["section_num"],
                    section_title=r["section_title"],
                    breadcrumb=r["breadcrumb"],
                    text=r["text"],
                    context_lines=context_lines,
                    bbox={
                        "x0": ux0,
                        "y0": uy0,
                        "x1": ux1,
                        "y1": uy1,
                        "page_w": pw,
                        "page_h": ph,
                        "nx0": round(ux0 / pw, 5),
                        "ny0": round(uy0 / ph, 5),
                        "nw": round((ux1 - ux0) / pw, 5),
                        "nh": round((uy1 - uy0) / ph, 5),
                    },
                    score=score,
                )
            )
            if len(hits) >= limit:
                break
        return hits

    def _run_fts(self, match_expr: str, doc_id: str | None, limit: int) -> list[sqlite3.Row]:
        # FTS5 bm25 weights correspond strictly to column declaration order in lines_fts:
        # Col 0: doc_id (UNINDEXED -> weight 0.0)
        # Col 1: section_title (structural match -> weight 2.0)
        # Col 2: text (body match -> weight 1.0)
        sql = """
            SELECT l.*, d.title AS doc_title, bm25(lines_fts, 0.0, 2.0, 1.0) AS rank
            FROM lines_fts
            JOIN lines l ON l.id = lines_fts.rowid
            JOIN documents d ON d.doc_id = l.doc_id
            WHERE lines_fts MATCH ?
        """
        params: list = [match_expr]
        if doc_id:
            sql += " AND l.doc_id = ?"
            params.append(doc_id)
        sql += " ORDER BY rank LIMIT ?"
        params.append(limit)
        try:
            return self._conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            return []

    @_locked
    def get_page_lines(self, doc_id: str, page: int) -> list[dict]:
        cache_key = (doc_id, page)
        cached_lines = self._page_lines_cache.get(cache_key)
        if cached_lines is not None:
            self._page_lines_cache.move_to_end(cache_key)
            return cached_lines
        rows = self._conn.execute(
            """
            SELECT line_no, section_num, section_title, breadcrumb, x0, y0, x1, y1, page_w, page_h, text
            FROM lines
            WHERE doc_id = ? AND page = ?
            ORDER BY line_no
            """,
            (doc_id, page),
        ).fetchall()
        out = []
        for r in rows:
            pw = float(r["page_w"]) or 1.0
            ph = float(r["page_h"]) or 1.0
            out.append(
                {
                    "line_no": int(r["line_no"]),
                    "section_num": r["section_num"],
                    "section_title": r["section_title"],
                    "breadcrumb": r["breadcrumb"],
                    "text": r["text"],
                    "nx0": round(float(r["x0"]) / pw, 5),
                    "ny0": round(float(r["y0"]) / ph, 5),
                    "nw": round((float(r["x1"]) - float(r["x0"])) / pw, 5),
                    "nh": round((float(r["y1"]) - float(r["y0"])) / ph, 5),
                }
            )
        self._page_lines_cache[cache_key] = out
        while len(self._page_lines_cache) > 64:
            self._page_lines_cache.popitem(last=False)
        return out

    @_locked
    def render_page(
        self,
        doc_id: str,
        page: int = 1,
        highlight_lines: list[int] | None = None,
        dpi: int = 135,
        bake_highlights: bool = False,
        include_toc: bool = True,
    ) -> dict:
        doc_info = self.get_document(doc_id)
        if doc_info is None:
            raise KeyError(f"Document '{doc_id}' is not indexed.")

        dpi = max(72, min(260, int(dpi)))
        page_count = int(doc_info["page_count"])
        page_num = max(1, min(page, page_count))
        page_lines = self.get_page_lines(doc_id, page_num)

        hl_set = set(highlight_lines or [])
        highlights = [
            {
                "line_no": ln["line_no"],
                "nx0": ln["nx0"],
                "ny0": ln["ny0"],
                "nw": ln["nw"],
                "nh": ln["nh"],
                "text": ln["text"],
                "section_num": ln["section_num"],
                "section_title": ln["section_title"],
            }
            for ln in page_lines
            if ln["line_no"] in hl_set
        ]

        cache_key = (doc_id, page_num, dpi)
        cached = self._page_img_cache.get(cache_key) if not bake_highlights else None
        if cached is not None:
            self._page_img_cache.move_to_end(cache_key)
            data_url, width_px, height_px, pw, ph = cached
        elif bake_highlights and highlights:
            if not Path(doc_info["file_path"]).exists():
                raise FileNotFoundError(f"Indexed PDF file no longer exists on disk: {doc_info['file_path']}")
            pdf = pymupdf.open(doc_info["file_path"])
            try:
                pdf_page = pdf[page_num - 1]
                pw, ph = float(pdf_page.rect.width), float(pdf_page.rect.height)
                for hl in highlights:
                    rect = pymupdf.Rect(
                        hl["nx0"] * pw,
                        hl["ny0"] * ph,
                        (hl["nx0"] + hl["nw"]) * pw,
                        (hl["ny0"] + hl["nh"]) * ph,
                    )
                    annot = pdf_page.add_highlight_annot(rect)
                    annot.set_colors(stroke=(1.0, 0.92, 0.25))
                    annot.update()
                pix = pdf_page.get_pixmap(dpi=dpi, alpha=False)
                data_url = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
                width_px, height_px = pix.width, pix.height
            finally:
                pdf.close()
        else:
            pdf = self._get_open_doc(doc_id, doc_info["file_path"])
            pdf_page = pdf[page_num - 1]
            pw, ph = float(pdf_page.rect.width), float(pdf_page.rect.height)
            pix = pdf_page.get_pixmap(dpi=dpi, alpha=False)
            data_url = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
            width_px, height_px = pix.width, pix.height
            self._page_img_cache[cache_key] = (data_url, width_px, height_px, pw, ph)
            while len(self._page_img_cache) > 36:
                self._page_img_cache.popitem(last=False)

        out = {
            "doc_id": doc_id,
            "doc_title": doc_info["title"],
            "page": page_num,
            "page_count": page_count,
            "dpi": dpi,
            "width_px": width_px,
            "height_px": height_px,
            "page_w": pw,
            "page_h": ph,
            "image_data_url": data_url,
            "highlights": highlights,
            "lines": page_lines,
        }
        if include_toc:
            out["toc"] = doc_info["toc"]
        return out
