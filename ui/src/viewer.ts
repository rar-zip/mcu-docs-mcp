import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";

import { I18N } from "./i18n";
import type {
  DocSummary,
  HighlightBox,
  Lang,
  PageLine,
  PanSession,
  SearchHit,
  SelectedRegion,
  TocEntry,
  ViewerState,
} from "./types";

const BASE_PAGE_WIDTH = 560;
const MIN_ZOOM = 50;
const MAX_ZOOM = 300;
const MAX_HIGHLIGHT_SPAN = 200;
const UPLOAD_CHUNK_BYTES = 900 * 1024;
const SAFE_DATA_IMAGE_RE = /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/;

const PORTAL_LINKS: ReadonlyArray<{ id: string; key: string; url: string }> = [
  { id: "portal-st", key: "portalStCn", url: "https://www.stmcu.com.cn/Search?keyword=RM0090" },
  { id: "portal-lcsc", key: "portalLcsc", url: "https://so.szlcsc.com/" },
  { id: "portal-esp32", key: "portalEsp32", url: "https://documentation.espressif.com/zh/documentList?eol=false" },
  { id: "portal-gd32", key: "portalGd32", url: "https://www.gigadevice.com.cn/technical-resource/mcu-resource-center" },
  { id: "portal-ch32", key: "portalCh32", url: "https://www.wch.cn/downloads/category/67.html" },
];

const root = document.getElementById("app")!;

let state: ViewerState | null = null;
let selectedLine: PageLine | null = null;
let selectedRegion: SelectedRegion | null = null;
let boxMode = false;
let showRuler = true;
let showSidebar = typeof window !== "undefined" ? window.innerWidth >= 820 : false;
let showImportPanel = false;
let searchAllDocs = true;
let zoomPct = 100;
let searchResults: SearchHit[] = [];
let statusToast = "";
let toastTimer: number | null = null;
let dragDepth = 0;
let pageReqSeq = 0;
let hdZoomTimer: number | null = null;
let spacePanHeld = false;
let suppressNextClick = false;
let isUploading = false;
let hasReceivedToolInput = false;
let emptyStateExplicit = false;
let tocFilterQuery = "";
let armedDeleteDocId: string | null = null;
let armedDeleteTimer: number | null = null;

// Change-tracking signatures so surgical updaters skip redundant DOM/image work
let lastDocsSig = "";
let lastImgKey = "";
let lastTocSig = "";
let lastHitsSig = "";
let panSession: PanSession | null = null;
let wasWideViewport = typeof window !== "undefined" ? window.innerWidth > 680 : true;

const tocCache = new Map<string, TocEntry[]>();
const pageImgCache = new Map<string, { url: string; w: number; h: number; dpi: number }>();

let currentLang: Lang =
  typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("zh")
    ? "zh"
    : "en";
let userChoseLang = false;

const app = new App({ name: "MCU Manual Viewer", version: "0.9.8" }, {});

interface ShellEls {
  shell: HTMLElement;
  emptyState: HTMLElement;
  emptyMsg: HTMLElement;
  emptyStarterBtn: HTMLButtonElement;
  emptyChooseBtn: HTMLButtonElement;
  toolbar: HTMLElement;
  btnToc: HTMLButtonElement;
  docSelect: HTMLSelectElement;
  btnImport: HTMLButtonElement;
  searchForm: HTMLFormElement;
  btnScope: HTMLButtonElement;
  searchInput: HTMLInputElement;
  btnFind: HTMLButtonElement;
  btnPrev: HTMLButtonElement;
  pageJumpInput: HTMLInputElement;
  pageTotalPill: HTMLElement;
  btnNext: HTMLButtonElement;
  btnRuler: HTMLButtonElement;
  btnBox: HTMLButtonElement;
  btnLang: HTMLButtonElement;
  banner: HTMLElement;
  bannerBadge: HTMLElement;
  bannerSub: HTMLElement;
  importDrawer: HTMLElement;
  pdfFileInput: HTMLInputElement;
  btnChoosePdf: HTMLButtonElement;
  importPathForm: HTMLFormElement;
  importPathInput: HTMLInputElement;
  btnImportPath: HTMLButtonElement;
  btnRescan: HTMLButtonElement;
  btnStarter: HTMLButtonElement;
  importUrlForm: HTMLFormElement;
  importUrlInput: HTMLInputElement;
  btnImportUrl: HTMLButtonElement;
  portalButtons: Map<string, HTMLButtonElement>;
  libraryLabel: HTMLElement;
  libraryChips: HTMLElement;
  workspace: HTMLElement;
  viewport: HTMLElement;
  pageCard: HTMLElement;
  pageImg: HTMLImageElement;
  overlaySvg: SVGSVGElement;
  hlLayer: SVGGElement;
  selLayer: SVGGElement;
  regionLayer: SVGGElement;
  rulerLayer: SVGGElement;
  hitLayer: SVGGElement;
  draftRegion: SVGRectElement;
  zoomFab: HTMLElement;
  btnZoomOut: HTMLButtonElement;
  btnZoom: HTMLButtonElement;
  btnZoomIn: HTMLButtonElement;
  btnZoomFit: HTMLButtonElement;
  sidebar: HTMLElement;
  hitsContainer: HTMLElement;
  chaptersHdr: HTMLElement;
  tocFilterInput: HTMLInputElement;
  tocList: HTMLElement;
  footerBar: HTMLElement;
  footerCite: HTMLElement;
  btnCopy: HTMLButtonElement;
  btnAttach: HTMLButtonElement;
  btnAsk: HTMLButtonElement;
  dropOverlay: HTMLElement;
  dropCard: HTMLElement;
}

let els!: ShellEls;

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

function iconSvg(name: "toc" | "import" | "ruler" | "box" | "copy" | "attach" | "ask" | "lang"): string {
  const attrs = 'class="btn-ico" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
  switch (name) {
    case "toc":
      return `<svg ${attrs}><path d="M4 6h16M4 12h10M4 18h14"/></svg>`;
    case "import":
      return `<svg ${attrs}><path d="M12 5v14M5 12h14"/></svg>`;
    case "ruler":
      return `<svg ${attrs}><path d="M4 7h16M4 12h16M4 17h10"/></svg>`;
    case "box":
      return `<svg ${attrs}><rect x="4" y="4" width="16" height="16" rx="2" stroke-dasharray="3 2"/></svg>`;
    case "copy":
      return `<svg ${attrs}><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
    case "attach":
      return `<svg ${attrs}><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>`;
    case "ask":
      return `<svg ${attrs}><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`;
    case "lang":
      return `<svg ${attrs}><circle cx="12" cy="12" r="9"/><path d="M2.5 12h19M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>`;
  }
}

function setBtnLabel(btn: HTMLButtonElement, ico: "toc" | "import" | "ruler" | "box" | "copy" | "attach" | "ask" | "lang", label: string): void {
  btn.innerHTML = `${iconSvg(ico)}<span>${escapeHtml(label)}</span>`;
}

function isSafeDataImageUrl(url: string | undefined): url is string {
  return typeof url === "string" && SAFE_DATA_IMAGE_RE.test(url);
}

function desiredDpiForZoom(z: number): number {
  if (z <= 115) return 125;
  if (z <= 175) return 175;
  return 225;
}

function cachePageImage(docId: string, page: number, dpi: number, url: string, w: number, h: number): void {
  const key = `${docId}:${page}:${dpi}`;
  pageImgCache.delete(key);
  pageImgCache.set(key, { url, w, h, dpi });
  while (pageImgCache.size > 24) {
    const oldest = pageImgCache.keys().next().value;
    if (oldest) pageImgCache.delete(oldest);
    else break;
  }
}

function invalidateClientDocCache(docId: string): void {
  tocCache.delete(docId);
  for (const k of Array.from(pageImgCache.keys())) {
    if (k.startsWith(`${docId}:`)) {
      pageImgCache.delete(k);
    }
  }
  if (lastImgKey.startsWith(`${docId}:`)) {
    lastImgKey = "";
  }
}

function uint8ToBase64(bytes: Uint8Array): string {
  let binary = "";
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) {
    const sub = bytes.subarray(i, Math.min(i + step, bytes.length));
    binary += String.fromCharCode(...sub);
  }
  return btoa(binary);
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
  return {
    cite,
    snippet: `${t("regionDiagram")} (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)`,
  };
}

function isViewportPannable(vp: HTMLElement | null): boolean {
  if (!vp) return false;
  return vp.scrollWidth > vp.clientWidth + 2 || vp.scrollHeight > vp.clientHeight + 2;
}

function syncViewportPanState(): void {
  if (!els) return;
  const canPan = (!boxMode || spacePanHeld) && isViewportPannable(els.viewport);
  els.viewport.classList.toggle("pannable", canPan);
}

function setTransientToast(msg: string, durationMs = 3200): void {
  if (toastTimer !== null) {
    window.clearTimeout(toastTimer);
    toastTimer = null;
  }
  statusToast = msg;
  syncFooter();
  if (!state) syncEmptyState();
  if (msg && durationMs > 0) {
    toastTimer = window.setTimeout(() => {
      toastTimer = null;
      if (statusToast === msg) {
        statusToast = "";
        syncFooter();
        if (!state) syncEmptyState();
      }
    }, durationMs);
  }
}

