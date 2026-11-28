import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";

interface TocEntry {
  level: number;
  title: string;
  section_num: string;
  section_title: string;
  breadcrumb: string;
  page: number;
}

interface PageLine {
  line_no: number;
  section_num: string;
  section_title: string;
  breadcrumb: string;
  text: string;
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
}

interface HighlightBox {
  line_no: number;
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
  text: string;
  section_num: string;
  section_title: string;
}

interface SearchHit {
  doc_id: string;
  page: number;
  line_no: number;
  citation: string;
  text: string;
}

interface DocSummary {
  doc_id: string;
  title: string;
  page_count: number;
}

interface ViewerState {
  doc_id: string;
  doc_title: string;
  page: number;
  page_count: number;
  width_px: number;
  height_px: number;
  image_data_url: string;
  toc: TocEntry[];
  highlights: HighlightBox[];
  lines: PageLine[];
  docs?: DocSummary[];
  hits?: SearchHit[];
  banner_title?: string;
  banner_subtitle?: string;
  banner_severity?: string;
  query?: string;
}

const root = document.getElementById("app")!;

let state: ViewerState | null = null;
let selectedLine: PageLine | null = null;
let showRuler = true;
let showSidebar = true;
let zoomPct = 100;
let searchResults: SearchHit[] = [];
let statusToast = "";

const app = new App({ name: "MCU Manual Viewer", version: "0.1.0" }, {});

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildCitation(line: PageLine | HighlightBox): string {
  if (!state) return "";
  const sec = line.section_num ? `§${line.section_num}` : line.section_title;
  return `[${state.doc_id} ${sec}, P.${state.page}, L.${line.line_no}]`;
}

function applyPayload(structured: unknown): void {
  if (!structured || typeof structured !== "object") return;
  const obj = structured as Record<string, unknown>;
  const viewer = (obj.viewer_state as ViewerState | undefined) ?? (obj as unknown as ViewerState);
  if (!viewer || !viewer.image_data_url) return;

  state = viewer;
  if (Array.isArray(viewer.hits)) {
    searchResults = viewer.hits;
  }
  if (viewer.highlights && viewer.highlights.length > 0) {
    const firstHl = viewer.highlights[0];
    selectedLine =
      viewer.lines.find((l) => l.line_no === firstHl.line_no) ?? {
        ...firstHl,
        breadcrumb: firstHl.section_title,
      };
  } else {
    selectedLine = null;
  }
  render();

  // Auto-scroll highlighted line into view
  requestAnimationFrame(() => {
    const target = document.getElementById("primary-hl");
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });
}

