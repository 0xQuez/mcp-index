// Check that the leaderboard filter can match a server by its description.
//
// The filter in app/leaderboard.tsx searches name, title, and description (d).
// This check fails if public/data/servers.json drops d, or if a query that only
// appears in descriptions returns no rows in the built page.
//
// Expects a completed `node scripts/check-pages-export.mjs` build (out/ under /mcp-index/).
// Usage: node scripts/check-description-search.mjs
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const BASE = "/mcp-index";
const OUT = path.resolve("out");
const problems = [];

const served = JSON.parse(fs.readFileSync("public/data/servers.json", "utf8")).servers;
const source = JSON.parse(fs.readFileSync("data/dashboard.json", "utf8")).servers;

// 1. Data presence: every server whose description survived into the aggregate keeps it.
const sourceWithDesc = source.filter((s) => (s.description || "").trim()).length;
const servedWithDesc = served.filter((s) => typeof s.d === "string" && s.d.trim()).length;
if (servedWithDesc < sourceWithDesc) {
  problems.push(
    `servers.json has descriptions for ${servedWithDesc} of ${sourceWithDesc} servers that have one; ` +
      "description search cannot work without d",
  );
}

// 2. Pick a deterministic query that appears only in descriptions, never in a name or title.
const nameText = (r) => `${r.n} ${r.t || ""}`.toLowerCase();
const matches = (q) =>
  served.filter((r) => r.sc !== null && (nameText(r).includes(q) || (r.d || "").toLowerCase().includes(q)));
let query = null;
const candidates = new Set();
for (const s of source) {
  for (const w of (s.description || "").toLowerCase().match(/[a-z]{6,}/g) || []) candidates.add(w);
}
for (const w of [...candidates].sort()) {
  const descOnly = source.filter(
    (s) => (s.description || "").slice(0, 180).toLowerCase().includes(w) &&
      !`${s.server} ${s.title || ""}`.toLowerCase().includes(w),
  ).length;
  const inAnyName = served.some((r) => nameText(r).includes(w));
  if (descOnly > 0 && !inAnyName) {
    query = w;
    break;
  }
}
if (!query) problems.push("no description-only query found in the dataset");

// 3. Browser: type the query into the filter and require rows.
if (query && fs.existsSync(path.join(OUT, "index.html"))) {
  const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".txt": "text/plain" };
  const server = http.createServer((req, res) => {
    const url = decodeURIComponent(req.url.split("?")[0]);
    if (!url.startsWith(BASE + "/")) return void res.writeHead(404).end();
    let file = path.join(OUT, url.slice(BASE.length));
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    if (!fs.existsSync(file)) return void res.writeHead(404).end();
    res.writeHead(200, { "content-type": types[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const chrome = ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find((p) => fs.existsSync(p));
  if (!chrome) {
    problems.push("no Chrome found for the description search check");
  } else {
    const { chromium } = await import("playwright-core");
    const browser = await chromium.launch({ executablePath: chrome, args: ["--no-sandbox"] });
    const page = await browser.newPage();
    await page.goto(`http://127.0.0.1:${server.address().port}${BASE}/`, { waitUntil: "networkidle", timeout: 120000 });
    await page.waitForSelector("table tbody tr", { timeout: 60000 });
    await page.fill("input[aria-label='Filter servers']", query);
    await page.waitForTimeout(1000);
    const shown = await page.locator("table tbody tr").count();
    const expected = matches(query).length;
    console.log(`description search '${query}': ${shown} rows shown, ${expected} rows match in servers.json`);
    if (shown === 0) problems.push(`description-only query '${query}' showed no rows`);
    await browser.close();
  }
  server.close();
} else if (query) {
  problems.push("out/index.html missing: run node scripts/check-pages-export.mjs first");
}

if (problems.length) {
  console.log("check-description-search: FAIL");
  for (const p of problems) console.log("  " + p);
  process.exit(1);
}
console.log(`check-description-search: OK (${servedWithDesc} servers carry a description)`);
