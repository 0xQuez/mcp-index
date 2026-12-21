"""Check license layout and GitHub Actions runtime versions.

  - LICENSE contains only the MIT license text, so GitHub's license detector
    recognizes it. A trailing data-license note makes GitHub report "Other".
  - The CC BY 4.0 data license is stated in DATA_LICENSE.md.
  - No workflow uses a JavaScript action major that runs on the deprecated
    Node 20 runtime.

Usage: python3 scripts/check_repo_polish.py
"""

from __future__ import annotations

import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MIT_PARAGRAPHS = [
    "Permission is hereby granted, free of charge, to any person obtaining a copy",
    "The above copyright notice and this permission notice shall be included in all",
    'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,',
]

# First major of each action that runs on Node 24.
NODE20_BELOW = {
    "actions/checkout": 5,
    "actions/setup-node": 5,
    "actions/setup-python": 6,
    "actions/configure-pages": 6,
    "actions/deploy-pages": 5,
    "actions/upload-pages-artifact": 4,  # v3 used upload-artifact v3/v4 (Node 20)
}
USES = re.compile(r"uses:\s*([\w.-]+/[\w.-]+)@v(\d+)")


def read(path: str) -> str:
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def main() -> int:
    problems: list[str] = []

    license_text = read("LICENSE")
    problems.extend(
        [
            f"LICENSE is missing MIT text: {para!r}"
            for para in MIT_PARAGRAPHS
            if para not in license_text
        ]
    )
    tail = license_text.split(
        "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\nSOFTWARE."
    )
    if len(tail) != 2 or tail[1].strip():
        problems.append(
            "LICENSE has text after the MIT license body; move other license notes out of LICENSE"
        )
    if "CC BY" in license_text:
        problems.append("LICENSE mixes in the CC BY data license note")

    if not os.path.exists(os.path.join(ROOT, "DATA_LICENSE.md")):
        problems.append("DATA_LICENSE.md is missing")
    elif "CC BY 4.0" not in read("DATA_LICENSE.md"):
        problems.append("DATA_LICENSE.md does not state CC BY 4.0")

    for path in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))):
        rel = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                m = USES.search(line)
                if not m:
                    continue
                action, major = m.group(1), int(m.group(2))
                if action in NODE20_BELOW and major < NODE20_BELOW[action]:
                    problems.append(f"{rel}:{n}: {action}@v{major} runs on deprecated Node 20")

    if problems:
        print("check_repo_polish: FAIL")
        for p in problems:
            print("  " + p)
        return 1
    print("check_repo_polish: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
