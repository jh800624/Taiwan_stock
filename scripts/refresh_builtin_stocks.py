#!/usr/bin/env python3
"""Quarterly clean-up of the builtin ALL_STOCKS list in index.html.

Uses data/market-universe.json (official TWSE/TPEx snapshot) to:
- replace names with the official name for each code
- drop codes that are no longer listed (delisted, merged or mistyped)
- drop duplicate codes
Writes a report to stdout and, with --report, to a JSON file.
"""

import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
INDEX_FILE = ROOT / "index.html"
UNIVERSE_FILE = ROOT / "data" / "market-universe.json"
ARRAY_PATTERN = re.compile(r"const ALL_STOCKS=(\[.*?\]\]);", re.S)
MIN_UNIVERSE_ROWS = 1000      # a smaller snapshot means the download was partial
MAX_REMOVED_RATIO = 0.2       # refuse to wipe out a large part of the curated list


def refresh(html, universe_rows, min_universe=MIN_UNIVERSE_ROWS, max_removed_ratio=MAX_REMOVED_RATIO):
    if len(universe_rows) < min_universe:
        raise ValueError(f"universe has only {len(universe_rows)} rows; refusing to refresh")
    match = ARRAY_PATTERN.search(html)
    if not match:
        raise ValueError("ALL_STOCKS array not found in index.html")

    official = {row["code"]: row["name"] for row in universe_rows}
    current = json.loads(match.group(1))
    kept, removed, renamed, seen = [], [], [], set()
    for code, name in current:
        if code in seen:
            continue
        seen.add(code)
        if code not in official:
            removed.append([code, name])
            continue
        if official[code] != name:
            renamed.append([code, name, official[code]])
        kept.append([code, official[code]])

    if current and len(removed) / len(current) > max_removed_ratio:
        raise ValueError(f"{len(removed)}/{len(current)} codes would be removed; refusing to refresh")

    array_text = json.dumps(kept, ensure_ascii=False, separators=(",", ":"))
    new_html = html[: match.start(1)] + array_text + html[match.end(1):]
    report = {"before": len(current), "after": len(kept), "removed": removed, "renamed": renamed}
    return new_html, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", help="write the change report as JSON to this path")
    args = parser.parse_args()

    universe = json.loads(UNIVERSE_FILE.read_text(encoding="utf-8")).get("rows", [])
    new_html, report = refresh(INDEX_FILE.read_text(encoding="utf-8"), universe)
    INDEX_FILE.write_text(new_html, encoding="utf-8")
    print(f"ALL_STOCKS {report['before']} -> {report['after']}; removed {len(report['removed'])}, renamed {len(report['renamed'])}")
    for code, name in report["removed"]:
        print(f"removed {code} {name}")
    for code, old, new in report["renamed"]:
        print(f"renamed {code} {old} -> {new}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
