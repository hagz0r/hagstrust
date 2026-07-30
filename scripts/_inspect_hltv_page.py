"""Inspect HLTV totalstats markup more carefully."""
from __future__ import annotations

import re
from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "data" / "benchmark" / "_hltv_page.html"


def main() -> None:
    text = HTML.read_text(encoding="utf-8")

    # Pull the first totalstats table block in full so we can see all
    # the column headers and one player's row of data.
    m = re.search(
        r'<table[^>]*class="table totalstats">(.+?)</table>',
        text,
        re.DOTALL,
    )
    if m is None:
        print("no totalstats table found")
        return
    block = m.group(1)
    print(f"totalstats block size: {len(block)}")

    # Headers
    headers = re.findall(r"<th[^>]*>(.*?)</th>", block, re.DOTALL)
    print(f"\n=== {len(headers)} column headers ===")
    for h in headers:
        # strip nested tags
        clean = re.sub(r"<[^>]+>", "", h).strip()
        print(f"  {clean!r}")

    # First two players' data
    rows = re.findall(r"<tr[^>]*>(.+?)</tr>", block, re.DOTALL)
    print(f"\n=== {len(rows)} rows (incl header) ===")
    for i, row in enumerate(rows[:3]):
        print(f"\n--- row {i} ---")
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.DOTALL)
        for cell in cells:
            clean = re.sub(r"<[^>]+>", " ", cell).strip()
            clean = re.sub(r"\s+", " ", clean)
            print(f"  {clean!r}")


if __name__ == "__main__":
    main()
