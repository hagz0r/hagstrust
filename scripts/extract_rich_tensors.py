"""Parallel batch extraction of RICH tensors (v2 schema) from benchmark demos.

Output layout (content-addressed, parallel to motor v1):
  data/ml/tensors/<schema_v>/<sha256>.npz     where schema_v == "v2"
  data/ml/tensors/<schema_v>/manifest.jsonl

Each .npz contains:
  tensors  : float32 array (N_segments, 15, L)   # +8 channels vs v1
  steamids : <U24 array (N_segments,)
  rounds   : int32 array (N_segments,)
  match    : <U200 single-element array with the match external id

Coexists with v1 — running this script does NOT touch motor v1 tensors.

Idempotent: skip if sha-keyed .npz already exists at v2 path. Workers are
ProcessPoolExecutor (~7 GB RAM peak per worker, ~12-15 s per demo).
Default --workers 4.
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.rich_channels import RICH_SCHEMA_VERSION

DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"
TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
OUT_DIR = TENSOR_ROOT / RICH_SCHEMA_VERSION


def worker_extract_one(demo_path_str: str) -> dict:
    """Worker process: compute SHA, check cache, parse + extract rich tensors."""
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))

    import hashlib as _hashlib
    import numpy as _np
    import time as _time

    from hagstrust.adapters.cs2.adapter import PLAYER_PROPS
    from hagstrust.ml.rich_channels import RICH_SCHEMA_VERSION, extract_round_rich_tensors
    from utils.awpy_adapter import parse_demo_with_awpy

    demo_path = _Path(demo_path_str)
    match_id = demo_path.stem

    sha = _hashlib.sha256(demo_path.read_bytes()).hexdigest()

    schema_dir = (
        _Path(__file__).resolve().parents[1]
        / "data"
        / "ml"
        / "tensors"
        / RICH_SCHEMA_VERSION
    )
    out_path = schema_dir / f"{sha}.npz"
    manifest_path = schema_dir / "manifest.jsonl"
    schema_dir.mkdir(parents=True, exist_ok=True)

    if out_path.exists() and out_path.stat().st_size > 1024:
        import json as _json
        already = False
        if manifest_path.exists():
            for line in manifest_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = _json.loads(line)
                except Exception:
                    continue
                if obj.get("sha256") == sha:
                    already = True
                    break
        if not already:
            import datetime as _dt
            record = _json.dumps(
                {
                    "sha256": sha,
                    "match_external_id": match_id,
                    "source_path": str(demo_path),
                    "extracted_at": _dt.datetime.utcnow().isoformat() + "Z",
                },
                separators=(",", ":"),
            )
            with manifest_path.open("a", encoding="utf-8") as fh:
                fh.write(record + "\n")
        return {"match": match_id, "sha256": sha, "status": "skipped", "segments": None}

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
            "sha256": sha,
            "status": "parse_failed",
            "error": f"{type(err).__name__}: {err}",
            "elapsed": _time.perf_counter() - t0,
        }

    try:
        segments = extract_round_rich_tensors(parsed)
    except Exception as err:
        return {
            "match": match_id,
            "sha256": sha,
            "status": "extract_failed",
            "error": f"{type(err).__name__}: {err}",
            "elapsed": _time.perf_counter() - t0,
        }

    if not segments:
        return {
            "match": match_id,
            "sha256": sha,
            "status": "empty",
            "segments": 0,
            "elapsed": _time.perf_counter() - t0,
        }

    tensors = _np.stack([s["tensor"] for s in segments]).astype(_np.float32)
    steamids = _np.array([s["steamid"] for s in segments], dtype="<U24")
    rounds = _np.array([s["round_num"] for s in segments], dtype=_np.int32)

    import os as _os
    tmp = schema_dir / f"{sha}.tmp_{_os.getpid()}.npz"
    _np.savez_compressed(
        tmp,
        tensors=tensors,
        steamids=steamids,
        rounds=rounds,
        match=_np.array([match_id], dtype="<U200"),
    )
    tmp.replace(out_path)

    import datetime as _dt
    import json as _json
    record = _json.dumps(
        {
            "sha256": sha,
            "match_external_id": match_id,
            "source_path": str(demo_path),
            "extracted_at": _dt.datetime.utcnow().isoformat() + "Z",
        },
        separators=(",", ":"),
    )
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(record + "\n")

    return {
        "match": match_id,
        "sha256": sha,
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

    print(
        f"=== rich-tensor extraction (schema={RICH_SCHEMA_VERSION}): "
        f"{len(demos)} demos, {args.workers} workers ==="
    )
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
            sha_short = result.get("sha256", "")[:12]
            if tag == "ok":
                total_segments += result["segments"]
                rate = done / max(time.time() - t_start, 1e-6) * 60
                eta = (len(demos) - done) / rate * 60 if rate > 0 else 0
                print(
                    f"[{done}/{len(demos)}] {result['match']:<48} "
                    f"sha={sha_short}  "
                    f"OK  {result['segments']:>4} segs  "
                    f"{result['elapsed']:.1f}s  (rate {rate:.1f}/min, ETA {eta:.0f}s)",
                    flush=True,
                )
            elif tag == "skipped":
                print(
                    f"[{done}/{len(demos)}] {result['match']:<48} "
                    f"sha={sha_short}  skip (exists)",
                    flush=True,
                )
            else:
                err = result.get("error", "?")
                print(
                    f"[{done}/{len(demos)}] {result['match']:<48} "
                    f"sha={sha_short}  {tag.upper()}: {err}",
                    flush=True,
                )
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