function getActiveSelection(): { hasSelection: boolean; cite: string; snippet: string } {
  if (selectedLine) {
    return { hasSelection: true, cite: buildCitation(selectedLine), snippet: selectedLine.text };
  }
  if (selectedRegion) {
    const meta = buildRegionCitation(selectedRegion);
    return { hasSelection: true, cite: meta.cite, snippet: meta.snippet };
  }
  return { hasSelection: false, cite: "", snippet: "" };
}

async function callToolBounded(
  params: { name: string; arguments?: Record<string, unknown> },
  timeoutMs = 25000
): Promise<Awaited<ReturnType<typeof app.callServerTool>>> {
  let timer: number | undefined;
  try {
    return await Promise.race([
      app.callServerTool(params),
      new Promise<never>((_resolve, reject) => {
        timer = window.setTimeout(() => {
          reject(new Error(`Tool '${params.name}' timed out after ${Math.round(timeoutMs / 1000)}s`));
        }, timeoutMs);
      }),
    ]);
  } finally {
    if (timer !== undefined) window.clearTimeout(timer);
  }
}

async function copyTextReliable(text: string): Promise<boolean> {
  try {
    const res = await app.callServerTool({
      name: "app_copy_to_clipboard",
      arguments: { text },
    });
    const sc = res.structuredContent as { ok?: boolean } | undefined;
    if (sc?.ok === true) {
      try {
        await navigator.clipboard?.writeText(text);
      } catch {
        // Expected inside sandboxed iframes
      }
      return true;
    }
  } catch {
    // Fallback to browser clipboard APIs below
  }

  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Blocked by iframe Permissions-Policy
  }

  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    ta.style.top = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    if (ok) return true;
  } catch {
    // Blocked
  }

  return false;
}

function mountShell(): void {
  const portalButtonsHtml = PORTAL_LINKS.map(
    (p) => `<button type="button" id="${p.id}" class="btn" data-ext-url="${p.url}">${escapeHtml(t(p.key))}</button>`
  ).join("");

  // Note: id="viewport" MUST precede <aside class="sidebar in HTML output (regression invariant).
  root.innerHTML = `
    <div id="shell" class="shell">
      <input id="pdf-file-input" type="file" accept=".pdf,application/pdf" multiple hidden />

      <div id="toolbar" class="toolbar hidden">
        <div class="toolbar-group">
          <button id="btn-toc" type="button" class="btn" aria-pressed="false"></button>
          <select id="doc-select" class="toolbar-doc" aria-label="Document"></select>
          <button id="btn-import" type="button" class="btn" aria-pressed="false"></button>
        </div>

        <form id="search-form" class="search-wrap">
          <button type="button" id="btn-scope" class="btn scope-btn" aria-pressed="true"></button>
          <input id="search-input" type="search" />
          <button id="btn-find" type="submit" class="btn"></button>
        </form>

        <div class="toolbar-group page-nav">
          <button id="btn-prev" type="button" class="btn btn-icon">&lsaquo;</button>
          <input id="page-jump-input" class="page-jump-input" type="number" min="1" value="1" />
          <span id="page-total-pill" class="page-pill"></span>
          <button id="btn-next" type="button" class="btn btn-icon">&rsaquo;</button>
        </div>

        <div class="toolbar-group">
          <button id="btn-ruler" type="button" class="btn" aria-pressed="true"></button>
          <button id="btn-box" type="button" class="btn" aria-pressed="false"></button>
          <button id="btn-lang" type="button" class="btn"></button>
        </div>
      </div>

      <div id="banner" class="banner hidden">
        <span id="banner-badge" class="banner-badge"></span>
        <span id="banner-sub" class="banner-sub"></span>
      </div>

      <div id="import-drawer" class="import-drawer hidden">
        <div class="import-row">
          <button id="btn-choose-pdf" type="button" class="btn btn-primary"></button>
          <form id="import-path-form" class="import-path-wrap">
            <input id="import-path-input" type="text" />
            <button id="btn-import-path" type="submit" class="btn"></button>
          </form>
          <button id="btn-rescan" type="button" class="btn"></button>
          <button id="btn-starter" type="button" class="btn"></button>
        </div>
        <div class="import-row">
          <form id="import-url-form" class="import-path-wrap">
            <input id="import-url-input" type="url" />
            <button id="btn-import-url" type="submit" class="btn"></button>
          </form>
          ${portalButtonsHtml}
        </div>
        <div class="library-strip">
          <span id="library-label" class="library-label"></span>
          <span id="library-chips" class="library-strip"></span>
        </div>
      </div>

      <div id="empty-state" class="empty-state">
        <div class="empty-card">
          <div id="empty-msg" role="status" aria-live="polite"></div>
          <div class="empty-actions">
            <button id="btn-empty-starter" type="button" class="btn btn-primary"></button>
            <button id="btn-empty-choose" type="button" class="btn"></button>
          </div>
        </div>
      </div>

      <div id="workspace" class="workspace hidden">
        <div class="viewport-stage">
          <div id="viewport" class="viewport">
            <div id="page-card" class="page-card">
              <img id="page-img" alt="MCU Manual Page" draggable="false" />
              <svg id="overlay-svg" class="overlay-svg" preserveAspectRatio="none">
                <g id="hl-layer"></g>
                <g id="sel-layer"></g>
                <g id="region-layer"></g>
                <g id="ruler-layer" class="ruler-layer"></g>
                <g id="hit-layer"></g>
                <rect id="draft-region" class="region-rect-draft" x="0" y="0" width="0" height="0" rx="2" style="display:none" />
              </svg>
            </div>
          </div>
          <div id="zoom-fab" class="zoom-fab">
            <button id="btn-zoom-out" type="button" class="btn btn-icon">&minus;</button>
            <button id="btn-zoom" type="button" class="btn btn-zoom-val">100%</button>
            <button id="btn-zoom-in" type="button" class="btn btn-icon">+</button>
            <button id="btn-zoom-fit" type="button" class="btn"></button>
          </div>
        </div>

        <aside class="sidebar hidden" id="sidebar">
          <div id="hits-container"></div>
          <div id="chapters-hdr" class="sidebar-hdr"></div>
          <input id="toc-filter" class="toc-filter" type="search" />
          <div id="toc-list"></div>
        </aside>
      </div>

      <div id="footer-bar" class="footer-bar hidden">
        <span id="footer-cite" class="footer-cite" role="status" aria-live="polite"></span>
        <div class="footer-actions">
          <button id="btn-copy" type="button" class="btn" disabled></button>
          <button id="btn-attach" type="button" class="btn hidden" disabled></button>
          <button id="btn-ask" type="button" class="btn btn-primary hidden" disabled></button>
        </div>
      </div>

      <div id="drop-overlay" class="drop-overlay">
        <div id="drop-card" class="drop-card"></div>
      </div>
    </div>
  `;

  const byId = <T extends HTMLElement | SVGElement>(id: string): T =>
    document.getElementById(id) as unknown as T;

  const portalButtons = new Map<string, HTMLButtonElement>();
  for (const p of PORTAL_LINKS) {
    portalButtons.set(p.id, byId<HTMLButtonElement>(p.id));
  }

  els = {
    shell: byId("shell"),
    emptyState: byId("empty-state"),
    emptyMsg: byId("empty-msg"),
    emptyStarterBtn: byId("btn-empty-starter"),
    emptyChooseBtn: byId("btn-empty-choose"),
    toolbar: byId("toolbar"),
    btnToc: byId("btn-toc"),
    docSelect: byId("doc-select"),
    btnImport: byId("btn-import"),
    searchForm: byId("search-form"),
    btnScope: byId("btn-scope"),
    searchInput: byId("search-input"),
    btnFind: byId("btn-find"),
    btnPrev: byId("btn-prev"),
    pageJumpInput: byId("page-jump-input"),
    pageTotalPill: byId("page-total-pill"),
    btnNext: byId("btn-next"),
    btnRuler: byId("btn-ruler"),
    btnBox: byId("btn-box"),
    btnLang: byId("btn-lang"),
    banner: byId("banner"),
    bannerBadge: byId("banner-badge"),
    bannerSub: byId("banner-sub"),
    importDrawer: byId("import-drawer"),
    pdfFileInput: byId("pdf-file-input"),
    btnChoosePdf: byId("btn-choose-pdf"),
    importPathForm: byId("import-path-form"),
    importPathInput: byId("import-path-input"),
    btnImportPath: byId("btn-import-path"),
    btnRescan: byId("btn-rescan"),
    btnStarter: byId("btn-starter"),
    importUrlForm: byId("import-url-form"),
    importUrlInput: byId("import-url-input"),
    btnImportUrl: byId("btn-import-url"),
    portalButtons,
    libraryLabel: byId("library-label"),
    libraryChips: byId("library-chips"),
    workspace: byId("workspace"),
    viewport: byId("viewport"),
    pageCard: byId("page-card"),
    pageImg: byId("page-img"),
    overlaySvg: byId("overlay-svg"),
    hlLayer: byId("hl-layer"),
    selLayer: byId("sel-layer"),
    regionLayer: byId("region-layer"),
    rulerLayer: byId("ruler-layer"),
    hitLayer: byId("hit-layer"),
    draftRegion: byId("draft-region"),
    zoomFab: byId("zoom-fab"),
    btnZoomOut: byId("btn-zoom-out"),
    btnZoom: byId("btn-zoom"),
    btnZoomIn: byId("btn-zoom-in"),
    btnZoomFit: byId("btn-zoom-fit"),
    sidebar: byId("sidebar"),
    hitsContainer: byId("hits-container"),
    chaptersHdr: byId("chapters-hdr"),
    tocFilterInput: byId("toc-filter"),
    tocList: byId("toc-list"),
    footerBar: byId("footer-bar"),
    footerCite: byId("footer-cite"),
    btnCopy: byId("btn-copy"),
    btnAttach: byId("btn-attach"),
    btnAsk: byId("btn-ask"),
    dropOverlay: byId("drop-overlay"),
    dropCard: byId("drop-card"),
  };

  bindPersistentListeners();
  syncAll();
}

