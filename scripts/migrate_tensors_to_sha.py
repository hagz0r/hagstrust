"""One-off migration: move legacy tensor files to SHA-256-keyed layout.

For each data/ml/tensors/<match_id>.npz (old layout):
  1. Find the matching .dem in data/benchmark/demos/ by stem.
  2. Compute the SHA-256 of the .dem bytes.
  3. Copy (not move) the .npz to data/ml/tensors/v1/<sha>.npz.
  4. Append an entry to data/ml/tensors/v1/manifest.jsonl.

Idempotent: if the sha-keyed destination already exists, only the
manifest check/append step is run.  Re-run safely after interruption.

Usage:
    python scripts/migrate_tensors_to_sha.py [--demos-dir <path>]

The original data/ml/tensors/<match_id>.npz files are NOT deleted —
remove them manually once you have verified the new layout is complete.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.motor_channels import TENSOR_SCHEMA_VERSION

LEGACY_DIR = ROOT / "data" / "ml" / "tensors"
SCHEMA_DIR = LEGACY_DIR / TENSOR_SCHEMA_VERSION
DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_has_sha(manifest_path: Path, sha: str) -> bool:
    if not manifest_path.exists():
        return False
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("sha256") == sha:
            return True
    return False


def _append_manifest(
    manifest_path: Path, sha: str, match_id: str, source_path: str
) -> None:
    record = json.dumps(
        {
            "sha256": sha,
            "match_external_id": match_id,
            "source_path": source_path,
            "extracted_at": datetime.datetime.utcnow().isoformat() + "Z",
        },
        separators=(",", ":"),
    )
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(record + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy tensors to SHA layout.")
    parser.add_argument("--demos-dir", type=Path, default=DEMOS_DIR)
    args = parser.parse_args()

    legacy_npzs = sorted(LEGACY_DIR.glob("*.npz"))
    if not legacy_npzs:
        print("No legacy .npz files found in", LEGACY_DIR)
        return 0

    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = SCHEMA_DIR / "manifest.jsonl"

    ok = 0
    skipped = 0
    missing_demo = 0

    for npz_path in legacy_npzs:
        match_id = npz_path.stem
        demo_path = args.demos_dir / f"{match_id}.dem"
        if not demo_path.exists():
            print(f"  SKIP (no .dem found) {match_id}")
            missing_demo += 1
            continue

        sha = _sha256(demo_path)
        dst_path = SCHEMA_DIR / f"{sha}.npz"

        # Copy if not present.
        if not dst_path.exists():
            shutil.copy2(npz_path, dst_path)
            print(f"  COPIED  {match_id} -> v1/{sha[:12]}...")
        else:
            print(f"  EXISTS  {match_id}  sha={sha[:12]}...")
            skipped += 1

        # Ensure manifest entry exists.
        if not _manifest_has_sha(manifest_path, sha):
            _append_manifest(manifest_path, sha, match_id, str(demo_path))

        ok += 1

    print(
        f"\nDone. migrated={ok}  already_existed={skipped}  "
        f"missing_demo={missing_demo}"
    )
    print(
        "Legacy files in data/ml/tensors/*.npz were NOT deleted.\n"
        "Verify the new layout, then remove them manually."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
