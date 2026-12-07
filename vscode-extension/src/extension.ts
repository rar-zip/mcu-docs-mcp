import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { McpStdioClient } from "./mcpClient";
import { ManualViewerPanel } from "./viewerPanel";

interface AuditFinding {
  severity: string;
  code: string;
  title: string;
  detail: string;
  citation?: { citation?: string } | null;
}

function getWorkspaceDir(): string | undefined {
  return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
}

function resolveLocale(setting: string): string {
  if (setting === "zh") return "zh-CN";
  if (setting === "en") return "en-US";
  return vscode.env.language || "en-US";
}

function findIocLine(iocLines: string[], finding: AuditFinding): number {
  const code = finding.code || "";
  const title = finding.title || "";
  const needles: string[] = [];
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

export function activate(context: vscode.ExtensionContext): void {
  const out = vscode.window.createOutputChannel("MCU Docs & CubeMX Auditor");
  const diagnostics = vscode.languages.createDiagnosticCollection("mcu-docs");
  context.subscriptions.push(out, diagnostics);

  const cfg = vscode.workspace.getConfiguration("mcuDocs");
  const langSetting = cfg.get<string>("language", "auto");
  const locale = resolveLocale(langSetting);

  const client = new McpStdioClient({
    pythonPath: cfg.get<string>("pythonPath", "python"),
    workspaceDir: getWorkspaceDir(),
    docsDir: cfg.get<string>("docsDir", "") || undefined,
    language: langSetting,
    extensionRoot: context.extensionPath,
    onLog: (line) => out.appendLine(line),
  });
  context.subscriptions.push({ dispose: () => client.dispose() });

  const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusBar.text = "$(book) MCU Docs";
  statusBar.tooltip = "Open Interactive MCU Manual Viewer";
  statusBar.command = "mcuDocs.openViewer";
  statusBar.show();
  context.subscriptions.push(statusBar);

  // 1. Open interactive manual viewer
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.openViewer", async () => {
      try {
        const resp = await client.callTool("open_manual_viewer", { lang: langSetting });
        await ManualViewerPanel.show(client, locale, resp.result);
      } catch (err) {
        void vscode.window.showErrorMessage(`MCU Docs openViewer failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 2. Search across all indexed manuals
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.searchManual", async () => {
      const query = await vscode.window.showInputBox({
        prompt: "Search MCU Reference Manuals / Errata / Sensor Datasheets",
        placeHolder: "e.g. TIMx_BDTR DTG, 死区时间, I2C1 BUSY, WHO_AM_I",
      });
      if (!query?.trim()) return;
      try {
        const resp = await client.callTool("search_manual", { query: query.trim(), limit: 12, lang: langSetting });
        await ManualViewerPanel.show(client, locale, resp.result);
      } catch (err) {
        void vscode.window.showErrorMessage(`MCU Docs search failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 3. Right-click selected symbol in C/H editor -> lookup register & jump viewer
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.searchSelection", async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) return;
      const sel = editor.document.getText(editor.selection).trim();
      const wordRange = editor.document.getWordRangeAtPosition(editor.selection.active);
      const query = sel || (wordRange ? editor.document.getText(wordRange).trim() : "");
      if (!query) return;
      try {
        const resp = await client.callTool("lookup_register", { query, lang: langSetting });
        const sc = (resp.result?.structuredContent as Record<string, unknown> | undefined) ?? {};
        if (sc.viewer_state) {
          await ManualViewerPanel.show(client, locale, resp.result);
        } else {
          const searchResp = await client.callTool("search_manual", { query, limit: 8, lang: langSetting });
          await ManualViewerPanel.show(client, locale, searchResp.result);
        }
        out.appendLine(`[lookup_register] ${query}\n${JSON.stringify(sc.registers ?? [], null, 2)}`);
      } catch (err) {
        void vscode.window.showErrorMessage(`MCU Docs lookup failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 4. Import local PDF file(s) or whole manuals directory
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.importManual", async (uri?: vscode.Uri) => {
      let targetPath = uri?.fsPath;
      if (!targetPath) {
        const picked = await vscode.window.showOpenDialog({
          canSelectFiles: true,
          canSelectFolders: true,
          canSelectMany: true,
          filters: { "PDF Manuals": ["pdf"] },
          openLabel: "Import PDF Manual(s) or Folder",
        });
        if (!picked || picked.length === 0) return;
        for (const item of picked) {
          await vscode.window.withProgress(
            { location: vscode.ProgressLocation.Notification, title: `Indexing ${path.basename(item.fsPath)}...` },
            async () => {
              const res = await client.callTool("index_pdf_manual", { path: item.fsPath });
              const sc = (res.result?.structuredContent as { primary_doc_id?: string } | undefined) ?? {};
              if (sc.primary_doc_id) {
                const openResp = await client.callTool("open_manual_viewer", {
                  doc_id: sc.primary_doc_id,
                  page: 1,
                  lang: langSetting,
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
        const sc = (res.result?.structuredContent as { primary_doc_id?: string } | undefined) ?? {};
        if (sc.primary_doc_id) {
          const openResp = await client.callTool("open_manual_viewer", {
            doc_id: sc.primary_doc_id,
            page: 1,
            lang: langSetting,
          });
          await ManualViewerPanel.show(client, locale, openResp.result);
        }
        void vscode.window.showInformationMessage(`MCU Docs imported: ${path.basename(targetPath)}`);
      } catch (err) {
        void vscode.window.showErrorMessage(`Import failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 5. Audit .ioc and/or Keil .uvprojx, populate VS Code Problems panel & open highlighted manual page
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.auditIoc", async (uri?: vscode.Uri) => {
      let targetUri = uri;
      if (!targetUri) {
        const activePath = vscode.window.activeTextEditor?.document.uri.fsPath || "";
        if (activePath.endsWith(".ioc") || activePath.endsWith(".uvprojx")) {
          targetUri = vscode.window.activeTextEditor!.document.uri;
        }
      }
      if (!targetUri) {
        const foundIoc = await vscode.workspace.findFiles("**/*.ioc", "**/node_modules/**", 10);
        if (foundIoc.length > 0) {
          targetUri = foundIoc[0];
        } else {
          const foundUv = await vscode.workspace.findFiles("**/*.uvprojx", "**/node_modules/**", 10);
          if (foundUv.length === 0) {
            void vscode.window.showWarningMessage("No CubeMX .ioc or Keil .uvprojx file found in workspace.");
            return;
          }
          targetUri = foundUv[0];
        }
      }

      const targetPath = targetUri.fsPath;
      const isUv = targetPath.toLowerCase().endsWith(".uvprojx");
      const auditArgs: Record<string, unknown> = { lang: langSetting };
      if (isUv) {
        auditArgs.uvprojx_path = targetPath;
      } else {
        auditArgs.ioc_path = targetPath;
        const dir = path.dirname(targetPath);
        const stem = path.basename(targetPath, ".ioc");
        const exactUv = path.join(dir, `${stem}.uvprojx`);
        if (fs.existsSync(exactUv)) {
          auditArgs.uvprojx_path = exactUv;
        } else {
          const siblingUv = fs.readdirSync(dir).find((f) => f.endsWith(".uvprojx"));
          if (siblingUv) auditArgs.uvprojx_path = path.join(dir, siblingUv);
        }
      }

      try {
        const resp = await client.callTool("audit_project", auditArgs);
        const sc = (resp.result?.structuredContent as { findings?: AuditFinding[]; viewer_state?: Record<string, unknown> } | undefined) ?? {};
        const findings = sc.findings ?? [];
        const fileLines = fs.readFileSync(targetPath, "utf8").split(/\r?\n/);

        const diags = findings.map((f) => {
          const lineIdx = isUv ? 0 : findIocLine(fileLines, f);
          const lineLen = Math.max(1, (fileLines[lineIdx] || "").length);
          const sev =
            f.severity === "CRITICAL"
              ? vscode.DiagnosticSeverity.Error
              : f.severity === "HIGH" || f.severity === "WARN"
                ? vscode.DiagnosticSeverity.Warning
                : vscode.DiagnosticSeverity.Information;
          const cite = f.citation?.citation ? ` ${f.citation.citation}` : "";
          const d = new vscode.Diagnostic(
            new vscode.Range(lineIdx, 0, lineIdx, lineLen),
            `[${f.code}] ${f.title}${cite} — ${f.detail}`,
            sev
          );
          d.source = "mcu-docs-mcp";
          return d;
        });
        diagnostics.set(targetUri, diags);

        out.clear();
        out.appendLine(`=== MCU Hardware Audit: ${path.basename(targetPath)} ===`);
        for (const f of findings) {
          out.appendLine(`[${f.severity}] ${f.title} ${f.citation?.citation || ""}`);
          out.appendLine(`  ${f.detail}`);
        }
        out.show(true);

        if (sc.viewer_state) {
          await ManualViewerPanel.show(client, locale, resp.result);
        }
      } catch (err) {
        void vscode.window.showErrorMessage(`MCU Docs audit failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 5b. Panoramic project analysis (.ioc / .uvprojx / workspace folder)
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.analyzeProject", async (uri?: vscode.Uri) => {
      let targetPath = uri?.fsPath;
      if (!targetPath) {
        const activePath = vscode.window.activeTextEditor?.document.uri.fsPath || "";
        if (activePath.endsWith(".ioc") || activePath.endsWith(".uvprojx")) {
          targetPath = activePath;
        } else {
          targetPath = getWorkspaceDir();
        }
      }
      if (!targetPath) {
        void vscode.window.showWarningMessage("Open a CubeMX .ioc, Keil .uvprojx, or workspace folder first.");
        return;
      }

      try {
        await vscode.window.withProgress(
          { location: vscode.ProgressLocation.Notification, title: `Analyzing ${path.basename(targetPath)}...` },
          async () => {
            const resp = await client.callTool("analyze_project", {
              path: targetPath,
              lang: langSetting,
            });
            const text = (resp.result?.content as Array<{ text?: string }> | undefined)?.[0]?.text || "";
            const sc = (resp.result?.structuredContent as { viewer_state?: Record<string, unknown> } | undefined) ?? {};
            out.clear();
            out.appendLine(`=== MCU Panoramic Project Analysis: ${path.basename(targetPath)} ===`);
            out.appendLine(text);
            out.show(true);
            if (sc.viewer_state) {
              await ManualViewerPanel.show(client, locale, resp.result);
            }
          }
        );
      } catch (err) {
        void vscode.window.showErrorMessage(`MCU Docs analysis failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 6. Decode Cortex-M HardFault registers
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.decodeFault", async () => {
      const cfsr = await vscode.window.showInputBox({
        prompt: "Enter SCB->CFSR hex value",
        value: "0x00008200",
      });
      if (!cfsr) return;
      const bfar = await vscode.window.showInputBox({
        prompt: "Optional SCB->BFAR faulting address (leave empty if unused)",
        value: "0x40010044",
      });
      try {
        const resp = await client.callTool("decode_fault_registers", {
          cfsr: cfsr.trim(),
          bfar: bfar?.trim() || undefined,
          lang: langSetting,
        });
        const text = (resp.result?.content as Array<{ text?: string }> | undefined)?.[0]?.text || "";
        out.clear();
        out.appendLine("=== Cortex-M HardFault Decoder ===");
        out.appendLine(text);
        out.show(true);
      } catch (err) {
        void vscode.window.showErrorMessage(`Fault decode failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    })
  );

  // 7. Write native VS Code .vscode/mcp.json for Copilot Agent Mode
  context.subscriptions.push(
    vscode.commands.registerCommand("mcuDocs.configureMcp", async () => {
      const ws = getWorkspaceDir();
      if (!ws) {
        void vscode.window.showWarningMessage("Open a workspace folder first to write .vscode/mcp.json.");
        return;
      }
      const vscodeDir = path.join(ws, ".vscode");
      const mcpPath = path.join(vscodeDir, "mcp.json");
      let data: Record<string, unknown> = {};
      if (fs.existsSync(mcpPath)) {
        try {
          data = JSON.parse(fs.readFileSync(mcpPath, "utf8")) as Record<string, unknown>;
        } catch {
          data = {};
        }
      }
      const servers = (data.servers as Record<string, unknown> | undefined) ?? {};
      servers.mcu_docs_mcp = {
        type: "stdio",
        command: cfg.get<string>("pythonPath", "python"),
        args: ["-m", "mcu_docs_mcp.mcp_server", "--workspace", "${workspaceFolder}"],
        env: langSetting !== "auto" ? { MCU_DOCS_LANG: langSetting } : undefined,
      };
      data.servers = servers;
      fs.mkdirSync(vscodeDir, { recursive: true });
      fs.writeFileSync(mcpPath, JSON.stringify(data, null, 2) + "\n", "utf8");
      const doc = await vscode.workspace.openTextDocument(mcpPath);
      await vscode.window.showTextDocument(doc);
      void vscode.window.showInformationMessage("Configured .vscode/mcp.json for mcu-docs-mcp!");
    })
  );
}

export function deactivate(): void {
  // Subscriptions cleaned up automatically by VS Code
}
