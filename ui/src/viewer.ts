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
    searchPlaceholder: "Search register, formula, errata...",
    find: "Find",
    ruler: "L#",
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
    clickHint: "Click any line (L1..L{n}) to cite or ask AI",
    copiedPrefix: "Copied",
    attachedPrefix: "Attached",
    attachedSuffix: "to next message",
    pageShort: "P.{p}/{t}",
    langToggle: "中/EN",
  },
  zh: {
    toc: "目录",
    searchPlaceholder: "搜索寄存器、死区公式、芯片勘误...",
    find: "查找",
    ruler: "行号",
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
    clickHint: "点击页面任意行（L1..L{n}）即可复制引用或追问 AI",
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
let showRuler = true;
let showSidebar = true;
let zoomPct = 100;
let searchResults: SearchHit[] = [];
let statusToast = "";
let currentLang: Lang =
  typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("zh")
    ? "zh"
    : "en";
let userChoseLang = false;

const app = new App({ name: "MCU Manual Viewer", version: "0.2.0" }, {});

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

function applyPayload(structured: unknown): void {
  if (!structured || typeof structured !== "object") return;
  const obj = structured as Record<string, unknown>;
  const viewer = (obj.viewer_state as ViewerState | undefined) ?? (obj as unknown as ViewerState);
  if (!viewer || !viewer.image_data_url) return;

  if (!userChoseLang && (viewer.lang === "zh" || viewer.lang === "en")) {
    currentLang = viewer.lang;
  }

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
      arguments: { doc_id: docId, page, highlight_lines: highlightLines, lang: currentLang },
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
  const footerText = activeLine
    ? `${buildCitation(activeLine)} — ${activeLine.text}`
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
        <button id="btn-prev" class="btn" ${state.page <= 1 ? "disabled" : ""}>&lsaquo;</button>
        <span class="page-pill">${escapeHtml(pageText)}</span>
        <button id="btn-next" class="btn" ${state.page >= state.page_count ? "disabled" : ""}>&rsaquo;</button>
        <button id="btn-ruler" class="btn ${showRuler ? "btn-active" : ""}">${escapeHtml(t("ruler"))}</button>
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
          <button id="btn-copy" class="btn" ${activeLine ? "" : "disabled"}>${escapeHtml(t("copy"))}</button>
          ${canUpdateCtx ? `<button id="btn-attach" class="btn" ${activeLine ? "" : "disabled"}>${escapeHtml(t("attach"))}</button>` : ""}
          ${canMessage ? `<button id="btn-ask" class="btn btn-primary" ${activeLine ? "" : "disabled"}>${escapeHtml(t("ask"))}</button>` : ""}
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
      selectedLine = state?.lines.find((l) => l.line_no === lnNo) ?? null;
      render();
    });
  });

  document.getElementById("btn-copy")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const text = `${buildCitation(activeLine)} ${activeLine.text}`;
    try {
      await navigator.clipboard.writeText(text);
      statusToast = `${t("copiedPrefix")} ${buildCitation(activeLine)}`;
    } catch {
      statusToast = buildCitation(activeLine);
    }
    render();
  });

  document.getElementById("btn-attach")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const citation = `${buildCitation(activeLine)} ${activeLine.text}`;
    const payloadText =
      currentLang === "zh"
        ? `用户选中的芯片手册引用：${citation}`
        : `Manual citation selected by user: ${citation}`;
    await app.updateModelContext({
      content: [{ type: "text", text: payloadText }],
    });
    statusToast = `${t("attachedPrefix")} ${buildCitation(activeLine)} ${t("attachedSuffix")}`;
    render();
  });

  document.getElementById("btn-ask")?.addEventListener("click", async () => {
    if (!activeLine) return;
    const citation = buildCitation(activeLine);
    const prompt =
      currentLang === "zh"
        ? `请结合手册原文 ${citation}：“${activeLine.text}”，详细解释其硬件机制及对应的 STM32 寄存器/HAL 配置要点。`
        : `Explain ${citation}: "${activeLine.text}" and show the exact STM32 register/HAL implication.`;
    await app.sendMessage({
      role: "user",
      content: {
        type: "text",
        text: prompt,
      },
    });
  });
}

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
