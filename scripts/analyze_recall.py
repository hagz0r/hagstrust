"""Pretty per-player recall breakdown joined against Postgres for names.

The Qdrant payload sometimes doesn't include canonical_name (depends on
how the indexer was set up). We pull names from Postgres directly via
account_id so the report uses human-readable nicknames.
"""
from __future__ import annotations

import json
import sys
import os
from collections import defaultdict
from pathlib import Path

import psycopg
from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"


def load_account_names() -> dict[str, str]:
    dsn = os.environ.get(
        "HAGSTRUST_DB_URL_SYNC",
        "postgresql://hagstrust:hagstrust@localhost:5432/hagstrust",
    )
    with psycopg.connect(dsn) as conn:
        cur = conn.execute("select id::text, canonical_name from accounts")
        return {row[0]: row[1] or row[0] for row in cur.fetchall()}


def load_match_labels() -> dict[str, str]:
    dsn = os.environ.get(
        "HAGSTRUST_DB_URL_SYNC",
        "postgresql://hagstrust:hagstrust@localhost:5432/hagstrust",
    )
    with psycopg.connect(dsn) as conn:
        cur = conn.execute(
            "select id::text, external_match_id, map_name from matches"
        )
        return {
            row[0]: f"{row[1]} ({row[2]})"
            for row in cur.fetchall()
        }


def collection_summary(collection: str, name_map: dict[str, str], match_map: dict[str, str]) -> dict:
    client = QdrantClient(url="http://localhost:6333")
    all_points: list[dict] = []
    offset = None
    while True:
        records, offset = client.scroll(
            collection_name=collection,
            with_vectors=False,
            with_payload=True,
            limit=512,
            offset=offset,
        )
        for rec in records:
            payload = rec.payload or {}
            all_points.append(
                {
                    "id": rec.id,
                    "account_id": payload.get("account_id"),
                    "match_id": payload.get("match_id"),
                }
            )
        if offset is None:
            break

    matches_by_player: dict[str, set] = defaultdict(set)
    for p in all_points:
        if p["account_id"] and p["match_id"]:
            matches_by_player[p["account_id"]].add(p["match_id"])
    eligible = {acc for acc, ms in matches_by_player.items() if len(ms) >= 2}

    rows: list[dict] = []
    for query in all_points:
        if query["account_id"] not in eligible:
            continue
        try:
            query_vec = client.retrieve(collection, [query["id"]], with_vectors=True)[0].vector
        except Exception:
            continue
        response = client.query_points(
            collection_name=collection,
            query=query_vec,
            limit=11,
            with_payload=True,
        )
        ordered: list[dict] = []
        for hit in response.points:
            if hit.id == query["id"]:
                continue
            payload = hit.payload or {}
            ordered.append(
                {
                    "account_id": payload.get("account_id"),
                    "match_id": payload.get("match_id"),
                    "score": float(hit.score),
                    "same_player": payload.get("account_id") == query["account_id"],
                    "different_match": payload.get("match_id") != query["match_id"],
                }
            )
            if len(ordered) == 10:
                break
        rows.append(
            {
                "player": name_map.get(query["account_id"], query["account_id"]),
                "query_match": match_map.get(query["match_id"], query["match_id"]),
                "top10": ordered,
            }
        )
    return {"queries": rows}


def main() -> int:
    name_map = load_account_names()
    match_map = load_match_labels()

    collections = [
        "game_fingerprints__cs2__cs2_behavior_v2__per_match",
        "game_fingerprints__cs2__cs2_behavior_v3__per_match",
    ]
    for collection in collections:
        print(f"\n==== {collection} ====")
        summary = collection_summary(collection, name_map, match_map)

        # Per-player table: how many of THEIR queries land their other match in top-K
        by_player_k = defaultdict(lambda: {1: 0, 3: 0, 5: 0, 10: 0, "n": 0})
        for row in summary["queries"]:
            by_player_k[row["player"]]["n"] += 1
            for k in (1, 3, 5, 10):
                if any(c["same_player"] and c["different_match"] for c in row["top10"][:k]):
                    by_player_k[row["player"]][k] += 1

        print(f"\n{'player':>10} | {'n':>3} | {'@1':>5} {'@3':>5} {'@5':>5} {'@10':>5}")
        print("-" * 60)
        for player in sorted(by_player_k):
            stat = by_player_k[player]
            n = stat["n"]
            line = f"{player:>10} | {n:>3} | "
            for k in (1, 3, 5, 10):
                line += f"{stat[k]}/{n:<3}"
            print(line)

        print("\n--- detail: top-3 neighbours per query ---")
        for row in summary["queries"]:
            top3 = row["top10"][:3]
            disp = " | ".join(
                f"{name_map.get(c['account_id'], '???')[:8]:>8}@{c['score']:.3f}"
                + ("*" if c["same_player"] and c["different_match"] else "")
                for c in top3
            )
            q_player = row["player"]
            q_match = row["query_match"][:30]
            print(f"  {q_player:>10} {q_match:>30}: {disp}")

        out = BENCH / f"analyze_{collection.split('__')[2]}.json"
        out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())
