// Check that the static export works as a GitHub Pages project site under /mcp-index/.
//
// 1. Builds with NEXT_PUBLIC_BASE_PATH=/mcp-index.
// 2. Serves `out/` mounted at /mcp-index/ (the rest of the host returns 404, like Pages).
// 3. Loads the page in headless Chrome and fails on any failed request, HTTP error or console error.
// 4. Checks every local src/href in the exported HTML resolves under /mcp-index/, and that the
//    data files the page fetches (servers.json, summary.json) exist there.
//
// Usage: node scripts/check-pages-export.mjs [--skip-build]
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const BASE = "/mcp-index";
const OUT = path.resolve("out");
const problems = [];

if (!process.argv.includes("--skip-build")) {
  fs.rmSync(OUT, { recursive: true, force: true });
  const b = spawnSync("npm", ["run", "build"], {
    stdio: "inherit",
    env: { ...process.env, NEXT_PUBLIC_BASE_PATH: BASE },
  });
  if (b.status !== 0) {
    console.log("check-pages-export: FAIL (build failed)");
    process.exit(1);
  }
}

const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".txt": "text/plain", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png" };
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  if (url !== BASE && !url.startsWith(BASE + "/")) {
    res.writeHead(404).end("outside base path");
    return;
  }
  let rel = url.slice(BASE.length) || "/";
  let file = path.join(OUT, rel);
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
  if (!fs.existsSync(file)) {
    res.writeHead(404).end("not found");
    return;
  }
  res.writeHead(200, { "content-type": types[path.extname(file)] || "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const port = server.address().port;
const origin = `http://127.0.0.1:${port}`;

// Static link check over the exported HTML.
function htmlFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? htmlFiles(p) : p.endsWith(".html") ? [p] : [];
  });
}
if (!fs.existsSync(path.join(OUT, "index.html"))) problems.push("out/index.html missing: build did not export");
let checked = 0;
for (const f of fs.existsSync(OUT) ? htmlFiles(OUT) : []) {
  const html = fs.readFileSync(f, "utf8");
  for (const m of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
    const u = m[1];
    if (/^(https?:|mailto:|#|data:)/.test(u)) continue;
    checked++;
    if (!u.startsWith(BASE + "/")) {
      problems.push(`${path.relative(OUT, f)}: ${u} is not under ${BASE}/`);
      continue;
    }
    let target = path.join(OUT, u.slice(BASE.length).split("#")[0]);
    if (fs.existsSync(target) && fs.statSync(target).isDirectory()) target = path.join(target, "index.html");
    if (!fs.existsSync(target)) problems.push(`${path.relative(OUT, f)}: ${u} does not exist in out/`);
  }
}
for (const d of ["servers.json", "summary.json"]) {
  const r = await fetch(`${origin}${BASE}/data/${d}`);
  if (!r.ok) problems.push(`${BASE}/data/${d} -> HTTP ${r.status}`);
}
if (!fs.existsSync(path.join(OUT, ".nojekyll"))) problems.push("out/.nojekyll missing: GitHub Pages would not serve _next/");

// Browser check: the page must load its scripts and its data from under the base path.
const chrome = ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find((p) => fs.existsSync(p));
if (!chrome) {
  problems.push("no Chrome found for the browser check");
} else {
  const { chromium } = await import("playwright-core");
  const browser = await chromium.launch({ executablePath: chrome, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  const bad = [];
  page.on("response", (r) => { if (r.status() >= 400) bad.push(`HTTP ${r.status()} ${r.url()}`); });
  page.on("requestfailed", (r) => bad.push(`failed ${r.url()}`));
  page.on("pageerror", (e) => bad.push(`pageerror ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") // Browsers request /favicon.ico from the host root on their own; Pages has no icon there either.
      if ((m.location()?.url ?? "").endsWith("/favicon.ico")) return;
      bad.push(`console ${m.text()} ${m.location()?.url ?? ""}`); });
  let dataLoaded = false;
  page.on("response", (r) => { if (r.url().endsWith(`${BASE}/data/servers.json`) && r.ok()) dataLoaded = true; });
  await page.goto(`${origin}${BASE}/`, { waitUntil: "networkidle", timeout: 120000 });
  await page.waitForTimeout(2000);
  const rows = await page.locator("table tbody tr").count();
  if (!dataLoaded) bad.push(`the page never loaded ${BASE}/data/servers.json`);
  if (rows === 0) bad.push("the leaderboard rendered no rows");
  console.log(`browser: ${rows} leaderboard rows, data loaded: ${dataLoaded}`);
  problems.push(...bad);
  await browser.close();
}
server.close();

if (!problems.length) {
  const d = spawnSync(process.execPath, ["scripts/check-description-search.mjs"], { stdio: "inherit" });
  if (d.status !== 0) problems.push("description search check failed");
}

if (problems.length) {
  console.log("check-pages-export: FAIL");
  for (const p of [...new Set(problems)]) console.log("  " + p);
  process.exit(1);
}
console.log(`check-pages-export: OK (${checked} local links resolve under ${BASE}/)`);
