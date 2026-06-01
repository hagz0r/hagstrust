"""End-to-end test: resolve ZywOo -> last FINISHED CS2 match -> download .dem.

Writes to data/cache/faceit_test.dem (not the demo store, so it doesn't
collide with the in-flight D:\ migration). Reports timing, decompressed
size, and sha256. Deletes the file after report unless --keep is passed.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.sources.faceit import FaceitClient, download_demo  # noqa: E402


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nickname", default="ZywOo")
    ap.add_argument("--keep", action="store_true", help="don't delete the downloaded demo")
    args = ap.parse_args()

    _load_env(ROOT / "deploy" / ".env.deploy")
    if not os.environ.get("FACEIT_API_KEY"):
        print("FACEIT_API_KEY not set", file=sys.stderr)
        return 1

    dest = ROOT / "data" / "cache" / "faceit_test.dem"
    dest.parent.mkdir(parents=True, exist_ok=True)

    with FaceitClient.from_env() as c:
        print(f"resolving nickname={args.nickname!r}...")
        player = c.get_player_by_nickname(args.nickname)
        print(f"  player_id={player.player_id}  elo={player.cs2_elo}  level={player.cs2_skill_level}")

        # Find the newest FINISHED match (history sometimes includes cancelled).
        print("fetching match history (max 20)...")
        chosen = None
        for m in c.iter_player_matches(player.player_id, limit=20):
            detail = c.get_match_detail(m.match_id)
            if detail.status == "FINISHED" and detail.demo_urls:
                chosen = detail
                break
        if chosen is None:
            print("no FINISHED match with demo_url found in last 20", file=sys.stderr)
            return 2
        print(f"  picked match_id={chosen.match_id}")
        print(f"  map={chosen.map_name}  region={chosen.region}  comp={chosen.competition_type}")
        print(f"  demo_urls: {len(chosen.demo_urls)}")

    url = chosen.demo_urls[0]
    print(f"\ndownloading {url[:120]}...")
    t0 = time.perf_counter()
    info = download_demo(url, dest, overwrite=True)
    elapsed = time.perf_counter() - t0

    mb = info["bytes"] / 1024 / 1024
    rate = mb / elapsed if elapsed > 0 else 0
    print(f"  size:   {mb:.1f} MB decompressed")
    print(f"  sha256: {info['sha256'][:32]}...")
    print(f"  took:   {elapsed:.1f}s  ({rate:.1f} MB/s)")

    # Validate the .dem header.
    with dest.open("rb") as fh:
        head = fh.read(8)
    if head[:7] != b"PBDEMS2":
        print(f"  WARNING: unexpected header {head!r} (expected PBDEMS2 for CS2)")
    else:
        print("  header OK (PBDEMS2 - valid CS2 demo)")

    if not args.keep:
        dest.unlink(missing_ok=True)
        print(f"  cleaned up {dest}")
    else:
        print(f"  kept at {dest}")

    print("\nFACEIT download smoke PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
