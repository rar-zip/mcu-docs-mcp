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
  line_end?: number;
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
  dpi?: number;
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
    searchPlaceholder: "Search registers, formulas, errata... (/)",
    find: "Find",
    scopeAll: "All Docs",
    scopeDoc: "This Doc",
    scopeTitle: "Toggle search scope: All indexed manuals vs. Current manual",
    importBtn: "+ Import",
    importTitle: "Import local PDF manual(s) or folder",
    chooseFiles: "Choose PDF(s)",
    pathPlaceholder: "Paste local .pdf file or manuals folder path (e.g. D:\\MCU_Docs)",
    importPathBtn: "Import Path",
    rescanBtn: "Rescan",
    libraryHdr: "Library",
    removeDoc: "Remove from index",
    dropPrompt: "Drop PDF manual(s) here to import & index",
    importingFile: "Importing",
    importingPath: "Indexing path...",
    rescanning: "Scanning workspace for PDFs...",
    noHitImport: "Missing your chip manual? Import PDF now",
    ruler: "L#",
    region: "Region",
    regionHint: "Drag on the page to box-select a diagram or multi-line table",
    fit: "Fit",
    zoomTip: "Ctrl + Scroll to zoom (50%–300%); click to reset 100%",
    hits: "Hits",
    chapters: "Chapters",
    noToc: "No TOC bookmarks",
    copy: "Copy Citation",
    attach: "Attach Context",
    ask: "Ask AI",
    waiting: "Waiting for MCU manual page...",
    loadingPage: "Loading page...",
    searching: "Searching manuals...",
    located: "Located",
    noHits: "No hits",
    clickHint: "Click line (L1..L{n}), Ctrl+Scroll zoom, drag to pan when zoomed, drop PDF to import",
    copiedPrefix: "Copied",
    attachedPrefix: "Attached",
    attachedSuffix: "to next message",
    pageShort: "P.{p}/{t}",
    langToggle: "中/EN",
  },
  zh: {
    toc: "目录",
    searchPlaceholder: "搜索寄存器、公式、勘误... (按 / 聚焦)",
    find: "查找",
    scopeAll: "全库",
    scopeDoc: "本册",
    scopeTitle: "切换搜索范围：全库所有手册 / 仅当前手册",
    importBtn: "+ 导入",
    importTitle: "导入本地 PDF 手册或整个手册文件夹（也可直接拖拽 PDF 到页面）",
    chooseFiles: "选择 PDF 文件",
    pathPlaceholder: "粘贴本机 .pdf 文件或手册目录路径，如 D:\\MCU_Docs",
    importPathBtn: "导入路径",
    rescanBtn: "刷新扫描",
    libraryHdr: "已索引文档库",
    removeDoc: "从索引移除（不删源文件）",
    dropPrompt: "松开鼠标即可导入并索引 PDF 芯片手册",
    importingFile: "正在导入",
    importingPath: "正在扫描并索引路径...",
    rescanning: "正在扫描工作区新增 PDF...",
    noHitImport: "没找到目标芯片手册？点此导入本地 PDF",
    ruler: "行号",
    region: "框选",
    regionHint: "按住左键拖拽可框选波形图、原理图或多行表格",
    fit: "适应",
    zoomTip: "支持 Ctrl + 滚轮平滑缩放（50%–300%），点击重置 100%",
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
    clickHint: "点击行号引用 · Ctrl+滚轮缩放 · 放大后按住拖拽平移 · 拖放 PDF 导入 · ←/→ 翻页",
    copiedPrefix: "已复制",
    attachedPrefix: "已附加",
    attachedSuffix: "到下一轮对话",
    pageShort: "第 {p}/{t} 页",
    langToggle: "中/EN",
  },
};

const BASE_PAGE_WIDTH = 560;
const MIN_ZOOM = 50;
const MAX_ZOOM = 300;
const UPLOAD_CHUNK_BYTES = 900 * 1024; // 900 KB raw -> ~1.2 MB base64 per MCP frame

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
let lastPanEndedAt = 0;
let spacePanHeld = false;

interface PanSession {
  vp: HTMLElement;
  pointerId: number;
  startX: number;
  startY: number;
  startScrollLeft: number;
  startScrollTop: number;
  moved: boolean;
}
let panSession: PanSession | null = null;