function syncStaticLabels(): void {
  els.emptyStarterBtn.textContent = t("starterBtnEmpty");
  els.emptyChooseBtn.textContent = t("chooseFiles");
  setBtnLabel(els.btnToc, "toc", t("toc"));
  els.btnToc.title = t("tocTitle");
  setBtnLabel(els.btnImport, "import", t("importBtn").replace(/^\+\s*/, ""));
  els.btnImport.title = t("importTitle");
  els.btnScope.textContent = searchAllDocs ? t("scopeAll") : t("scopeDoc");
  els.btnScope.title = t("scopeTitle");
  els.searchInput.placeholder = t("searchPlaceholder");
  els.btnFind.textContent = t("find");
  els.btnPrev.title = "←";
  els.btnPrev.setAttribute("aria-label", t("prevPageLabel"));
  els.btnNext.title = "→";
  els.btnNext.setAttribute("aria-label", t("nextPageLabel"));
  els.pageJumpInput.setAttribute("aria-label", t("pageInputLabel"));
  setBtnLabel(els.btnRuler, "ruler", t("ruler"));
  els.btnRuler.title = t("rulerTitle");
  setBtnLabel(els.btnBox, "box", t("region"));
  els.btnBox.title = t("regionHint");
  setBtnLabel(els.btnLang, "lang", t("langToggle"));
  els.btnLang.title = t("langToggleTitle");
  els.btnChoosePdf.textContent = t("chooseFiles");
  els.importPathInput.placeholder = t("pathPlaceholder");
  els.btnImportPath.textContent = t("importPathBtn");
  els.btnRescan.textContent = t("rescanBtn");
  els.btnStarter.textContent = t("starterBtn");
  els.importUrlInput.placeholder = t("urlPlaceholder");
  els.btnImportUrl.textContent = t("importUrlBtn");
  for (const p of PORTAL_LINKS) {
    const btn = els.portalButtons.get(p.id);
    if (btn) btn.textContent = t(p.key);
  }
  els.zoomFab.title = t("zoomTip");
  els.btnZoomOut.setAttribute("aria-label", t("zoomOutLabel"));
  els.btnZoomIn.setAttribute("aria-label", t("zoomInLabel"));
  els.btnZoomFit.textContent = t("fit");
  els.chaptersHdr.textContent = t("chapters");
  els.tocFilterInput.placeholder = t("tocFilterPlaceholder");
  setBtnLabel(els.btnCopy, "copy", t("copy"));
  setBtnLabel(els.btnAttach, "attach", t("attach"));
  setBtnLabel(els.btnAsk, "ask", t("ask"));
  els.dropCard.textContent = t("dropPrompt");
}

function syncEmptyState(): void {
  const hasDoc = Boolean(state);
  els.emptyState.classList.toggle("hidden", hasDoc);
  els.toolbar.classList.toggle("hidden", !hasDoc);
  els.banner.classList.toggle("hidden", !hasDoc);
  els.workspace.classList.toggle("hidden", !hasDoc);
  els.footerBar.classList.toggle("hidden", !hasDoc);
  if (!hasDoc) {
    els.importDrawer.classList.add("hidden");
    els.emptyMsg.textContent = statusToast || (emptyStateExplicit ? t("emptyLibrary") : t("waiting"));
    const actionsRow = els.emptyStarterBtn.parentElement;
    if (actionsRow) {
      actionsRow.classList.toggle("hidden", !emptyStateExplicit && !statusToast);
    }
  }
}

function syncToolbar(): void {
  if (!state) return;
  const docs = state.docs ?? [{ doc_id: state.doc_id, title: state.doc_title, page_count: state.page_count }];
  const docsSig = docs.map((d) => `${d.doc_id}:${d.page_count}`).join("|");
  if (docsSig !== lastDocsSig) {
    lastDocsSig = docsSig;
    els.docSelect.innerHTML = docs
      .map((d) => `<option value="${escapeHtml(d.doc_id)}">${escapeHtml(d.doc_id)} (${d.page_count}p)</option>`)
      .join("");
  }
  if (els.docSelect.value !== state.doc_id) {
    els.docSelect.value = state.doc_id;
  }

  els.btnToc.classList.toggle("btn-active", showSidebar);
  els.btnToc.setAttribute("aria-pressed", String(showSidebar));
  els.btnImport.classList.toggle("btn-active", showImportPanel);
  els.btnImport.setAttribute("aria-pressed", String(showImportPanel));
  els.btnScope.classList.toggle("btn-active", searchAllDocs);
  els.btnScope.setAttribute("aria-pressed", String(searchAllDocs));
  els.btnScope.textContent = searchAllDocs ? t("scopeAll") : t("scopeDoc");
  els.btnRuler.classList.toggle("btn-active", showRuler);
  els.btnRuler.setAttribute("aria-pressed", String(showRuler));
  els.btnBox.classList.toggle("btn-active", boxMode);
  els.btnBox.setAttribute("aria-pressed", String(boxMode));

  els.btnPrev.disabled = state.page <= 1;
  els.btnNext.disabled = state.page >= state.page_count;
  els.pageJumpInput.max = String(Math.max(1, state.page_count));
  if (document.activeElement !== els.pageJumpInput) {
    els.pageJumpInput.value = String(state.page);
  }
  els.pageTotalPill.textContent = `/ ${state.page_count}`;
  els.btnZoom.textContent = `${zoomPct}%`;
}

function syncBanner(): void {
  if (!state) return;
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

  els.banner.classList.toggle("critical", state.banner_severity === "CRITICAL");
  els.bannerBadge.textContent = bannerTitle;
  els.bannerSub.textContent = bannerSub;
  els.bannerSub.title = bannerSub;
}

function syncPageCard(): void {
  if (!state) return;
  const pageWidthPx = Math.round((BASE_PAGE_WIDTH * zoomPct) / 100);
  const aspectRatio = state.height_px / Math.max(1, state.width_px);
  const pageHeightPx = Math.round(pageWidthPx * aspectRatio);

  els.pageCard.style.width = `${pageWidthPx}px`;
  els.pageCard.style.height = `${pageHeightPx}px`;
  els.overlaySvg.setAttribute("viewBox", `0 0 1000 ${(1000 * aspectRatio).toFixed(2)}`);
  els.overlaySvg.classList.toggle("box-mode", boxMode);

  const imgKey = `${state.doc_id}:${state.page}:${state.dpi ?? 125}`;
  if (imgKey !== lastImgKey) {
    if (isSafeDataImageUrl(state.image_data_url)) {
      lastImgKey = imgKey;
      els.pageImg.src = state.image_data_url;
      els.pageImg.alt = `${state.doc_id} Page ${state.page}`;
    } else {
      els.pageImg.removeAttribute("src");
    }
  }
  syncViewportPanState();
}

