"""Parallel benchmark parser: N worker processes, one demo each.

The sequential parse_benchmark_demos.py leaves 8-15 CPU cores idle —
awpy parsing of one demo is effectively single-threaded for the
expensive pandas/polars conversion. This script fans demos out across
a ProcessPoolExecutor so several parse end-to-end (parse -> features ->
Postgres + Qdrant) at once.

Each worker process is fully self-contained: its own DB engine, its
own Qdrant client, its own asyncio loop for a single demo. That keeps
asyncpg (which can't cross a process boundary) and awpy's ~7 GB
resident set isolated per worker.

RAM is the limiter, not CPU: each worker peaks ~7 GB during parse, so
--workers 4 needs ~28 GB headroom. Default 4.

Idempotent: skips demos whose external_match_id is already in Postgres,
same as the sequential script. Safe to re-run after an interrupt.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _match_external_id_for(demo_path: Path) -> str:
    return demo_path.stem


# ---------------------------------------------------------------------------
# Worker — runs in a child process
# ---------------------------------------------------------------------------


def worker_parse_one(demo_path_str: str) -> dict:
    """Parse + persist a single demo. Returns a status dict.

    Imports happen inside the function so the parent process doesn't pay
    for them and each child gets a clean module state.
    """
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))

    import uuid as _uuid

    from hagstrust.adapters.base import AdapterRegistry
    from hagstrust.adapters.cs2 import CS2Adapter
    from hagstrust.jobs import AnalyzeJobRunner
    from hagstrust.jobs.events import JobEventBus
    from hagstrust.storage.db.config import default_db_config
    from hagstrust.storage.db.engine import (
        create_async_engine_from_config,
        create_session_factory,
    )
    from hagstrust.storage.db.repositories import JobRepo, get_tenant_id_by_slug
    from hagstrust.vector.qdrant import QdrantVectorIndex

    demo_path = _Path(demo_path_str)
    started = time.perf_counter()

    async def _run() -> dict:
        config = default_db_config()
        engine = create_async_engine_from_config(config)
        session_factory = create_session_factory(engine)
        qdrant = QdrantVectorIndex(url=config.qdrant_url, api_key=config.qdrant_api_key)
        registry = AdapterRegistry()
        registry.register(CS2Adapter())
        runner = AnalyzeJobRunner(
            session_factory=session_factory,
            qdrant=qdrant,
            registry=registry,
            event_bus=JobEventBus(),
        )
        try:
            async with session_factory() as session:
                tenant_id = await get_tenant_id_by_slug(session, "local")
                job_id = await JobRepo(session).create(
                    tenant_id=tenant_id,
                    job_type="analyze_demos",
                    input_payload={
                        "filenames": [demo_path.name],
                        "tenant_slug": "local",
                        "platform_key": "local",
                        "game_key": "cs2",
                    },
                )
                await session.commit()
            await runner.run(job_id, [demo_path], game_key="cs2")
            async with session_factory() as session:
                job = await JobRepo(session).get(job_id)
                md = job.metadata_ or {}
                return {
                    "demo": demo_path.name,
                    "status": job.status,
                    "feature_sets": md.get("feature_sets"),
                    "fingerprints": md.get("fingerprints"),
                    "matches": len(md.get("match_ids", [])),
                    "seconds": time.perf_counter() - started,
                }
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_run())
    except Exception as err:
        return {
            "demo": demo_path.name,
            "status": "failed",
            "error": f"{type(err).__name__}: {err}",
            "seconds": time.perf_counter() - started,
        }


# ---------------------------------------------------------------------------
# Parent — discovery + pool orchestration
# ---------------------------------------------------------------------------


async def _already_parsed_ids() -> set[str]:
    from sqlalchemy import select

    from hagstrust.storage.db.config import default_db_config
    from hagstrust.storage.db.engine import (
        create_async_engine_from_config,
        create_session_factory,
    )
    from hagstrust.storage.db.models import Match

    config = default_db_config()
    engine = create_async_engine_from_config(config)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            rows = (await session.execute(select(Match.external_match_id))).all()
        return {row[0] for row in rows}
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--demos-dir", type=Path, default=ROOT / "data" / "benchmark" / "demos"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel parse processes. Each peaks ~7 GB RAM.",
    )
    parser.add_argument("--force-reparse", action="store_true")
    args = parser.parse_args()

    demo_files = sorted(args.demos_dir.glob("*.dem"))
    if not demo_files:
        print(f"no .dem files in {args.demos_dir}")
        return 1
    print(f"found {len(demo_files)} demos in {args.demos_dir}")

    skip: set[str] = set()
    if not args.force_reparse:
        skip = asyncio.run(_already_parsed_ids())
        print(f"  {len(skip)} matches already in Postgres; will skip")

    pending = [p for p in demo_files if _match_external_id_for(p) not in skip]
    print(f"  {len(pending)} demos to parse across {args.workers} workers")
    if not pending:
        print("nothing to do")
        return 0

    started = time.time()
    done = 0
    fails: list[dict] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(worker_parse_one, str(p)): p for p in pending
        }
        for fut in as_completed(futures):
            result = fut.result()
            done += 1
            elapsed_total = time.time() - started
            rate = done / elapsed_total * 60  # demos/min
            eta_min = (len(pending) - done) / rate if rate > 0 else 0
            tag = "OK " if result["status"] == "done" else "ERR"
            print(
                f"[{done}/{len(pending)}] {tag} {result['demo']:<48} "
                f"{result['seconds']:.0f}s "
                f"(rate {rate:.1f}/min, ETA {eta_min:.0f} min)",
                flush=True,
            )
            if result["status"] != "done":
                fails.append(result)

    print(f"\n=== finished in {(time.time() - started) / 60:.1f} min; "
          f"ok={done - len(fails)} failed={len(fails)} ===")
    for f in fails:
        print(f"  FAIL {f['demo']}: {f.get('error', '?')}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
