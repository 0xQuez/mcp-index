"""Post-process a snapshot: compress, prune, and update the file index.

    python3 collector/publish.py --dir data/snapshots --keep-days 90

Snapshots already scored with the current rule version are left byte-for-byte
alone, so a daily commit only adds the new day's files. Gzip output is written
with mtime=0, so the same records always compress to the same bytes. Old
snapshots are pruned by the date in the filename, not by file mtime, because a
fresh checkout gives every file a new mtime.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe  # noqa: E402
import scoring  # noqa: E402

NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl(\.gz)?$")


def read_records(path):
    """Return (records, skipped) from a .jsonl or .jsonl.gz file."""
    opener = gzip.open if path.endswith(".gz") else open
    records = []
    skipped = 0
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                skipped += 1
    return records, skipped


def on_current_rule(records):
    return bool(records) and all(
        (rec.get("score") or {}).get("rule_version") == scoring.RULE_VERSION for rec in records
    )


def encode(records):
    return "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records).encode("utf-8")


def write_gz(path, data):
    """Write gzip bytes with mtime=0 and no stored filename, so output is deterministic."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(data)
    with open(path, "wb") as fh:
        fh.write(buf.getvalue())


def rescore(records):
    """Recompute scores with the current rule version. Returns (records, changed)."""
    changed = 0
    for rec in records:
        probe.refine_mode(rec)
        new = scoring.score(rec)
        if (rec.get("score") or {}).get("rule_version") != new.get("rule_version"):
            changed += 1
        rec["score"] = new
    return records, changed


def snapshot_date(name):
    match = NAME.match(name)
    if not match:
        return None
    try:
        return dt.date.fromisoformat(match.group(1))
    except ValueError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/snapshots")
    ap.add_argument("--keep-days", type=int, default=90)
    ap.add_argument("--today", default=None, help="UTC date (YYYY-MM-DD) used for pruning; default today")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(dt.timezone.utc).date()

    # Rescore only snapshots written under an older rule version.
    for name in sorted(os.listdir(args.dir)):
        if not NAME.match(name):
            continue
        path = os.path.join(args.dir, name)
        records, skipped = read_records(path)
        if skipped:
            print(f"warning: {name}: skipped {skipped} unparseable line(s)")
        if name.endswith(".gz") and on_current_rule(records):
            print(f"kept {name}: already rule {scoring.RULE_VERSION}, {len(records)} records")
            continue
        records, changed = rescore(records)
        if name.endswith(".gz"):
            write_gz(path, encode(records))
        else:
            with open(path, "wb") as fh:
                fh.write(encode(records))
        print(f"rescored {name}: {changed} rule changes, {len(records)} records")

    compressed = []
    for name in sorted(os.listdir(args.dir)):
        if not NAME.match(name) or name.endswith(".gz"):
            continue
        raw_path = os.path.join(args.dir, name)
        with open(raw_path, "rb") as src:
            write_gz(raw_path + ".gz", src.read())
        os.remove(raw_path)
        compressed.append(raw_path + ".gz")
        print(f"compressed {name}")

    # Keep snapshots dated within the last keep-days days, counting back from today.
    oldest = today - dt.timedelta(days=args.keep_days)
    pruned = 0
    for name in sorted(os.listdir(args.dir)):
        date = snapshot_date(name)
        if date is None or not name.endswith(".jsonl.gz"):
            continue
        if date < oldest:
            os.remove(os.path.join(args.dir, name))
            summary = os.path.join(args.dir, f"{date.isoformat()}.summary.json")
            if os.path.exists(summary):
                os.remove(summary)
            pruned += 1
            print(f"pruned {name}")

    files = sorted(n for n in os.listdir(args.dir) if n.endswith(".jsonl.gz"))
    index = {"snapshots": files, "count": len(files)}
    index_path = os.path.join(args.dir, "index.json")
    previous = {}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as fh:
            previous = json.load(fh)
    # Only rewrite the index when the snapshot list changes, so reruns leave no diff.
    if previous.get("snapshots") != files:
        index["updated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(index_path, "w", encoding="utf-8") as fh:
            json.dump({**index, "pruned": pruned, "new_this_run": len(compressed)}, fh, indent=2)
    print(json.dumps({**index, "pruned": pruned, "new_this_run": len(compressed)}, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
