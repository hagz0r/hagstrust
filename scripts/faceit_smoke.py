"""Smoke test for the FACEIT Data API key.

Reads FACEIT_API_KEY from env (loaded from deploy/.env.deploy by the
dev-backend script, or set manually). Calls three endpoints to verify:
  1. Key is valid (any 200 response)
  2. CS2 match history endpoint works
  3. Demo URL is exposed on individual match payload

Prints what it finds. No data persisted to disk or DB.
Run:
  & .venv/Scripts/python.exe scripts/faceit_smoke.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

BASE = "https://open.faceit.com/data/v4"
PROBE_NICKNAME = "ZywOo"  # known to exist; if missing we'll learn quickly


def load_env_from_file(path: Path) -> None:
    """Minimal .env loader so the smoke test works without the dev wrapper."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    load_env_from_file(repo_root / "deploy" / ".env.deploy")

    key = os.environ.get("FACEIT_API_KEY", "").strip()
    if not key:
        print("FACEIT_API_KEY not set in env or deploy/.env.deploy", file=sys.stderr)
        return 1

    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}

    with httpx.Client(headers=headers, timeout=30.0) as client:
        # 1. resolve nickname -> player_id
        r = client.get(f"{BASE}/players", params={"nickname": PROBE_NICKNAME})
        if r.status_code != 200:
            print(f"FAIL /players (status={r.status_code}): {r.text[:300]}", file=sys.stderr)
            return 2
        player = r.json()
        player_id = player["player_id"]
        cs2_id = player.get("games", {}).get("cs2", {}).get("game_player_id")
        elo = player.get("games", {}).get("cs2", {}).get("faceit_elo")
        level = player.get("games", {}).get("cs2", {}).get("skill_level")
        print(
            f"OK /players  nickname={PROBE_NICKNAME}  player_id={player_id}\n"
            f"          cs2 game_id={cs2_id}  elo={elo}  level={level}"
        )

        # 2. match history (cs2)
        r = client.get(
            f"{BASE}/players/{player_id}/history",
            params={"game": "cs2", "limit": 3},
        )
        if r.status_code != 200:
            print(f"FAIL /history (status={r.status_code}): {r.text[:300]}", file=sys.stderr)
            return 3
        history = r.json()
        items = history.get("items", [])
        if not items:
            print("WARNING: empty history (player may not have played cs2 on FACEIT recently)")
            return 0
        print(f"OK /history  {len(items)} matches returned (newest first):")
        for m in items:
            print(
                f"          {m.get('match_id'):<40}  "
                f"played={m.get('started_at')}  "
                f"map={(m.get('teams', {}).get('faction1', {}).get('nickname') or '?')[:20]}"
            )

        # 3. match detail for the newest - does demo_url exist?
        first = items[0]
        match_id = first["match_id"]
        r = client.get(f"{BASE}/matches/{match_id}")
        if r.status_code != 200:
            print(f"FAIL /matches/{{id}} (status={r.status_code}): {r.text[:300]}", file=sys.stderr)
            return 4
        m = r.json()
        demo_urls = m.get("demo_url") or []
        if isinstance(demo_urls, str):
            demo_urls = [demo_urls]
        print(f"OK /matches/{match_id}")
        print(f"          status={m.get('status')}  region={m.get('region')}")
        print(f"          map={(m.get('voting') or {}).get('map', {}).get('pick', ['?'])}")
        print(f"          demo_url count={len(demo_urls)}")
        if demo_urls:
            url = demo_urls[0]
            print(f"          first demo_url (first 120 chars): {url[:120]}")
        else:
            print("          (no demo_url on this match - try an older completed match)")

    print("\nSmoke test PASSED. API key is valid and the endpoints we need work.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
