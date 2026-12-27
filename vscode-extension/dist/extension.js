var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
  // If the importer is in node compatibility mode or this is not an ESM
  // file that has been converted to a CommonJS file using a Babel-
  // compatible transform (i.e. "__esModule" has not been set), then set
  // "default" to the CommonJS "module.exports" for node compatibility.
  isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
  mod
));
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// vscode-extension/src/extension.ts
var extension_exports = {};
__export(extension_exports, {
  activate: () => activate,
  deactivate: () => deactivate
});
module.exports = __toCommonJS(extension_exports);
var fs2 = __toESM(require("fs"));
var path2 = __toESM(require("path"));
var vscode2 = __toESM(require("vscode"));

// vscode-extension/src/mcpClient.ts
var import_child_process = require("child_process");
var fs = __toESM(require("fs"));
var path = __toESM(require("path"));
var MAX_STDOUT_BUFFER_BYTES = 32 * 1024 * 1024;
var McpStdioClient = class {
  constructor(opts) {
    this.opts = opts;
  }
  proc = null;
  startingPromise = null;
  nextId = 1;
  buffer = "";
  initialized = false;
  pending = /* @__PURE__ */ new Map();
  buildEnv() {
    const env3 = { ...process.env, PYTHONUTF8: "1" };
    if (this.opts.language && this.opts.language !== "auto") {
      env3.MCU_DOCS_LANG = this.opts.language;
    }
    if (this.opts.extensionRoot) {
      const siblingSrc = path.resolve(this.opts.extensionRoot, "..", "src");
      if (fs.existsSync(path.join(siblingSrc, "mcu_docs_mcp", "mcp_server.py"))) {
        env3.PYTHONPATH = env3.PYTHONPATH ? `${siblingSrc}${path.delimiter}${env3.PYTHONPATH}` : siblingSrc;
      }
    }
    return env3;
  }
  rejectAllPending(err) {
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer);
      req.reject(err);
      this.pending.delete(id);
    }
  }
  async ensureStarted() {
    if (this.proc && !this.proc.killed && this.initialized) {
      return;
    }
    if (this.startingPromise) {
      return this.startingPromise;
    }
    this.startingPromise = (async () => {
      const args = ["-m", "mcu_docs_mcp.mcp_server"];
      if (this.opts.workspaceDir) {
        args.push("--workspace", this.opts.workspaceDir);
      }
      if (this.opts.docsDir) {
        args.push("--docs-dir", this.opts.docsDir);
      }
      if (this.opts.language && this.opts.language !== "auto") {
        args.push("--lang", this.opts.language);
      }
      const child = (0, import_child_process.spawn)(this.opts.pythonPath || "python", args, {
        env: this.buildEnv(),
        stdio: ["pipe", "pipe", "pipe"]
      });
      this.proc = child;
      this.buffer = "";
      this.initialized = false;
      child.on("error", (spawnErr) => {
        const err = new Error(`Failed to launch mcu-docs-mcp (${this.opts.pythonPath || "python"}): ${spawnErr.message}`);
        this.opts.onLog?.(`[spawn-error] ${err.message}`);
        this.rejectAllPending(err);
        if (this.proc === child) {
          this.proc = null;
          this.initialized = false;
        }
      });
      child.stdin.on("error", (stdinErr) => {
        const err = new Error(`mcu-docs-mcp stdin error: ${stdinErr.message}`);
        this.opts.onLog?.(`[stdin-error] ${err.message}`);
        this.rejectAllPending(err);
      });
      child.stdout.setEncoding("utf8");
      child.stdout.on("data", (chunk) => this.handleStdout(chunk));
      child.stderr.setEncoding("utf8");
      child.stderr.on("data", (chunk) => {
        this.opts.onLog?.(`[stderr] ${chunk.trimEnd()}`);
      });
      child.on("exit", (code, signal) => {
        this.opts.onLog?.(`[exit] mcu-docs-mcp exited (code=${code}, signal=${signal})`);
        const err = new Error(`mcu-docs-mcp process exited unexpectedly (code=${code})`);
        this.rejectAllPending(err);
        if (this.proc === child) {
          this.proc = null;
          this.initialized = false;
        }
      });
      const initResp = await this.sendRaw("initialize", { protocolVersion: "2025-03-26" }, 3e4);
      if (initResp.error) {
        throw new Error(`MCP initialize failed: ${initResp.error.message}`);
      }
      child.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");
      this.initialized = true;
    })().finally(() => {
      this.startingPromise = null;
    });
    return this.startingPromise;
  }
  handleStdout(chunk) {
    this.buffer += chunk;
    if (Buffer.byteLength(this.buffer, "utf8") > MAX_STDOUT_BUFFER_BYTES && !this.buffer.includes("\n")) {
      this.opts.onLog?.("[buffer-overflow] Dropping oversized stdout frame > 32 MiB");
      this.buffer = "";
      return;
    }
    let newlineIdx = this.buffer.indexOf("\n");
    while (newlineIdx !== -1) {
      const line = this.buffer.slice(0, newlineIdx).trim();
      this.buffer = this.buffer.slice(newlineIdx + 1);
      if (line) {
        try {
          const msg = JSON.parse(line);
          if (typeof msg.id === "number" && this.pending.has(msg.id)) {
            const req = this.pending.get(msg.id);
            clearTimeout(req.timer);
            this.pending.delete(msg.id);
            req.resolve(msg);
          }
        } catch (err) {
          this.opts.onLog?.(`[parse-error] ${String(err)}: ${line.slice(0, 120)}`);
        }
      }
      newlineIdx = this.buffer.indexOf("\n");
    }
  }
  sendRaw(method, params, timeoutMs = 9e4) {
    if (!this.proc || this.proc.killed) {
      return Promise.reject(new Error("mcu-docs-mcp backend process is not running."));
    }
    const id = this.nextId++;
    const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";
    return new Promise((resolve2, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`MCP request '${method}' timed out after ${timeoutMs}ms`));
      }, timeoutMs);
      this.pending.set(id, { resolve: resolve2, reject, timer });
      this.proc.stdin.write(payload, "utf8", (err) => {
        if (err) {
          clearTimeout(timer);
          this.pending.delete(id);
          reject(err);
        }
      });
    });
  }
  async callTool(name, args = {}, timeoutMs = 12e4) {
    await this.ensureStarted();
    return this.sendRaw("tools/call", { name, arguments: args }, timeoutMs);
  }
  async readResource(uri) {
    await this.ensureStarted();
    const resp = await this.sendRaw("resources/read", { uri }, 3e4);
    if (resp.error) {
      throw new Error(resp.error.message);
    }
    const contents = resp.result?.contents ?? [];
    if (!contents[0]?.text) {
      throw new Error(`Empty resource content for ${uri}`);
    }
    return contents[0].text;
  }
  dispose() {
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer);
      req.reject(new Error("Client disposed"));
      this.pending.delete(id);
    }
    if (this.proc && !this.proc.killed) {
      this.proc.kill();
    }
    this.proc = null;
    this.initialized = false;
  }
};

