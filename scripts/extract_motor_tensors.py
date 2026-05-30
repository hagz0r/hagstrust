"""Parallel batch extraction of motor tensors from all benchmark demos.

For each .dem in data/benchmark/demos/ we awpy-parse and run
extract_round_motor_tensors. Output per match: one .npz at
data/ml/tensors/<match_external_id>.npz containing:

  tensors  : float32 array (N_segments, C, L)
  steamids : <U24 array (N_segments,)
  rounds   : int32 array (N_segments,)
  match    : <U200 single-element array with the match external id

Idempotent: skips matches whose .npz already exists. Workers are
ProcessPoolExecutor so each holds its own awpy parse (~7 GB RAM peak,
~12-15 s per demo after the vectorisation work). --workers 4 by default.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"
OUT_DIR = ROOT / "data" / "ml" / "tensors"


def worker_extract_one(demo_path_str: str) -> dict:
    """Worker process: parse + extract motor tensors + write .npz."""
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))

    import numpy as _np
    import time as _time

    from hagstrust.adapters.cs2.adapter import PLAYER_PROPS
    from hagstrust.ml.motor_channels import extract_round_motor_tensors
    from utils.awpy_adapter import parse_demo_with_awpy

    demo_path = _Path(demo_path_str)
    match_id = demo_path.stem
    out_path = OUT_DIR / f"{match_id}.npz"

    if out_path.exists():
        # Lightweight sanity check: file is non-empty.
        if out_path.stat().st_size > 1024:
            return {"match": match_id, "status": "skipped", "segments": None}

    t0 = _time.perf_counter()
    try:
        parsed = parse_demo_with_awpy(
            demo_path=demo_path,
            parse_ticks=True,
            tick_player_props=PLAYER_PROPS,
            verbose=False,
        )
    except Exception as err:
        return {
            "match": match_id,
            "status": "parse_failed",
            "error": f"{type(err).__name__}: {err}",
            "elapsed": _time.perf_counter() - t0,
        }

    try:
        segments = extract_round_motor_tensors(parsed)
    except Exception as err:
        return {
            "match": match_id,
            "status": "extract_failed",
            "error": f"{type(err).__name__}: {err}",
            "elapsed": _time.perf_counter() - t0,
        }

    if not segments:
        return {
            "match": match_id,
            "status": "empty",
            "segments": 0,
            "elapsed": _time.perf_counter() - t0,
        }

    tensors = _np.stack([s["tensor"] for s in segments]).astype(_np.float32)
    steamids = _np.array([s["steamid"] for s in segments], dtype="<U24")
    rounds = _np.array([s["round_num"] for s in segments], dtype=_np.int32)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # numpy auto-appends .npz if the path doesn't end in .npz, so the temp
    # path MUST end in .npz too — otherwise we save to <stem>.npz.tmp.npz
    # and the rename target doesn't exist. Include pid so concurrent workers
    # don't collide.
    import os as _os
    tmp = out_path.parent / f"{match_id}.tmp_{_os.getpid()}.npz"
    _np.savez_compressed(
        tmp,
        tensors=tensors,
        steamids=steamids,
        rounds=rounds,
        match=_np.array([match_id], dtype="<U200"),
    )
    tmp.replace(out_path)

    return {
        "match": match_id,
        "status": "ok",
        "segments": len(segments),
        "elapsed": _time.perf_counter() - t0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demos-dir", type=Path, default=DEMOS_DIR)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    demos = sorted(args.demos_dir.glob("*.dem"))
    if args.limit:
        demos = demos[: args.limit]
    if not demos:
        print(f"no demos in {args.demos_dir}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"=== motor-tensor extraction: {len(demos)} demos, {args.workers} workers ===")
    t_start = time.time()
    done = 0
    fails: list[dict] = []
    total_segments = 0

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(worker_extract_one, str(p)): p for p in demos}
        for fut in as_completed(futures):
            result = fut.result()
            done += 1
            tag = result["status"]
            if tag == "ok":
                total_segments += result["segments"]
                rate = done / max(time.time() - t_start, 1e-6) * 60
                eta = (len(demos) - done) / rate * 60 if rate > 0 else 0
                print(
                    f"[{done}/{len(demos)}] {result['match']:<48} "
                    f"OK  {result['segments']:>4} segs  "
                    f"{result['elapsed']:.1f}s  (rate {rate:.1f}/min, "
                    f"ETA {eta:.0f}s)",
                    flush=True,
                )
            elif tag == "skipped":
                print(f"[{done}/{len(demos)}] {result['match']:<48} skip (exists)", flush=True)
            else:
                err = result.get("error", "?")
                print(f"[{done}/{len(demos)}] {result['match']:<48} {tag.upper()}: {err}", flush=True)
                fails.append(result)

    elapsed_total = time.time() - t_start
    print(
        f"\n=== finished in {elapsed_total / 60:.1f} min  total_segments={total_segments} "
        f"  failed={len(fails)} ==="
    )
    for f in fails:
        print(f"  FAIL {f['match']}: {f.get('error', '?')}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
