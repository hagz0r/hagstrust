"""Measure per-match recall@K on whatever fingerprints sit in Qdrant.

For each (account, match) point in the per-match collection we treat it as
the "query" and ask Qdrant for the N nearest neighbours. We then check how
many of the K nearest are the same player in a *different* match — that's
the cross-match self-identification signal the product depends on.

Output: console table + JSON summary saved to data/benchmark/recall.json.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"
DEFAULT_OUT = BENCH / "recall.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--collection",
        default="game_fingerprints__cs2__cs2_behavior_v2__per_match",
        help="Qdrant collection to evaluate.",
    )
    parser.add_argument("--top-k", type=int, nargs="+", default=[1, 3, 5, 10])
    parser.add_argument(
        "--qdrant-url",
        default=os.environ.get("HAGSTRUST_QDRANT_URL", "http://localhost:6333"),
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    client = QdrantClient(url=args.qdrant_url)

    info = client.get_collection(args.collection)
    total_points = info.points_count
    print(f"collection: {args.collection}  points={total_points}")

    # Pull every point with payload to know account/match identity for each.
    all_points: list[dict] = []
    offset = None
    while True:
        records, offset = client.scroll(
            collection_name=args.collection,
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
                    "canonical_name": payload.get("canonical_name"),
                    "map_name": payload.get("map_name"),
                }
            )
        if offset is None:
            break

    # How many matches per player?
    matches_by_player: dict[str, set] = defaultdict(set)
    for p in all_points:
        if p["account_id"] and p["match_id"]:
            matches_by_player[p["account_id"]].add(p["match_id"])
    players_with_enough_data = {
        acc: ms for acc, ms in matches_by_player.items() if len(ms) >= 2
    }
    print(f"players with >=2 matches: {len(players_with_enough_data)} of {len(matches_by_player)}")

    max_k = max(args.top_k)
    per_query_hits: list[dict] = []
    for query in all_points:
        if query["account_id"] not in players_with_enough_data:
            continue
        query_vec = client.retrieve(
            args.collection, [query["id"]], with_vectors=True
        )[0].vector
        # query_points is the qdrant-client 1.10+ replacement for .search()
        response = client.query_points(
            collection_name=args.collection,
            query=query_vec,
            limit=max_k + 1,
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
                    "score": hit.score,
                    "canonical_name": payload.get("canonical_name"),
                }
            )
            if len(ordered) == max_k:
                break

        hits = {
            k: any(
                cand["account_id"] == query["account_id"]
                and cand["match_id"] != query["match_id"]
                for cand in ordered[:k]
            )
            for k in args.top_k
        }
        per_query_hits.append(
            {
                "query_account": query["canonical_name"] or query["account_id"],
                "query_match": query["match_id"],
                "query_map": query["map_name"],
                "hits": hits,
                "top": [
                    {
                        "name": c["canonical_name"],
                        "match": c["match_id"],
                        "score": float(c["score"]),
                        "same_player": c["account_id"] == query["account_id"],
                    }
                    for c in ordered[:max_k]
                ],
            }
        )

    if not per_query_hits:
        print("no queries with eligible ground truth — need >=2 matches per player")
        return 1

    summary = {
        k: sum(1 for r in per_query_hits if r["hits"][k]) / len(per_query_hits)
        for k in args.top_k
    }

    print("\n=== recall summary ===")
    print(f"queries evaluated: {len(per_query_hits)}")
    for k in args.top_k:
        hits = sum(1 for r in per_query_hits if r["hits"][k])
        pct = summary[k] * 100
        print(f"  recall@{k:>2}: {hits}/{len(per_query_hits)} = {pct:.1f}%")

    # Per-player breakdown
    print("\n=== per-player breakdown (recall@5) ===")
    by_player: dict[str, list[bool]] = defaultdict(list)
    for r in per_query_hits:
        by_player[r["query_account"]].append(r["hits"].get(5, False))
    for name, results in sorted(by_player.items()):
        hits = sum(results)
        n = len(results)
        print(f"  {name:>12}: {hits}/{n}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fp:
        json.dump(
            {
                "collection": args.collection,
                "points": total_points,
                "queries_evaluated": len(per_query_hits),
                "recall_at_k": summary,
                "per_query": per_query_hits,
            },
            fp,
            indent=2,
        )
    print(f"\nsaved {args.output}")
    return 0


if __name__ == "__main__":
    main()