async function loadPage(docId: string, page: number, highlightLines: number[] = []): Promise<void> {
  try {
    statusToast = "Loading page...";
    render();
    const res = await app.callServerTool({
      name: "app_render_page",
      arguments: { doc_id: docId, page, highlight_lines: highlightLines },
    });
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    statusToast = `Failed to load page: ${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function runDocSearch(query: string): Promise<void> {
  if (!query.trim()) return;
  try {
    statusToast = "Searching manual...";
    render();
    const res = await app.callServerTool({
      name: "app_search_in_doc",
      arguments: { query: query.trim(), doc_id: state?.doc_id ?? null },
    });
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    statusToast = `Search error: ${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

function render(): void {
  if (!state) {
    root.innerHTML = `<div class="shell"><div class="empty-state">Waiting for MCU manual page...</div></div>`;
    return;
  }

  const caps = app.getHostCapabilities();
  const canMessage = Boolean(caps?.message);
  const canUpdateCtx = Boolean(caps?.updateModelContext);
  const docs = state.docs ?? [{ doc_id: state.doc_id, title: state.doc_title, page_count: state.page_count }];
  const bannerCls = state.banner_severity === "CRITICAL" ? "banner critical" : "banner";
  const bannerTitle =
    state.banner_title ||
    (state.highlights.length > 0
      ? `Located ${buildCitation(state.highlights[0])}`
      : `${state.doc_id} · Page ${state.page}/${state.page_count}`);
  const bannerSub =
    state.banner_subtitle ||
    (state.highlights.length > 0 ? state.highlights[0].text : state.doc_title);

  const pageWidthPx = Math.round((560 * zoomPct) / 100);
  const aspectRatio = state.height_px / Math.max(1, state.width_px);
  const pageHeightPx = Math.round(pageWidthPx * aspectRatio);

  const hlSet = new Set(state.highlights.map((h) => h.line_no));

  const svgRects = state.highlights
    .map((h, idx) => {
      const rx = Math.max(0, h.nx0 * 1000 - 6);
      const ry = Math.max(0, h.ny0 * 1000 * aspectRatio - 3);
      const rw = Math.min(1000 - rx, h.nw * 1000 + 12);
      const rh = h.nh * 1000 * aspectRatio + 6;
      const idAttr = idx === 0 ? 'id="primary-hl"' : "";
      return `<rect ${idAttr} class="hl-rect" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" rx="3" />`;
    })
    .join("");

  const selRect = selectedLine
    ? (() => {
        const rx = Math.max(0, selectedLine.nx0 * 1000 - 6);
        const ry = Math.max(0, selectedLine.ny0 * 1000 * aspectRatio - 3);
        const rw = Math.min(1000 - rx, selectedLine.nw * 1000 + 12);
        const rh = selectedLine.nh * 1000 * aspectRatio + 6;
        return `<rect class="hl-sel" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" rx="3" />`;
      })()
    : "";

  const lineBands = state.lines
    .map((ln) => {
      const ry = ln.ny0 * 1000 * aspectRatio - 2;
      const rh = Math.max(12, ln.nh * 1000 * aspectRatio + 4);
      const tick = showRuler
        ? `<text class="line-tick ${hlSet.has(ln.line_no) || selectedLine?.line_no === ln.line_no ? "active" : ""}" x="10" y="${(ry + rh * 0.72).toFixed(1)}">L${ln.line_no}</text>`
        : "";
      return `${tick}<rect class="line-hit-band" data-line="${ln.line_no}" x="0" y="${ry.toFixed(1)}" width="1000" height="${rh.toFixed(1)}" />`;
    })
    .join("");

  const tocHtml = state.toc
    .map((t) => {
      const activeCls = t.page === state!.page ? "active" : "";
      const lvlCls = t.level >= 2 ? "toc-lvl-2" : "";
      return `<button class="toc-item ${lvlCls} ${activeCls}" data-toc-page="${t.page}" title="${escapeHtml(t.title)}">
        <span>${escapeHtml(t.title)}</span>
        <span class="toc-pg">P.${t.page}</span>
      </button>`;
    })
    .join("");

  const hitsHtml =
    searchResults.length > 0
      ? `<div class="search-results">
          <div class="sidebar-hdr">Hits (${searchResults.length})</div>
          ${searchResults
            .map(
              (h) => `<button class="hit-item" data-hit-doc="${escapeHtml(h.doc_id)}" data-hit-page="${h.page}" data-hit-line="${h.line_no}">
                <div class="hit-cite">${escapeHtml(h.citation)}</div>
                <div class="hit-text">${escapeHtml(h.text)}</div>
              </button>`
            )
            .join("")}
        </div>`
      : "";

  const activeLine = selectedLine;
  const footerText = activeLine
    ? `${buildCitation(activeLine)} — ${activeLine.text}`
    : statusToast || `Click any line (L1..L${state.lines.length}) to cite or ask AI`;

  root.innerHTML = `
    <div class="shell">
      <div class="toolbar">
        <button id="btn-toc" class="btn ${showSidebar ? "btn-active" : ""}" title="Toggle Chapters">TOC</button>
        <select id="doc-select" aria-label="Document">
          ${docs
            .map(
              (d) =>
                `<option value="${escapeHtml(d.doc_id)}" ${d.doc_id === state!.doc_id ? "selected" : ""}>${escapeHtml(d.doc_id)} (${d.page_count}p)</option>`
            )
            .join("")}
        </select>
        <form id="search-form" class="search-wrap">
          <input id="search-input" type="search" placeholder="Search register, formula, errata..." value="${escapeHtml(state.query || "")}" />
          <button type="submit" class="btn">Find</button>
        </form>
        <button id="btn-prev" class="btn" ${state.page <= 1 ? "disabled" : ""}>&lsaquo;</button>
        <span class="page-pill">P.${state.page}/${state.page_count}</span>
        <button id="btn-next" class="btn" ${state.page >= state.page_count ? "disabled" : ""}>&rsaquo;</button>
        <button id="btn-ruler" class="btn ${showRuler ? "btn-active" : ""}" title="Toggle Line Numbers">L#</button>
        <button id="btn-zoom" class="btn">${zoomPct}%</button>
      </div>

      <div class="${bannerCls}">
        <span class="banner-badge">${escapeHtml(bannerTitle)}</span>
        <span class="banner-sub">${escapeHtml(bannerSub)}</span>
      </div>

      <div class="workspace">
        <aside class="sidebar ${showSidebar ? "" : "hidden"}">
          ${hitsHtml}
          <div class="sidebar-hdr">Chapters</div>
          ${tocHtml || '<div style="padding:6px;opacity:.6">No TOC bookmarks</div>'}
        </aside>

        <div class="viewport">
          <div class="page-card" style="width:${pageWidthPx}px;height:${pageHeightPx}px;">
            <img src="${state.image_data_url}" alt="${escapeHtml(state.doc_id)} Page ${state.page}" />
            <svg class="overlay-svg" viewBox="0 0 1000 ${(1000 * aspectRatio).toFixed(2)}" preserveAspectRatio="none">
              ${svgRects}
              ${selRect}
              ${lineBands}
            </svg>
          </div>
        </div>
      </div>

      <div class="footer-bar">
        <span class="footer-cite" title="${escapeHtml(footerText)}">${escapeHtml(footerText)}</span>
        <div class="footer-actions">
          <button id="btn-copy" class="btn" ${activeLine ? "" : "disabled"}>Copy Citation</button>
          ${canUpdateCtx ? `<button id="btn-attach" class="btn" ${activeLine ? "" : "disabled"}>Attach Context</button>` : ""}
          ${canMessage ? `<button id="btn-ask" class="btn btn-primary" ${activeLine ? "" : "disabled"}>Ask AI</button>` : ""}
        </div>
      </div>
    </div>
  `;

  // Bind toolbar handlers
  document.getElementById("btn-toc")?.addEventListener("click", () => {
    showSidebar = !showSidebar;
    render();
  });

  document.getElementById("btn-ruler")?.addEventListener("click", () => {
    showRuler = !showRuler;
    render();
  });

  document.getElementById("btn-zoom")?.addEventListener("click", () => {
    zoomPct = zoomPct === 100 ? 125 : zoomPct === 125 ? 150 : 100;
    render();
  });

  document.getElementById("doc-select")?.addEventListener("change", (e) => {
    const docId = (e.target as HTMLSelectElement).value;
    void loadPage(docId, 1, []);
  });

  document.getElementById("btn-prev")?.addEventListener("click", () => {
    if (state && state.page > 1) void loadPage(state.doc_id, state.page - 1, []);
  });

  document.getElementById("btn-next")?.addEventListener("click", () => {
    if (state && state.page < state.page_count) void loadPage(state.doc_id, state.page + 1, []);
  });

  document.getElementById("search-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("search-input") as HTMLInputElement | null;
    if (inp) void runDocSearch(inp.value);
  });

  root.querySelectorAll<HTMLButtonElement>("[data-toc-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pg = Number(btn.dataset.tocPage || "1");
      if (state) void loadPage(state.doc_id, pg, []);
    });
  });

  root.querySelectorAll<HTMLButtonElement>("[data-hit-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const docId = btn.dataset.hitDoc || state?.doc_id || "";
      const pg = Number(btn.dataset.hitPage || "1");
      const ln = Number(btn.dataset.hitLine || "1");
      void loadPage(docId, pg, [ln]);
    });
  });

  root.querySelectorAll<SVGRectElement>(".line-hit-band").forEach((rect) => {
    rect.addEventListener("click", () => {
      const lnNo = Number(rect.dataset.line || "0");
      selectedLine = state?.lines.find((l) => l.line_no === lnNo) ?? null;
      render();
    });
  });

  document.getElementById("btn-copy")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const text = `${buildCitation(activeLine)} ${activeLine.text}`;
    try {
      await navigator.clipboard.writeText(text);
      statusToast = `Copied ${buildCitation(activeLine)}`;
    } catch {
      statusToast = buildCitation(activeLine);
    }
    render();
  });

  document.getElementById("btn-attach")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const citation = `${buildCitation(activeLine)} ${activeLine.text}`;
    await app.updateModelContext({
      content: [{ type: "text", text: `Manual citation selected by user: ${citation}` }],
    });
    statusToast = `Attached ${buildCitation(activeLine)} to next message`;
    render();
  });

  document.getElementById("btn-ask")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const citation = buildCitation(activeLine);
    await app.sendMessage({
      role: "user",
      content: {
        type: "text",
        text: `Explain ${citation}: "${activeLine.text}" and show the exact STM32 register/HAL implication.`,
      },
    });
  });
}

// Register lifecycle handlers BEFORE app.connect() per SEP-1865 / Antigravity MCP Apps spec.
app.ontoolinput = ({ arguments: args }) => {
  const q = args && typeof args === "object" ? String((args as Record<string, unknown>).query ?? "") : "";
  statusToast = q ? `Inspecting "${q}"...` : "Loading manual...";
  if (!state) {
    root.innerHTML = `<div class="shell"><div class="empty-state">${escapeHtml(statusToast)}</div></div>`;
  }
};

app.ontoolresult = (result) => {
  applyPayload(result.structuredContent);
};

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

async function init(): Promise<void> {
  render();
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);

  // If opened from side-pane "+" menu with no initial tool result yet, fetch Page 1
  if (!state) {
    try {
      const docsRes = await app.callServerTool({ name: "app_list_docs", arguments: {} });
      const data = docsRes.structuredContent as { docs?: DocSummary[] } | undefined;
      if (data?.docs && data.docs.length > 0) {
        await loadPage(data.docs[0].doc_id, 1, []);
      }
    } catch {
      // Wait for host tool result
    }
  }
}

void init();
