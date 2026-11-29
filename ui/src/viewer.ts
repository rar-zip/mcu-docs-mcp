import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";

type Lang = "en" | "zh";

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

interface SelectedRegion {
  nx0: number;
  ny0: number;
  nw: number;
  nh: number;
  lines: PageLine[];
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
  lang?: Lang;
}

const I18N: Record<Lang, Record<string, string>> = {
  en: {
    toc: "TOC",
    searchPlaceholder: "Search register, formula, errata... (/)",
    find: "Find",
    ruler: "L#",
    region: "Region",
    regionHint: "Drag on the page to box-select a diagram or multi-line table",
    hits: "Hits",
    chapters: "Chapters",
    noToc: "No TOC bookmarks",
    copy: "Copy Citation",
    attach: "Attach Context",
    ask: "Ask AI",
    waiting: "Waiting for MCU manual page...",
    loadingPage: "Loading page...",
    searching: "Searching manual...",
    located: "Located",
    noHits: "No hits",
    clickHint: "Click any line (L1..L{n}), drag Region, or use ←/→ & /",
    copiedPrefix: "Copied",
    attachedPrefix: "Attached",
    attachedSuffix: "to next message",
    pageShort: "P.{p}/{t}",
    langToggle: "中/EN",
  },
  zh: {
    toc: "目录",
    searchPlaceholder: "搜索寄存器、死区公式、芯片勘误... (按 / 聚焦)",
    find: "查找",
    ruler: "行号",
    region: "框选",
    regionHint: "在页面上按住左键拖拽，可框选波形图、原理图或多行表格",
    hits: "命中结果",
    chapters: "章节目录",
    noToc: "暂无目录书签",
    copy: "复制引用",
    attach: "附加到对话",
    ask: "问 AI",
    waiting: "正在加载芯片手册页面...",
    loadingPage: "正在翻页加载...",
    searching: "正在检索手册...",
    located: "已定位",
    noHits: "未找到匹配项",
    clickHint: "点击页面任意行（L1..L{n}）、开启「框选」或用 ←/→ 翻页",
    copiedPrefix: "已复制",
    attachedPrefix: "已附加",
    attachedSuffix: "到下一轮对话",
    pageShort: "第 {p}/{t} 页",
    langToggle: "中/EN",
  },
};

const root = document.getElementById("app")!;

let state: ViewerState | null = null;
let selectedLine: PageLine | null = null;
let selectedRegion: SelectedRegion | null = null;
let boxMode = false;
let showRuler = true;
let showSidebar = true;
let zoomPct = 100;
let searchResults: SearchHit[] = [];
let statusToast = "";
const tocCache = new Map<string, TocEntry[]>();
let currentLang: Lang =
  typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("zh")
    ? "zh"
    : "en";
let userChoseLang = false;

const app = new App({ name: "MCU Manual Viewer", version: "0.3.0" }, {});

function t(key: string): string {
  return I18N[currentLang][key] ?? I18N.en[key] ?? key;
}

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

function buildRegionCitation(region: SelectedRegion): { cite: string; snippet: string } {
  if (!state) return { cite: "", snippet: "" };
  const x0p = Math.round(region.nx0 * 100);
  const y0p = Math.round(region.ny0 * 100);
  const x1p = Math.round((region.nx0 + region.nw) * 100);
  const y1p = Math.round((region.ny0 + region.nh) * 100);
  if (region.lines.length > 0) {
    const first = region.lines[0];
    const last = region.lines[region.lines.length - 1];
    const sec = first.section_num ? `§${first.section_num}` : first.section_title;
    const span = first.line_no === last.line_no ? `L.${first.line_no}` : `L.${first.line_no}-${last.line_no}`;
    const joined = region.lines.map((l) => l.text).join(" / ");
    return {
      cite: `[${state.doc_id} ${sec}, P.${state.page}, ${span}]`,
      snippet: joined.length > 220 ? `${joined.slice(0, 220)}…` : joined,
    };
  }
  const fallbackSec = state.lines[0]?.section_num ? `§${state.lines[0].section_num}` : state.doc_title;
  const cite = `[${state.doc_id} ${fallbackSec}, P.${state.page}, Region (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)]`;
  const snippet =
    currentLang === "zh"
      ? `图示/波形框选区域 (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)`
      : `Diagram/table region (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)`;
  return { cite, snippet };
}