// vscode-extension/src/viewerPanel.ts
var crypto = __toESM(require("crypto"));
var vscode = __toESM(require("vscode"));
var APP_URI = "ui://mcu-docs/viewer.html";
var ALLOWED_APP_TOOLS = /* @__PURE__ */ new Set([
  "app_list_docs",
  "app_render_page",
  "app_search_in_doc",
  "app_import_pdf_chunk",
  "app_import_path",
  "app_rescan_workspace",
  "app_delete_doc",
  "app_copy_to_clipboard",
  "app_workspace_status",
  "app_manual_catalog",
  "app_load_starter_pack",
  "app_import_url"
]);
function isLightThemeKind(kind) {
  return kind === vscode.ColorThemeKind.Light || kind === vscode.ColorThemeKind.HighContrastLight;
}
var ManualViewerPanel = class _ManualViewerPanel {
  constructor(panel, client, locale, viewerHtml) {
    this.client = client;
    this.locale = locale;
    this.panel = panel;
    this.panel.webview.html = this.buildHostHtml(viewerHtml);
    this.panel.webview.onDidReceiveMessage(
      (msg) => void this.handleWebviewMessage(msg),
      null,
      this.disposables
    );
    vscode.window.onDidChangeActiveColorTheme(
      (theme) => {
        const mode = isLightThemeKind(theme.kind) ? "light" : "dark";
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: {
            jsonrpc: "2.0",
            method: "ui/notifications/host-context-changed",
            params: { theme: mode }
          }
        });
      },
      null,
      this.disposables
    );
    this.panel.onDidDispose(() => this.dispose(), null, this.disposables);
  }
  static current;
  panel;
  disposables = [];
  ready = false;
  queuedToolResult = null;
  static async show(client, locale, initialResult) {
    if (_ManualViewerPanel.current) {
      _ManualViewerPanel.current.panel.reveal(vscode.ViewColumn.Beside, true);
      if (initialResult) {
        _ManualViewerPanel.current.pushToolResult(initialResult);
      }
      return _ManualViewerPanel.current;
    }
    const viewerHtml = await client.readResource(APP_URI);
    const panel = vscode.window.createWebviewPanel(
      "mcuDocsManualViewer",
      "MCU Manual Viewer",
      vscode.ViewColumn.Beside,
      {
        enableScripts: true,
        retainContextWhenHidden: true
      }
    );
    const instance = new _ManualViewerPanel(panel, client, locale, viewerHtml);
    _ManualViewerPanel.current = instance;
    if (initialResult) {
      instance.pushToolResult(initialResult);
    }
    return instance;
  }
  pushToolResult(toolResult) {
    if (!this.ready) {
      this.queuedToolResult = toolResult;
      return;
    }
    void this.panel.webview.postMessage({
      type: "to-frame",
      payload: {
        jsonrpc: "2.0",
        method: "ui/notifications/tool-result",
        params: toolResult
      }
    });
  }
  async handleWebviewMessage(msg) {
    if (!msg || msg.type !== "from-frame" || !msg.payload) return;
    const rpc = msg.payload;
    const method = rpc.method;
    const id = rpc.id;
    if (method === "ui/initialize") {
      const isLight = isLightThemeKind(vscode.window.activeColorTheme.kind);
      void this.panel.webview.postMessage({
        type: "to-frame",
        payload: {
          jsonrpc: "2.0",
          id,
          result: {
            protocolVersion: "2026-01-26",
            hostInfo: { name: "mcu-docs-vscode", version: "0.9.8" },
            hostCapabilities: { message: {}, openLinks: {} },
            hostContext: {
              theme: isLight ? "light" : "dark",
              locale: this.locale
            }
          }
        }
      });
      return;
    }
    if (method === "ui/notifications/initialized") {
      this.ready = true;
      if (this.queuedToolResult) {
        const pending = this.queuedToolResult;
        this.queuedToolResult = null;
        this.pushToolResult(pending);
      }
      return;
    }
    if (method === "tools/call") {
      const params = rpc.params ?? {};
      const toolName = String(params.name || "");
      if (!ALLOWED_APP_TOOLS.has(toolName)) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: {
            jsonrpc: "2.0",
            id,
            error: { code: -32601, message: `Tool '${toolName}' is not allowed from viewer webview.` }
          }
        });
        return;
      }
      try {
        const resp = await this.client.callTool(toolName, params.arguments ?? {});
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { ...resp, id }
        });
      } catch (err) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: {
            jsonrpc: "2.0",
            id,
            error: { code: -32603, message: err instanceof Error ? err.message : String(err) }
          }
        });
      }
      return;
    }
    if (method === "ui/message") {
      const params = rpc.params ?? {};
      let prompt = "";
      if (Array.isArray(params.content)) {
        prompt = params.content.filter((b) => b && typeof b.text === "string").map((b) => b.text).join("\n").trim();
      } else if (params.content && typeof params.content.text === "string") {
        prompt = params.content.text.trim();
      }
      if (prompt) {
        await vscode.env.clipboard.writeText(prompt);
        void vscode.window.showInformationMessage("MCU Docs citation prompt copied to clipboard for Chat.");
        try {
          await vscode.commands.executeCommand("workbench.action.chat.open", { query: prompt });
        } catch {
        }
      }
      if (id !== void 0) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { jsonrpc: "2.0", id, result: {} }
        });
      }
      return;
    }
    if (method === "ui/open-link") {
      const params = rpc.params ?? {};
      const rawUrl = String(params.url || "").trim();
      let isError = true;
      try {
        const parsed = new URL(rawUrl);
        if (parsed.protocol === "http:" || parsed.protocol === "https:") {
          const opened = await vscode.env.openExternal(vscode.Uri.parse(rawUrl));
          isError = !opened;
        }
      } catch {
        isError = true;
      }
      if (id !== void 0) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { jsonrpc: "2.0", id, result: isError ? { isError: true } : {} }
        });
      }
      return;
    }
    if (id !== void 0) {
      void this.panel.webview.postMessage({
        type: "to-frame",
        payload: { jsonrpc: "2.0", id, result: {} }
      });
    }
  }
  buildHostHtml(viewerHtml) {
    const nonce = crypto.randomBytes(16).toString("hex");
    const escapedSrcdoc = viewerHtml.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src 'self' data: blob:; script-src 'nonce-${nonce}'; style-src 'unsafe-inline';" />
  <style>
    html, body { margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: var(--vscode-editor-background); }
    iframe { border: none; width: 100%; height: 100%; display: block; }
  </style>
</head>
<body>
  <iframe id="viewer-frame" srcdoc="${escapedSrcdoc}" sandbox="allow-scripts allow-forms allow-downloads" allow="clipboard-write"></iframe>
  <script nonce="${nonce}">
    (function () {
      const vscode = acquireVsCodeApi();
      const frame = document.getElementById("viewer-frame");

      window.addEventListener("message", (event) => {
        if (event.source === frame.contentWindow) {
          vscode.postMessage({ type: "from-frame", payload: event.data });
          return;
        }
        const msg = event.data;
        if (msg && msg.type === "to-frame" && frame.contentWindow) {
          frame.contentWindow.postMessage(msg.payload, "*");
        }
      });
    })();
  </script>
</body>
</html>`;
  }
  dispose() {
    _ManualViewerPanel.current = void 0;
    this.panel.dispose();
    while (this.disposables.length > 0) {
      this.disposables.pop()?.dispose();
    }
  }
};

// vscode-extension/src/extension.ts
function getWorkspaceDir() {
  return vscode2.workspace.workspaceFolders?.[0]?.uri.fsPath;
}
function resolveLocale(setting) {
  if (setting === "zh") return "zh-CN";
  if (setting === "en") return "en-US";
  return vscode2.env.language || "en-US";
}
function findIocLine(iocLines, finding) {
  const code = finding.code || "";
  const title = finding.title || "";
  const needles = [];
  if (code.includes("TIM")) needles.push("TIM1.DeadTime", "TIM8.DeadTime", "TIM1", "TIM8");
  else if (code.includes("CAN")) needles.push("CAN1.", "FDCAN1.", "APB1CLKDivider");
  else if (code.includes("HSE")) needles.push("RCC.HSE_VALUE", "HSE");
  else if (code.includes("SYSCLK")) needles.push("RCC.SYSCLKFreq_VALUE");
  else if (code.includes("APB1")) needles.push("RCC.APB1", "RCC.PCLK1");
  else if (code.includes("APB2")) needles.push("RCC.APB2", "RCC.PCLK2");
  else if (code.includes("I2C1")) needles.push("I2C1.");
  else if (code.includes("SPI1")) needles.push("SPI1.");
  else {
    const pinMatch = title.match(/\b(P[A-K]\d+)\b/);
    if (pinMatch) needles.push(`${pinMatch[1]}.`);
  }
  for (const needle of needles) {
    const idx = iocLines.findIndex((ln) => ln.includes(needle));
    if (idx >= 0) return idx;
  }
  return 0;
}
function activate(context) {
  const out = vscode2.window.createOutputChannel("MCU Docs & CubeMX Auditor");
  const diagnostics = vscode2.languages.createDiagnosticCollection("mcu-docs");
  context.subscriptions.push(out, diagnostics);
  const cfg = vscode2.workspace.getConfiguration("mcuDocs");
  const langSetting = cfg.get("language", "auto");
  const locale = resolveLocale(langSetting);
  const client = new McpStdioClient({
    pythonPath: cfg.get("pythonPath", "python"),
    workspaceDir: getWorkspaceDir(),
    docsDir: cfg.get("docsDir", "") || void 0,
    language: langSetting,
    extensionRoot: context.extensionPath,
    onLog: (line) => out.appendLine(line)
  });
  context.subscriptions.push({ dispose: () => client.dispose() });
  const statusBar = vscode2.window.createStatusBarItem(vscode2.StatusBarAlignment.Right, 100);
  statusBar.text = "$(book) MCU Docs";
  statusBar.tooltip = "Open Interactive MCU Manual Viewer";
  statusBar.command = "mcuDocs.openViewer";
  statusBar.show();
  context.subscriptions.push(statusBar);
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.openViewer", async () => {
      try {
        const resp = await client.callTool("open_manual_viewer", { lang: langSetting });
        await ManualViewerPanel.show(client, locale, resp.result);
      } catch (err) {
        void vscode2.window.showErrorMessage(`MCU Docs openViewer failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.searchManual", async () => {
      const query = await vscode2.window.showInputBox({
        prompt: "Search MCU Reference Manuals / Errata / Sensor Datasheets",
        placeHolder: "e.g. TIMx_BDTR DTG, \u6B7B\u533A\u65F6\u95F4, I2C1 BUSY, WHO_AM_I"
      });
      if (!query?.trim()) return;
      try {
        const resp = await client.callTool("search_manual", { query: query.trim(), limit: 12, lang: langSetting });
        await ManualViewerPanel.show(client, locale, resp.result);
      } catch (err) {
        void vscode2.window.showErrorMessage(`MCU Docs search failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.searchSelection", async () => {
      const editor = vscode2.window.activeTextEditor;
      if (!editor) return;
      const sel = editor.document.getText(editor.selection).trim();
      const wordRange = editor.document.getWordRangeAtPosition(editor.selection.active);
      const query = sel || (wordRange ? editor.document.getText(wordRange).trim() : "");
      if (!query) return;
      try {
        const resp = await client.callTool("lookup_register", { query, lang: langSetting });
        const sc = resp.result?.structuredContent ?? {};
        if (sc.viewer_state) {
          await ManualViewerPanel.show(client, locale, resp.result);
        } else {
          const searchResp = await client.callTool("search_manual", { query, limit: 8, lang: langSetting });
          await ManualViewerPanel.show(client, locale, searchResp.result);
        }
        out.appendLine(`[lookup_register] ${query}
${JSON.stringify(sc.registers ?? [], null, 2)}`);
      } catch (err) {
        void vscode2.window.showErrorMessage(`MCU Docs lookup failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.importManual", async (uri) => {
      let targetPath = uri?.fsPath;
      if (!targetPath) {
        const picked = await vscode2.window.showOpenDialog({
          canSelectFiles: true,
          canSelectFolders: true,
          canSelectMany: true,
          filters: { "PDF Manuals": ["pdf"] },
          openLabel: "Import PDF Manual(s) or Folder"
        });
        if (!picked || picked.length === 0) return;
        for (const item of picked) {
          await vscode2.window.withProgress(
            { location: vscode2.ProgressLocation.Notification, title: `Indexing ${path2.basename(item.fsPath)}...` },
            async () => {
              const res = await client.callTool("index_pdf_manual", { path: item.fsPath });
              const sc = res.result?.structuredContent ?? {};
              if (sc.primary_doc_id) {
                const openResp = await client.callTool("open_manual_viewer", {
                  doc_id: sc.primary_doc_id,
                  page: 1,
                  lang: langSetting
                });
                await ManualViewerPanel.show(client, locale, openResp.result);
              }
            }
          );
        }
        return;
      }
      try {
        const res = await client.callTool("index_pdf_manual", { path: targetPath });
        const sc = res.result?.structuredContent ?? {};
        if (sc.primary_doc_id) {
          const openResp = await client.callTool("open_manual_viewer", {
            doc_id: sc.primary_doc_id,
            page: 1,
            lang: langSetting
          });
          await ManualViewerPanel.show(client, locale, openResp.result);
        }
        void vscode2.window.showInformationMessage(`MCU Docs imported: ${path2.basename(targetPath)}`);
      } catch (err) {
        void vscode2.window.showErrorMessage(`Import failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.auditIoc", async (uri) => {
      let targetUri = uri;
      if (!targetUri) {
        const activePath = vscode2.window.activeTextEditor?.document.uri.fsPath || "";
        if (activePath.endsWith(".ioc") || activePath.endsWith(".uvprojx")) {
          targetUri = vscode2.window.activeTextEditor.document.uri;
        }
      }
      if (!targetUri) {
        const foundIoc = await vscode2.workspace.findFiles("**/*.ioc", "**/node_modules/**", 10);
        if (foundIoc.length > 0) {
          targetUri = foundIoc[0];
        } else {
          const foundUv = await vscode2.workspace.findFiles("**/*.uvprojx", "**/node_modules/**", 10);
          if (foundUv.length === 0) {
            void vscode2.window.showWarningMessage("No CubeMX .ioc or Keil .uvprojx file found in workspace.");
            return;
          }
          targetUri = foundUv[0];
        }
      }
      const targetPath = targetUri.fsPath;
      const isUv = targetPath.toLowerCase().endsWith(".uvprojx");
      const auditArgs = { lang: langSetting };
      if (isUv) {
        auditArgs.uvprojx_path = targetPath;
      } else {
        auditArgs.ioc_path = targetPath;
        const dir = path2.dirname(targetPath);
        const stem = path2.basename(targetPath, ".ioc");
        const exactUv = path2.join(dir, `${stem}.uvprojx`);
        if (fs2.existsSync(exactUv)) {
          auditArgs.uvprojx_path = exactUv;
        } else {
          const siblingUv = fs2.readdirSync(dir).find((f) => f.endsWith(".uvprojx"));
          if (siblingUv) auditArgs.uvprojx_path = path2.join(dir, siblingUv);
        }
      }
      try {
        const resp = await client.callTool("audit_project", auditArgs);
        const sc = resp.result?.structuredContent ?? {};
        const findings = sc.findings ?? [];
        const fileLines = fs2.readFileSync(targetPath, "utf8").split(/\r?\n/);
        const diags = findings.map((f) => {
          const lineIdx = isUv ? 0 : findIocLine(fileLines, f);
          const lineLen = Math.max(1, (fileLines[lineIdx] || "").length);
          const sev = f.severity === "CRITICAL" ? vscode2.DiagnosticSeverity.Error : f.severity === "HIGH" || f.severity === "WARN" ? vscode2.DiagnosticSeverity.Warning : vscode2.DiagnosticSeverity.Information;
          const cite = f.citation?.citation ? ` ${f.citation.citation}` : "";
          const d = new vscode2.Diagnostic(
            new vscode2.Range(lineIdx, 0, lineIdx, lineLen),
            `[${f.code}] ${f.title}${cite} \u2014 ${f.detail}`,
            sev
          );
          d.source = "mcu-docs-mcp";
          return d;
        });
        diagnostics.set(targetUri, diags);
        out.clear();
        out.appendLine(`=== MCU Hardware Audit: ${path2.basename(targetPath)} ===`);
        for (const f of findings) {
          out.appendLine(`[${f.severity}] ${f.title} ${f.citation?.citation || ""}`);
          out.appendLine(`  ${f.detail}`);
        }
        out.show(true);
        if (sc.viewer_state) {
          await ManualViewerPanel.show(client, locale, resp.result);
        }
      } catch (err) {
        void vscode2.window.showErrorMessage(`MCU Docs audit failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.analyzeProject", async (uri) => {
      let targetPath = uri?.fsPath;
      if (!targetPath) {
        const activePath = vscode2.window.activeTextEditor?.document.uri.fsPath || "";
        if (activePath.endsWith(".ioc") || activePath.endsWith(".uvprojx")) {
          targetPath = activePath;
        } else {
          targetPath = getWorkspaceDir();
        }
      }
      if (!targetPath) {
        void vscode2.window.showWarningMessage("Open a CubeMX .ioc, Keil .uvprojx, or workspace folder first.");
        return;
      }
      try {
        await vscode2.window.withProgress(
          { location: vscode2.ProgressLocation.Notification, title: `Analyzing ${path2.basename(targetPath)}...` },
          async () => {
            const resp = await client.callTool("analyze_project", {
              path: targetPath,
              lang: langSetting
            });
            const text = resp.result?.content?.[0]?.text || "";
            const sc = resp.result?.structuredContent ?? {};
            out.clear();
            out.appendLine(`=== MCU Panoramic Project Analysis: ${path2.basename(targetPath)} ===`);
            out.appendLine(text);
            out.show(true);
            if (sc.viewer_state) {
              await ManualViewerPanel.show(client, locale, resp.result);
            }
          }
        );
      } catch (err) {
        void vscode2.window.showErrorMessage(`MCU Docs analysis failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.decodeFault", async () => {
      const cfsr = await vscode2.window.showInputBox({
        prompt: "Enter SCB->CFSR hex value",
        value: "0x00008200"
      });
      if (!cfsr) return;
      const bfar = await vscode2.window.showInputBox({
        prompt: "Optional SCB->BFAR faulting address (leave empty if unused)",
        value: "0x40010044"
      });
      try {
        const resp = await client.callTool("decode_fault_registers", {
          cfsr: cfsr.trim(),
          bfar: bfar?.trim() || void 0,
          lang: langSetting
        });
        const text = resp.result?.content?.[0]?.text || "";
        out.clear();
        out.appendLine("=== Cortex-M HardFault Decoder ===");
        out.appendLine(text);
        out.show(true);
      } catch (err) {
        void vscode2.window.showErrorMessage(`Fault decode failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );
  context.subscriptions.push(
    vscode2.commands.registerCommand("mcuDocs.configureMcp", async () => {
      const ws = getWorkspaceDir();
      if (!ws) {
        void vscode2.window.showWarningMessage("Open a workspace folder first to write .vscode/mcp.json.");
        return;
      }
      const vscodeDir = path2.join(ws, ".vscode");
      const mcpPath = path2.join(vscodeDir, "mcp.json");
      let data = {};
      if (fs2.existsSync(mcpPath)) {
        try {
          data = JSON.parse(fs2.readFileSync(mcpPath, "utf8"));
        } catch {
          data = {};
        }
      }
      const servers = data.servers ?? {};
      servers.mcu_docs_mcp = {
        type: "stdio",
        command: cfg.get("pythonPath", "python"),
        args: ["-m", "mcu_docs_mcp.mcp_server", "--workspace", "${workspaceFolder}"],
        env: langSetting !== "auto" ? { MCU_DOCS_LANG: langSetting } : void 0
      };
      data.servers = servers;
      fs2.mkdirSync(vscodeDir, { recursive: true });
      fs2.writeFileSync(mcpPath, JSON.stringify(data, null, 2) + "\n", "utf8");
      const doc = await vscode2.workspace.openTextDocument(mcpPath);
      await vscode2.window.showTextDocument(doc);
      void vscode2.window.showInformationMessage("Configured .vscode/mcp.json for mcu-docs-mcp!");
    })
  );
}
function deactivate() {
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  activate,
  deactivate
});
