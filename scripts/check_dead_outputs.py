"""Fail if removed outputs, helpers, or clutter come back.

Checks:
  - scripts/build-data.mjs does not write servers-full.json, and nothing in app/,
    scripts/, or .github/ references it.
  - collector/aggregate.py does not build the unused "leaderboard" array.
  - collector/run.py does not compute the unused published_at field.
  - collector/scoring.py does not define probe_ok().
  - package.json has no "start" script (next start cannot serve a static export).
  - .gitignore has no duplicate entries and no stale *.jsonl.tmp entry
    (run.py writes *.part, which is already ignored).

Usage: python3 scripts/check_dead_outputs.py
"""

from __future__ import annotations

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def source_files():
    for base in ("app", "scripts", ".github"):
        for dirpath, _dirs, files in os.walk(os.path.join(ROOT, base)):
            for name in files:
                full = os.path.join(dirpath, name)
                yield os.path.relpath(full, ROOT)


def main():
    problems = []

    for rel in sorted(source_files()):
        if rel == "scripts/check_dead_outputs.py":
            continue
        if "servers-full" in read(rel):
            problems.append(f"{rel} references servers-full.json")

    if re.search(r'"leaderboard"|\bleaderboard\s*=', read("collector/aggregate.py")):
        problems.append("collector/aggregate.py still builds the unused leaderboard array")

    if "published_at" in read("collector/run.py"):
        problems.append("collector/run.py still computes the unused published_at field")

    if re.search(r"def probe_ok\(", read("collector/scoring.py")):
        problems.append("collector/scoring.py still defines the pointless probe_ok()")

    scripts = json.loads(read("package.json")).get("scripts", {})
    if "start" in scripts:
        problems.append(
            f'package.json still has a "start" script ({scripts["start"]!r}); next start cannot serve output: "export"'
        )

    entries = [
        ln.strip()
        for ln in read(".gitignore").splitlines()
        if ln.strip() and not ln.startswith("#")
    ]
    seen = set()
    for entry in entries:
        key = entry.rstrip("/")
        if key in seen:
            problems.append(f".gitignore lists {entry!r} more than once")
        seen.add(key)
    if "data/snapshots/*.jsonl.tmp" in entries:
        problems.append(".gitignore still has the stale data/snapshots/*.jsonl.tmp entry")
    if "*.part" not in entries:
        problems.append(".gitignore does not ignore *.part, which run.py writes while probing")

    if problems:
        print("check_dead_outputs: FAIL")
        for p in problems:
            print("  " + p)
        return 1
    print("check_dead_outputs: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
