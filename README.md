# MCP Conformance Index

## Executive summary

**The MCP Conformance Index tests every remote server listed in the official MCP registry, every day, and keeps the evidence.**

MCP servers give AI agents tools. When a server is down, answers an invalid call as if it succeeded, or ships tools with undocumented parameters, the agent fails in ways that are hard to debug. This project checks, for each server:

1. **Liveness.** Does the server answer the MCP handshake and return its tool list?
2. **Detectable failure.** When sent one call to a tool that does not exist, does it report an error the agent can detect, or does it answer as if the call succeeded?
3. **Tool description quality.** Do its tools document their parameters and declare whether they change or delete data?
4. **Per-turn token cost (context tax).** How many tokens does its tool catalog add to every model turn?

The probe never calls a real tool. Every server's raw responses are stored next to its result, so every score can be traced back to what the server actually said. The results are published as a static dashboard, a daily dataset, and JSON files.

**Live dashboard: https://0xquez.github.io/mcp-index/**

## At a glance

| | |
|---|---|
| Daily snapshots | 41, from 2026-11-09 to 2026-12-21 (no snapshot on 2026-12-02 or 2026-12-13) |
| Registry entries probed (2026-12-21) | 72,593, up from 40,600 on 2026-11-09 |
| Verified end to end | 34,941 (48.1%) |
| Excluded, counted by reason | 37,652, of which 25,764 (35.5% of the registry) need a key |
| Median context tax | 2,176 tokens per turn (p90 9,087) |
| Parameters documented | 89% |
| Invalid call answered with no error signal | 2,003 verified servers (5.7%), of which 1,954 (97.5%) come from one publisher, `io.usefulapi` |
| Median score | 89.5 (rule v1.2.0) |

These counts are from the 2026-12-21 snapshot. The live dashboard always shows the latest one, and `data/dashboard.json` holds the same numbers.

![MCP Conformance Index dashboard: coverage, headline numbers, context tax, error handling, and trends over time](docs/dashboard.png)

## How it works

```mermaid
flowchart LR
  R["Official MCP registry<br/>registry.modelcontextprotocol.io"] --> C["collector/run.py<br/>daily GitHub Actions job"]
  C --> P["collector/probe.py<br/>preflight, initialize, tools/list,<br/>invalid tools/call, unknown method"]
  P --> S["collector/publish.py<br/>compress, rescore if rules changed, prune"]
  S --> D[("data/snapshots/<br/>YYYY-MM-DD.jsonl.gz<br/>raw evidence per server")]
  D --> A["collector/aggregate.py<br/>+ collector/scoring.py"]
  A --> J["data/dashboard.json"]
  D --> B["scripts/build-data.mjs"]
  J --> B
  B --> W["Static dashboard on GitHub Pages<br/>servers.json, summary.json, history.json"]
```

1. **Collector** (`collector/`). A scheduled job reads the registry and probes each remote server: a TCP preflight, `initialize`, `notifications/initialized`, `tools/list`, one `tools/call` with a tool name that does not exist, and one request with a method that does not exist. It writes one JSONL record per server, with the raw responses as evidence.
2. **Dataset.** One gzipped JSONL snapshot plus a summary per day, committed under `data/snapshots/`. The record format is in [`docs/DATA.md`](docs/DATA.md).
3. **Scoring** (`collector/scoring.py`). Four weighted components (protocol conformance, documentation, safety annotations, schema quality), with reachability as a gate. Weights and raw inputs are public; see [`docs/SCORING.md`](docs/SCORING.md).
4. **Dashboard** (`app/`). A static Next.js page with coverage, headline numbers, the context tax distribution, the error-handling breakdown with its publisher concentration, trends over time across all snapshots, and a searchable, sortable table of verified servers.
5. **Static JSON.** The site publishes `data/servers.json`, `data/summary.json`, and `data/history.json` next to the page.

## How it compares

Other projects also list, test, or monitor MCP servers. The difference here is what is published and kept.

