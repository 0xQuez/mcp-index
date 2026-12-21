"""Check that publishing never rewrites snapshots that are already stored.

    python3 scripts/check_snapshot_immutability.py            # behaviour checks
    python3 scripts/check_snapshot_immutability.py --base REF # also check a commit range

Behaviour checks, run on a temporary copy of data/snapshots:
  1. Idempotent: running publish.py twice leaves every existing file byte-identical.
  2. Deterministic gzip: a new raw .jsonl compresses to the same bytes when the
     clock differs, and the gzip header stores mtime 0.
  3. Filename-date pruning: with every file mtime set to now (as after a CI
     checkout), a snapshot older than --keep-days is pruned and a recent one stays.

Commit-range check (--base REF): if collector/scoring.py has the same
RULE_VERSION at REF and in the working tree, no *.jsonl.gz that existed at REF may be
modified or deleted between REF and HEAD, unless it is older than the retention
window (pruned).
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_RE = re.compile(r"^data/snapshots/(\d{4}-\d{2}-\d{2})\.jsonl\.gz$")
KEEP_DAYS = 90


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def digest_dir(d):
    return {n: sha(os.path.join(d, n)) for n in sorted(os.listdir(d))}


def publish(d, *extra):
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "collector", "publish.py"), "--dir", d, *extra],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"publish.py failed:\n{proc.stdout}\n{proc.stderr}")


def rule_version(ref=None):
    if ref is None:
        with open(os.path.join(ROOT, "collector", "scoring.py"), encoding="utf-8") as fh:
            src = fh.read()
    else:
        src = subprocess.run(
            ["git", "show", f"{ref}:collector/scoring.py"],
            capture_output=True,
            text=True,
            cwd=ROOT,
            check=True,
        ).stdout
    m = re.search(r'^RULE_VERSION\s*=\s*"([^"]+)"', src, re.M)
    return m.group(1) if m else None


def behaviour_checks(problems):
    src = os.path.join(ROOT, "data", "snapshots")
    snaps = sorted(n for n in os.listdir(src) if n.endswith(".jsonl.gz"))
    if len(snaps) < 2:
        problems.append("need at least two snapshots in data/snapshots")
        return
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "snapshots")
        os.makedirs(d)
        # Use two real snapshots to keep the check fast.
        for n in (snaps[0], snaps[-1]):
            shutil.copy2(os.path.join(src, n), os.path.join(d, n))
            s = n.replace(".jsonl.gz", ".summary.json")
            if os.path.exists(os.path.join(src, s)):
                shutil.copy2(os.path.join(src, s), os.path.join(d, s))
        # An index that matches the copied subset, so only publish.py can change it.
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as fh:
            json.dump(
                {"snapshots": sorted(n for n in os.listdir(d) if n.endswith(".jsonl.gz"))}, fh
            )

        # 1. Idempotent rerun.
        before = digest_dir(d)
        publish(d, "--keep-days", str(KEEP_DAYS))
        publish(d, "--keep-days", str(KEEP_DAYS))
        after = digest_dir(d)
        changed = sorted(n for n in before if before[n] != after.get(n))
        if changed:
            problems.append(f"rerunning publish.py changed existing files: {', '.join(changed)}")
        else:
            print(f"ok: rerunning publish.py left {len(before)} existing files byte-identical")

        # 2. Deterministic gzip for a newly compressed snapshot.
        with open(os.path.join(src, snaps[-1]), "rb") as fh:
            raw = gzip.decompress(fh.read())
        outs = []
        for stamp in (1_000_000_000, 1_700_000_000):
            nd = os.path.join(tmp, f"new{stamp}")
            os.makedirs(nd)
            with open(os.path.join(nd, "2030-01-01.jsonl"), "wb") as fh:
                fh.write(raw)
            time.sleep(0.01)
            publish(nd)
            gz = os.path.join(nd, "2030-01-01.jsonl.gz")
            with open(gz, "rb") as fh:
                outs.append(fh.read())
            os.utime(gz, (stamp, stamp))
        header_mtime = int.from_bytes(outs[0][4:8], "little")
        if outs[0] != outs[1]:
            problems.append("compressing the same records twice gave different gzip bytes")
        elif header_mtime != 0:
            problems.append(f"gzip header mtime is {header_mtime}, expected 0")
        else:
            print("ok: new snapshots compress to deterministic gzip bytes (header mtime 0)")

        # 3. Pruning by filename date with fresh mtimes.
        pd = os.path.join(tmp, "prune")
        os.makedirs(pd)
        today = dt.datetime.now(dt.UTC).date()
        old = (today - dt.timedelta(days=KEEP_DAYS + 10)).isoformat()
        recent = (today - dt.timedelta(days=1)).isoformat()
        for date in (old, recent):
            shutil.copy2(os.path.join(src, snaps[-1]), os.path.join(pd, f"{date}.jsonl.gz"))
        now = time.time()
        for n in os.listdir(pd):
            os.utime(os.path.join(pd, n), (now, now))
        publish(pd, "--keep-days", str(KEEP_DAYS))
        left = set(os.listdir(pd))
        if f"{old}.jsonl.gz" in left:
            problems.append(f"snapshot {old} is older than {KEEP_DAYS} days but was not pruned")
        elif f"{recent}.jsonl.gz" not in left:
            problems.append(f"recent snapshot {recent} was pruned")
        else:
            print(
                f"ok: pruning uses the filename date ({old} pruned, {recent} kept, all mtimes fresh)"
            )


def range_check(base, problems):
    head_rule, base_rule = rule_version(), rule_version(base)
    if head_rule != base_rule:
        print(
            f"skip: RULE_VERSION changed {base_rule} -> {head_rule}; rescoring history is allowed"
        )
        return
    # Compare the base with the working tree, so the check also sees uncommitted changes.
    merge_base = base
    at_base = set(
        subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", merge_base, "data/snapshots"],
            capture_output=True,
            text=True,
            cwd=ROOT,
            check=True,
        ).stdout.split()
    )
    diff = subprocess.run(
        ["git", "diff", "--name-status", merge_base, "--", "data/snapshots"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    ).stdout.splitlines()
    dates = sorted(m.group(1) for p in at_base if (m := SNAP_RE.match(p)))
    newest = dt.date.fromisoformat(dates[-1]) if dates else None
    bad = []
    for line in diff:
        status, path = line.split("\t", 1)
        m = SNAP_RE.match(path)
        if not m or path not in at_base or status.startswith("A"):
            continue
        if status.startswith("D") and newest is not None:
            age = (newest - dt.date.fromisoformat(m.group(1))).days
            if age > KEEP_DAYS:
                continue  # retention pruning
        bad.append(f"{status}\t{path}")
    if bad:
        problems.append(
            f"RULE_VERSION is {head_rule} at both {base} and HEAD, but older snapshots changed:\n    "
            + "\n    ".join(bad)
        )
    else:
        print(f"ok: no stored snapshot modified or deleted since {base} (rule {head_rule})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="git ref to compare HEAD against")
    args = ap.parse_args()
    problems = []
    behaviour_checks(problems)
    if args.base:
        range_check(args.base, problems)
    if problems:
        print("check_snapshot_immutability: FAIL")
        for p in problems:
            print("  " + p)
        return 1
    print("check_snapshot_immutability: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
