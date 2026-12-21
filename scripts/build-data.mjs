// Split the aggregate into the files the site loads, and build the daily history.
// Runs before `next build`, so the deployed site is fully static.
// The aggregate is the single source of truth: no filtering happens here.

import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import zlib from "node:zlib";

const summaryPath = "data/dashboard.json";
if (!fs.existsSync(summaryPath)) {
  console.log("build-data: no data/dashboard.json, nothing to publish");
  process.exit(0);
}

const summary = JSON.parse(fs.readFileSync(summaryPath, "utf8"));
const servers = summary.servers || [];

// Compact keys for the browser. The table reads these exact names.
const compact = (r) => ({
  n: r.server,
  t: r.title || null,
  u: r.url,
  d: (r.description || "").slice(0, 180),
  o: "ok",
  sc: r.score,
  g: r.grade,
  tk: r.est_tokens,
  tl: r.tools || 0,
  pa: r.params || 0,
  pd: r.params_documented || 0,
  cf: r.conformance || null,
  la: r.latency_ms,
});

// servers.json keeps d: the leaderboard filter searches descriptions.
const rows = servers.map(compact);

fs.mkdirSync("public/data", { recursive: true });
fs.writeFileSync(
  "public/data/servers.json",
  JSON.stringify({ date: summary.date, count: rows.length, servers: rows }),
);
const { servers: _omit, ...summaryOnly } = summary;
fs.writeFileSync("public/data/summary.json", JSON.stringify(summaryOnly));

// ---- history.json: one row per daily snapshot, recomputed from the raw records. ----
//
// Definitions match collector/aggregate.py exactly, so the latest row equals the dashboard:
//   verified     outcome == "ok" and checks.call_testable
//   median tax   sorted tokens at index int(n * 0.5), the aggregate's percentile()
//   no error     verified servers whose invalid call came back as silent_success
// A publisher is the namespace before "/" in the registry name (io.usefulapi/x -> io.usefulapi).

const SNAPSHOTS = "data/snapshots";
const SNAPSHOT_NAME = /^(\d{4}-\d{2}-\d{2})\.jsonl(\.gz)?$/;

function percentile(values, q) {
  if (!values.length) return null;
  const ordered = [...values].sort((a, b) => a - b);
  return ordered[Math.min(ordered.length - 1, Math.floor(ordered.length * q))];
}

const share = (num, den) => (den ? Math.round((num / den) * 10000) / 10000 : null);

async function summarizeSnapshot(file, date) {
  const raw = fs.createReadStream(file);
  const input = file.endsWith(".gz") ? raw.pipe(zlib.createGunzip()) : raw;
  const lines = readline.createInterface({ input, crlfDelay: Infinity });
  let total = 0;
  let verified = 0;
  const tokens = [];
  const silentByPublisher = new Map();
  let silent = 0;
  for await (const line of lines) {
    if (!line.trim()) continue;
    let rec;
    try {
      rec = JSON.parse(line);
    } catch {
      continue; // same rule as aggregate.py: skip a torn line, never crash
    }
    total++;
    const checks = rec.checks || {};
    if (rec.outcome !== "ok" || !checks.call_testable) continue;
    verified++;
    if (rec.stats && "est_tokens" in rec.stats) tokens.push(rec.stats.est_tokens);
    if (checks.unknown_tool_mode === "silent_success") {
      silent++;
      const publisher = String(rec.server || "").split("/")[0];
      silentByPublisher.set(publisher, (silentByPublisher.get(publisher) || 0) + 1);
    }
  }
  // Ties break alphabetically so the output is stable.
  const top = [...silentByPublisher.entries()].sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]),
  )[0];
  return {
    date,
    registry_entries: total,
    verified,
    verified_share: share(verified, total),
    median_context_tax: percentile(tokens, 0.5),
    no_error: silent,
    no_error_share: share(silent, verified),
    top_no_error_publisher: top ? top[0] : null,
    top_no_error_publisher_count: top ? top[1] : 0,
    top_no_error_publisher_share: top ? share(top[1], silent) : null,
  };
}

async function buildHistory() {
  if (!fs.existsSync(SNAPSHOTS)) return null;
  const byDate = new Map();
  for (const name of fs.readdirSync(SNAPSHOTS).sort()) {
    const m = SNAPSHOT_NAME.exec(name);
    if (!m) continue;
    // Prefer the compressed copy if both exist.
    if (!byDate.has(m[1]) || name.endsWith(".gz")) byDate.set(m[1], path.join(SNAPSHOTS, name));
  }
  const days = await Promise.all(
    [...byDate.entries()].sort().map(([date, file]) => summarizeSnapshot(file, date)),
  );
  return { snapshots: days.length, days };
}

const history = await buildHistory();
if (history) {
  fs.writeFileSync("public/data/history.json", JSON.stringify(history));
}

console.log(
  `build-data: ${rows.length} verified servers for ${summary.date}, ` +
    `${summary.totals?.excluded ?? 0} excluded, ` +
    `history: ${history ? history.snapshots : 0} snapshots`,
);
