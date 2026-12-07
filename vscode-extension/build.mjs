import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
let esbuild;
try {
  esbuild = require("esbuild");
} catch {
  esbuild = require(path.resolve(__dirname, "..", "ui", "node_modules", "esbuild"));
}

const outFile = path.resolve(__dirname, "dist", "extension.js");
fs.mkdirSync(path.dirname(outFile), { recursive: true });

await esbuild.build({
  entryPoints: [path.resolve(__dirname, "src", "extension.ts")],
  bundle: true,
  platform: "node",
  format: "cjs",
  target: "node18",
  external: ["vscode"],
  outfile: outFile,
  sourcemap: false,
  minify: false,
});

const size = fs.statSync(outFile).size;
console.log(`Built VS Code extension bundle (${size} bytes) -> ${outFile}`);
