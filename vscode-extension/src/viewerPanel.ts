import * as crypto from "crypto";
import * as vscode from "vscode";
import { McpStdioClient } from "./mcpClient";

const APP_URI = "ui://mcu-docs/viewer.html";
const ALLOWED_APP_TOOLS = new Set([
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
  "app_import_url",
]);

function isLightThemeKind(kind: vscode.ColorThemeKind): boolean {
  return kind === vscode.ColorThemeKind.Light || kind === vscode.ColorThemeKind.HighContrastLight;
}

/**
 * Manages the VS Code Webview panel hosting the exact SEP-1865 viewer.html bundle
 * with bidirectional JSON-RPC bridging to the live Python mcu-docs-mcp process.
 */
export class ManualViewerPanel {
  private static current: ManualViewerPanel | undefined;
  private readonly panel: vscode.WebviewPanel;
  private readonly disposables: vscode.Disposable[] = [];
  private ready = false;
  private queuedToolResult: Record<string, unknown> | null = null;

  private constructor(
    panel: vscode.WebviewPanel,
    private readonly client: McpStdioClient,
    private readonly locale: string,
    viewerHtml: string
  ) {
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
            params: { theme: mode },
          },
        });
      },
      null,
      this.disposables
    );

    this.panel.onDidDispose(() => this.dispose(), null, this.disposables);
  }

  public static async show(
    client: McpStdioClient,
    locale: string,
    initialResult?: Record<string, unknown>
  ): Promise<ManualViewerPanel> {
    if (ManualViewerPanel.current) {
      ManualViewerPanel.current.panel.reveal(vscode.ViewColumn.Beside, true);
      if (initialResult) {
        ManualViewerPanel.current.pushToolResult(initialResult);
      }
      return ManualViewerPanel.current;
    }

    const viewerHtml = await client.readResource(APP_URI);
    const panel = vscode.window.createWebviewPanel(
      "mcuDocsManualViewer",
      "MCU Manual Viewer",
      vscode.ViewColumn.Beside,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
      }
    );

    const instance = new ManualViewerPanel(panel, client, locale, viewerHtml);
    ManualViewerPanel.current = instance;
    if (initialResult) {
      instance.pushToolResult(initialResult);
    }
    return instance;
  }

  public pushToolResult(toolResult: Record<string, unknown>): void {
    if (!this.ready) {
      this.queuedToolResult = toolResult;
      return;
    }
    void this.panel.webview.postMessage({
      type: "to-frame",
      payload: {
        jsonrpc: "2.0",
        method: "ui/notifications/tool-result",
        params: toolResult,
      },
    });
  }

  private async handleWebviewMessage(msg: { type?: string; payload?: Record<string, unknown> }): Promise<void> {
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
            hostInfo: { name: "mcu-docs-vscode", version: "0.9.8" }, // x-release-please-version
            hostCapabilities: { message: {}, openLinks: {} },
            hostContext: {
              theme: isLight ? "light" : "dark",
              locale: this.locale,
            },
          },
        },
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
      const params = (rpc.params as { name?: string; arguments?: Record<string, unknown> } | undefined) ?? {};
      const toolName = String(params.name || "");
      if (!ALLOWED_APP_TOOLS.has(toolName)) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: {
            jsonrpc: "2.0",
            id,
            error: { code: -32601, message: `Tool '${toolName}' is not allowed from viewer webview.` },
          },
        });
        return;
      }
      try {
        const resp = await this.client.callTool(toolName, params.arguments ?? {});
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { ...resp, id },
        });
      } catch (err) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: {
            jsonrpc: "2.0",
            id,
            error: { code: -32603, message: err instanceof Error ? err.message : String(err) },
          },
        });
      }
      return;
    }

    if (method === "ui/message") {
      const params = (rpc.params as { content?: { text?: string } | Array<{ type?: string; text?: string }> } | undefined) ?? {};
      let prompt = "";
      if (Array.isArray(params.content)) {
        prompt = params.content
          .filter((b) => b && typeof b.text === "string")
          .map((b) => b.text as string)
          .join("\n")
          .trim();
      } else if (params.content && typeof params.content.text === "string") {
        prompt = params.content.text.trim();
      }
      if (prompt) {
        await vscode.env.clipboard.writeText(prompt);
        void vscode.window.showInformationMessage("MCU Docs citation prompt copied to clipboard for Chat.");
        try {
          await vscode.commands.executeCommand("workbench.action.chat.open", { query: prompt });
        } catch {
          // Chat command unavailable (e.g. VS Code without Copilot) — clipboard fallback already succeeded
        }
      }
      if (id !== undefined) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { jsonrpc: "2.0", id, result: {} },
        });
      }
      return;
    }

    if (method === "ui/open-link") {
      const params = (rpc.params as { url?: string } | undefined) ?? {};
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
      if (id !== undefined) {
        void this.panel.webview.postMessage({
          type: "to-frame",
          payload: { jsonrpc: "2.0", id, result: isError ? { isError: true } : {} },
        });
      }
      return;
    }

    if (id !== undefined) {
      void this.panel.webview.postMessage({
        type: "to-frame",
        payload: { jsonrpc: "2.0", id, result: {} },
      });
    }
  }

  private buildHostHtml(viewerHtml: string): string {
    const nonce = crypto.randomBytes(16).toString("hex");
    const escapedSrcdoc = viewerHtml
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;");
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

  private dispose(): void {
    ManualViewerPanel.current = undefined;
    this.panel.dispose();
    while (this.disposables.length > 0) {
      this.disposables.pop()?.dispose();
    }
  }
}
