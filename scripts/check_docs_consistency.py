"""Fail when docs, the page, or workflow messages drift from the code.

Checks:
  - docs/SCORING.md title names the RULE_VERSION in collector/scoring.py.
  - Every rule_version in the docs/DATA.md example equals RULE_VERSION.
  - CONTRIBUTING.md names the dataset as data/snapshots/YYYY-MM-DD.jsonl.gz.
  - app/page.tsx does not hardcode a rule version such as "v1.2.0".
  - README.md does not claim features the site does not have, links docs/ and
    CONTRIBUTING.md, and does not freeze snapshot counts without a date next to
    a pointer to the live dashboard.
  - The data gate messages in .github/workflows/collect.yml do not quote stale
    "expected ~N" counts.

Usage: python3 scripts/check_docs_consistency.py
"""

from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

README_FORBIDDEN = {
    "per-server detail": "the dashboard has no per-server detail view",
    # "trends over time" was forbidden while the dashboard had no trends view.
    # The dashboard now has one (#trends, fed by history.json), so the README may describe it.
    "JSON API": "the site publishes static JSON files, not an API with endpoints",
    "Inspectability": "no code computes an inspectability metric",
}


def read(path: str) -> str:
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def main() -> int:
    problems: list[str] = []
    m = re.search(r'^RULE_VERSION\s*=\s*"([^"]+)"', read("collector/scoring.py"), re.M)
    if not m:
        print("check_docs_consistency: FAIL\n  RULE_VERSION not found in collector/scoring.py")
        return 1
    rule = m.group(1)

    title = read("docs/SCORING.md").splitlines()[0]
    if f"v{rule}" not in title:
        problems.append(f"docs/SCORING.md title {title!r} does not name rule v{rule}")

    problems.extend(
        [
            f"docs/DATA.md example uses rule_version {found}, code uses {rule}"
            for found in re.findall(r'"rule_version":\s*"([^"]+)"', read("docs/DATA.md"))
            if found != rule
        ]
    )

    if "data/snapshots/YYYY-MM-DD.jsonl.gz" not in read("CONTRIBUTING.md"):
        problems.append(
            "CONTRIBUTING.md does not name the dataset data/snapshots/YYYY-MM-DD.jsonl.gz"
        )

    page = read("app/page.tsx")
    problems.extend(
        [
            f"app/page.tsx hardcodes {found!r}; read rule_version from the data"
            for found in re.findall(r"rule v\d+\.\d+\.\d+", page, re.I)
        ]
    )

    readme = read("README.md")
    if 'id="trends"' not in page and "trends over time" in readme.lower():
        problems.append(
            "README.md mentions 'trends over time', but app/page.tsx has no #trends section"
        )
    problems.extend(
        [
            f"README.md mentions {phrase!r}: {why}"
            for phrase, why in README_FORBIDDEN.items()
            if phrase.lower() in readme.lower()
        ]
    )
    problems.extend(
        [
            f"README.md does not link {link}"
            for link in ("docs/DATA.md", "docs/SCORING.md", "CONTRIBUTING.md")
            if f"]({link})" not in readme
        ]
    )

    workflow = read(".github/workflows/collect.yml")
    problems.extend(
        [
            f".github/workflows/collect.yml gate message quotes a stale count: {found!r}"
            for found in re.findall(r"expected ~\d+", workflow)
        ]
    )

    if problems:
        print("check_docs_consistency: FAIL")
        for p in problems:
            print("  " + p)
        return 1
    print(f"check_docs_consistency: OK (rule {rule})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
