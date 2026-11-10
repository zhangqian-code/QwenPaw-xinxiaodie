// Vite preserves the source HTML filename for multi-page builds. Tauri expects
// the bundled frontend directory to contain index.html, so rename the small
// desktop bootstrap page after the Vite build.
//
// The desktop app ships its own frontend build (`dist-tauri`, referenced by
// tauri.conf.json `frontendDist`), separate from the web console (`dist`).
// Brand strings and brand images must be applied HERE too: branding only the
// console build leaves the desktop window — header logo and chat copy — on the
// upstream branding, which is invisible until someone opens the app.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(scriptDir, "../..");
const distDir = path.join(repoRoot, "console", "dist-tauri");
const source = path.join(distDir, "tauri.html");
const target = path.join(distDir, "index.html");

if (!fs.existsSync(source)) {
  throw new Error(`Tauri bootstrap HTML not found: ${source}`);
}

if (fs.existsSync(target)) {
  fs.rmSync(target);
}

fs.renameSync(source, target);

execFileSync("bash", [path.join(scriptDir, "apply_brand.sh"), distDir], {
  stdio: "inherit",
});

console.log(`Wrote branded Tauri bootstrap ${target}`);
