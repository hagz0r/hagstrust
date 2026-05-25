"""Run the analyze pipeline (AnalyzeJobRunner) on extracted benchmark demos.

Mimics what /v1/jobs/analyze does inside the FastAPI app but invoked from
the command line — useful for batch-parsing a directory of .dem files
after the downloader has populated `data/benchmark/demos/`.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.adapters.base import AdapterRegistry
from hagstrust.jobs import AnalyzeJobRunner
from hagstrust.jobs.events import JobEventBus
from hagstrust.storage.db.config import default_db_config
from hagstrust.storage.db.engine import (
    create_async_engine_from_config,
    create_session_factory,
)
from hagstrust.storage.db.repositories import JobRepo, get_tenant_id_by_slug
from hagstrust.vector.qdrant import QdrantVectorIndex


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
        default=3,
        help="How many demos per analyze job (matches a single bo3 series).",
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

    # Group demos into bo3-sized batches.
    batches = [
        demo_files[i : i + args.batch_size]
        for i in range(0, len(demo_files), args.batch_size)
    ]
    print(f"will run {len(batches)} analyze jobs")

    for batch_idx, batch in enumerate(batches, 1):
        names = ", ".join(p.name for p in batch)
        print(f"\n[{batch_idx}/{len(batches)}] starting job on: {names}")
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
        print(f"  job_id={job_id}")
        try:
            await runner.run(job_id, list(batch), game_key="cs2")
            async with session_factory() as session:
                job = await JobRepo(session).get(job_id)
                print(
                    f"  done: status={job.status} "
                    f"feature_sets={job.metadata_.get('feature_sets')} "
                    f"fingerprints={job.metadata_.get('fingerprints')} "
                    f"matches={len(job.metadata_.get('match_ids', []))}"
                )
        except Exception as err:
            print(f"  FAILED: {err}")

    await engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
