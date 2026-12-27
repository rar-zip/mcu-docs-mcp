import { ChildProcessWithoutNullStreams, spawn } from "child_process";
import * as fs from "fs";
import * as path from "path";

export interface JsonRpcResponse {
  jsonrpc: "2.0";
  id?: number | string | null;
  result?: Record<string, unknown>;
  error?: { code: number; message: string };
}

interface PendingRequest {
  resolve: (res: JsonRpcResponse) => void;
  reject: (err: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

export interface McpClientOptions {
  pythonPath: string;
  workspaceDir?: string;
  docsDir?: string;
  language?: string;
  extensionRoot?: string;
  onLog?: (line: string) => void;
}

/**
 * Line-delimited JSON-RPC 2.0 stdio client for the local mcu-docs-mcp Python backend.
 * Handles partial pipe chunks, request timeouts, clean restarts, and zero external dependencies.
 */
const MAX_STDOUT_BUFFER_BYTES = 32 * 1024 * 1024;

export class McpStdioClient {
  private proc: ChildProcessWithoutNullStreams | null = null;
  private startingPromise: Promise<void> | null = null;
  private nextId = 1;
  private buffer = "";
  private initialized = false;
  private readonly pending = new Map<number, PendingRequest>();

  constructor(private readonly opts: McpClientOptions) {}

  private buildEnv(): NodeJS.ProcessEnv {
    const env: NodeJS.ProcessEnv = { ...process.env, PYTHONUTF8: "1" };
    if (this.opts.language && this.opts.language !== "auto") {
      env.MCU_DOCS_LANG = this.opts.language;
    }
    // Auto-detect sibling repo src/ during local development before pip install
    if (this.opts.extensionRoot) {
      const siblingSrc = path.resolve(this.opts.extensionRoot, "..", "src");
      if (fs.existsSync(path.join(siblingSrc, "mcu_docs_mcp", "mcp_server.py"))) {
        env.PYTHONPATH = env.PYTHONPATH
          ? `${siblingSrc}${path.delimiter}${env.PYTHONPATH}`
          : siblingSrc;
      }
    }
    return env;
  }

  private rejectAllPending(err: Error): void {
    for (const [id, req] of this.pending.entries()) {
      clearTimeout(req.timer);
      req.reject(err);
      this.pending.delete(id);
    }
  }

  private async ensureStarted(): Promise<void> {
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

      const child = spawn(this.opts.pythonPath || "python", args, {
        env: this.buildEnv(),
        stdio: ["pipe", "pipe", "pipe"],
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
      child.stdout.on("data", (chunk: string) => this.handleStdout(chunk));

      child.stderr.setEncoding("utf8");
      child.stderr.on("data", (chunk: string) => {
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

      const initResp = await this.sendRaw("initialize", { protocolVersion: "2025-03-26" }, 30_000);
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

  private handleStdout(chunk: string): void {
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
          const msg = JSON.parse(line) as JsonRpcResponse;
          if (typeof msg.id === "number" && this.pending.has(msg.id)) {
            const req = this.pending.get(msg.id)!;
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

  private sendRaw(
    method: string,
    params: Record<string, unknown>,
    timeoutMs = 90_000
  ): Promise<JsonRpcResponse> {
    if (!this.proc || this.proc.killed) {
      return Promise.reject(new Error("mcu-docs-mcp backend process is not running."));
    }
    const id = this.nextId++;
    const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";

    return new Promise<JsonRpcResponse>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`MCP request '${method}' timed out after ${timeoutMs}ms`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      this.proc!.stdin.write(payload, "utf8", (err) => {
        if (err) {
          clearTimeout(timer);
          this.pending.delete(id);
          reject(err);
        }
      });
    });
  }

  public async callTool(
    name: string,
    args: Record<string, unknown> = {},
    timeoutMs = 120_000
  ): Promise<JsonRpcResponse> {
    await this.ensureStarted();
    return this.sendRaw("tools/call", { name, arguments: args }, timeoutMs);
  }

  public async readResource(uri: string): Promise<string> {
    await this.ensureStarted();
    const resp = await this.sendRaw("resources/read", { uri }, 30_000);
    if (resp.error) {
      throw new Error(resp.error.message);
    }
    const contents = (resp.result?.contents as Array<{ text?: string }> | undefined) ?? [];
    if (!contents[0]?.text) {
      throw new Error(`Empty resource content for ${uri}`);
    }
    return contents[0].text;
  }

  public dispose(): void {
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
}