function applyPayload(structured: unknown): void {
  if (!structured || typeof structured !== "object") return;
  const obj = structured as Record<string, unknown>;
  const viewer = (obj.viewer_state as ViewerState | undefined) ?? (obj as unknown as ViewerState);
  if (!viewer || !viewer.image_data_url) return;

  if (!userChoseLang && (viewer.lang === "zh" || viewer.lang === "en")) {
    currentLang = viewer.lang;
  }

  if (Array.isArray(viewer.toc) && viewer.toc.length > 0) {
    tocCache.set(viewer.doc_id, viewer.toc);
  } else if (tocCache.has(viewer.doc_id)) {
    viewer.toc = tocCache.get(viewer.doc_id)!;
  } else if (!Array.isArray(viewer.toc)) {
    viewer.toc = [];
  }

  state = viewer;
  selectedRegion = null;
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

  requestAnimationFrame(() => {
    const target = document.getElementById("primary-hl");
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });
}

async function loadPage(docId: string, page: number, highlightLines: number[] = []): Promise<void> {
  try {
    statusToast = t("loadingPage");
    render();
    const res = await app.callServerTool({
      name: "app_render_page",
      arguments: {
        doc_id: docId,
        page,
        highlight_lines: highlightLines,
        include_toc: !tocCache.has(docId),
        lang: currentLang,
      },
    });
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function runDocSearch(query: string): Promise<void> {
  if (!query.trim()) return;
  try {
    statusToast = t("searching");
    render();
    const res = await app.callServerTool({
      name: "app_search_in_doc",
      arguments: { query: query.trim(), doc_id: state?.doc_id ?? null, lang: currentLang },
    });
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

function render(): void {
  if (!state) {
    root.innerHTML = `<div class="shell"><div class="empty-state">${escapeHtml(t("waiting"))}</div></div>`;
    return;
  }

  const caps = app.getHostCapabilities();
  const canMessage = Boolean(caps?.message);
  const canUpdateCtx = Boolean(caps?.updateModelContext);
  const docs = state.docs ?? [{ doc_id: state.doc_id, title: state.doc_title, page_count: state.page_count }];
  const bannerCls = state.banner_severity === "CRITICAL" ? "banner critical" : "banner";
  const pageText = t("pageShort")
    .replace("{p}", String(state.page))
    .replace("{t}", String(state.page_count));
  const bannerTitle =
    state.banner_title ||
    (state.highlights.length > 0
      ? `${t("located")} ${buildCitation(state.highlights[0])}`
      : `${state.doc_id} · ${pageText}`);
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

  const regionRect = selectedRegion
    ? (() => {
        const rx = selectedRegion.nx0 * 1000;
        const ry = selectedRegion.ny0 * 1000 * aspectRatio;
        const rw = selectedRegion.nw * 1000;
        const rh = selectedRegion.nh * 1000 * aspectRatio;
        return `<rect class="region-rect" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" rx="3" />`;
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
    .map((tItem) => {
      const activeCls = tItem.page === state!.page ? "active" : "";
      const lvlCls = tItem.level >= 2 ? "toc-lvl-2" : "";
      return `<button class="toc-item ${lvlCls} ${activeCls}" data-toc-page="${tItem.page}" title="${escapeHtml(tItem.title)}">
        <span>${escapeHtml(tItem.title)}</span>
        <span class="toc-pg">P.${tItem.page}</span>
      </button>`;
    })
    .join("");

  const hitsHtml =
    searchResults.length > 0
      ? `<div class="search-results">
          <div class="sidebar-hdr">${escapeHtml(t("hits"))} (${searchResults.length})</div>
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
  const regionMeta = selectedRegion ? buildRegionCitation(selectedRegion) : null;
  const hasSelection = Boolean(activeLine || regionMeta);
  const activeCite = activeLine ? buildCitation(activeLine) : regionMeta ? regionMeta.cite : "";
  const activeSnippet = activeLine ? activeLine.text : regionMeta ? regionMeta.snippet : "";
  const footerText = hasSelection
    ? `${activeCite} — ${activeSnippet}`
    : boxMode
      ? t("regionHint")
      : statusToast || t("clickHint").replace("{n}", String(state.lines.length));

  root.innerHTML = `
    <div class="shell">
      <div class="toolbar">
        <button id="btn-toc" class="btn ${showSidebar ? "btn-active" : ""}">${escapeHtml(t("toc"))}</button>
        <select id="doc-select" aria-label="Document">
          ${docs
            .map(
              (d) =>
                `<option value="${escapeHtml(d.doc_id)}" ${d.doc_id === state!.doc_id ? "selected" : ""}>${escapeHtml(d.doc_id)} (${d.page_count}p)</option>`
            )
            .join("")}
        </select>
        <form id="search-form" class="search-wrap">
          <input id="search-input" type="search" placeholder="${escapeHtml(t("searchPlaceholder"))}" value="${escapeHtml(state.query || "")}" />
          <button type="submit" class="btn">${escapeHtml(t("find"))}</button>
        </form>
        <button id="btn-prev" class="btn" ${state.page <= 1 ? "disabled" : ""} title="←">&lsaquo;</button>
        <span class="page-pill">${escapeHtml(pageText)}</span>
        <button id="btn-next" class="btn" ${state.page >= state.page_count ? "disabled" : ""} title="→">&rsaquo;</button>
        <button id="btn-ruler" class="btn ${showRuler ? "btn-active" : ""}">${escapeHtml(t("ruler"))}</button>
        <button id="btn-box" class="btn ${boxMode ? "btn-active" : ""}" title="${escapeHtml(t("regionHint"))}">${escapeHtml(t("region"))}</button>
        <button id="btn-zoom" class="btn">${zoomPct}%</button>
        <button id="btn-lang" class="btn" title="Switch Chinese / English">${escapeHtml(t("langToggle"))}</button>
      </div>

      <div class="${bannerCls}">
        <span class="banner-badge">${escapeHtml(bannerTitle)}</span>
        <span class="banner-sub">${escapeHtml(bannerSub)}</span>
      </div>

      <div class="workspace">
        <aside class="sidebar ${showSidebar ? "" : "hidden"}">
          ${hitsHtml}
          <div class="sidebar-hdr">${escapeHtml(t("chapters"))}</div>
          ${tocHtml || `<div style="padding:6px;opacity:.6">${escapeHtml(t("noToc"))}</div>`}
        </aside>

        <div class="viewport">
          <div class="page-card" style="width:${pageWidthPx}px;height:${pageHeightPx}px;">
            <img src="${state.image_data_url}" alt="${escapeHtml(state.doc_id)} Page ${state.page}" draggable="false" />
            <svg id="overlay-svg" class="overlay-svg ${boxMode ? "box-mode" : ""}" viewBox="0 0 1000 ${(1000 * aspectRatio).toFixed(2)}" preserveAspectRatio="none">
              ${svgRects}
              ${selRect}
              ${regionRect}
              ${boxMode ? "" : lineBands}
              <rect id="draft-region" class="region-rect-draft" x="0" y="0" width="0" height="0" rx="2" style="display:none" />
            </svg>
          </div>
        </div>
      </div>

      <div class="footer-bar">
        <span class="footer-cite" title="${escapeHtml(footerText)}">${escapeHtml(footerText)}</span>
        <div class="footer-actions">
          <button id="btn-copy" class="btn" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("copy"))}</button>
          ${canUpdateCtx ? `<button id="btn-attach" class="btn" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("attach"))}</button>` : ""}
          ${canMessage ? `<button id="btn-ask" class="btn btn-primary" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("ask"))}</button>` : ""}
        </div>
      </div>
    </div>
  `;

  document.getElementById("btn-toc")?.addEventListener("click", () => {
    showSidebar = !showSidebar;
    render();
  });

  document.getElementById("btn-ruler")?.addEventListener("click", () => {
    showRuler = !showRuler;
    render();
  });

  document.getElementById("btn-box")?.addEventListener("click", () => {
    boxMode = !boxMode;
    if (boxMode) {
      selectedLine = null;
    }
    render();
  });

  document.getElementById("btn-zoom")?.addEventListener("click", () => {
    zoomPct = zoomPct === 100 ? 125 : zoomPct === 125 ? 150 : 100;
    render();
  });

  document.getElementById("btn-lang")?.addEventListener("click", () => {
    userChoseLang = true;
    currentLang = currentLang === "zh" ? "en" : "zh";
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
      selectedRegion = null;
      selectedLine = state?.lines.find((l) => l.line_no === lnNo) ?? null;
      render();
    });
  });

  const overlaySvg = document.getElementById("overlay-svg") as SVGSVGElement | null;
  const draftRect = document.getElementById("draft-region") as SVGRectElement | null;
  if (boxMode && overlaySvg && draftRect) {
    let dragging = false;
    let startNx = 0;
    let startNy = 0;
    const toNorm = (evt: PointerEvent): { nx: number; ny: number } => {
      const b = overlaySvg.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (evt.clientX - b.left) / Math.max(1, b.width)));
      const ny = Math.max(0, Math.min(1, (evt.clientY - b.top) / Math.max(1, b.height)));
      return { nx, ny };
    };
    overlaySvg.addEventListener("pointerdown", (evt) => {
      if (evt.button !== 0) return;
      evt.preventDefault();
      dragging = true;
      overlaySvg.setPointerCapture(evt.pointerId);
      const p = toNorm(evt);
      startNx = p.nx;
      startNy = p.ny;
      draftRect.style.display = "block";
      draftRect.setAttribute("x", (startNx * 1000).toFixed(1));
      draftRect.setAttribute("y", (startNy * 1000 * aspectRatio).toFixed(1));
      draftRect.setAttribute("width", "0");
      draftRect.setAttribute("height", "0");
    });
    overlaySvg.addEventListener("pointermove", (evt) => {
      if (!dragging) return;
      const p = toNorm(evt);
      const nx0 = Math.min(startNx, p.nx);
      const ny0 = Math.min(startNy, p.ny);
      const nw = Math.abs(p.nx - startNx);
      const nh = Math.abs(p.ny - startNy);
      draftRect.setAttribute("x", (nx0 * 1000).toFixed(1));
      draftRect.setAttribute("y", (ny0 * 1000 * aspectRatio).toFixed(1));
      draftRect.setAttribute("width", (nw * 1000).toFixed(1));
      draftRect.setAttribute("height", (nh * 1000 * aspectRatio).toFixed(1));
    });
    const finishDrag = (evt: PointerEvent) => {
      if (!dragging) return;
      dragging = false;
      draftRect.style.display = "none";
      const p = toNorm(evt);
      const nx0 = Math.min(startNx, p.nx);
      const ny0 = Math.min(startNy, p.ny);
      const nw = Math.abs(p.nx - startNx);
      const nh = Math.abs(p.ny - startNy);
      if (nw >= 0.015 && nh >= 0.015 && state) {
        const nx1 = nx0 + nw;
        const ny1 = ny0 + nh;
        const overlapped = state.lines.filter((ln) => {
          const lx0 = ln.nx0;
          const ly0 = ln.ny0;
          const lx1 = ln.nx0 + ln.nw;
          const ly1 = ln.ny0 + ln.nh;
          return lx0 <= nx1 && lx1 >= nx0 && ly0 <= ny1 && ly1 >= ny0;
        });
        selectedLine = null;
        selectedRegion = { nx0, ny0, nw, nh, lines: overlapped };
        render();
      }
    };
    overlaySvg.addEventListener("pointerup", finishDrag);
    overlaySvg.addEventListener("pointercancel", finishDrag);
  }

  document.getElementById("btn-copy")?.addEventListener("click", async () => {
    if (!hasSelection) return;
    const text = `${activeCite} ${activeSnippet}`;
    try {
      await navigator.clipboard.writeText(text);
      statusToast = `${t("copiedPrefix")} ${activeCite}`;
    } catch {
      statusToast = activeCite;
    }
    render();
  });

  document.getElementById("btn-attach")?.addEventListener("click", async () => {
    if (!hasSelection) return;
    const citation = `${activeCite} ${activeSnippet}`;
    const payloadText =
      currentLang === "zh"
        ? `用户选中的芯片手册引用：${citation}`
        : `Manual citation selected by user: ${citation}`;
    await app.updateModelContext({
      content: [{ type: "text", text: payloadText }],
    });
    statusToast = `${t("attachedPrefix")} ${activeCite} ${t("attachedSuffix")}`;
    render();
  });

  document.getElementById("btn-ask")?.addEventListener("click", async () => {
    if (!hasSelection) return;
    const prompt =
      currentLang === "zh"
        ? `请结合手册原文 ${activeCite}：“${activeSnippet}”，详细解释其硬件机制及对应的 STM32 寄存器/HAL 配置要点。`
        : `Explain ${activeCite}: "${activeSnippet}" and show the exact STM32 register/HAL implication.`;
    await app.sendMessage({
      role: "user",
      content: {
        type: "text",
        text: prompt,
      },
    });
  });
}

window.addEventListener("keydown", (e) => {
  if (!state) return;
  const tag = (document.activeElement?.tagName || "").toUpperCase();
  const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  if (e.key === "Escape") {
    if (inInput) {
      (document.activeElement as HTMLElement).blur();
    }
    if (selectedLine || selectedRegion || boxMode) {
      selectedLine = null;
      selectedRegion = null;
      boxMode = false;
      render();
    }
    return;
  }
  if (inInput || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") {
    e.preventDefault();
    const inp = document.getElementById("search-input") as HTMLInputElement | null;
    if (inp) {
      inp.focus();
      inp.select();
    }
  } else if (e.key === "ArrowLeft" && state.page > 1) {
    e.preventDefault();
    void loadPage(state.doc_id, state.page - 1, []);
  } else if (e.key === "ArrowRight" && state.page < state.page_count) {
    e.preventDefault();
    void loadPage(state.doc_id, state.page + 1, []);
  }
});

app.ontoolinput = ({ arguments: args }) => {
  const q = args && typeof args === "object" ? String((args as Record<string, unknown>).query ?? "") : "";
  statusToast = q ? `${t("searching")} "${q}"` : t("waiting");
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
  if (!userChoseLang && ctx.locale) {
    currentLang = ctx.locale.toLowerCase().startsWith("zh") ? "zh" : "en";
    render();
  }
};

async function init(): Promise<void> {
  render();
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (!userChoseLang && ctx?.locale) {
    currentLang = ctx.locale.toLowerCase().startsWith("zh") ? "zh" : "en";
  }

  if (!state) {
    try {
      const docsRes = await app.callServerTool({ name: "app_list_docs", arguments: {} });
      const data = docsRes.structuredContent as { docs?: DocSummary[] } | undefined;
      if (data?.docs && data.docs.length > 0) {
        const preferred =
          currentLang === "zh"
            ? data.docs.find((d) => d.doc_id.toUpperCase().includes("ZH")) ?? data.docs[0]
            : data.docs[0];
        await loadPage(preferred.doc_id, 1, []);
      }
    } catch {
      // Wait for host tool result
    }
  }
}

void init();
