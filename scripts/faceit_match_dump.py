"""Dump full match-detail JSON for the most recent finished match found
across a handful of pro nicknames. Goal: find which fields actually hold
a working demo URL, since demo_url returns dead Backblaze hosts."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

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


def main() -> int:
    _load_env(ROOT / "deploy" / ".env.deploy")
    from hagstrust.sources.faceit.api import FaceitClient

    with FaceitClient.from_env() as c:
        player = c.get_player_by_nickname("donk")
        # raw client._get to peek payload
        history = c._get(f"/players/{player.player_id}/history", params={"game": "cs2", "limit": 5})
        match_id = history["items"][0]["match_id"]
        print(f"match_id = {match_id}")

        detail = c._get(f"/matches/{match_id}")
        print("\n=== /matches/{id} full payload (top-level keys) ===")
        for k, v in detail.items():
            preview = repr(v)[:140]
            print(f"  {k:<25} = {preview}")

        # Try stats endpoint
        print("\n=== /matches/{id}/stats ===")
        try:
            stats = c._get(f"/matches/{match_id}/stats")
            print(f"  ok, top-level keys: {list(stats.keys())}")
            if "rounds" in stats:
                rounds = stats["rounds"]
                if rounds:
                    print(f"  first round keys: {list(rounds[0].keys())}")
        except Exception as err:
            print(f"  FAIL: {err}")

        # Save full detail for inspection
        out = ROOT / "data" / "cache" / "faceit_match_dump.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(detail, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nfull detail saved to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
