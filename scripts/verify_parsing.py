"""HLTV scoreboard cross-check.

For each match URL in `data/benchmark/demo_links.csv`, fetches the HLTV
match page, extracts the `totalstats` table (per-player series totals:
kills, deaths, ADR), pairs it with our parsed kills/deaths/damages from
Postgres for the matches that belong to that series, and reports the
delta. A delta of 0 means our parser agrees with HLTV; large deltas
flag an extraction or aggregation bug.

The HLTV match page does not expose per-map breakdowns directly. We
work around that by summing our per-map numbers across all DB matches
whose `external_match_id` starts with the same series prefix (e.g.
`spirit-vs-falcons-*` collapses m1-dust2 + m2-nuke into a series).

Output: console table + JSON at data/benchmark/verify.json.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from pathlib import Path

import psycopg
from curl_cffi.requests import Session

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"
LINKS = BENCH / "demo_links.csv"
OUT = BENCH / "verify.json"

PG_DSN = os.environ.get(
    "HAGSTRUST_DB_URL_SYNC",
    "postgresql://hagstrust:hagstrust@localhost:5432/hagstrust",
)


def fetch_totalstats(session: Session, url: str) -> list[dict]:
    """Extract per-player series totals from one HLTV match page."""
    r = session.get(url, impersonate="chrome124", timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code} for {url}")
    text = r.text

    out: list[dict] = []
    seen_nicks: set[str] = set()
    # Each team has its own totalstats table; one match page has two of them.
    for block in re.finditer(
        r'<table[^>]*class="table totalstats">(.+?)</table>',
        text,
        re.DOTALL,
    ):
        rows = re.findall(r"<tr[^>]*>(.+?)</tr>", block.group(1), re.DOTALL)
        for row in rows[1:]:  # skip header
            cells = re.findall(r"<t[d][^>]*>(.*?)</td>", row, re.DOTALL)
            if len(cells) < 6:
                continue

            def _clean(html: str) -> str:
                return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()

            nick_match = re.search(
                r'class="player-nick"[^>]*>([^<]+)<', cells[0]
            )
            nick = nick_match.group(1).strip() if nick_match else _clean(cells[0])
            if not nick or nick in seen_nicks:
                continue
            seen_nicks.add(nick)

            kd_raw = _clean(cells[1])
            kd_match = re.match(r"(\d+)\s*-\s*(\d+)", kd_raw)
            if not kd_match:
                continue
            kills = int(kd_match.group(1))
            deaths = int(kd_match.group(2))
            try:
                adr = float(_clean(cells[4]))
            except ValueError:
                adr = None
            out.append(
                {
                    "nick": nick,
                    "kills": kills,
                    "deaths": deaths,
                    "adr": adr,
                }
            )
    return out


def fetch_parsed_series(
    conn: psycopg.Connection, series_prefix: str
) -> dict[str, dict]:
    """Reconstruct kills/deaths across our parsed matches with given prefix.

    The current adapter stores per-side kills *rates* (per-half-round) in
    `feature_sets.values`. We reverse the formula in `adapter.py`:
      ct_kills ≈ combat.ct.kills_per_round × (total_rounds / 2)
      t_kills  ≈ combat.t.kills_per_round  × (total_rounds / 2)
    `total_rounds` lives on `matches.metadata`. This is approximate — the
    adapter assumes equal-split side rounds, which is wrong by a few
    rounds on lopsided maps — but the approximation averages out across
    a bo3 cross-check.
    """
    cur = conn.execute(
        """
        SELECT
          a.canonical_name AS nick,
          m.external_match_id AS match_id,
          m.map_name AS map_name,
          (m.metadata->>'total_rounds')::float AS total_rounds,
          (fs.values->>'combat.ct.kills_per_round')::float AS ct_kpr,
          (fs.values->>'combat.t.kills_per_round')::float AS t_kpr,
          (fs.values->>'combat.ct.deaths_per_round')::float AS ct_dpr,
          (fs.values->>'combat.t.deaths_per_round')::float AS t_dpr
        FROM feature_sets fs
        JOIN accounts a ON a.id = fs.account_id
        JOIN matches m ON m.id = fs.match_id
        WHERE m.external_match_id LIKE %s
          AND fs.feature_version = 'cs2_behavior:v3'
          AND fs.scope = 'player_match'
        ORDER BY a.canonical_name, m.external_match_id
        """,
        (series_prefix + "%",),
    )
    rows = cur.fetchall()
    agg: dict[str, dict] = {}
    for nick, match_id, map_name, total_rounds, ct_kpr, t_kpr, ct_dpr, t_dpr in rows:
        if nick is None or total_rounds is None:
            continue
        half = total_rounds / 2.0
        ct_k = (ct_kpr or 0) * half
        t_k = (t_kpr or 0) * half
        ct_d = (ct_dpr or 0) * half
        t_d = (t_dpr or 0) * half
        kills = ct_k + t_k
        deaths = ct_d + t_d
        entry = agg.setdefault(
            nick, {"kills": 0.0, "deaths": 0.0, "rounds": 0, "maps": []}
        )
        entry["kills"] += kills
        entry["deaths"] += deaths
        entry["rounds"] += int(total_rounds)
        entry["maps"].append(f"{map_name}:{int(round(kills))}-{int(round(deaths))}")
    # Round to int after summing for nicer comparison output
    for entry in agg.values():
        entry["kills"] = int(round(entry["kills"]))
        entry["deaths"] = int(round(entry["deaths"]))
    return agg


def series_prefix_for(filename_root: str) -> str:
    """Strip the per-map suffix to get the series key.

    e.g. 'spirit-vs-falcons-m1-dust2' -> 'spirit-vs-falcons'.
    Single-map archives like 'faze-vs-spirit-dust2' already are the
    series-level name.
    """
    # m1, m2, m3 suffixes
    stripped = re.sub(r"-m[123](?:-[a-z0-9_]+)?$", "", filename_root)
    # also strip -dust2 / -nuke / -mirage on series-level demos
    stripped = re.sub(
        r"-(dust2|nuke|mirage|inferno|ancient|anubis|train|overpass|vertigo|cache|cobble)$",
        "",
        stripped,
    )
    return stripped


def compare(hltv: list[dict], parsed: dict[str, dict]) -> list[dict]:
    parsed_by_nick = {nick.lower(): data for nick, data in parsed.items()}
    out: list[dict] = []
    for row in hltv:
        nick = row["nick"]
        ours = parsed_by_nick.get(nick.lower())
        if ours is None:
            out.append(
                {
                    "nick": nick,
                    "hltv_kills": row["kills"],
                    "hltv_deaths": row["deaths"],
                    "parsed_kills": None,
                    "parsed_deaths": None,
                    "delta_kills": None,
                    "delta_deaths": None,
                    "status": "missing-in-db",
                }
            )
            continue
        delta_k = ours["kills"] - row["kills"]
        delta_d = ours["deaths"] - row["deaths"]
        out.append(
            {
                "nick": nick,
                "hltv_kills": row["kills"],
                "hltv_deaths": row["deaths"],
                "parsed_kills": ours["kills"],
                "parsed_deaths": ours["deaths"],
                "delta_kills": delta_k,
                "delta_deaths": delta_d,
                "rounds": ours["rounds"],
                "maps": ours["maps"],
                "status": "ok" if abs(delta_k) <= 2 and abs(delta_d) <= 2 else "diff",
            }
        )
    return out


def main() -> int:
    links: list[dict[str, str]] = []
    with LINKS.open("r", encoding="utf-8") as fp:
        for row in csv.DictReader(fp):
            links.append(row)

    summary: list[dict] = []
    with Session() as session, psycopg.connect(PG_DSN) as conn:
        for link in links:
            url = link["match_url"]
            # series-prefix derived from the bo3 archive filename pattern
            # in download_benchmark; e.g. 'starladder-budapest-major-2025-
            # spirit-vs-vitality-bo3-...' -> we want 'spirit-vs-vitality'.
            # Easier: pull from the URL slug.
            slug = url.rstrip("/").rsplit("/", 1)[-1]
            slug_parts = slug.split("-")
            # find the 'vs' position; the series teams flank it.
            try:
                vs_idx = slug_parts.index("vs")
            except ValueError:
                continue
            team_a = slug_parts[vs_idx - 1] if vs_idx > 0 else slug_parts[0]
            team_b = slug_parts[vs_idx + 1] if vs_idx + 1 < len(slug_parts) else ""
            series_prefix = f"{team_a}-vs-{team_b}"

            print(f"\n=== {team_a} vs {team_b} ({url}) ===", flush=True)
            try:
                hltv = fetch_totalstats(session, url)
            except Exception as err:
                print(f"  fetch failed: {err}")
                continue
            print(f"  HLTV reports {len(hltv)} players")
            parsed = fetch_parsed_series(conn, series_prefix)
            print(f"  DB has {len(parsed)} participants under prefix {series_prefix!r}")
            if not parsed:
                print("  -> no parsed data, skipping")
                continue
            rows = compare(hltv, parsed)
            print(
                f"\n{'nick':>10} {'hltv K':>7} {'ours K':>7} {'Δ K':>5} "
                f"{'hltv D':>7} {'ours D':>7} {'Δ D':>5}  status"
            )
            print("-" * 70)
            for row in rows:
                if row["parsed_kills"] is None:
                    print(
                        f"{row['nick']:>10} {row['hltv_kills']:>7} "
                        f"{'?':>7} {'?':>5} {row['hltv_deaths']:>7} "
                        f"{'?':>7} {'?':>5}  {row['status']}"
                    )
                    continue
                print(
                    f"{row['nick']:>10} "
                    f"{row['hltv_kills']:>7} {row['parsed_kills']:>7} "
                    f"{row['delta_kills']:+5d} "
                    f"{row['hltv_deaths']:>7} {row['parsed_deaths']:>7} "
                    f"{row['delta_deaths']:+5d}  {row['status']}"
                )
            summary.append(
                {
                    "series": f"{team_a}-vs-{team_b}",
                    "url": url,
                    "rows": rows,
                }
            )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nsaved -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
