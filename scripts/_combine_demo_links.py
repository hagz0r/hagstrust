"""Combine demo_links*.csv into a single 100-demo master list."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"

ORDER = [
    "demo_links.csv",          # batch1, 12 already-validated demos
    "demo_links_batch2.csv",   # batch2, 22 picked by us
    "demo_links_batch3.csv",   # batch3, 54 from event scrapes
    "demo_links_batch4.csv",   # batch4, 27 from extra events
]

TARGET = 100
OUT = BENCH / "demo_links_combined.csv"


def main() -> int:
    seen_ids: set[str] = set()
    rows_kept: list[dict[str, str]] = []
    fieldnames: list[str] | None = None

    for source in ORDER:
        path = BENCH / source
        if not path.exists():
            print(f"  missing: {path}", file=sys.stderr)
            continue
        with path.open("r", encoding="utf-8") as fp:
            reader = csv.DictReader(fp)
            if fieldnames is None:
                fieldnames = list(reader.fieldnames or [])
            for row in reader:
                demo_id = row.get("demo_id", "")
                if not demo_id or demo_id in seen_ids:
                    continue
                seen_ids.add(demo_id)
                row["source_batch"] = source
                rows_kept.append(row)
                if len(rows_kept) >= TARGET:
                    break
        if len(rows_kept) >= TARGET:
            break

    fields_out = (fieldnames or []) + ["source_batch"]
    with OUT.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields_out)
        writer.writeheader()
        for row in rows_kept:
            writer.writerow(row)

    print(f"wrote {len(rows_kept)} demos -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
