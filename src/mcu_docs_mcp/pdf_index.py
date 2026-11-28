"""PyMuPDF + SQLite FTS5 line-level & bounding-box MCU manual index and fast page renderer."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3

import pymupdf

# Prevent MuPDF C-level stderr/stdout warnings from corrupting MCP stdio JSON-RPC streams.
pymupdf.TOOLS.mupdf_display_errors(False)

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "and", "or", "with", "how", "what", "why", "when", "where", "which",
    "can", "do", "does", "set", "use", "using", "register", "manual", "datasheet",
    "怎么", "如何", "什么", "为什么", "请问", "一下", "哪个", "哪些",
}


def _fts_cjk_segment(text: str) -> str:
    """Insert spaces around CJK ideographs so SQLite unicode61 FTS5 indexes every Chinese character."""
    return re.sub(r"([\u4e00-\u9fff])", r" \1 ", text)


def _split_section(title: str) -> tuple[str, str]:
    clean = re.sub(r"\s+", " ", title).strip()
    m = re.match(r"^(\d+(?:\.\d+)*)\s+(.+)$", clean)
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


class ManualIndex:
    """SQLite FTS5 index mapping PDF manuals down to section, page, visual line number, and bbox."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        ver = cur.execute("PRAGMA user_version").fetchone()[0]
        if ver < 2:
            cur.executescript(
                """
                DROP TABLE IF EXISTS lines_fts;
                DROP TABLE IF EXISTS lines;
                DROP TABLE IF EXISTS documents;
                PRAGMA user_version = 2;
                """
            )
        cur.executescript(
            """
            PRAGMA journal_mode=WAL;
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

    def index_pdf(
        self,
        pdf_path: str | Path,
        doc_id: str | None = None,
        title: str | None = None,
        force: bool = False,
    ) -> dict:
        path = Path(pdf_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")

        resolved_id = (doc_id or path.stem).strip()
        file_hash = _sha256_file(path)

        existing = self._conn.execute(
            "SELECT sha256, page_count, title FROM documents WHERE doc_id = ?",
            (resolved_id,),
        ).fetchone()
        if not force and existing is not None and existing["sha256"] == file_hash:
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

            # Clear previous entries if re-indexing
            old_ids = [
                r["id"]
                for r in self._conn.execute("SELECT id FROM lines WHERE doc_id = ?", (resolved_id,)).fetchall()
            ]
            if old_ids:
                self._conn.execute("DELETE FROM lines_fts WHERE doc_id = ?", (resolved_id,))
                self._conn.execute("DELETE FROM lines WHERE doc_id = ?", (resolved_id,))
                self._conn.execute("DELETE FROM documents WHERE doc_id = ?", (resolved_id,))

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
                        txt = re.sub(r"\s+", " ", txt).strip()
                        if not txt:
                            continue
                        x0, y0, x1, y1 = [float(v) for v in ln["bbox"]]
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

                    # Fallback heading heuristic if PDF lacked bookmarks
                    if not toc_entries:
                        sec_m = re.match(r"^(\d+(?:\.\d+)+)\s+([A-Z][A-Za-z0-9_ /()-]{3,})$", txt)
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

            cur = self._conn.cursor()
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
            self._conn.commit()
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
        raw_tokens = re.findall(r"[A-Za-z0-9_.\u4e00-\u9fff]+", query)
        fts_tokens: list[str] = []
        boost_phrases: list[str] = []
        seen_fts: set[str] = set()
        seen_phrase: set[str] = set()

        for tok in raw_tokens:
            if tok.lower() in _STOPWORDS:
                continue
            if re.search(r"[\u4e00-\u9fff]", tok):
                # Keep full CJK phrase for re-ranking, segment CJK chars + ASCII chunks for FTS5
                if len(tok) >= 2 and tok not in seen_phrase:
                    seen_phrase.add(tok)
                    boost_phrases.append(tok)
                for sub in re.findall(r"[A-Za-z0-9_.]+|[\u4e00-\u9fff]", tok):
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
                for sub in re.findall(r"[A-Za-z0-9_.]+|[\u4e00-\u9fff]", tok):
                    sl = sub.lower()
                    if sl not in seen_fts:
                        seen_fts.add(sl)
                        fts_tokens.append(sub)
        return fts_tokens, boost_phrases

    @staticmethod
    def _tokenize_query(query: str) -> list[str]:
        tokens, _ = ManualIndex._extract_query_terms(query)
        return tokens

    def search(self, query: str, doc_id: str | None = None, limit: int = 6) -> list[ManualHit]:
        tokens, boost_phrases = self._extract_query_terms(query)
        if not tokens:
            return []

        quoted = [f'"{tok.replace(chr(34), "")}"' for tok in tokens]
        and_expr = " AND ".join(quoted)
        or_expr = " OR ".join(quoted)

        rows = self._run_fts(and_expr, doc_id=doc_id, limit=limit * 3)
        if not rows and len(quoted) > 1:
            rows = self._run_fts(or_expr, doc_id=doc_id, limit=limit * 4)

        # Fallback substring search if FTS finds nothing (e.g. partial register suffix)
        if not rows:
            like_terms = boost_phrases or tokens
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
            rows = self._conn.execute(sql, params).fetchall()

        # Re-rank by CJK/phrase match + token match density + BM25 and merge adjacent hits on same page
        lower_tokens = [t.lower() for t in tokens]
        lower_phrases = [p.lower() for p in boost_phrases]
        scored_rows = []
        for r in rows:
            hay = f"{r['section_title']} {r['text']}".lower()
            phrase_hits = sum(1 for p in lower_phrases if p in hay)
            overlap = sum(1 for t in lower_tokens if t in hay)
            exact_phrase = 8.0 if query.strip().lower() in hay else 0.0
            bm25_bonus = max(0.0, -float(r["rank"]))
            total_score = phrase_hits * 25.0 + overlap * 8.0 + exact_phrase + bm25_bonus
            scored_rows.append((total_score, r))
        scored_rows.sort(key=lambda item: (-item[0], item[1]["doc_id"], item[1]["page"], item[1]["line_no"]))

        hits: list[ManualHit] = []
        seen_anchors: set[tuple[str, int, int]] = set()
        for score, r in scored_rows:
            bucket = (r["doc_id"], int(r["page"]), int(r["line_no"]) // 3)
            if bucket in seen_anchors:
                continue
            seen_anchors.add(bucket)

            ctx_rows = self._conn.execute(
                """
                SELECT line_no, x0, y0, x1, y1, page_w, page_h, text
                FROM lines
                WHERE doc_id = ? AND page = ? AND line_no BETWEEN ? AND ?
                ORDER BY line_no
                """,
                (r["doc_id"], r["page"], max(1, int(r["line_no"]) - 1), int(r["line_no"]) + 3),
            ).fetchall()
            context_lines = [
                {
                    "line_no": int(c["line_no"]),
                    "text": c["text"],
                    "is_hit": int(c["line_no"]) == int(r["line_no"]),
                }
                for c in ctx_rows
            ]
            hits.append(
                ManualHit(
                    doc_id=r["doc_id"],
                    doc_title=r["doc_title"],
                    page=int(r["page"]),
                    line_no=int(r["line_no"]),
                    line_end=int(r["line_no"]),
                    section_num=r["section_num"],
                    section_title=r["section_title"],
                    breadcrumb=r["breadcrumb"],
                    text=r["text"],
                    context_lines=context_lines,
                    bbox={
                        "x0": float(r["x0"]),
                        "y0": float(r["y0"]),
                        "x1": float(r["x1"]),
                        "y1": float(r["y1"]),
                        "page_w": float(r["page_w"]),
                        "page_h": float(r["page_h"]),
                        "nx0": round(float(r["x0"]) / float(r["page_w"]), 5),
                        "ny0": round(float(r["y0"]) / float(r["page_h"]), 5),
                        "nw": round((float(r["x1"]) - float(r["x0"])) / float(r["page_w"]), 5),
                        "nh": round((float(r["y1"]) - float(r["y0"])) / float(r["page_h"]), 5),
                    },
                    score=score,
                )
            )
            if len(hits) >= limit:
                break
        return hits

    def _run_fts(self, match_expr: str, doc_id: str | None, limit: int) -> list[sqlite3.Row]:
        sql = """
            SELECT l.*, d.title AS doc_title, bm25(lines_fts, 2.0, 1.0) AS rank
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

    def get_page_lines(self, doc_id: str, page: int) -> list[dict]:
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
        return out

    def render_page(
        self,
        doc_id: str,
        page: int = 1,
        highlight_lines: list[int] | None = None,
        dpi: int = 135,
        bake_highlights: bool = False,
    ) -> dict:
        doc_info = self.get_document(doc_id)
        if doc_info is None:
            raise KeyError(f"Document '{doc_id}' is not indexed.")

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

        pdf = pymupdf.open(doc_info["file_path"])
        try:
            pdf_page = pdf[page_num - 1]
            pw, ph = float(pdf_page.rect.width), float(pdf_page.rect.height)
            if bake_highlights and highlights:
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
            png_bytes = pix.tobytes("png")
            data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
            return {
                "doc_id": doc_id,
                "doc_title": doc_info["title"],
                "page": page_num,
                "page_count": page_count,
                "width_px": pix.width,
                "height_px": pix.height,
                "page_w": pw,
                "page_h": ph,
                "image_data_url": data_url,
                "toc": doc_info["toc"],
                "highlights": highlights,
                "lines": page_lines,
            }
        finally:
            pdf.close()
