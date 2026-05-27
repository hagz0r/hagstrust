"""cProfile the synchronous heavy path: parse_artifact + extract_features.

Runs the exact code the analyze pipeline runs (minus DB/Qdrant writes)
on a single demo and prints the top functions by cumulative time, so we
stop guessing where the ~3 min/demo actually goes.
"""
from __future__ import annotations

import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.adapters.base import RawArtifact

DEMO = ROOT / "data" / "benchmark" / "demos" / "spirit-vs-falcons-m1-dust2.dem"


def build_artifact(path: Path) -> RawArtifact:
    return RawArtifact(
        tenant_id="local",
        game_key="cs2",
        platform_key="local",
        match_external_id=path.stem,
        artifact_external_id=path.stem,
        artifact_type="demo",
        local_path=path,
        metadata={},
    )


def run_once(adapter: CS2Adapter, artifact: RawArtifact) -> None:
    t0 = time.perf_counter()
    bundle = adapter.parse_artifact(artifact)
    t1 = time.perf_counter()
    feature_sets = adapter.extract_features(bundle)
    t2 = time.perf_counter()
    print(f"  parse_artifact:  {t1 - t0:7.1f}s")
    print(f"  extract_features:{t2 - t1:7.1f}s")
    print(f"  feature_sets:    {len(feature_sets)}")
    print(f"  canonical events:{len(bundle.events)}")


def main() -> int:
    if not DEMO.exists():
        print(f"demo not found: {DEMO}")
        return 1
    adapter = CS2Adapter()
    artifact = build_artifact(DEMO)

    print(f"profiling {DEMO.name} ({DEMO.stat().st_size / 1024 / 1024:.0f} MB)")
    profiler = cProfile.Profile()
    profiler.enable()
    run_once(adapter, artifact)
    profiler.disable()

    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream).sort_stats("cumulative")
    stats.print_stats(35)
    print("\n=== TOP BY CUMULATIVE TIME ===")
    print(stream.getvalue())

    # Also by total (self) time — catches hot leaf functions.
    stream2 = io.StringIO()
    stats2 = pstats.Stats(profiler, stream=stream2).sort_stats("tottime")
    stats2.print_stats(20)
    print("\n=== TOP BY SELF TIME ===")
    print(stream2.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