| | What it does | Open daily history | Raw responses stored per server |
|---|---|---|---|
| [Official MCP Registry](https://registry.modelcontextprotocol.io) | Lists servers and their metadata. Does not test them. | No | No |
| [Official conformance suite](https://github.com/modelcontextprotocol/conformance) | A test suite for checking one MCP implementation against the spec, run by whoever operates that implementation. | No | Not published as a dataset |
| [Glama](https://glama.ai/mcp) | A large directory that scans and scores servers and connectors, with a public API and a browser inspector. | Not published as downloadable daily snapshots | Not published as a dataset |
| [Smithery](https://smithery.ai) | A directory and hosting platform for MCP servers. | No | No |
| [AgentStatus](https://agentstatus.dev) | Outside-in monitoring that scores public MCP URLs on reach, tool success, speed, and spec behavior, including calling safe tools. | Scores summarize recent runs | Not published as a dataset |
| **MCP Conformance Index** | Probes every remote registry server daily for liveness, detectable failure, description quality, and context tax. | **Yes: 41 daily snapshots in this repo** | **Yes: every record keeps the raw response bodies** |

The comparison describes what each project publishes, as far as their public pages show. It is not a quality ranking.

## What the index measures

| Metric | The question it answers | Why it matters |
|---|---|---|
| Reachability (gate) | Can I reach it today? | An unreached server gets no score |
| Error conformance | Does it fail correctly? | An undetectable failure burns agent turns |
| Parameter documentation | Can a model fill in the arguments? | Undocumented fields cause wrong tool calls |
| Safety annotations | Does it declare risk? | Agents need to know which tools destroy data |
| **Context tax** | **What does this server cost per turn?** | **Token cost recurs on every request** |
| Latency | Is it usable in an agent loop? | Slow tools break the user experience |

Every score has a raw input behind it, so anyone can check the arithmetic.

## Design decisions and trade-offs

| Decision | Why | Trade-off accepted |
|---|---|---|
| **Never call a real tool.** The only call is to a tool name that does not exist. | Calling real tools on thousands of third-party servers would be intrusive, could cost money or change data, and is unsafe. | No signal about whether a tool's output is correct or useful. The index measures the tool layer, not answer quality. |
| **Auth-gated servers are excluded as unknown, not scored 0.** Servers that need a key to list tools or to call one are counted in `excluded_breakdown` and left out of every published number. | A server that correctly requires a key is not a bad server. Scoring it 0 would punish good security. | About 35% of registry entries (25,764 on 2026-12-21) are not rated, and the published set is not the whole registry. The coverage bar shows the denominator. |
| **Context tax is reported, not scored.** | A large tool catalog can be legitimate. Charging it as a defect would be dishonest. | The score does not reflect cost. The dashboard shows score and context tax side by side instead. |
| **Weights follow measured variance.** Rule v1.2.0 weights conformance 35, documentation 35, safety 25, and schema 5. Reachability is a gate. | The first weights gave every server 50 free points from components that never varied (standard deviation 0.00), and the median score was 94.4, which told nobody anything. | Weights reflect how much each component separates servers, not a judgment of absolute importance. Any change needs a new rule version. |
| **Keep raw evidence for every server, every day.** | Anyone can audit a classification or re-derive a mode after a rule change without re-probing (`publish.refine_mode`). | Storage cost. Snapshots are about 7–13 MB gzipped each, and git history from before the snapshot-immutability fix still holds rewritten copies of older snapshots. |
| **Static site on GitHub Pages.** The site is a Next.js static export that reads precomputed JSON. | No server to run or pay for, and the deployed numbers are exactly the committed data. | No query API and no per-server pages. The browser loads `servers.json` and filters it client-side. |
| **Tokens estimated as `bytes / 4`.** `est_tokens` is the UTF-8 size of the `tools/list` payload divided by 4. | It is tokenizer-independent, reproducible, and needs no model or API call. | It is an estimate. Real token counts vary by tokenizer and by language. |
| **History rebuilt from snapshots at site-build time.** `scripts/build-data.mjs` recomputes `history.json` from the raw snapshots. | No extra committed file and no workflow change, and the trend cannot drift from the stored records. | About 20 seconds of extra build time per deploy. |

## What the data shows

- **2026-11-16: one publisher changes the no-error rate.** Verified servers answering the invalid call with no error signal went from 44 to 1,046 in one day. 968 `io.usefulapi` servers that had required a key on the call the day before (`auth_on_call`) started answering with no error signal. Since then, `io.usefulapi` has accounted for about 96–98% of that count.
- **2026-11-18: a one-day outage of 2,352 servers.** 2,352 servers that answered on 2026-11-17 returned HTTP 404, almost all of them `io.github.sadri-dridi` servers on one host. Most were back and verified again on 2026-11-19, which is visible as the one-day dip in the verified-share and context-tax trends.
- **Registry growth.** Registry entries grew from 40,600 on 2026-11-09 to 72,593 on 2026-12-21, about 79% in six weeks. The verified share stayed near 45–48%.
- **Daily churn.** On a normal day, a few hundred servers already in the registry change between reachable and unreachable from one snapshot to the next: 223 to 678 per day outside the 2026-11-18 outage. A single snapshot is a point-in-time measurement, which is why the daily history matters.

## Self-corrections and lessons

**The 37% headline was false.** An early probe reported that 37% of servers answer an invalid call with a success code. The classifier had counted `401` responses and `result.isError` as silent failures. After the fix, undetectable successes measured **43 of 18,244 (0.2%)**.

**Text-only errors were split out after a manual audit.** The next version counted servers that put the error message in `result.content` without setting `isError` as silent. A manual read of 400 stored evidence bodies showed the error was there as plain text. That is a real but weaker defect, so `result_text_error` is now its own class and earns partial credit.

**The score was flat.** The first weights handed every server 50 free points from components that never varied. Median score was 94.4. Rule v1.2.0 weights only the components that separate servers.

The lesson: open the stored evidence before publishing any prevalence number.

## Scope and limits

- It does **not** judge the quality of a tool's output. A server can pass conformance and still return bad data.
- It does **not** test authenticated servers. Servers that need a key are excluded and counted separately.
- It does **not** replace evals. It measures the tool layer, not your prompt or your model.
- It is **not** a security audit. It reads public schemas only.

Version 1 publishes **only servers verified end to end**: the endpoint answered, the tool list was read, and the invalid-call test executed. Everything else is excluded from the dataset and from every number on the site, and the dashboard shows how many entries fall into each excluded bucket.

## Who gets value

**Applied AI engineers** can check a server before building on it. **MCP server authors** get a public score and specific defects to fix. **Agent framework and client maintainers** get a compatibility signal across many servers. **Platform teams** can set a policy such as "only adopt servers with conformance above X". **Researchers and builders** get a free daily dataset.

## Related project

[skill-atlas](https://github.com/0xQuez/skill-atlas) is a companion project. Where this index measures whether MCP servers behave correctly, skill-atlas asks which agent skills are actually useful, measuring them against outcomes rather than popularity.

## Documentation

- [`docs/DATA.md`](docs/DATA.md): snapshot record format.
- [`docs/SCORING.md`](docs/SCORING.md): scoring rules, weights, and known limits.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to run the probe locally and how to change a rule.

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
