"""Spot-check our parsed kill counts vs the HLTV scoreboard for one match."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
from curl_cffi.requests import Session

ROOT = Path(__file__).resolve().parents[1]


def fetch_hltv_scoreboard(match_url: str) -> dict[str, int]:
    """Return name → kills from HLTV. Best-effort regex against player rows."""
    with Session() as s:
        r = s.get(match_url, impersonate="chrome124", timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code} for {match_url}")

    # HLTV match scoreboard markup contains a row per player with:
    # <td class="players"> ... player-nick ... </td> followed by
    # <td class="kdiff" /><td class="kills">N</td>...
    # The reliable pattern is: nickname text near class="player-nick" then
    # a few <td class="kills">N</td> later.
    text = r.text
    out: dict[str, int] = {}
    # Crude but works: capture (nick, kills) pairs by scanning a moving
    # window of the html that contains both class="player-nick" and the
    # following class="kills".
    pattern = re.compile(
        r'class="player-nick"[^>]*>(?P<nick>[^<]+)</.*?class="kills(?:[^"]*)"[^>]*>(?P<k>\d+)</',
        re.DOTALL,
    )
    for m in pattern.finditer(text):
        nick = m.group("nick").strip()
        kills = int(m.group("k"))
        # Each player appears once per map; if duplicates, prefer first.
        if nick not in out:
            out[nick] = kills
    return out


def main() -> int:
    parsed_kills = pd.read_parquet(ROOT / "data" / "parsed" / "kills.parquet")
    parsed_kills["match_key"] = parsed_kills["demo_file"]
    # Use names from kills (steamids in legacy parsed are float-corrupted).
    parsed_counts = (
        parsed_kills.groupby(["match_key", "attacker_name"])
        .size()
        .reset_index(name="parsed_kills")
    )

    spot_matches = [
        (
            "spirit-vs-vitality-m2-nuke.dem",
            "https://www.hltv.org/matches/2388128/spirit-vs-vitality-starladder-budapest-major-2025",
            "nuke",
        ),
        (
            "spirit-vs-vitality-m3-dust2.dem",
            "https://www.hltv.org/matches/2388128/spirit-vs-vitality-starladder-budapest-major-2025",
            "dust2",
        ),
    ]
    print("MATCH | PLAYER | parsed_kills | hltv_kills | diff")
    print("-" * 70)
    for demo_file, match_url, _map in spot_matches:
        try:
            hltv = fetch_hltv_scoreboard(match_url)
        except Exception as err:
            print(f"  could not fetch HLTV for {demo_file}: {err}")
            continue
        ours = parsed_counts[parsed_counts["match_key"] == demo_file]
        # HLTV scoreboard returns kills aggregated across all maps of the
        # series — so we can't compare per-map. Instead compare totals.
        ours_sum = ours.set_index("attacker_name")["parsed_kills"].to_dict()
        for nick, hltv_k in hltv.items():
            ours_k = ours_sum.get(nick, 0)
            diff = ours_k - hltv_k
            mark = " " if abs(diff) <= 2 else "!"
            print(f"{_map:>5} | {nick:>10} | {ours_k:>12d} | {hltv_k:>10d} | {diff:+4d} {mark}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
