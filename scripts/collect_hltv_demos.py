"""Collect HLTV demo download IDs from a list of match-page URLs.

HLTV is Cloudflare-protected, so plain httpx returns 403. We use curl_cffi
with Chrome TLS impersonation. For each match page we extract the
`/download/demo/<id>` link and emit a CSV that the new analyze-from-urls
endpoint (or the legacy download CLI) can consume.

Output columns: match_url, event, teams, demo_url
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path

from curl_cffi.requests import Session

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "benchmark" / "demo_links.csv"

DEMO_ID_RE = re.compile(r"/download/demo/(\d+)")
TITLE_RE = re.compile(r"<title>([^<]+)</title>", re.IGNORECASE)


def scrape_match(session: Session, url: str) -> dict[str, str] | None:
    try:
        r = session.get(url, impersonate="chrome124", timeout=30)
    except Exception as err:
        print(f"  ERROR fetching {url}: {err}", flush=True)
        return None
    if r.status_code != 200:
        print(f"  HTTP {r.status_code} for {url}", flush=True)
        return None
    text = r.text
    ids = DEMO_ID_RE.findall(text)
    if not ids:
        print(f"  no demo id found at {url}", flush=True)
        return None
    title = TITLE_RE.search(text)
    title_clean = title.group(1).strip() if title else ""
    return {
        "match_url": url,
        "title": title_clean,
        "demo_id": ids[0],
        "demo_url": f"https://www.hltv.org/download/demo/{ids[0]}",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Text file with one HLTV match URL per line.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output CSV path.",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=2.0,
        help="Sleep between requests to avoid rate-limit.",
    )
    args = parser.parse_args()

    urls = [
        line.strip()
        for line in args.input.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        print("no urls to scrape", flush=True)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, str]] = []
    with Session() as session:
        for i, url in enumerate(urls, 1):
            print(f"[{i}/{len(urls)}] {url}", flush=True)
            row = scrape_match(session, url)
            if row is not None:
                rows.append(row)
                print(f"  -> demo_id={row['demo_id']}", flush=True)
            if i < len(urls):
                time.sleep(args.sleep_seconds)

    with args.output.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(
            fp, fieldnames=["match_url", "title", "demo_id", "demo_url"]
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    print(
        f"\nWrote {len(rows)} demo links to {args.output} "
        f"(skipped {len(urls) - len(rows)} unresolved)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