function syncSvgOverlay(): void {
  if (!state) return;
  const aspectRatio = state.height_px / Math.max(1, state.width_px);
  const hlSet = new Set(state.highlights.map((h) => h.line_no));

  els.hlLayer.innerHTML = state.highlights
    .map((h, idx) => {
      const rx = Math.max(0, h.nx0 * 1000 - 6);
      const ry = Math.max(0, h.ny0 * 1000 * aspectRatio - 3);
      const rw = Math.min(1000 - rx, h.nw * 1000 + 12);
      const rh = h.nh * 1000 * aspectRatio + 6;
      const idAttr = idx === 0 ? 'id="primary-hl"' : "";
      return `<rect ${idAttr} class="hl-rect" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" rx="3" />`;
    })
    .join("");

  els.selLayer.innerHTML = selectedLine
    ? (() => {
        const rx = Math.max(0, selectedLine.nx0 * 1000 - 6);
        const ry = Math.max(0, selectedLine.ny0 * 1000 * aspectRatio - 3);
        const rw = Math.min(1000 - rx, selectedLine.nw * 1000 + 12);
        const rh = selectedLine.nh * 1000 * aspectRatio + 6;
        return `<rect class="hl-sel" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" rx="3" />`;
      })()
    : "";

  els.regionLayer.innerHTML = selectedRegion
    ? `<rect class="region-rect" x="${(selectedRegion.nx0 * 1000).toFixed(1)}" y="${(selectedRegion.ny0 * 1000 * aspectRatio).toFixed(1)}" width="${(selectedRegion.nw * 1000).toFixed(1)}" height="${(selectedRegion.nh * 1000 * aspectRatio).toFixed(1)}" rx="3" />`
    : "";

  // Ruler ticks stay visible even in boxMode (pointer-events: none via CSS)
  els.rulerLayer.innerHTML = showRuler
    ? state.lines
        .map((ln) => {
          const ry = ln.ny0 * 1000 * aspectRatio - 2;
          const rh = Math.max(12, ln.nh * 1000 * aspectRatio + 4);
          const isAct = hlSet.has(ln.line_no) || selectedLine?.line_no === ln.line_no;
          return `<text class="line-tick ${isAct ? "active" : ""}" x="10" y="${(ry + rh * 0.72).toFixed(1)}">L${ln.line_no}</text>`;
        })
        .join("")
    : "";

  els.hitLayer.innerHTML = boxMode
    ? ""
    : state.lines
        .map((ln) => {
          const ry = ln.ny0 * 1000 * aspectRatio - 2;
          const rh = Math.max(12, ln.nh * 1000 * aspectRatio + 4);
          return `<rect class="line-hit-band" data-line="${ln.line_no}" x="0" y="${ry.toFixed(1)}" width="1000" height="${rh.toFixed(1)}" />`;
        })
        .join("");

  els.overlaySvg.classList.toggle("box-mode", boxMode);
}

function findActiveTocIndex(entries: TocEntry[], page: number): number {
  let bestIdx = -1;
  for (let i = 0; i < entries.length; i++) {
    if (entries[i].page <= page) {
      bestIdx = i;
    } else if (bestIdx >= 0) {
      break;
    }
  }
  return bestIdx;
}

function syncSidebar(forceTocRebuild = false): void {
  if (!state) return;
  els.sidebar.classList.toggle("hidden", !showSidebar);

  const hitsSig = `${currentLang}|${state.query || ""}|${searchResults.map((h) => `${h.doc_id}:${h.page}:${h.line_no}`).join(",")}`;
  if (hitsSig !== lastHitsSig) {
    lastHitsSig = hitsSig;
    if (searchResults.length > 0) {
      els.hitsContainer.innerHTML = `
        <div class="search-results">
          <div class="sidebar-hdr">${escapeHtml(t("hits"))} (${searchResults.length})</div>
          ${searchResults
            .map(
              (h) => `<button type="button" class="hit-item" data-hit-doc="${escapeHtml(h.doc_id)}" data-hit-page="${h.page}" data-hit-line="${h.line_no}" data-hit-end="${h.line_end ?? h.line_no}">
                <div class="hit-cite">${escapeHtml(h.citation)}</div>
                <div class="hit-text">${escapeHtml(h.text)}</div>
              </button>`
            )
            .join("")}
        </div>`;
    } else if (state.query) {
      els.hitsContainer.innerHTML = `
        <div class="search-results">
          <div class="sidebar-hdr">${escapeHtml(t("noHits"))}</div>
          <button type="button" id="btn-empty-import" class="btn btn-primary" style="width:100%;margin-top:4px">${escapeHtml(t("noHitImport"))}</button>
        </div>`;
    } else {
      els.hitsContainer.innerHTML = "";
    }
  }

  const filterLower = tocFilterQuery.trim().toLowerCase();
  const filteredToc = filterLower
    ? state.toc.filter(
        (item) =>
          item.title.toLowerCase().includes(filterLower) ||
          item.section_num.toLowerCase().includes(filterLower)
      )
    : state.toc;

  const tocSig = `${currentLang}|${state.doc_id}|${state.toc.length}|${filterLower}`;
  if (forceTocRebuild || tocSig !== lastTocSig) {
    lastTocSig = tocSig;
    if (filteredToc.length === 0) {
      els.tocList.innerHTML = `<div style="padding:6px;opacity:.65">${escapeHtml(state.toc.length === 0 ? t("noToc") : t("noTocMatch"))}</div>`;
    } else {
      els.tocList.innerHTML = filteredToc
        .map((item, idx) => {
          const lvlCls = item.level >= 3 ? "toc-lvl-3" : item.level === 2 ? "toc-lvl-2" : "";
          return `<button type="button" class="toc-item ${lvlCls}" data-toc-idx="${idx}" data-toc-page="${item.page}" title="${escapeHtml(item.title)}">
            <span class="toc-label">${escapeHtml(item.title)}</span>
            <span class="toc-pg">P.${item.page}</span>
          </button>`;
        })
        .join("");
    }
  }

  // Update active TOC class in-place without touching sidebar.scrollTop
  const activeIdx = findActiveTocIndex(filteredToc, state.page);
  const items = els.tocList.querySelectorAll<HTMLButtonElement>(".toc-item");
  items.forEach((btn) => {
    const idx = Number(btn.dataset.tocIdx ?? "-1");
    btn.classList.toggle("active", idx === activeIdx);
  });
}

function syncImportDrawer(): void {
  if (!state) return;
  els.importDrawer.classList.toggle("hidden", !showImportPanel);
  const docs = state.docs ?? [{ doc_id: state.doc_id, title: state.doc_title, page_count: state.page_count }];
  els.libraryLabel.textContent = `${t("libraryHdr")} (${docs.length}):`;
  els.libraryChips.innerHTML = docs
    .map((d) => {
      const isArmed = armedDeleteDocId === d.doc_id;
      const delTitle = isArmed ? t("confirmRemoveDoc") : t("removeDoc");
      const delText = isArmed ? "?" : "&times;";
      return `<span class="doc-chip ${d.doc_id === state!.doc_id ? "active" : ""}">
        <button type="button" class="doc-chip-open" data-open-doc="${escapeHtml(d.doc_id)}" title="${escapeHtml(d.title)}">${escapeHtml(d.doc_id)} <em>(${d.page_count}p)</em></button>
        ${docs.length > 1 ? `<button type="button" class="doc-chip-del ${isArmed ? "armed" : ""}" data-del-doc="${escapeHtml(d.doc_id)}" title="${escapeHtml(delTitle)}" aria-label="${escapeHtml(delTitle)}">${delText}</button>` : ""}
      </span>`;
    })
    .join("");
}

function syncFooter(): void {
  if (!state) return;
  const caps = app.getHostCapabilities();
  const canMessage = Boolean(caps?.message);
  const canUpdateCtx = Boolean(caps?.updateModelContext);
  const sel = getActiveSelection();

  const footerText = statusToast
    ? statusToast
    : sel.hasSelection
      ? `${sel.cite} — ${sel.snippet}`
      : boxMode
        ? t("regionHint")
        : t("clickHint").replace("{n}", String(state.lines.length));

  els.footerCite.textContent = footerText;
  els.footerCite.title = footerText;

  els.btnCopy.disabled = !sel.hasSelection;
  els.btnAttach.classList.toggle("hidden", !canUpdateCtx);
  els.btnAttach.disabled = !sel.hasSelection;
  els.btnAsk.classList.toggle("hidden", !canMessage);
  els.btnAsk.disabled = !sel.hasSelection;
}

function syncAll(forceTocRebuild = false): void {
  syncStaticLabels();
  syncEmptyState();
  if (!state) return;
  syncToolbar();
  syncBanner();
  syncPageCard();
  syncSvgOverlay();
  syncSidebar(forceTocRebuild);
  syncImportDrawer();
  syncFooter();
}

function applyPayload(structured: unknown): void {
  if (hdZoomTimer !== null) {
    window.clearTimeout(hdZoomTimer);
    hdZoomTimer = null;
  }
  pageReqSeq++;
  if (!structured || typeof structured !== "object") return;
  const obj = structured as Record<string, unknown>;

  if (!userChoseLang && (obj.lang === "zh" || obj.lang === "en")) {
    currentLang = obj.lang;
  }

  if (obj.empty === true && !obj.viewer_state) {
    emptyStateExplicit = true;
    const docsArr = Array.isArray(obj.docs) ? (obj.docs as DocSummary[]) : [];
    if (docsArr.length === 0) {
      state = null;
      selectedLine = null;
      selectedRegion = null;
      searchResults = [];
      lastImgKey = "";
      syncAll(true);
      return;
    }
  }

  const viewer = (obj.viewer_state as ViewerState | undefined) ?? (obj as unknown as ViewerState);
  if (!viewer || !viewer.image_data_url) {
    if (Array.isArray(obj.docs)) {
      const docsArr = obj.docs as DocSummary[];
      if (docsArr.length === 0) {
        state = null;
        emptyStateExplicit = true;
        lastImgKey = "";
        syncAll(true);
      } else if (state) {
        state.docs = docsArr;
        syncToolbar();
        syncImportDrawer();
      }
    }
    return;
  }

  emptyStateExplicit = false;
  if (!userChoseLang && (viewer.lang === "zh" || viewer.lang === "en")) {
    currentLang = viewer.lang;
  }

  if (Array.isArray(viewer.toc) && viewer.toc.length > 0) {
    if (!viewer.toc_truncated) {
      tocCache.set(viewer.doc_id, viewer.toc);
    }
  } else if (tocCache.has(viewer.doc_id)) {
    viewer.toc = tocCache.get(viewer.doc_id)!;
  } else if (!Array.isArray(viewer.toc)) {
    viewer.toc = [];
  }

  const dpi = viewer.dpi ?? 125;
  viewer.dpi = dpi;
  if (isSafeDataImageUrl(viewer.image_data_url)) {
    cachePageImage(viewer.doc_id, viewer.page, dpi, viewer.image_data_url, viewer.width_px, viewer.height_px);
  }

  const prevDocId = state?.doc_id;
  const prevPage = state?.page;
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

  if (viewer.query !== undefined && document.activeElement !== els.searchInput) {
    els.searchInput.value = viewer.query;
  }

  syncAll();

  // Scroll to primary highlight on fresh doc/page jumps
  if (viewer.highlights.length > 0 && (prevDocId !== viewer.doc_id || prevPage !== viewer.page)) {
    requestAnimationFrame(() => {
      const target = document.getElementById("primary-hl");
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    });
  }

  // Upgrade to HD DPI if the user is already zoomed in
  if (zoomPct > 115 && dpi < desiredDpiForZoom(zoomPct)) {
    scheduleHdUpgrade();
  }
}

