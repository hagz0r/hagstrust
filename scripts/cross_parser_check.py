"""Independent second-source parser cross-check.

Runs each benchmark demo through `demoparser2` (Rust core, separate
codebase from awpy) and compares per-player kill/death counts against
our awpy-derived numbers stored in Postgres. If the two parsers agree
within +/-1, our parsing layer is sound. Any larger delta is a red
flag in one of the parsers.

Our Postgres values are reconstructed from the per-side kills_per_round
and deaths_per_round features stored under `cs2_behavior:v3`, the same
way `scripts/verify_parsing.py` does it.

Output: console table + JSON at data/benchmark/cross_parser.json.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import psycopg
from demoparser2 import DemoParser

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"
DEMOS_DIR = BENCH / "demos"
OUT = BENCH / "cross_parser.json"

PG_DSN = os.environ.get(
    "HAGSTRUST_DB_URL_SYNC",
    "postgresql://hagstrust:hagstrust@localhost:5432/hagstrust",
)

# (demo_file_stem, external_match_id)
DEMOS = [
    ("faze-vs-spirit-dust2", "faze-vs-spirit-dust2"),
    ("spirit-vs-falcons-m1-dust2", "spirit-vs-falcons-m1-dust2"),
    ("spirit-vs-falcons-m2-nuke", "spirit-vs-falcons-m2-nuke"),
    ("spirit-vs-liquid-train", "spirit-vs-liquid-train"),
]


def demoparser2_kd(demo_path: Path) -> dict[str, dict]:
    """Count per-player kills + deaths from demoparser2 player_death events.

    Returns a dict keyed by steamid64 (string), with each entry holding
    `kills`, `deaths`, and the most recently seen `name` for display.
    """
    parser = DemoParser(str(demo_path))
    df = parser.parse_event(
        "player_death",
        player=["name", "steamid"],
        other=["total_rounds_played"],
    )
    counts: dict[str, dict] = {}
    for row in df.itertuples(index=False):
        attacker_id = getattr(row, "attacker_steamid", None)
        attacker_name = getattr(row, "attacker_name", None)
        victim_id = getattr(row, "user_steamid", None)
        victim_name = getattr(row, "user_name", None)
        weapon = getattr(row, "weapon", "") or ""

        # demoparser2 leaves attacker_steamid empty/NaN on world deaths
        # (fall damage, suicide). Those should not credit a kill but the
        # death still counts.
        if attacker_id and str(attacker_id) != "0" and not _isnan(attacker_id):
            # Filter team-kills out? HLTV totalstats counts team-kills as
            # kills for the attacker, so we keep them.
            aid = str(attacker_id)
            entry = counts.setdefault(
                aid, {"kills": 0, "deaths": 0, "name": attacker_name or aid}
            )
            entry["kills"] += 1
            if attacker_name:
                entry["name"] = attacker_name

        if victim_id and not _isnan(victim_id):
            vid = str(victim_id)
            entry = counts.setdefault(
                vid, {"kills": 0, "deaths": 0, "name": victim_name or vid}
            )
            entry["deaths"] += 1
            if victim_name:
                entry["name"] = victim_name

    # Self-inflicted death (suicide/world) shows up as victim==attacker
    # (sometimes) or as an empty attacker. The above already credits the
    # death from the user side; nothing extra to do.
    return counts


def _isnan(v) -> bool:
    try:
        return v != v  # NaN trick
    except Exception:
        return False


def awpy_kd(
    conn: psycopg.Connection, external_match_id: str
) -> dict[str, dict]:
    """Reconstruct per-player K/D for a single match from feature_sets.

    Returns a dict keyed by steamid64 (accounts.external_user_id), with
    `kills`, `deaths`, `name` rounded to ints. Mirrors the formula in
    verify_parsing.py but scoped to a single match instead of a series
    aggregate.
    """
    cur = conn.execute(
        """
        SELECT
          a.canonical_name AS nick,
          a.external_user_id AS steamid,
          (m.metadata->>'total_rounds')::float AS total_rounds,
          (fs.values->>'combat.ct.kills_per_round')::float AS ct_kpr,
          (fs.values->>'combat.t.kills_per_round')::float  AS t_kpr,
          (fs.values->>'combat.ct.deaths_per_round')::float AS ct_dpr,
          (fs.values->>'combat.t.deaths_per_round')::float  AS t_dpr
        FROM feature_sets fs
        JOIN accounts a ON a.id = fs.account_id
        JOIN matches  m ON m.id = fs.match_id
        WHERE m.external_match_id = %s
          AND fs.feature_version = 'cs2_behavior:v3'
          AND fs.scope = 'player_match'
        """,
        (external_match_id,),
    )
    out: dict[str, dict] = {}
    for nick, steamid, total_rounds, ct_kpr, t_kpr, ct_dpr, t_dpr in cur.fetchall():
        if total_rounds is None or steamid is None:
            continue
        half = total_rounds / 2.0
        kills = (ct_kpr or 0) * half + (t_kpr or 0) * half
        deaths = (ct_dpr or 0) * half + (t_dpr or 0) * half
        out[str(steamid)] = {
            "kills": int(round(kills)),
            "deaths": int(round(deaths)),
            "name": nick,
        }
    return out


def compare(
    awpy: dict[str, dict], dp2: dict[str, dict]
) -> list[dict]:
    """Build per-player comparison rows joined on steamid64."""
    all_ids = sorted(set(awpy) | set(dp2))
    rows: list[dict] = []
    for sid in all_ids:
        a = awpy.get(sid)
        d = dp2.get(sid)
        name = (a or d).get("name", sid)
        a_k = a["kills"] if a else None
        a_d = a["deaths"] if a else None
        d_k = d["kills"] if d else None
        d_d = d["deaths"] if d else None
        delta_k = (a_k - d_k) if (a_k is not None and d_k is not None) else None
        delta_d = (a_d - d_d) if (a_d is not None and d_d is not None) else None
        rows.append(
            {
                "steamid": sid,
                "name": name,
                "awpy_kills": a_k,
                "demoparser2_kills": d_k,
                "delta_kills": delta_k,
                "awpy_deaths": a_d,
                "demoparser2_deaths": d_d,
                "delta_deaths": delta_d,
            }
        )
    # Sort by demoparser2 kills desc for readability
    rows.sort(key=lambda r: (r["demoparser2_kills"] or 0), reverse=True)
    return rows


def print_table(demo: str, rows: list[dict]) -> None:
    print(f"\n=== {demo} ===")
    header = (
        f"{'player':>14} {'sid_tail':>8} "
        f"{'awpy K':>6} {'dp2 K':>6} {'dK':>4}  "
        f"{'awpy D':>6} {'dp2 D':>6} {'dD':>4}"
    )
    print(header)
    print("-" * len(header))
    for r in rows:
        sid_tail = r["steamid"][-6:] if r["steamid"] else "?"
        ak = "?" if r["awpy_kills"] is None else r["awpy_kills"]
        dk = "?" if r["demoparser2_kills"] is None else r["demoparser2_kills"]
        ad = "?" if r["awpy_deaths"] is None else r["awpy_deaths"]
        dd = "?" if r["demoparser2_deaths"] is None else r["demoparser2_deaths"]
        delk = (
            "?"
            if r["delta_kills"] is None
            else f"{r['delta_kills']:+d}"
        )
        deld = (
            "?"
            if r["delta_deaths"] is None
            else f"{r['delta_deaths']:+d}"
        )
        print(
            f"{r['name']:>14} {sid_tail:>8} "
            f"{ak:>6} {dk:>6} {delk:>4}  "
            f"{ad:>6} {dd:>6} {deld:>4}"
        )


def main() -> int:
    summary: list[dict] = []
    with psycopg.connect(PG_DSN) as conn:
        for demo_stem, match_id in DEMOS:
            demo_path = DEMOS_DIR / f"{demo_stem}.dem"
            if not demo_path.exists():
                print(f"missing demo: {demo_path}", file=sys.stderr)
                continue
            print(f"\nParsing {demo_path.name} with demoparser2...", flush=True)
            dp2 = demoparser2_kd(demo_path)
            print(f"  -> {len(dp2)} unique steamids in player_death events")
            awpy = awpy_kd(conn, match_id)
            print(f"  -> {len(awpy)} awpy participants in Postgres")
            rows = compare(awpy, dp2)
            print_table(demo_stem, rows)
            # Aggregate stats
            deltas_k = [
                abs(r["delta_kills"]) for r in rows if r["delta_kills"] is not None
            ]
            deltas_d = [
                abs(r["delta_deaths"]) for r in rows if r["delta_deaths"] is not None
            ]
            summary.append(
                {
                    "demo": demo_stem,
                    "external_match_id": match_id,
                    "n_rows": len(rows),
                    "max_abs_delta_kills": max(deltas_k) if deltas_k else None,
                    "max_abs_delta_deaths": max(deltas_d) if deltas_d else None,
                    "rows": rows,
                }
            )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nsaved -> {OUT}")

    # Final aggregate verdict
    all_dk = [
        abs(r["delta_kills"])
        for s in summary
        for r in s["rows"]
        if r["delta_kills"] is not None
    ]
    all_dd = [
        abs(r["delta_deaths"])
        for s in summary
        for r in s["rows"]
        if r["delta_deaths"] is not None
    ]
    print("\n=== AGGREGATE ===")
    print(f"  joined rows across all demos: {len(all_dk)}")
    if all_dk:
        print(
            f"  delta_kills:  max={max(all_dk)}  mean={sum(all_dk)/len(all_dk):.2f}"
            f"  >2 count={sum(1 for x in all_dk if x > 2)}"
        )
    if all_dd:
        print(
            f"  delta_deaths: max={max(all_dd)}  mean={sum(all_dd)/len(all_dd):.2f}"
            f"  >2 count={sum(1 for x in all_dd if x > 2)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