function isViewportPannable(vp: HTMLElement | null): boolean {
  if (!vp) return false;
  return vp.scrollWidth > vp.clientWidth + 2 || vp.scrollHeight > vp.clientHeight + 2;
}

function syncViewportPanState(): void {
  const vp = document.getElementById("viewport") as HTMLElement | null;
  if (!vp) return;
  const canPan = (!boxMode || spacePanHeld) && isViewportPannable(vp);
  vp.classList.toggle("pannable", canPan);
}

function setTransientToast(msg: string, durationMs = 3200): void {
  if (toastTimer !== null) {
    window.clearTimeout(toastTimer);
    toastTimer = null;
  }
  statusToast = msg;
  if (msg && durationMs > 0) {
    toastTimer = window.setTimeout(() => {
      toastTimer = null;
      if (statusToast === msg) {
        statusToast = "";
        render();
      }
    }, durationMs);
  }
}

async function copyTextReliable(text: string): Promise<boolean> {
  // 1. Primary in sandboxed MCP App iframes: write directly to host OS clipboard via local MCP server!
  try {
    const res = await app.callServerTool({
      name: "app_copy_to_clipboard",
      arguments: { text },
    });
    const sc = res.structuredContent as { ok?: boolean } | undefined;
    if (sc?.ok === true) {
      // Best-effort mirror to browser clipboard too (ignore sandbox rejection)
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

  // 2. Standard Async Clipboard API
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Blocked by iframe Permissions-Policy
  }

  // 3. Legacy execCommand("copy") fallback inside active user gesture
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

const tocCache = new Map<string, TocEntry[]>();
const pageImgCache = new Map<string, { url: string; w: number; h: number; dpi: number }>();

let currentLang: Lang =
  typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("zh")
    ? "zh"
    : "en";
let userChoseLang = false;

const app = new App({ name: "MCU Manual Viewer", version: "0.9.0" }, {});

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
  const snippet =
    currentLang === "zh"
      ? `图示/波形框选区域 (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)`
      : `Diagram/table region (${x0p}%,${y0p}%)..(${x1p}%,${y1p}%)`;
  return { cite, snippet };
}

function applyPayload(structured: unknown): void {
  if (hdZoomTimer !== null) {
    window.clearTimeout(hdZoomTimer);
    hdZoomTimer = null;
  }
  pageReqSeq++;
  if (!structured || typeof structured !== "object") return;
  const obj = structured as Record<string, unknown>;
  const viewer = (obj.viewer_state as ViewerState | undefined) ?? (obj as unknown as ViewerState);
  if (!viewer || !viewer.image_data_url) {
    if (Array.isArray(obj.docs) && state) {
      state.docs = obj.docs as DocSummary[];
      render();
    }
    return;
  }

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

  const dpi = viewer.dpi ?? 125;
  viewer.dpi = dpi;
  cachePageImage(viewer.doc_id, viewer.page, dpi, viewer.image_data_url, viewer.width_px, viewer.height_px);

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
  if (cached) {
    state.image_data_url = cached.url;
    state.width_px = cached.w;
    state.height_px = cached.h;
    state.dpi = cached.dpi;
    const img = document.getElementById("page-img") as HTMLImageElement | null;
    if (img) img.src = cached.url;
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
      if (vs?.image_data_url) {
        const gotDpi = vs.dpi ?? targetDpi;
        cachePageImage(docId, page, gotDpi, vs.image_data_url, vs.width_px, vs.height_px);
        state.image_data_url = vs.image_data_url;
        state.width_px = vs.width_px;
        state.height_px = vs.height_px;
        state.dpi = gotDpi;
        const img = document.getElementById("page-img") as HTMLImageElement | null;
        if (img) img.src = vs.image_data_url;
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

  const vp = document.getElementById("viewport") as HTMLElement | null;
  const card = document.getElementById("page-card") as HTMLElement | null;
  if (!vp || !card) {
    zoomPct = clamped;
    render();
    return;
  }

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

  const zoomBtn = document.getElementById("btn-zoom");
  if (zoomBtn) zoomBtn.textContent = `${zoomPct}%`;

  const cardRectAfter = card.getBoundingClientRect();
  const dx = cardRectAfter.left + relX * cardRectAfter.width - cx;
  const dy = cardRectAfter.top + relY * cardRectAfter.height - cy;
  vp.scrollLeft += dx;
  vp.scrollTop += dy;

  syncViewportPanState();
  scheduleHdUpgrade();
}

function fitToViewportWidth(): void {
  const vp = document.getElementById("viewport") as HTMLElement | null;
  if (!vp) return;
  const avail = Math.max(260, vp.clientWidth - 28);
  const target = Math.round((avail / BASE_PAGE_WIDTH) * 100);
  applyZoomInPlace(target);
}

async function loadPage(docId: string, page: number, highlightLines: number[] = []): Promise<void> {
  const seq = ++pageReqSeq;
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
        dpi: desiredDpiForZoom(zoomPct),
        lang: currentLang,
      },
    });
    if (seq !== pageReqSeq) return;
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    if (seq !== pageReqSeq) return;
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function runDocSearch(query: string): Promise<void> {
  if (!query.trim()) return;
  const seq = ++pageReqSeq;
  try {
    statusToast = t("searching");
    render();
    const res = await app.callServerTool({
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
    statusToast = "";
    applyPayload(res.structuredContent);
  } catch (err) {
    if (seq !== pageReqSeq) return;
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function uploadPdfFiles(files: FileList | File[]): Promise<void> {
  const pdfList = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
  if (pdfList.length === 0) {
    statusToast = currentLang === "zh" ? "请选择 .pdf 格式的手册文件" : "Please choose .pdf manual file(s)";
    render();
    return;
  }

  let lastPayload: unknown = null;
  for (const file of pdfList) {
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      const totalChunks = Math.max(1, Math.ceil(bytes.length / UPLOAD_CHUNK_BYTES));
      const uploadId = `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;

      for (let i = 0; i < totalChunks; i++) {
        statusToast = `${t("importingFile")} ${file.name} (${i + 1}/${totalChunks})...`;
        render();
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
    } catch (err) {
      statusToast = `${file.name}: ${err instanceof Error ? err.message : String(err)}`;
      render();
      return;
    }
  }

  statusToast = "";
  if (lastPayload) {
    pageReqSeq++;
    applyPayload(lastPayload);
  }
}

async function importLocalPath(rawPath: string): Promise<void> {
  const cleaned = rawPath.trim();
  if (!cleaned) return;
  const seq = ++pageReqSeq;
  try {
    statusToast = t("importingPath");
    render();
    const res = await app.callServerTool({
      name: "app_import_path",
      arguments: { path: cleaned, lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Path import failed";
      throw new Error(msg);
    }
    const sc = res.structuredContent as { import_result?: { primary_doc_id?: string; total_processed?: number }; docs?: DocSummary[] } | undefined;
    if (sc?.import_result?.primary_doc_id) {
      invalidateClientDocCache(sc.import_result.primary_doc_id);
      statusToast = "";
      applyPayload(sc);
    } else {
      statusToast =
        currentLang === "zh"
          ? `目录中未发现 PDF 文件：${cleaned}`
          : `No PDF files found in: ${cleaned}`;
      if (sc?.docs && state) state.docs = sc.docs;
      render();
    }
  } catch (err) {
    if (seq !== pageReqSeq) return;
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function loadStarterPack(): Promise<void> {
  const seq = ++pageReqSeq;
  try {
    statusToast = currentLang === "zh" ? "正在加载内置开箱示例手册（RM0440 / RM0090）..." : "Loading built-in starter manuals...";
    render();
    const res = await app.callServerTool({
      name: "app_load_starter_pack",
      arguments: { lang: currentLang },
    });
    if (seq !== pageReqSeq) return;
    if (res.isError) {
      const msg = res.content?.[0]?.type === "text" ? res.content[0].text : "Failed to load starter manuals";
      throw new Error(msg);
    }
    const sc = res.structuredContent as { viewer_state?: ViewerState; docs?: DocSummary[] } | undefined;
    statusToast = "";
    if (sc?.viewer_state) {
      applyPayload(sc);
    } else if (sc?.docs && state) {
      state.docs = sc.docs;
      render();
    } else {
      statusToast = currentLang === "zh" ? "未找到内置示例手册文件，请重新安装最新版 mcu-docs-mcp。" : "No built-in starter PDFs found.";
      render();
    }
  } catch (err) {
    if (seq !== pageReqSeq) return;
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function importPdfUrl(rawUrl: string): Promise<void> {
  const cleaned = rawUrl.trim();
  if (!cleaned) return;
  const seq = ++pageReqSeq;
  try {
    statusToast = currentLang === "zh" ? "正在在线下载并建立行级索引（大手册需 10~30 秒）..." : "Downloading & indexing PDF URL...";
    render();
    const res = await app.callServerTool({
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
    statusToast = "";
    if (sc?.viewer_state) applyPayload(sc);
    else render();
  } catch (err) {
    if (seq !== pageReqSeq) return;
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function rescanWorkspace(): Promise<void> {
  try {
    statusToast = t("rescanning");
    render();
    const res = await app.callServerTool({
      name: "app_rescan_workspace",
      arguments: { lang: currentLang },
    });
    const sc = res.structuredContent as
      | { rescan_result?: { indexed?: unknown[]; total_docs?: number }; docs?: DocSummary[] }
      | undefined;
    if (sc?.docs && state) {
      state.docs = sc.docs;
    }
    const added = sc?.rescan_result?.indexed?.length ?? 0;
    const total = sc?.rescan_result?.total_docs ?? state?.docs?.length ?? 0;
    statusToast =
      currentLang === "zh"
        ? `扫描完成：新增 ${added} 本，当前文档库共 ${total} 本手册`
        : `Rescan complete: +${added} new, ${total} manuals total`;
    render();
  } catch (err) {
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

async function deleteIndexedDoc(docId: string): Promise<void> {
  try {
    const res = await app.callServerTool({
      name: "app_delete_doc",
      arguments: { doc_id: docId, lang: currentLang },
    });
    invalidateClientDocCache(docId);
    const sc = res.structuredContent as { docs?: DocSummary[]; viewer_state?: ViewerState | null } | undefined;
    if (sc?.viewer_state) {
      applyPayload(sc);
    } else if (sc?.docs && state) {
      state.docs = sc.docs;
      render();
    }
  } catch (err) {
    statusToast = `${err instanceof Error ? err.message : String(err)}`;
    render();
  }
}

function render(): void {
  if (!state) {
    root.innerHTML = `
      <div class="shell">
        <div class="empty-state">
          <div>${escapeHtml(statusToast || t("waiting"))}</div>
          <div style="margin-top:12px;display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
            <input id="pdf-file-input" type="file" accept=".pdf,application/pdf" multiple hidden />
            <button id="btn-empty-starter" class="btn btn-primary">${currentLang === "zh" ? "加载开箱示例手册 (RM0440/RM0090)" : "Load Starter Manuals"}</button>
            <button id="btn-choose-pdf" class="btn">${escapeHtml(t("chooseFiles"))}</button>
          </div>
        </div>
        <div id="drop-overlay" class="drop-overlay ${dragDepth > 0 ? "visible" : ""}">
          <div class="drop-card">${escapeHtml(t("dropPrompt"))}</div>
        </div>
      </div>`;
    const fileInput = document.getElementById("pdf-file-input") as HTMLInputElement | null;
    document.getElementById("btn-empty-starter")?.addEventListener("click", () => {
      void loadStarterPack();
    });
    document.getElementById("btn-choose-pdf")?.addEventListener("click", () => fileInput?.click());
    fileInput?.addEventListener("change", () => {
      if (fileInput.files && fileInput.files.length > 0) {
        void uploadPdfFiles(fileInput.files);
        fileInput.value = "";
      }
    });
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

  const pageWidthPx = Math.round((BASE_PAGE_WIDTH * zoomPct) / 100);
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
              (h) => `<button class="hit-item" data-hit-doc="${escapeHtml(h.doc_id)}" data-hit-page="${h.page}" data-hit-line="${h.line_no}" data-hit-end="${h.line_end ?? h.line_no}">
                <div class="hit-cite">${escapeHtml(h.citation)}</div>
                <div class="hit-text">${escapeHtml(h.text)}</div>
              </button>`
            )
            .join("")}
        </div>`
      : state.query
        ? `<div class="search-results">
            <div class="sidebar-hdr">${escapeHtml(t("noHits"))}</div>
            <button id="btn-empty-import" class="btn btn-primary" style="width:100%;margin-top:4px">${escapeHtml(t("noHitImport"))}</button>
          </div>`
        : "";

  const importDrawerHtml = showImportPanel
    ? `<div class="import-drawer">
        <div class="import-row">
          <input id="pdf-file-input" type="file" accept=".pdf,application/pdf" multiple hidden />
          <button id="btn-choose-pdf" class="btn btn-primary">${escapeHtml(t("chooseFiles"))}</button>
          <form id="import-path-form" class="import-path-wrap">
            <input id="import-path-input" type="text" placeholder="${escapeHtml(t("pathPlaceholder"))}" />
            <button type="submit" class="btn">${escapeHtml(t("importPathBtn"))}</button>
          </form>
          <button id="btn-rescan" class="btn">${escapeHtml(t("rescanBtn"))}</button>
          <button id="btn-starter" class="btn">${currentLang === "zh" ? "加载示例手册" : "Starter Pack"}</button>
        </div>
        <div class="import-row" style="margin-top:6px">
          <form id="import-url-form" class="import-path-wrap" style="flex:1">
            <input id="import-url-input" type="url" placeholder="${currentLang === "zh" ? "粘贴官方 PDF 直链一键在线导入（如 ESP32 / RP2040 / W25Q128）" : "Paste direct PDF URL to download & index (e.g. ESP32 / RP2040)"}" />
            <button type="submit" class="btn">${currentLang === "zh" ? "URL 导入" : "Import URL"}</button>
          </form>
          <button type="button" class="btn" data-ext-url="https://www.stmcu.com.cn/Designresource/design_resource_detail">ST 中文</button>
          <button type="button" class="btn" data-ext-url="https://so.szlcsc.com/">立创查手册</button>
          <button type="button" class="btn" data-ext-url="https://documentation.espressif.com/zh/documentList?eol=false">ESP32</button>
          <button type="button" class="btn" data-ext-url="https://www.gigadevice.com.cn/technical-resource/mcu-resource-center">GD32</button>
          <button type="button" class="btn" data-ext-url="https://www.wch.cn/downloads/category/67.html">CH32V</button>
        </div>
        <div class="library-strip">
          <span class="library-label">${escapeHtml(t("libraryHdr"))} (${docs.length}):</span>
          ${docs
            .map(
              (d) => `<span class="doc-chip ${d.doc_id === state!.doc_id ? "active" : ""}">
                <button class="doc-chip-open" data-open-doc="${escapeHtml(d.doc_id)}" title="${escapeHtml(d.title)}">${escapeHtml(d.doc_id)} <em>(${d.page_count}p)</em></button>
                ${docs.length > 1 ? `<button class="doc-chip-del" data-del-doc="${escapeHtml(d.doc_id)}" title="${escapeHtml(t("removeDoc"))}">&times;</button>` : ""}
              </span>`
            )
            .join("")}
        </div>
      </div>`
    : "";

  const activeLine = selectedLine;
  const regionMeta = selectedRegion ? buildRegionCitation(selectedRegion) : null;
  const hasSelection = Boolean(activeLine || regionMeta);
  const activeCite = activeLine ? buildCitation(activeLine) : regionMeta ? regionMeta.cite : "";
  const activeSnippet = activeLine ? activeLine.text : regionMeta ? regionMeta.snippet : "";
  const footerText = statusToast
    ? statusToast
    : hasSelection
      ? `${activeCite} — ${activeSnippet}`
      : boxMode
        ? t("regionHint")
        : t("clickHint").replace("{n}", String(state.lines.length));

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
        <button id="btn-import" class="btn ${showImportPanel ? "btn-active" : ""}" title="${escapeHtml(t("importTitle"))}">${escapeHtml(t("importBtn"))}</button>
        <form id="search-form" class="search-wrap">
          <button type="button" id="btn-scope" class="btn scope-btn ${searchAllDocs ? "btn-active" : ""}" title="${escapeHtml(t("scopeTitle"))}">${escapeHtml(searchAllDocs ? t("scopeAll") : t("scopeDoc"))}</button>
          <input id="search-input" type="search" placeholder="${escapeHtml(t("searchPlaceholder"))}" value="${escapeHtml(state.query || "")}" />
          <button type="submit" class="btn">${escapeHtml(t("find"))}</button>
        </form>
        <button id="btn-prev" class="btn" ${state.page <= 1 ? "disabled" : ""} title="←">&lsaquo;</button>
        <span class="page-pill">${escapeHtml(pageText)}</span>
        <button id="btn-next" class="btn" ${state.page >= state.page_count ? "disabled" : ""} title="→">&rsaquo;</button>
        <button id="btn-ruler" class="btn ${showRuler ? "btn-active" : ""}">${escapeHtml(t("ruler"))}</button>
        <button id="btn-box" class="btn ${boxMode ? "btn-active" : ""}" title="${escapeHtml(t("regionHint"))}">${escapeHtml(t("region"))}</button>
        <button id="btn-lang" class="btn" title="Switch Chinese / English">${escapeHtml(t("langToggle"))}</button>
      </div>

      <div class="${bannerCls}">
        <span class="banner-badge">${escapeHtml(bannerTitle)}</span>
        <span class="banner-sub">${escapeHtml(bannerSub)}</span>
      </div>

      ${importDrawerHtml}

      <div class="workspace">
        <div class="viewport-stage">
          <div id="viewport" class="viewport">
            <div id="page-card" class="page-card" style="width:${pageWidthPx}px;height:${pageHeightPx}px;">
              <img id="page-img" src="${state.image_data_url}" alt="${escapeHtml(state.doc_id)} Page ${state.page}" draggable="false" />
              <svg id="overlay-svg" class="overlay-svg ${boxMode ? "box-mode" : ""}" viewBox="0 0 1000 ${(1000 * aspectRatio).toFixed(2)}" preserveAspectRatio="none">
                ${svgRects}
                ${selRect}
                ${regionRect}
                ${boxMode ? "" : lineBands}
                <rect id="draft-region" class="region-rect-draft" x="0" y="0" width="0" height="0" rx="2" style="display:none" />
              </svg>
            </div>
          </div>
          <div class="zoom-fab" title="${escapeHtml(t("zoomTip"))}">
            <button id="btn-zoom-out" class="btn btn-icon">&minus;</button>
            <button id="btn-zoom" class="btn btn-zoom-val">${zoomPct}%</button>
            <button id="btn-zoom-in" class="btn btn-icon">+</button>
            <button id="btn-zoom-fit" class="btn">${escapeHtml(t("fit"))}</button>
          </div>
        </div>

        <aside class="sidebar ${showSidebar ? "" : "hidden"}">
          ${hitsHtml}
          <div class="sidebar-hdr">${escapeHtml(t("chapters"))}</div>
          ${tocHtml || `<div style="padding:6px;opacity:.6">${escapeHtml(t("noToc"))}</div>`}
        </aside>
      </div>

      <div class="footer-bar">
        <span class="footer-cite" title="${escapeHtml(footerText)}">${escapeHtml(footerText)}</span>
        <div class="footer-actions">
          <button id="btn-copy" class="btn" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("copy"))}</button>
          ${canUpdateCtx ? `<button id="btn-attach" class="btn" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("attach"))}</button>` : ""}
          ${canMessage ? `<button id="btn-ask" class="btn btn-primary" ${hasSelection ? "" : "disabled"}>${escapeHtml(t("ask"))}</button>` : ""}
        </div>
      </div>

      <div id="drop-overlay" class="drop-overlay ${dragDepth > 0 ? "visible" : ""}">
        <div class="drop-card">${escapeHtml(t("dropPrompt"))}</div>
      </div>
    </div>
  `;

  document.getElementById("btn-toc")?.addEventListener("click", () => {
    showSidebar = !showSidebar;
    render();
  });

  document.getElementById("btn-import")?.addEventListener("click", () => {
    showImportPanel = !showImportPanel;
    render();
  });

  document.getElementById("btn-empty-import")?.addEventListener("click", () => {
    showImportPanel = true;
    render();
  });

  document.getElementById("btn-scope")?.addEventListener("click", () => {
    searchAllDocs = !searchAllDocs;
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

  document.getElementById("btn-zoom-out")?.addEventListener("click", () => applyZoomInPlace(zoomPct - 15));
  document.getElementById("btn-zoom-in")?.addEventListener("click", () => applyZoomInPlace(zoomPct + 15));
  document.getElementById("btn-zoom")?.addEventListener("click", () => applyZoomInPlace(100));
  document.getElementById("btn-zoom-fit")?.addEventListener("click", () => fitToViewportWidth());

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

  const fileInput = document.getElementById("pdf-file-input") as HTMLInputElement | null;
  document.getElementById("btn-choose-pdf")?.addEventListener("click", () => fileInput?.click());
  fileInput?.addEventListener("change", () => {
    if (fileInput.files && fileInput.files.length > 0) {
      void uploadPdfFiles(fileInput.files);
      fileInput.value = "";
    }
  });

  document.getElementById("import-path-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("import-path-input") as HTMLInputElement | null;
    if (inp && inp.value.trim()) {
      void importLocalPath(inp.value);
    }
  });

  document.getElementById("btn-rescan")?.addEventListener("click", () => {
    void rescanWorkspace();
  });

  document.getElementById("btn-starter")?.addEventListener("click", () => {
    void loadStarterPack();
  });

  document.getElementById("import-url-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("import-url-input") as HTMLInputElement | null;
    if (inp && inp.value.trim()) {
      void importPdfUrl(inp.value);
    }
  });

  root.querySelectorAll<HTMLButtonElement>("[data-ext-url]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const url = btn.dataset.extUrl || "";
      if (url) void openExternalUrl(url);
    });
  });

  root.querySelectorAll<HTMLButtonElement>("[data-open-doc]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const docId = btn.dataset.openDoc || "";
      if (docId) void loadPage(docId, 1, []);
    });
  });

  root.querySelectorAll<HTMLButtonElement>("[data-del-doc]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const docId = btn.dataset.delDoc || "";
      if (docId) void deleteIndexedDoc(docId);
    });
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
      const lnEnd = Number(btn.dataset.hitEnd || String(ln));
      const span: number[] = [];
      for (let i = ln; i <= Math.max(ln, lnEnd); i++) span.push(i);
      void loadPage(docId, pg, span);
    });
  });

  root.querySelectorAll<SVGRectElement>(".line-hit-band").forEach((rect) => {
    rect.addEventListener("click", () => {
      if (performance.now() - lastPanEndedAt < 160) return;
      const lnNo = Number(rect.dataset.line || "0");
      selectedRegion = null;
      selectedLine = state?.lines.find((l) => l.line_no === lnNo) ?? null;
      setTransientToast("", 0);
      render();
    });
  });

  syncViewportPanState();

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
        setTransientToast("", 0);
        render();
      }
    };
    overlaySvg.addEventListener("pointerup", finishDrag);
    overlaySvg.addEventListener("pointercancel", finishDrag);
  }

  document.getElementById("btn-copy")?.addEventListener("click", async () => {
    if (!hasSelection) return;
    const text = `${activeCite} ${activeSnippet}`.trim();
    const ok = await copyTextReliable(text);
    if (ok) {
      setTransientToast(`${t("copiedPrefix")} ${activeCite} — ${activeSnippet}`);
    } else {
      setTransientToast(
        currentLang === "zh"
          ? `当前环境禁止剪贴板写入，请手动选中复制：${text}`
          : `Clipboard blocked; select text manually: ${text}`,
        6000
      );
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
    setTransientToast(`${t("attachedPrefix")} ${activeCite} ${t("attachedSuffix")}`);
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

// Persistent drag-to-pan controller when zoomed in (bound once on root)
root.addEventListener("pointerdown", (e: PointerEvent) => {
  if (!state) return;
  const targetEl = e.target as HTMLElement | null;
  const vp = targetEl?.closest("#viewport") as HTMLElement | null;
  if (!vp) return;
  // Never hijack clicks on native viewport scrollbars
  const rect = vp.getBoundingClientRect();
  if (e.clientX >= rect.left + vp.clientWidth || e.clientY >= rect.top + vp.clientHeight) return;
  const isMiddle = e.button === 1;
  const isPrimaryPan = e.button === 0 && (!boxMode || spacePanHeld) && isViewportPannable(vp);
  if (!isMiddle && !isPrimaryPan) return;
  if (isMiddle) e.preventDefault();
  panSession = {
    vp,
    pointerId: e.pointerId,
    startX: e.clientX,
    startY: e.clientY,
    startScrollLeft: vp.scrollLeft,
    startScrollTop: vp.scrollTop,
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
      // Ignore pointer capture errors
    }
  }
  if (panSession.moved) {
    e.preventDefault();
    panSession.vp.scrollLeft = panSession.startScrollLeft - dx;
    panSession.vp.scrollTop = panSession.startScrollTop - dy;
  }
});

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
    lastPanEndedAt = performance.now();
  }
}

window.addEventListener("pointerup", endPanSession);
window.addEventListener("pointercancel", endPanSession);
window.addEventListener("resize", () => syncViewportPanState());
window.addEventListener("keyup", (e) => {
  if (e.code === "Space" && spacePanHeld) {
    spacePanHeld = false;
    syncViewportPanState();
  }
});

// Persistent Ctrl/Cmd + Wheel smooth cursor-anchored zoom listener (bound once on root)
root.addEventListener(
  "wheel",
  (e: WheelEvent) => {
    if (!state || !(e.ctrlKey || e.metaKey)) return;
    const targetEl = e.target as HTMLElement | null;
    if (!targetEl?.closest(".viewport")) return;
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

// Persistent drag-and-drop PDF import listeners (bound once on root)
function updateDropOverlay(): void {
  const el = document.getElementById("drop-overlay");
  if (el) el.classList.toggle("visible", dragDepth > 0);
}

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

// Global keyboard navigation + Ctrl/Cmd zoom shortcuts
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
  const tag = (document.activeElement?.tagName || "").toUpperCase();
  const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  if (e.key === "Escape") {
    if (inInput) {
      (document.activeElement as HTMLElement).blur();
    }
    if (selectedLine || selectedRegion || boxMode || showImportPanel) {
      selectedLine = null;
      selectedRegion = null;
      boxMode = false;
      showImportPanel = false;
      render();
    }
    return;
  }
  if (inInput || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.code === "Space" && !spacePanHeld) {
    spacePanHeld = true;
    syncViewportPanState();
    return;
  }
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

async function openExternalUrl(rawUrl: string): Promise<void> {
  const url = String(rawUrl || "").trim();
  if (!/^https?:\/\//i.test(url)) return;

  try {
    const res = await Promise.race([
      app.openLink({ url }),
      new Promise<{ isError: boolean }>((resolve) =>
        window.setTimeout(() => resolve({ isError: true }), 2500)
      ),
    ]);
    if (!res || !res.isError) {
      return;
    }
  } catch {
    // Fallback below if host does not implement ui/open-link
  }

  try {
    const win = window.open(url, "_blank", "noopener,noreferrer");
    if (win) return;
  } catch {
    // Blocked by sandboxed iframe
  }

  const copied = await copyTextReliable(url);
  setTransientToast(
    currentLang === "zh"
      ? copied
        ? `宿主禁止直接跳转，已复制链接到剪贴板：${url}`
        : `宿主禁止直接跳转，请手动访问：${url}`
      : copied
        ? `Host blocked direct navigation; link copied to clipboard: ${url}`
        : `Host blocked direct navigation; open manually: ${url}`,
    5000
  );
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

  // Give host-pushed tool results (e.g. DSH right-sidebar / VS Code / Antigravity
  // highlighted citation jump) a brief grace window before falling back to page 1.
  if (!state) {
    await new Promise((resolve) => window.setTimeout(resolve, 180));
  }

  if (!state) {
    try {
      const docsRes = await app.callServerTool({ name: "app_list_docs", arguments: {} });
      if (state) return;
      const data = docsRes.structuredContent as { docs?: DocSummary[] } | undefined;
      if (data?.docs && data.docs.length > 0 && !state) {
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