function scheduleHdUpgrade(): void {
  if (!state) return;
  if (hdZoomTimer !== null) {
    window.clearTimeout(hdZoomTimer);
    hdZoomTimer = null;
  }
  const targetDpi = desiredDpiForZoom(zoomPct);
  const currentDpi = state.dpi ?? 125;
  if (targetDpi <= currentDpi) return;

  const docId = state.doc_id;
  const page = state.page;
  const cacheKey = `${docId}:${page}:${targetDpi}`;
  const cached = pageImgCache.get(cacheKey);
  if (cached && isSafeDataImageUrl(cached.url)) {
    state.image_data_url = cached.url;
    state.width_px = cached.w;
    state.height_px = cached.h;
    state.dpi = cached.dpi;
    lastImgKey = cacheKey;
    els.pageImg.src = cached.url;
    return;
  }

  const seq = pageReqSeq;
  hdZoomTimer = window.setTimeout(async () => {
    hdZoomTimer = null;
    if (!state || state.doc_id !== docId || state.page !== page || seq !== pageReqSeq) return;
    try {
      const res = await app.callServerTool({
        name: "app_render_page",
        arguments: {
          doc_id: docId,
          page,
          highlight_lines: state.highlights.map((h) => h.line_no),
          include_toc: false,
          dpi: targetDpi,
          lang: currentLang,
        },
      });
      if (!state || state.doc_id !== docId || state.page !== page || seq !== pageReqSeq) return;
      const sc = res.structuredContent as { viewer_state?: ViewerState } | undefined;
      const vs = sc?.viewer_state;
      if (vs && isSafeDataImageUrl(vs.image_data_url)) {
        const gotDpi = vs.dpi ?? targetDpi;
        cachePageImage(docId, page, gotDpi, vs.image_data_url, vs.width_px, vs.height_px);
        state.image_data_url = vs.image_data_url;
        state.width_px = vs.width_px;
        state.height_px = vs.height_px;
        state.dpi = gotDpi;
        lastImgKey = `${docId}:${page}:${gotDpi}`;
        els.pageImg.src = vs.image_data_url;
      }
    } catch {
      // Non-fatal: keep existing rendered image
    }
  }, 220);
}

/** Smooth 60fps in-place zoom without rebuilding DOM or losing scroll position. */
function applyZoomInPlace(nextZoom: number, anchorClientX?: number, anchorClientY?: number): void {
  const clamped = Math.round(Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, nextZoom)));
  if (clamped === zoomPct || !state) return;

  const vp = els.viewport;
  const card = els.pageCard;
  const vpRect = vp.getBoundingClientRect();
  const cardRectBefore = card.getBoundingClientRect();
  const cx = anchorClientX ?? vpRect.left + vpRect.width / 2;
  const cy = anchorClientY ?? vpRect.top + vpRect.height / 2;
  const relX = (cx - cardRectBefore.left) / Math.max(1, cardRectBefore.width);
  const relY = (cy - cardRectBefore.top) / Math.max(1, cardRectBefore.height);

  zoomPct = clamped;
  const aspectRatio = state.height_px / Math.max(1, state.width_px);
  const newW = Math.round((BASE_PAGE_WIDTH * zoomPct) / 100);
  const newH = Math.round(newW * aspectRatio);
  card.style.width = `${newW}px`;
  card.style.height = `${newH}px`;
  els.btnZoom.textContent = `${zoomPct}%`;

  const cardRectAfter = card.getBoundingClientRect();
  const dx = cardRectAfter.left + relX * cardRectAfter.width - cx;
  const dy = cardRectAfter.top + relY * cardRectAfter.height - cy;
  vp.scrollLeft += dx;
  vp.scrollTop += dy;

  syncViewportPanState();
  scheduleHdUpgrade();
}

function fitToViewportWidth(): void {
  const avail = Math.max(260, els.viewport.clientWidth - 28);
  const target = Math.round((avail / BASE_PAGE_WIDTH) * 100);
  applyZoomInPlace(target);
}

async function loadPage(docId: string, page: number, highlightLines: number[] = []): Promise<boolean> {
  const seq = ++pageReqSeq;
  try {
    setTransientToast(t("loadingPage"), 0);
    const res = await callToolBounded({
      name: "app_render_page",
      arguments: {
        doc_id: docId,
        page,
        highlight_lines: highlightLines.slice(0, MAX_HIGHLIGHT_SPAN),
        include_toc: !tocCache.has(docId),
        dpi: desiredDpiForZoom(zoomPct),
        lang: currentLang,
      },
    });
    if (seq !== pageReqSeq) return false;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Failed to render page";
      setTransientToast(msg, 5000);
      return false;
    }
    const sc = res.structuredContent as { viewer_state?: ViewerState } | undefined;
    if (!sc?.viewer_state?.image_data_url) {
      setTransientToast("Empty page payload", 4000);
      return false;
    }
    setTransientToast("", 0);
    applyPayload(sc);
    return true;
  } catch (err) {
    if (seq !== pageReqSeq) return false;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
    return false;
  }
}

