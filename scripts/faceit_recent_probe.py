"""Probe recent FACEIT activity to find a working demo URL.

Strategy: list ongoing/recent championships -> pick most recent FINISHED
match -> inspect demo_url -> attempt DNS resolution. Also tests a few
known FPL Pro players to see which (if any) have downloadable demos.
"""

from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def _resolves(host: str) -> str:
    try:
        return socket.gethostbyname(host)
    except OSError as err:
        return f"DNS-FAIL ({err})"


def main() -> int:
    _load_env(ROOT / "deploy" / ".env.deploy")
    from hagstrust.sources.faceit import FaceitClient

    # Try a few active high-elo nicknames + see what hosts appear in their
    # most recent demo URLs.
    probe_nicks = ["donk", "ZywOo", "m0NESY", "s1mple", "NiKo", "ropz", "device"]

    with FaceitClient.from_env() as c:
        host_seen: dict[str, str] = {}  # host -> first match_id seen with that host
        for nick in probe_nicks:
            try:
                player = c.get_player_by_nickname(nick)
            except Exception as err:
                print(f"  {nick:>10}  resolve FAIL: {err}")
                continue
            for m in c.iter_player_matches(player.player_id, limit=5):
                try:
                    detail = c.get_match_detail(m.match_id)
                except Exception:
                    continue
                age_days = ((time.time() - (detail.started_at or 0)) / 86400) if detail.started_at else -1
                if detail.status != "FINISHED" or not detail.demo_urls:
                    print(
                        f"  {nick:>10}  match={detail.match_id[:20]}.. "
                        f"status={detail.status}  demos={len(detail.demo_urls)}  age={age_days:.1f}d  (skip)"
                    )
                    continue
                url = detail.demo_urls[0]
                host = urlparse(url).netloc
                if host not in host_seen:
                    host_seen[host] = detail.match_id
                print(
                    f"  {nick:>10}  match={detail.match_id[:20]}..  age={age_days:.1f}d  "
                    f"host={host}"
                )
                break  # one good match per nickname

        print("\n=== Distinct demo hosts encountered (DNS check) ===")
        for host, mid in host_seen.items():
            print(f"  {host:<60} -> {_resolves(host)}  (seen on {mid[:20]}..)")


if __name__ == "__main__":
    sys.exit(main() or 0)
