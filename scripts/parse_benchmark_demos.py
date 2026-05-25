"""Drive the analyze pipeline (AnalyzeJobRunner) on extracted demos.

Mimics what /v1/jobs/analyze does inside the FastAPI app, but invoked
from the command line — useful for batch-parsing a directory of .dem
files after the downloader populates data/benchmark/demos/.

Robustness for long unattended runs:

  - default batch-size = 1. awpy parsing of a 500-900 MB Source 2 demo
    holds ~7 GB RAM resident; batching multiple demos in one job
    accumulates memory and OOMs the worker around the 6-8 demo mark.
    One demo per job releases between demos.
  - explicit gc.collect() between demos.
  - skip-already-parsed: if a match with the same external_match_id is
    already in Postgres at status=done, skip its demo unless
    --force-reparse is passed.
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import select

from hagstrust.adapters.base import AdapterRegistry
from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.jobs import AnalyzeJobRunner
from hagstrust.jobs.events import JobEventBus
from hagstrust.storage.db.config import default_db_config
from hagstrust.storage.db.engine import (
    create_async_engine_from_config,
    create_session_factory,
)
from hagstrust.storage.db.models import Match
from hagstrust.storage.db.repositories import JobRepo, get_tenant_id_by_slug
from hagstrust.vector.qdrant import QdrantVectorIndex


def _match_external_id_for(demo_path: Path) -> str:
    """Mirror the convention runner.run uses to key matches in Postgres."""
    return demo_path.stem


async def _already_parsed_match_ids(session_factory) -> set[str]:
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Match.external_match_id).where(
                    Match.metadata_.contains({"feature_version": "cs2_behavior:v3"})
                )
            )
        ).all()
    return {row[0] for row in rows}


async def _all_match_external_ids(session_factory) -> set[str]:
    async with session_factory() as session:
        rows = (
            await session.execute(select(Match.external_match_id))
        ).all()
    return {row[0] for row in rows}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--demos-dir",
        type=Path,
        default=ROOT / "data" / "benchmark" / "demos",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1,
        help=(
            "Demos per analyze job. Default 1 — awpy keeps ~7 GB RAM resident, "
            "and batching across demos accumulates that until the worker OOMs."
        ),
    )
    parser.add_argument(
        "--force-reparse",
        action="store_true",
        help="Re-parse even if the match already exists in Postgres.",
    )
    args = parser.parse_args()

    demo_files = sorted(args.demos_dir.glob("*.dem"))
    if not demo_files:
        print(f"no .dem files in {args.demos_dir}")
        return 1
    print(f"found {len(demo_files)} demos in {args.demos_dir}")

    config = default_db_config()
    engine = create_async_engine_from_config(config)
    session_factory = create_session_factory(engine)
    qdrant = QdrantVectorIndex(url=config.qdrant_url, api_key=config.qdrant_api_key)
    registry = AdapterRegistry()
    registry.register(CS2Adapter())
    bus = JobEventBus()
    runner = AnalyzeJobRunner(
        session_factory=session_factory,
        qdrant=qdrant,
        registry=registry,
        event_bus=bus,
    )

    # Skip-if-already-parsed: pull every match_external_id currently in
    # Postgres; any demo whose stem matches one of those is treated as
    # already done. This is "stem matches" not "exact match" because the
    # runner derives external_match_id from the demo filename.
    skip: set[str] = set()
    if not args.force_reparse:
        skip = await _all_match_external_ids(session_factory)
        print(f"  {len(skip)} matches already in Postgres; will skip")

    pending = [p for p in demo_files if _match_external_id_for(p) not in skip]
    print(f"  {len(pending)} demos remain to parse")

    # Batch into runs of `batch_size`. Default = 1.
    batches = [
        pending[i : i + args.batch_size]
        for i in range(0, len(pending), args.batch_size)
    ]
    print(f"will run {len(batches)} analyze jobs (batch_size={args.batch_size})")

    fails: list[tuple[str, str]] = []
    for batch_idx, batch in enumerate(batches, 1):
        names = ", ".join(p.name for p in batch)
        print(f"\n[{batch_idx}/{len(batches)}] starting job on: {names}", flush=True)
        async with session_factory() as session:
            tenant_id = await get_tenant_id_by_slug(session, "local")
            job_id = await JobRepo(session).create(
                tenant_id=tenant_id,
                job_type="analyze_demos",
                input_payload={
                    "filenames": [p.name for p in batch],
                    "tenant_slug": "local",
                    "platform_key": "local",
                    "game_key": "cs2",
                },
            )
            await session.commit()
        print(f"  job_id={job_id}", flush=True)
        try:
            await runner.run(job_id, list(batch), game_key="cs2")
            async with session_factory() as session:
                job = await JobRepo(session).get(job_id)
                md = job.metadata_ or {}
                print(
                    f"  done: status={job.status} "
                    f"feature_sets={md.get('feature_sets')} "
                    f"fingerprints={md.get('fingerprints')} "
                    f"matches={len(md.get('match_ids', []))}",
                    flush=True,
                )
        except Exception as err:
            print(f"  FAILED: {err}", flush=True)
            fails.append((names, str(err)))

        # Force-release awpy's giant in-memory parse trees between
        # demos. asyncio.to_thread'd worker keeps references alive past
        # the await otherwise, and a 100-demo run would burn through
        # RAM by demo 5-6.
        gc.collect()

    await engine.dispose()

    print(
        f"\n=== summary: total={len(batches)} ok={len(batches) - len(fails)} "
        f"failed={len(fails)} ==="
    )
    for name, err in fails:
        print(f"  FAIL  {name}: {err}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
