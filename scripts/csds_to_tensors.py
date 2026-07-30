"""Convert PureSkill.gg CSDS Parquet matches to our motor v1 + rich v2 tensors.

Reads from D:\\hagstrust\\datasets\\csds_2023-11-23\\ (downloaded via Kaggle
CLI) and emits content-addressed .npz files alongside the HLTV-extracted
ones at:
  data/ml/tensors/v1/csds_<match_id>.npz
  data/ml/tensors/v2/csds_<match_id>.npz

(prefix 'csds_' distinguishes the source so we never mix sha256-keyed
HLTV demos with CSDS demo_ids in the same listing.)

Idempotent: if both v1 and v2 .npz already exist for a match_id, skip.
Manifest entries appended to each schema dir's manifest.jsonl as we go.

Run:
  & .venv/Scripts/python.exe scripts/csds_to_tensors.py \\
      --root D:\\hagstrust\\datasets\\csds_2023-11-23 \\
      [--schema v1|v2|both] \\
      [--limit N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.motor_channels import TENSOR_SCHEMA_VERSION  # noqa: E402
from hagstrust.ml.rich_channels import RICH_SCHEMA_VERSION  # noqa: E402
from hagstrust.sources.csds import (  # noqa: E402
    build_v1_tensors,
    build_v2_tensors,
    iter_matches,
)

TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"


def _save_match(out_path: Path, segments: list[dict], match_id: str) -> int:
    tensors = np.stack([s["tensor"] for s in segments]).astype(np.float32)
    steamids = np.array([s["steamid"] for s in segments], dtype="<U24")
    rounds = np.array([s["round_num"] for s in segments], dtype=np.int32)
    tmp = out_path.with_suffix(".tmp.npz")
    np.savez_compressed(
        tmp,
        tensors=tensors,
        steamids=steamids,
        rounds=rounds,
        match=np.array([match_id], dtype="<U200"),
    )
    tmp.replace(out_path)
    return len(segments)


def _append_manifest(manifest_path: Path, match_id: str, schema: str, source: str) -> None:
    record = json.dumps(
        {
            "sha256": None,
            "match_external_id": match_id,
            "source": source,
            "schema": schema,
            "extracted_at": dt.datetime.utcnow().isoformat() + "Z",
        },
        separators=(",", ":"),
    )
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(record + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--root",
        type=Path,
        default=Path("D:/hagstrust/datasets/csds_2023-11-23"),
        help="root of the unzipped CSDS dataset",
    )
    ap.add_argument(
        "--schema",
        choices=["v1", "v2", "both"],
        default="both",
        help="which tensor schema(s) to emit",
    )
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    if not args.root.exists():
        print(f"CSDS root not found: {args.root}", file=sys.stderr)
        return 1

    schemas = ["v1", "v2"] if args.schema == "both" else [args.schema]
    out_dirs: dict[str, Path] = {}
    manifests: dict[str, Path] = {}
    for s in schemas:
        ver = TENSOR_SCHEMA_VERSION if s == "v1" else RICH_SCHEMA_VERSION
        d = TENSOR_ROOT / ver
        d.mkdir(parents=True, exist_ok=True)
        out_dirs[s] = d
        manifests[s] = d / "manifest.jsonl"

    t0 = time.time()
    seen = 0
    skipped = 0
    failed = 0
    total_v1_segs = 0
    total_v2_segs = 0

    print(f"=== CSDS -> tensors  root={args.root}  schemas={schemas}  limit={args.limit}")

    for mc in iter_matches(args.root, limit=args.limit):
        seen += 1
        match_id = str(mc.match_id)
        out_paths = {
            s: out_dirs[s] / f"csds_{match_id}.npz" for s in schemas
        }
        if all(p.exists() and p.stat().st_size > 1024 for p in out_paths.values()):
            skipped += 1
            print(f"[{seen}] {match_id}  skip (already extracted)")
            continue

        try:
            if "v1" in schemas and not out_paths["v1"].exists():
                segs = build_v1_tensors(mc)
                if segs:
                    n = _save_match(out_paths["v1"], segs, match_id)
                    _append_manifest(manifests["v1"], match_id, "v1", "csds")
                    total_v1_segs += n
                    print(f"[{seen}] {match_id}  v1 OK  {n:>4} segs")
                else:
                    print(f"[{seen}] {match_id}  v1 EMPTY (no joined steamids?)")

            if "v2" in schemas and not out_paths["v2"].exists():
                segs = build_v2_tensors(mc)
                if segs:
                    n = _save_match(out_paths["v2"], segs, match_id)
                    _append_manifest(manifests["v2"], match_id, "v2", "csds")
                    total_v2_segs += n
                    print(f"[{seen}] {match_id}  v2 OK  {n:>4} segs")
                else:
                    print(f"[{seen}] {match_id}  v2 EMPTY")
        except Exception as err:
            failed += 1
            print(f"[{seen}] {match_id}  FAIL: {type(err).__name__}: {err}")

    elapsed = time.time() - t0
    print()
    print(f"=== done in {elapsed/60:.1f} min")
    print(f"    matches seen     : {seen}")
    print(f"    matches skipped  : {skipped}")
    print(f"    matches failed   : {failed}")
    print(f"    total v1 segments: {total_v1_segs}")
    print(f"    total v2 segments: {total_v2_segs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
