import esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const outHtmlPath = path.resolve(__dirname, "../src/mcu_docs_mcp/static/viewer.html");
fs.mkdirSync(path.dirname(outHtmlPath), { recursive: true });

const jsResult = await esbuild.build({
  entryPoints: [path.resolve(__dirname, "src/viewer.ts")],
  bundle: true,
  minify: true,
  format: "iife",
  platform: "browser",
  target: ["es2020"],
  write: false,
});

const cssText = fs.readFileSync(path.resolve(__dirname, "src/styles.css"), "utf8");
const jsText = jsResult.outputFiles[0].text;

// Escape </script> inside bundled JS just in case
const safeJs = jsText.replace(/<\/script>/gi, "<\\/script>");

const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MCU Manual Viewer</title>
  <style>${cssText}</style>
</head>
<body>
  <div id="app"></div>
  <script>${safeJs}</script>
</body>
</html>
`;

fs.writeFileSync(outHtmlPath, html, "utf8");
console.log(`Built single-file MCP App viewer (${Buffer.byteLength(html, "utf8")} bytes) -> ${outHtmlPath}`);