async function runDocSearch(query: string): Promise<void> {
  if (!query.trim()) return;
  const seq = ++pageReqSeq;
  try {
    setTransientToast(t("searching"), 0);
    const res = await callToolBounded({
      name: "app_search_in_doc",
      arguments: {
        query: query.trim(),
        doc_id: searchAllDocs ? null : state?.doc_id ?? null,
        fallback_doc_id: state?.doc_id ?? null,
        limit: 12,
        lang: currentLang,
      },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Search failed";
      setTransientToast(msg, 5000);
      return;
    }
    setTransientToast("", 0);
    applyPayload(res.structuredContent);
  } catch (err) {
    if (seq !== pageReqSeq) return;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  }
}

async function uploadPdfFiles(files: FileList | File[]): Promise<void> {
  if (isUploading) return;
  const pdfList = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
  if (pdfList.length === 0) {
    setTransientToast(t("choosePdfOnly"), 4000);
    return;
  }

  isUploading = true;
  let lastPayload: unknown = null;
  try {
    for (const file of pdfList) {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      const totalChunks = Math.max(1, Math.ceil(bytes.length / UPLOAD_CHUNK_BYTES));
      const uploadId = `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;

      for (let i = 0; i < totalChunks; i++) {
        setTransientToast(`${t("importingFile")} ${file.name} (${i + 1}/${totalChunks})...`, 0);
        const slice = bytes.subarray(i * UPLOAD_CHUNK_BYTES, Math.min(bytes.length, (i + 1) * UPLOAD_CHUNK_BYTES));
        const res = await app.callServerTool({
          name: "app_import_pdf_chunk",
          arguments: {
            filename: file.name,
            chunk_b64: uint8ToBase64(slice),
            chunk_index: i,
            total_chunks: totalChunks,
            upload_id: uploadId,
            lang: currentLang,
          },
        });
        if (res.isError) {
          const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Import failed";
          throw new Error(msg);
        }
        if (i === totalChunks - 1) {
          lastPayload = res.structuredContent;
          const imp = (lastPayload as { import_result?: { doc_id?: string } } | undefined)?.import_result;
          if (imp?.doc_id) invalidateClientDocCache(imp.doc_id);
        }
      }
    }

    setTransientToast("", 0);
    if (lastPayload) {
      applyPayload(lastPayload);
    }
  } catch (err) {
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  } finally {
    isUploading = false;
  }
}

async function importLocalPath(rawPath: string): Promise<void> {
  const cleaned = rawPath.trim();
  if (!cleaned) return;
  const seq = ++pageReqSeq;
  try {
    setTransientToast(t("importingPath"), 0);
    const res = await callToolBounded({
      name: "app_import_path",
      arguments: { path: cleaned, lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Path import failed";
      throw new Error(msg);
    }
    const sc = res.structuredContent as { import_result?: { primary_doc_id?: string }; docs?: DocSummary[] } | undefined;
    if (sc?.import_result?.primary_doc_id) {
      invalidateClientDocCache(sc.import_result.primary_doc_id);
      setTransientToast("", 0);
      applyPayload(sc);
    } else {
      if (sc?.docs && state) {
        state.docs = sc.docs;
        syncToolbar();
        syncImportDrawer();
      }
      setTransientToast(`${t("noPdfInPath")} ${cleaned}`, 4500);
    }
  } catch (err) {
    if (seq !== pageReqSeq) return;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  }
}

async function loadStarterPack(): Promise<void> {
  const seq = ++pageReqSeq;
  els.emptyStarterBtn.disabled = true;
  els.btnStarter.disabled = true;
  try {
    setTransientToast(t("loadingStarter"), 0);
    const res = await callToolBounded({
      name: "app_load_starter_pack",
      arguments: { lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Failed to load starter manuals";
      throw new Error(msg);
    }
    const sc = res.structuredContent as { viewer_state?: ViewerState; docs?: DocSummary[] } | undefined;
    setTransientToast("", 0);
    if (sc?.viewer_state) {
      applyPayload(sc);
    } else if (sc?.docs && state) {
      state.docs = sc.docs;
      syncToolbar();
      syncImportDrawer();
    } else {
      emptyStateExplicit = true;
      setTransientToast(t("noStarterFound"), 5000);
    }
  } catch (err) {
    if (seq !== pageReqSeq) return;
    emptyStateExplicit = true;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  } finally {
    els.emptyStarterBtn.disabled = false;
    els.btnStarter.disabled = false;
  }
}

async function importPdfUrl(rawUrl: string): Promise<void> {
  const cleaned = rawUrl.trim();
  if (!cleaned) return;
  const seq = ++pageReqSeq;
  try {
    setTransientToast(t("importingUrl"), 0);
    const res = await callToolBounded({
      name: "app_import_url",
      arguments: { url: cleaned, lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "URL import failed";
      throw new Error(msg);
    }
    const sc = res.structuredContent as { viewer_state?: ViewerState; import_result?: { doc_id?: string } } | undefined;
    if (sc?.import_result?.doc_id) invalidateClientDocCache(sc.import_result.doc_id);
    setTransientToast("", 0);
    if (sc?.viewer_state) applyPayload(sc);
  } catch (err) {
    if (seq !== pageReqSeq) return;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  }
}

async function rescanWorkspace(): Promise<void> {
  const seq = ++pageReqSeq;
  try {
    setTransientToast(t("rescanning"), 0);
    const res = await callToolBounded({
      name: "app_rescan_workspace",
      arguments: { lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    const sc = res.structuredContent as
      | { rescan_result?: { indexed?: unknown[]; total_docs?: number }; docs?: DocSummary[] }
      | undefined;
    if (sc?.docs && state) {
      state.docs = sc.docs;
      syncToolbar();
      syncImportDrawer();
    }
    const added = sc?.rescan_result?.indexed?.length ?? 0;
    const total = sc?.rescan_result?.total_docs ?? state?.docs?.length ?? 0;
    setTransientToast(
      t("rescanDone").replace("{added}", String(added)).replace("{total}", String(total)),
      3600
    );
  } catch (err) {
    if (seq !== pageReqSeq) return;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  }
}

async function deleteIndexedDoc(docId: string): Promise<void> {
  const seq = ++pageReqSeq;
  const activeDocId = state?.doc_id;
  const activePage = state?.page ?? 1;
  try {
    const res = await callToolBounded({
      name: "app_delete_doc",
      arguments: {
        doc_id: docId,
        active_doc_id: activeDocId && activeDocId !== docId ? activeDocId : undefined,
        active_page: activePage,
        lang: currentLang,
      },
    });
    if (seq !== pageReqSeq) return;
    invalidateClientDocCache(docId);
    const sc = res.structuredContent as { docs?: DocSummary[]; viewer_state?: ViewerState | null; empty?: boolean } | undefined;
    if (sc?.viewer_state) {
      applyPayload(sc);
    } else if (sc?.docs) {
      if (sc.docs.length === 0) {
        state = null;
        emptyStateExplicit = true;
        syncAll(true);
      } else if (state) {
        state.docs = sc.docs;
        syncToolbar();
        syncImportDrawer();
      }
    }
  } catch (err) {
    if (seq !== pageReqSeq) return;
    setTransientToast(err instanceof Error ? err.message : String(err), 5000);
  }
}

async function openExternalUrl(rawUrl: string): Promise<void> {
  const url = String(rawUrl || "").trim();
  if (!/^https?:\/\//i.test(url)) return;

  const caps = app.getHostCapabilities();
  if (caps?.openLinks) {
    try {
      const res = await Promise.race([
        app.openLink({ url }),
        new Promise<{ isError: boolean }>((resolve) =>
          window.setTimeout(() => resolve({ isError: true }), 2000)
        ),
      ]);
      if (!res || !res.isError) {
        return;
      }
    } catch {
      // Fallback below
    }
  }

  try {
    const win = window.open(url, "_blank", "noopener,noreferrer");
    if (win) return;
  } catch {
    // Blocked by sandboxed iframe
  }

  const copied = await copyTextReliable(url);
  setTransientToast(`${copied ? t("linkCopied") : t("linkManual")} ${url}`, 5000);
}

function updateDropOverlay(): void {
  els.dropOverlay.classList.toggle("visible", dragDepth > 0);
}

function endPanSession(e?: PointerEvent): void {
  if (!panSession) return;
  if (e && e.pointerId !== panSession.pointerId) return;
  const { vp, pointerId, moved } = panSession;
  panSession = null;
  vp.classList.remove("panning");
  try {
    if (vp.hasPointerCapture(pointerId)) vp.releasePointerCapture(pointerId);
  } catch {
    // Ignore
  }
  if (moved) {
    suppressNextClick = true;
    window.setTimeout(() => {
      suppressNextClick = false;
    }, 0);
  }
}

function bindPersistentListeners(): void {
  // Deterministic capture-phase click suppression right after a pan drag
  els.viewport.addEventListener(
    "click",
    (e) => {
      if (suppressNextClick) {
        suppressNextClick = false;
        e.stopPropagation();
        e.preventDefault();
      }
    },
    true
  );

  // Empty state actions
  els.emptyStarterBtn.addEventListener("click", () => void loadStarterPack());
  els.emptyChooseBtn.addEventListener("click", () => els.pdfFileInput.click());

  // File picker
  els.btnChoosePdf.addEventListener("click", () => els.pdfFileInput.click());
  els.pdfFileInput.addEventListener("change", () => {
    if (els.pdfFileInput.files && els.pdfFileInput.files.length > 0) {
      void uploadPdfFiles(els.pdfFileInput.files);
      els.pdfFileInput.value = "";
    }
  });

  // Toolbar controls
  els.btnToc.addEventListener("click", () => {
    showSidebar = !showSidebar;
    syncToolbar();
    syncSidebar();
  });

  els.btnImport.addEventListener("click", () => {
    showImportPanel = !showImportPanel;
    syncToolbar();
    syncImportDrawer();
  });

  els.btnScope.addEventListener("click", () => {
    searchAllDocs = !searchAllDocs;
    syncToolbar();
  });

  els.btnRuler.addEventListener("click", () => {
    showRuler = !showRuler;
    syncToolbar();
    syncSvgOverlay();
  });

  els.btnBox.addEventListener("click", () => {
    boxMode = !boxMode;
    if (boxMode) selectedLine = null;
    syncToolbar();
    syncSvgOverlay();
    syncViewportPanState();
    syncFooter();
  });

  els.btnLang.addEventListener("click", () => {
    userChoseLang = true;
    currentLang = currentLang === "zh" ? "en" : "zh";
    syncAll(true);
  });

  els.docSelect.addEventListener("change", () => {
    if (els.docSelect.value) {
      void loadPage(els.docSelect.value, 1, []);
    }
  });

  els.btnPrev.addEventListener("click", () => {
    if (state && state.page > 1) void loadPage(state.doc_id, state.page - 1, []);
  });

  els.btnNext.addEventListener("click", () => {
    if (state && state.page < state.page_count) void loadPage(state.doc_id, state.page + 1, []);
  });

  const commitPageJump = () => {
    if (!state) return;
    const raw = parseInt(els.pageJumpInput.value, 10);
    if (!Number.isFinite(raw)) {
      els.pageJumpInput.value = String(state.page);
      return;
    }
    const clamped = Math.max(1, Math.min(state.page_count, raw));
    els.pageJumpInput.value = String(clamped);
    if (clamped !== state.page) {
      void loadPage(state.doc_id, clamped, []);
    }
  };

  els.pageJumpInput.addEventListener("change", commitPageJump);
  els.pageJumpInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commitPageJump();
      els.pageJumpInput.blur();
    }
  });

  els.searchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void runDocSearch(els.searchInput.value);
  });

  // Import drawer forms & buttons
  els.importPathForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (els.importPathInput.value.trim()) {
      void importLocalPath(els.importPathInput.value);
    }
  });

  els.importUrlForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (els.importUrlInput.value.trim()) {
      void importPdfUrl(els.importUrlInput.value);
    }
  });

  els.btnRescan.addEventListener("click", () => void rescanWorkspace());
  els.btnStarter.addEventListener("click", () => void loadStarterPack());

  for (const btn of els.portalButtons.values()) {
    btn.addEventListener("click", () => {
      const url = btn.dataset.extUrl || "";
      if (url) void openExternalUrl(url);
    });
  }

  // Event delegation for library chips (with 2-click delete confirmation)
  els.libraryChips.addEventListener("click", (e) => {
    const target = (e.target as HTMLElement | null)?.closest<HTMLButtonElement>("button");
    if (!target) return;
    const openDoc = target.dataset.openDoc;
    if (openDoc) {
      void loadPage(openDoc, 1, []);
      return;
    }
    const delDoc = target.dataset.delDoc;
    if (delDoc) {
      if (armedDeleteDocId === delDoc) {
        armedDeleteDocId = null;
        if (armedDeleteTimer !== null) {
          window.clearTimeout(armedDeleteTimer);
          armedDeleteTimer = null;
        }
        void deleteIndexedDoc(delDoc);
      } else {
        armedDeleteDocId = delDoc;
        if (armedDeleteTimer !== null) window.clearTimeout(armedDeleteTimer);
        armedDeleteTimer = window.setTimeout(() => {
          armedDeleteTimer = null;
          if (armedDeleteDocId === delDoc) {
            armedDeleteDocId = null;
            syncImportDrawer();
          }
        }, 3000);
        syncImportDrawer();
        setTransientToast(t("confirmRemoveDoc"), 2800);
      }
    }
  });

  // Zoom controls
  els.btnZoomOut.addEventListener("click", () => applyZoomInPlace(zoomPct - 15));
  els.btnZoomIn.addEventListener("click", () => applyZoomInPlace(zoomPct + 15));
  els.btnZoom.addEventListener("click", () => applyZoomInPlace(100));
  els.btnZoomFit.addEventListener("click", () => fitToViewportWidth());

  // Sidebar delegation (hits + empty-hit import + TOC filter + TOC jump)
  els.hitsContainer.addEventListener("click", (e) => {
    const emptyBtn = (e.target as HTMLElement | null)?.closest<HTMLButtonElement>("#btn-empty-import");
    if (emptyBtn) {
      showImportPanel = true;
      syncToolbar();
      syncImportDrawer();
      return;
    }
    const hitBtn = (e.target as HTMLElement | null)?.closest<HTMLButtonElement>("[data-hit-page]");
    if (!hitBtn) return;
    const docId = hitBtn.dataset.hitDoc || state?.doc_id || "";
    const pg = Number(hitBtn.dataset.hitPage || "1");
    const ln = Math.max(1, Number(hitBtn.dataset.hitLine || "1"));
    const lnEnd = Math.min(ln + MAX_HIGHLIGHT_SPAN - 1, Math.max(ln, Number(hitBtn.dataset.hitEnd || String(ln))));
    const span: number[] = [];
    for (let i = ln; i <= lnEnd; i++) span.push(i);
    void loadPage(docId, pg, span);
  });

  els.tocFilterInput.addEventListener("input", () => {
    tocFilterQuery = els.tocFilterInput.value;
    syncSidebar();
  });

  els.tocList.addEventListener("click", (e) => {
    const btn = (e.target as HTMLElement | null)?.closest<HTMLButtonElement>("[data-toc-page]");
    if (!btn || !state) return;
    const pg = Number(btn.dataset.tocPage || "1");
    void loadPage(state.doc_id, pg, []);
  });

  // Line selection delegation on SVG hit layer (never resets viewport scroll!)
  els.hitLayer.addEventListener("click", (e) => {
    const rect = (e.target as Element | null)?.closest<SVGRectElement>(".line-hit-band");
    if (!rect || !state) return;
    const lnNo = Number(rect.dataset.line || "0");
    selectedRegion = null;
    selectedLine = state.lines.find((l) => l.line_no === lnNo) ?? null;
    setTransientToast("", 0);
    syncSvgOverlay();
    syncFooter();
  });

  // Box-selection controller on overlaySvg (yields cleanly to Space-pan and middle-button pan)
  let boxDragging = false;
  let boxStartNx = 0;
  let boxStartNy = 0;

  const toNorm = (evt: PointerEvent): { nx: number; ny: number } => {
    const b = els.overlaySvg.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (evt.clientX - b.left) / Math.max(1, b.width)));
    const ny = Math.max(0, Math.min(1, (evt.clientY - b.top) / Math.max(1, b.height)));
    return { nx, ny };
  };

  els.overlaySvg.addEventListener("pointerdown", (evt) => {
    if (!boxMode || !state || spacePanHeld || evt.button !== 0) return;
    evt.preventDefault();
    evt.stopPropagation();
    boxDragging = true;
    const aspectRatio = state.height_px / Math.max(1, state.width_px);
    try {
      els.overlaySvg.setPointerCapture(evt.pointerId);
    } catch {
      // Ignore
    }
    const p = toNorm(evt);
    boxStartNx = p.nx;
    boxStartNy = p.ny;
    els.draftRegion.style.display = "block";
    els.draftRegion.setAttribute("x", (boxStartNx * 1000).toFixed(1));
    els.draftRegion.setAttribute("y", (boxStartNy * 1000 * aspectRatio).toFixed(1));
    els.draftRegion.setAttribute("width", "0");
    els.draftRegion.setAttribute("height", "0");
  });

  els.overlaySvg.addEventListener("pointermove", (evt) => {
    if (!boxDragging || !state) return;
    const aspectRatio = state.height_px / Math.max(1, state.width_px);
    const p = toNorm(evt);
    const nx0 = Math.min(boxStartNx, p.nx);
    const ny0 = Math.min(boxStartNy, p.ny);
    const nw = Math.abs(p.nx - boxStartNx);
    const nh = Math.abs(p.ny - boxStartNy);
    els.draftRegion.setAttribute("x", (nx0 * 1000).toFixed(1));
    els.draftRegion.setAttribute("y", (ny0 * 1000 * aspectRatio).toFixed(1));
    els.draftRegion.setAttribute("width", (nw * 1000).toFixed(1));
    els.draftRegion.setAttribute("height", (nh * 1000 * aspectRatio).toFixed(1));
  });

  const finishBoxDrag = (evt: PointerEvent) => {
    if (!boxDragging) return;
    boxDragging = false;
    els.draftRegion.style.display = "none";
    try {
      if (els.overlaySvg.hasPointerCapture(evt.pointerId)) {
        els.overlaySvg.releasePointerCapture(evt.pointerId);
      }
    } catch {
      // Ignore
    }
    if (!state) return;
    const p = toNorm(evt);
    const nx0 = Math.min(boxStartNx, p.nx);
    const ny0 = Math.min(boxStartNy, p.ny);
    const nw = Math.abs(p.nx - boxStartNx);
    const nh = Math.abs(p.ny - boxStartNy);
    if (nw >= 0.015 && nh >= 0.015) {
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
      setTransientToast("", 0);
      syncSvgOverlay();
      syncFooter();
    }
  };

  els.overlaySvg.addEventListener("pointerup", finishBoxDrag);
  els.overlaySvg.addEventListener("pointercancel", finishBoxDrag);

  // Drag-to-pan controller on viewport
  els.viewport.addEventListener("pointerdown", (e: PointerEvent) => {
    if (!state || boxDragging) return;
    const rect = els.viewport.getBoundingClientRect();
    if (e.clientX >= rect.left + els.viewport.clientWidth || e.clientY >= rect.top + els.viewport.clientHeight) {
      return;
    }
    const isMiddle = e.button === 1;
    const isPrimaryPan = e.button === 0 && (!boxMode || spacePanHeld) && isViewportPannable(els.viewport);
    if (!isMiddle && !isPrimaryPan) return;
    if (isMiddle) e.preventDefault();
    panSession = {
      vp: els.viewport,
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      startScrollLeft: els.viewport.scrollLeft,
      startScrollTop: els.viewport.scrollTop,
      moved: false,
    };
  });

  window.addEventListener("pointermove", (e: PointerEvent) => {
    if (!panSession || e.pointerId !== panSession.pointerId) return;
    const dx = e.clientX - panSession.startX;
    const dy = e.clientY - panSession.startY;
    if (!panSession.moved && Math.hypot(dx, dy) >= 5) {
      panSession.moved = true;
      panSession.vp.classList.add("panning");
      try {
        panSession.vp.setPointerCapture(panSession.pointerId);
      } catch {
        // Ignore
      }
    }
    if (panSession.moved) {
      e.preventDefault();
      panSession.vp.scrollLeft = panSession.startScrollLeft - dx;
      panSession.vp.scrollTop = panSession.startScrollTop - dy;
    }
  });

  window.addEventListener("pointerup", endPanSession);
  window.addEventListener("pointercancel", endPanSession);

  window.addEventListener("blur", () => {
    if (spacePanHeld) {
      spacePanHeld = false;
      syncViewportPanState();
    }
    endPanSession();
  });

  window.addEventListener("resize", () => {
    const isWide = window.innerWidth > 680;
    if (wasWideViewport && !isWide && showSidebar) {
      showSidebar = false;
      syncToolbar();
      syncSidebar();
    }
    wasWideViewport = isWide;
    syncViewportPanState();
  });

  window.addEventListener("keyup", (e) => {
    if (e.code === "Space" && spacePanHeld) {
      spacePanHeld = false;
      syncViewportPanState();
    }
  });

  // Footer citation actions
  els.btnCopy.addEventListener("click", async () => {
    const sel = getActiveSelection();
    if (!sel.hasSelection) return;
    const text = `${sel.cite} ${sel.snippet}`.trim();
    const ok = await copyTextReliable(text);
    if (ok) {
      setTransientToast(`${t("copiedPrefix")} ${sel.cite} — ${sel.snippet}`);
    } else {
      setTransientToast(`${t("clipboardBlocked")} ${text}`, 6000);
    }
  });

  els.btnAttach.addEventListener("click", async () => {
    const sel = getActiveSelection();
    if (!sel.hasSelection) return;
    const citation = `${sel.cite} ${sel.snippet}`;
    const payloadText = `${t("attachContextPrefix")} ${citation}`;
    try {
      await app.updateModelContext({
        content: [
          {
            type: "text",
            text: payloadText,
            _meta: {
              "com.google.antigravity/ui": {
                label: sel.cite,
                description: sel.snippet,
              },
            },
          } as unknown as { type: "text"; text: string },
        ],
      });
      setTransientToast(`${t("attachedPrefix")} ${sel.cite} ${t("attachedSuffix")}`);
    } catch (err) {
      setTransientToast(`${t("attachFailed")} ${err instanceof Error ? err.message : String(err)}`, 5000);
    }
  });

  els.btnAsk.addEventListener("click", async () => {
    const sel = getActiveSelection();
    if (!sel.hasSelection) return;
    const prompt = t("askPromptTemplate")
      .replace("{cite}", sel.cite)
      .replace("{snippet}", sel.snippet);
    try {
      await app.sendMessage({
        role: "user",
        content: [{ type: "text", text: prompt }],
      });
    } catch (err) {
      setTransientToast(`${t("askFailed")} ${err instanceof Error ? err.message : String(err)}`, 5000);
    }
  });

  // Ctrl/Cmd + Wheel smooth cursor-anchored zoom
  els.viewport.addEventListener(
    "wheel",
    (e: WheelEvent) => {
      if (!state || !(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      const isPinch = Math.abs(e.deltaY) < 40;
      const delta = isPinch
        ? Math.max(-18, Math.min(18, -e.deltaY * 0.8))
        : e.deltaY < 0
          ? 12
          : -12;
      applyZoomInPlace(zoomPct + delta, e.clientX, e.clientY);
    },
    { passive: false }
  );

  // Drag-and-drop PDF import
  root.addEventListener("dragenter", (e: DragEvent) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    dragDepth++;
    updateDropOverlay();
  });

  root.addEventListener("dragover", (e: DragEvent) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
  });

  root.addEventListener("dragleave", (e: DragEvent) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    dragDepth = Math.max(0, dragDepth - 1);
    updateDropOverlay();
  });

  root.addEventListener("drop", (e: DragEvent) => {
    e.preventDefault();
    dragDepth = 0;
    updateDropOverlay();
    if (e.dataTransfer?.files && e.dataTransfer.files.length > 0) {
      void uploadPdfFiles(e.dataTransfer.files);
    }
  });

  // Global keyboard shortcuts + ArrowUp/Down line stepping
  window.addEventListener("keydown", (e) => {
    if (!state) return;
    if (e.ctrlKey || e.metaKey) {
      if (e.key === "=" || e.key === "+") {
        e.preventDefault();
        applyZoomInPlace(zoomPct + 15);
        return;
      }
      if (e.key === "-" || e.key === "_") {
        e.preventDefault();
        applyZoomInPlace(zoomPct - 15);
        return;
      }
      if (e.key === "0") {
        e.preventDefault();
        applyZoomInPlace(100);
        return;
      }
    }

    const activeEl = document.activeElement as HTMLElement | null;
    const tag = (activeEl?.tagName || "").toUpperCase();
    const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    if (e.key === "Escape") {
      if (inInput && activeEl) activeEl.blur();
      if (selectedLine || selectedRegion || boxMode || showImportPanel) {
        selectedLine = null;
        selectedRegion = null;
        boxMode = false;
        showImportPanel = false;
        syncToolbar();
        syncImportDrawer();
        syncSvgOverlay();
        syncViewportPanState();
        syncFooter();
      }
      return;
    }

    if (inInput || e.metaKey || e.ctrlKey || e.altKey) return;

    if (e.code === "Space") {
      e.preventDefault();
      if (!spacePanHeld) {
        spacePanHeld = true;
        syncViewportPanState();
      }
      return;
    }

    if (e.key === "/") {
      e.preventDefault();
      els.searchInput.focus();
      els.searchInput.select();
    } else if (e.key === "ArrowLeft" && state.page > 1) {
      e.preventDefault();
      void loadPage(state.doc_id, state.page - 1, []);
    } else if (e.key === "ArrowRight" && state.page < state.page_count) {
      e.preventDefault();
      void loadPage(state.doc_id, state.page + 1, []);
    } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && state.lines.length > 0 && !boxMode) {
      e.preventDefault();
      const idx = selectedLine ? state.lines.findIndex((l) => l.line_no === selectedLine!.line_no) : -1;
      const nextIdx =
        e.key === "ArrowDown"
          ? idx < 0
            ? 0
            : Math.min(state.lines.length - 1, idx + 1)
          : idx < 0
            ? state.lines.length - 1
            : Math.max(0, idx - 1);
      selectedRegion = null;
      selectedLine = state.lines[nextIdx] ?? null;
      setTransientToast("", 0);
      syncSvgOverlay();
      syncFooter();
    }
  });
}

function applyHostContext(ctx: ReturnType<App["getHostContext"]> | undefined): void {
  if (!ctx) return;
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  const maxH = ctx.containerDimensions?.maxHeight;
  if (els) {
    els.shell.classList.toggle("inline-mode", typeof maxH === "number" && maxH > 0 && maxH <= 1200);
  }
  if (!userChoseLang && ctx.locale) {
    const nextLang: Lang = ctx.locale.toLowerCase().startsWith("zh") ? "zh" : "en";
    if (nextLang !== currentLang) {
      currentLang = nextLang;
      if (els) syncAll(true);
    }
  }
}

app.ontoolinput = ({ arguments: args }) => {
  hasReceivedToolInput = true;
  const q = args && typeof args === "object" ? String((args as Record<string, unknown>).query ?? "") : "";
  statusToast = q ? `${t("searching")} "${q}"` : t("waiting");
  if (els && !state) {
    syncEmptyState();
  }
};

app.ontoolresult = (result) => {
  applyPayload(result.structuredContent);
};

app.onhostcontextchanged = (ctx) => {
  applyHostContext(ctx);
};

async function init(): Promise<void> {
  mountShell();
  try {
    await app.connect();
  } catch (err) {
    setTransientToast(err instanceof Error ? err.message : String(err), 0);
    return;
  }

  applyHostContext(app.getHostContext());
  syncFooter();

  // Brief grace window for host-pushed tool results; never override an in-flight tool input
  if (!state && !hasReceivedToolInput && !emptyStateExplicit) {
    await new Promise((resolve) => window.setTimeout(resolve, 180));
  }

  if (!state && !hasReceivedToolInput && !emptyStateExplicit) {
    try {
      const docsRes = await callToolBounded({ name: "app_list_docs", arguments: {} });
      if (state || hasReceivedToolInput || emptyStateExplicit) return;
      const data = docsRes.structuredContent as { docs?: DocSummary[] } | undefined;
      if (data?.docs && data.docs.length > 0) {
        const preferred =
          currentLang === "zh"
            ? data.docs.find((d) => d.doc_id.toUpperCase().includes("ZH")) ?? data.docs[0]
            : data.docs[0];
        const ordered = [preferred, ...data.docs.filter((d) => d.doc_id !== preferred.doc_id)];
        let loaded = false;
        for (const cand of ordered) {
          if (state || hasReceivedToolInput) {
            loaded = true;
            break;
          }
          if (await loadPage(cand.doc_id, 1, [])) {
            loaded = true;
            break;
          }
        }
        if (!loaded && !state) {
          await loadStarterPack();
          if (!state) {
            emptyStateExplicit = true;
            syncEmptyState();
          }
        }
      } else {
        await loadStarterPack();
        if (!state) {
          emptyStateExplicit = true;
          syncEmptyState();
        }
      }
    } catch (err) {
      if (!state && !hasReceivedToolInput) {
        emptyStateExplicit = true;
        setTransientToast(err instanceof Error ? err.message : String(err), 6000);
        syncEmptyState();
      }
    }
  }
}

void init();
