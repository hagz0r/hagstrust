"""Pull every match URL from one or more HLTV event/results pages.

HLTV event pages embed each match as `<a class="a-reset" href="/matches/<id>/<slug>">`.
We fetch the page via curl_cffi (Cloudflare-aware), regex out the match
URLs, dedupe, and emit a plain text file ready for collect_hltv_demos.py.

Usage:
    uv run python scripts/collect_hltv_event_matches.py \\
        --event-id 8034 \\
        --event-id 7556 \\
        --output data/benchmark/match_urls_batch3.txt
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from curl_cffi.requests import Session

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "benchmark" / "match_urls_from_events.txt"

MATCH_HREF_RE = re.compile(r'/matches/(\d+)/([a-z0-9\-]+)')


def fetch_match_urls(session: Session, event_id: int) -> list[str]:
    url = f"https://www.hltv.org/results?event={event_id}"
    r = session.get(url, impersonate="chrome124", timeout=30)
    if r.status_code != 200:
        print(f"  HTTP {r.status_code} for event {event_id}", flush=True)
        return []
    found: dict[str, str] = {}
    for m in MATCH_HREF_RE.finditer(r.text):
        match_id, slug = m.group(1), m.group(2)
        if match_id in found:
            continue
        found[match_id] = f"https://www.hltv.org/matches/{match_id}/{slug}"
    return list(found.values())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--event-id",
        type=int,
        action="append",
        required=True,
        help="HLTV event ID. Pass multiple times for multiple events.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sleep-seconds", type=float, default=2.0)
    args = parser.parse_args()

    seen: set[str] = set()
    all_urls: list[str] = []

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with Session() as session:
        for i, event_id in enumerate(args.event_id, 1):
            print(f"[{i}/{len(args.event_id)}] event {event_id}", flush=True)
            urls = fetch_match_urls(session, event_id)
            new = [u for u in urls if u not in seen]
            seen.update(new)
            all_urls.extend(new)
            print(f"  -> {len(urls)} matches ({len(new)} new)", flush=True)
            if i < len(args.event_id):
                time.sleep(args.sleep_seconds)

    args.output.write_text("\n".join(all_urls) + "\n", encoding="utf-8")
    print(f"\nWrote {len(all_urls)} unique match URLs -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
