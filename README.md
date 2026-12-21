# MCP Conformance Index

A public, daily-updated record of whether MCP servers actually work.

Every day, this project probes every remote server listed in the public MCP registry. It performs a protocol handshake, lists the tools, sends one deliberately invalid request, and records the result. It then publishes a dashboard, the raw dataset, and static JSON files that the dashboard reads.

**Status:** running. A scheduled GitHub Actions job probes the registry every day, commits the snapshot, and publishes the dashboard to GitHub Pages: https://0xquez.github.io/mcp-index/

The live dashboard always shows the latest snapshot. The counts in this README are not kept in sync by hand.

---

## What this project achieves

### 1. It answers "does this server work" before anyone builds on it

Today an engineer connects a server to an agent, and the agent fails in a strange way. The engineer loses an hour.

The index lists only servers it could verify end to end. Auth-gated entries are counted and excluded.

### 2. It prices the context tax of every server

An agent sends the full `tools/list` payload to the model on every turn. That payload is a recurring cost, and it varies by orders of magnitude across servers. The dashboard reports the median, p90, p99, and worst case for the verified set.

### 3. It creates a dataset that does not exist

No public record exists of MCP server health over time.

- The official MCP registry lists servers. It does not rate them.
- The official conformance tool is a library you run against your own server. It is not an index.
- The commercial monitoring options are closed and paid.

This project publishes the raw JSONL snapshots, so other people can fork the data and build their own tools.

### 4. Every metric has one job

| Metric | The question it answers | Why it matters |
|---|---|---|
| Reachability (gate) | Can I reach it today? | An unreached server gets no score |
| Error conformance | Does it fail correctly? | An undetectable failure burns agent turns |
| Parameter documentation | Can a model fill in the arguments? | Undocumented fields cause wrong tool calls |
| Safety annotations | Does it declare risk? | Agents need to know which tools destroy data |
| **Context tax** | **What does this server cost per turn?** | **Token cost recurs on every request** |
| Latency | Is it usable in an agent loop? | Slow tools break the user experience |

Every score has a raw input behind it. Anyone can check the arithmetic. That is the difference between a rating and a guess.

Context tax is reported, not scored. A large tool catalog can be legitimate. Charging it as a defect would be dishonest. The dashboard shows quality scores and context tax side by side in the server table.

---

## Who gets value

**Applied AI engineers.** Pick a server, check the score, skip a debugging session.

**MCP server authors.** Get a public scoreboard and a specific list of defects to fix.

**Agent framework and client maintainers.** Get a compatibility signal across many servers without testing each one by hand.

**Platform and enterprise teams.** Shortlist servers and show due diligence. "We only adopt servers with conformance above X" is a policy they can defend.

**Researchers and builders.** Get a free dataset and a citation.

---

## What this project does not do

This scope is deliberately narrow. Overselling would weaken the project.

- It does **not** judge the quality of a tool's output. A server can pass conformance and still return bad data.
- It does **not** test authenticated servers at all. In v1, servers that need a key to list tools or to call one are excluded from the dataset and counted separately.
- It does **not** replace evals. It measures the tool layer, not your prompt or your model.
- It is **not** a security audit. It reads public schemas only.

The honest claim: **is this server reachable, what does it cost per turn, and is it well described?**

That is a narrow claim. It is also a claim nobody else can make with data today.

---

## Scope (v1)

Version 1 publishes **only servers that were verified end to end**: the endpoint answered, the tool list was read, and the invalid-call test executed. Everything else is excluded from the dataset and from every number on the site.

The dashboard shows how many registry entries fall into each excluded bucket: needs a key to list tools, needs a key to call a tool, dead or unreachable, protocol error, and call test not possible.

A server behind auth is not a bad server. It is an unknown server. Scoring it would be dishonest, so v1 does not score it and does not list it. The excluded counts stay on the page so the reader knows the denominator.

## Results

The live dashboard at https://0xquez.github.io/mcp-index/ shows the latest snapshot: verified servers, excluded counts, documentation coverage, context tax percentiles, score grades, and how verified servers answer an invalid tool call. `data/dashboard.json` holds the same numbers.

### Two corrections this project made to its own work

**The 37% headline was false.** An early probe reported that 37% of servers answer an invalid call with a success code. The classifier had counted `401` responses and `result.isError` as failures. After the fix, undetectable successes measured **43 of 18,244 (0.2%)**.

**The score was flat.** The first weights handed every server 50 free points from components that never varied. Median score was 94.4 and told nobody anything. Rule v1.2.0 weights only the components that separate servers.

## Architecture

1. **Collector** (`collector/`) — a scheduled job. Reads the registry, probes each remote server, writes one JSONL record per server with raw evidence.
2. **Dataset** — daily gzipped JSONL snapshots plus a summary per day, committed to the repo under `data/snapshots/`. The record format is in [`docs/DATA.md`](docs/DATA.md).
3. **Scoring** (`collector/scoring.py`) — four weighted components (protocol conformance, schema quality, documentation, safety annotations), with reachability as a gate. Weights and raw inputs are public; see [`docs/SCORING.md`](docs/SCORING.md).
4. **Dashboard** (`app/`) — a static Next.js page with headline numbers, the context tax distribution, the error-handling breakdown, and a searchable, sortable table of verified servers.
5. **Static JSON** — the site publishes `data/servers.json` and `data/summary.json` next to the page, for anyone who wants the published numbers as JSON.

## Documentation

- [`docs/DATA.md`](docs/DATA.md) — snapshot record format.
- [`docs/SCORING.md`](docs/SCORING.md) — scoring rules, weights, and known limits.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — how to run the probe locally and how to change a rule.

## License

Code: MIT ([LICENSE](LICENSE)). Data: CC BY 4.0 ([DATA_LICENSE.md](DATA_LICENSE.md)).

## Deployment

The site is a static Next.js export, published to GitHub Pages at https://0xquez.github.io/mcp-index/.

- `.github/workflows/pages.yml` builds the export with `NEXT_PUBLIC_BASE_PATH=/mcp-index`, checks that every link and data file resolves under that path (`scripts/check-pages-export.mjs`), and deploys it with `actions/upload-pages-artifact` and `actions/deploy-pages`. It runs on every push to `main`.
- `.github/workflows/collect.yml` runs the daily probe, commits the snapshot, then calls `pages.yml`, because a push made with the default `GITHUB_TOKEN` does not start another workflow.
- Local builds leave `NEXT_PUBLIC_BASE_PATH` empty and serve from `/`.

```bash
npm ci
node scripts/check-pages-export.mjs   # builds for /mcp-index and checks it in headless Chrome
```
