"""End-to-end CLI: parse CS2 demos, build fingerprints, search similar players.

Run from project root:
    uv run python src/run_pipeline.py <demo.dem> [<demo2.dem> ...] [--top-n 5]

Pipeline (all in-memory, no persistence):
    .dem  ->  CS2Adapter.parse_artifact  ->  CanonicalMatchBundle
          ->  CS2Adapter.extract_features  ->  FeatureSet[player, match]
          ->  build_fingerprints  ->  FingerprintVector (cs2_behavior + universal)
          ->  upsert_fingerprints into InMemoryVectorIndex
          ->  search_similar_fingerprints for each player

Prints stage counts, errors, and top-N nearest neighbours per fingerprint with
similarity score and link confidence.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.core.features import FeatureSet, FingerprintVector
from hagstrust.core.identity import AccountKey
from hagstrust.sdk.batch import PartnerBatchBuilder
from hagstrust.similarity.scoring import (
    SimilarityEvidenceConfig,
    build_link_candidate,
)
from hagstrust.vector import (
    collection_name_for_fingerprint,
    upsert_fingerprints,
)
from hagstrust.vector.memory import InMemoryVectorIndex
from hagstrust.worker.pipeline import BatchWorkflowService

PER_MATCH_SEPARATOR = "__match__"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run CS2 demo -> fingerprint -> similarity pipeline locally.",
    )
    parser.add_argument(
        "demos",
        nargs="+",
        type=Path,
        help="Path(s) to .dem file(s). Place multiple to populate a corpus to search against.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=5,
        help="Number of nearest neighbours to print per player (default 5).",
    )
    parser.add_argument(
        "--tenant-id",
        default="local",
        help="Tenant id stamped on records (default 'local').",
    )
    parser.add_argument(
        "--platform-key",
        default="local",
        help="Platform key stamped on records (default 'local').",
    )
    parser.add_argument(
        "--show-features",
        action="store_true",
        help="Print raw FeatureSet values per (player, match) for inspection.",
    )
    parser.add_argument(
        "--per-match",
        action="store_true",
        help=(
            "Treat each (player, match) as a separate fingerprint instead of "
            "aggregating per player. Lets you check whether the same player's "
            "fingerprints across different matches are similar to each other."
        ),
    )
    parser.add_argument(
        "--game-only",
        action="store_true",
        help="Skip universal-traits search; only show cs2_behavior nearest neighbours.",
    )
    parser.add_argument(
        "--universal-only",
        action="store_true",
        help="Skip game-specific search; only show universal_fps_traits nearest neighbours.",
    )
    return parser.parse_args(argv)


def _build_manifest_and_paths(
    demo_paths: list[Path],
    tenant_id: str,
    platform_key: str,
) -> tuple[object, dict[str, Path]]:
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    builder = PartnerBatchBuilder(
        game_key="cs2",
        platform_key=platform_key,
        batch_external_id=f"local-{timestamp}",
        metadata={"tenant_id": tenant_id},
    )
    artifact_paths: dict[str, Path] = {}
    for demo_path in demo_paths:
        resolved = demo_path.expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"demo file not found: {resolved}")
        artifact_external_id = resolved.name
        match_external_id = resolved.stem
        builder.add_local_artifact(
            path=resolved,
            artifact_external_id=artifact_external_id,
            artifact_type="demo",
            match_external_id=match_external_id,
        )
        artifact_paths[artifact_external_id] = resolved
    return builder.to_manifest(), artifact_paths


def _print_stages(result) -> None:  # noqa: ANN001
    print("\n=== Workflow stages ===")
    for stage in result.stages:
        line = f"  {stage.stage.value:<22} {stage.state.value:<10} count={stage.count}"
        if stage.reason:
            line += f"  reason={stage.reason}"
        print(line)
    counts = result.counts
    print(
        "\n  totals: "
        f"artifacts={counts.artifacts} bundles={counts.parsed_bundles} "
        f"features={counts.feature_sets} fingerprints={counts.fingerprints} "
        f"vector_points={counts.vector_points} errors={counts.errors}"
    )


def _print_errors(result) -> None:  # noqa: ANN001
    if not result.errors:
        return
    print("\n=== Errors ===")
    for error in result.errors:
        path = f" path={error.path}" if error.path else ""
        artifact = f" artifact={error.artifact_external_id}" if error.artifact_external_id else ""
        print(f"  [{error.stage.value}] {error.message}{path}{artifact}")


def _build_per_match_fingerprints(
    adapter: CS2Adapter,
    feature_sets,  # noqa: ANN001
) -> list[FingerprintVector]:
    """Make each (player, match) a separate fingerprint by suffixing external_user_id."""
    fingerprints: list[FingerprintVector] = []
    for feature_set in feature_sets:
        match_suffix = feature_set.match_external_id or "unknown"
        scoped = FeatureSet(
            tenant_id=feature_set.tenant_id,
            game_key=feature_set.game_key,
            platform_key=feature_set.platform_key,
            external_user_id=(
                f"{feature_set.external_user_id}{PER_MATCH_SEPARATOR}{match_suffix}"
            ),
            feature_version=feature_set.feature_version,
            scope=feature_set.scope,
            values=dict(feature_set.values),
            match_external_id=feature_set.match_external_id,
            completeness_score=feature_set.completeness_score,
            sample_count=feature_set.sample_count,
            metadata=dict(feature_set.metadata),
        )
        fingerprints.append(adapter.build_game_fingerprint([scoped]))
        if adapter.capabilities.emits_universal_traits:
            fingerprints.append(adapter.map_to_universal_traits([scoped]))
    return fingerprints


def _split_per_match_id(external_user_id: str) -> tuple[str, str | None]:
    if PER_MATCH_SEPARATOR in external_user_id:
        player, match = external_user_id.split(PER_MATCH_SEPARATOR, 1)
        return player, match
    return external_user_id, None


def _print_feature_values(feature_sets) -> None:  # noqa: ANN001
    if not feature_sets:
        return
    print("\n=== FeatureSet values (per player, per match) ===")
    grouped: dict[str, list] = {}
    for feature_set in feature_sets:
        grouped.setdefault(feature_set.external_user_id, []).append(feature_set)
    feature_names: list[str] = []
    if feature_sets:
        feature_names = sorted(feature_sets[0].values.keys())
    name_width = max(len(name) for name in feature_names) if feature_names else 0
    for player_id in sorted(grouped):
        sets = grouped[player_id]
        print(f"\n  player={player_id} (matches={len(sets)})")
        for name in feature_names:
            row_values = [
                feature_set.values.get(name, 0.0) for feature_set in sets
            ]
            joined = "  ".join(f"{value:9.4f}" for value in row_values)
            print(f"    {name.ljust(name_width)}  {joined}")


def _print_fingerprint_summary(fingerprints: tuple[FingerprintVector, ...]) -> None:
    print("\n=== Fingerprints ===")
    if not fingerprints:
        print("  (none — pipeline produced no fingerprints)")
        return
    for fingerprint in fingerprints:
        print(
            f"  {fingerprint.game_key:<10} "
            f"player={fingerprint.external_user_id:<20} "
            f"version={fingerprint.feature_version:<28} "
            f"dim={len(fingerprint.vector):<3} "
            f"samples={fingerprint.sample_count} "
            f"completeness={fingerprint.completeness_score:.2f}"
        )


def _format_search_section(
    title: str,
    fingerprints: list[FingerprintVector],
    index: InMemoryVectorIndex,
    top_n: int,
    config: SimilarityEvidenceConfig,
) -> None:
    if not fingerprints:
        return
    print(f"\n=== Top-{top_n} similar — {title} ===")
    fingerprint_by_id = {
        (collection_name_for_fingerprint(fp), _payload_id(fp)): fp for fp in fingerprints
    }
    for source_fp in fingerprints:
        collection_name = collection_name_for_fingerprint(source_fp)
        results = index.search(collection_name, source_fp.vector, top_n + 1)
        own_id = _payload_id(source_fp)
        peer_results = [r for r in results if r.payload.get("external_user_id") != own_id]
        peer_results = peer_results[:top_n]

        source_player, source_match = _split_per_match_id(source_fp.external_user_id)
        source_label = (
            f"{source_player} @ {source_match}" if source_match else source_player
        )
        print(
            f"\n  source: {source_label} "
            f"({source_fp.game_key}, samples={source_fp.sample_count}, "
            f"completeness={source_fp.completeness_score:.2f})"
        )
        if not peer_results:
            print("    (no peers in index — load more demos for cross-comparison)")
            continue
        for rank, candidate_result in enumerate(peer_results, start=1):
            candidate_fp = fingerprint_by_id.get(
                (collection_name, candidate_result.payload.get("external_user_id"))
            )
            if candidate_fp is None:
                print(
                    f"    {rank}. player={candidate_result.payload.get('external_user_id')} "
                    f"similarity={candidate_result.score:.4f}"
                )
                continue
            link_candidate = build_link_candidate(
                source_account=_account_key(source_fp),
                candidate_account=_account_key(candidate_fp),
                source_fingerprint=source_fp,
                candidate_fingerprint=candidate_fp,
                config=config,
            )
            cand_player, cand_match = _split_per_match_id(candidate_fp.external_user_id)
            same_player_marker = ""
            if cand_match is not None and cand_player == source_player:
                same_player_marker = "  <-- SAME PLAYER"
            cand_label = (
                f"{cand_player} @ {cand_match}" if cand_match else cand_player
            )
            print(
                f"    {rank}. {cand_label:<60}  "
                f"similarity={link_candidate.similarity_score:.4f}  "
                f"confidence={link_candidate.link_confidence:.4f}"
                f"{same_player_marker}"
            )


def _payload_id(fingerprint: FingerprintVector) -> str:
    return fingerprint.external_user_id


def _account_key(fingerprint: FingerprintVector) -> AccountKey:
    return AccountKey(
        tenant_id=fingerprint.tenant_id,
        game_key=fingerprint.game_key,
        platform_key=fingerprint.platform_key,
        external_user_id=fingerprint.external_user_id,
    )


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    if args.game_only and args.universal_only:
        print("error: --game-only and --universal-only are mutually exclusive", file=sys.stderr)
        return 2

    try:
        manifest, artifact_paths = _build_manifest_and_paths(
            demo_paths=list(args.demos),
            tenant_id=args.tenant_id,
            platform_key=args.platform_key,
        )
    except FileNotFoundError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    print(
        f"running pipeline: game=cs2 platform={args.platform_key} "
        f"tenant={args.tenant_id} artifacts={len(artifact_paths)}"
    )

    adapter = CS2Adapter()
    service = BatchWorkflowService(adapter=adapter)
    result = service.run(manifest, artifact_paths)

    _print_stages(result)
    _print_errors(result)

    if not result.fingerprints:
        print("\nno fingerprints produced — cannot search.")
        return 1 if not result.ok else 0

    if args.show_features:
        _print_feature_values(result.feature_sets)

    if args.per_match:
        fingerprints: list[FingerprintVector] = _build_per_match_fingerprints(
            adapter, result.feature_sets
        )
        print(
            f"\nper-match mode: built {len(fingerprints)} fingerprints "
            f"({len(result.feature_sets)} player-match feature_sets)"
        )
    else:
        fingerprints = list(result.fingerprints)

    _print_fingerprint_summary(tuple(fingerprints))

    index = InMemoryVectorIndex()
    upserted = upsert_fingerprints(index, fingerprints)
    print("\n=== Vector collections ===")
    for collection_name, count in sorted(upserted.items()):
        print(f"  {collection_name}: {count} points")

    game_specific = [fp for fp in fingerprints if fp.game_key != "universal"]
    universal = [fp for fp in fingerprints if fp.game_key == "universal"]

    config = SimilarityEvidenceConfig(model_version="local_inmem.v1")

    if not args.universal_only:
        _format_search_section(
            "cs2_behavior", game_specific, index, args.top_n, config
        )
    if not args.game_only:
        _format_search_section(
            "universal_fps_traits", universal, index, args.top_n, config
        )

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
