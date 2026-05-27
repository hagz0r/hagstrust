"""Dump fingerprint vectors for a demo so we can prove a refactor is
byte-identical. Run before a change (--out baseline.json) and after
(--out after.json), then diff the two files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.adapters.base import RawArtifact
from hagstrust.features import build_fingerprints

DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", default="spirit-vs-falcons-m1-dust2")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    demo = DEMOS_DIR / f"{args.demo}.dem"
    adapter = CS2Adapter()
    artifact = RawArtifact(
        tenant_id="local", game_key="cs2", platform_key="local",
        artifact_external_id=demo.stem, artifact_type="demo",
        match_external_id=demo.stem, local_path=demo, metadata={},
    )
    bundle = adapter.parse_artifact(artifact)
    feature_sets = adapter.extract_features(bundle)
    fingerprints = build_fingerprints(adapter, feature_sets)

    snapshot = {
        "participants": sorted(
            [
                {"id": p.external_user_id, "name": p.display_name, "team": p.team}
                for p in bundle.participants
            ],
            key=lambda r: r["id"],
        ),
        "feature_sets": sorted(
            [
                {
                    "account": fs.external_user_id,
                    "version": fs.feature_version,
                    "values": {k: round(float(v), 9) for k, v in sorted(fs.values.items())},
                }
                for fs in feature_sets
            ],
            key=lambda r: (r["account"], r["version"]),
        ),
        "fingerprints": sorted(
            [
                {
                    "account": fp.external_user_id,
                    "version": fp.feature_version,
                    "scope": fp.metadata.get("scope"),
                    "vector": [round(float(x), 9) for x in fp.vector],
                }
                for fp in fingerprints
            ],
            key=lambda r: (r["account"], r["version"], str(r["scope"])),
        ),
    }
    args.out.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    print(f"wrote {args.out}: {len(snapshot['fingerprints'])} fingerprints, "
          f"{len(snapshot['feature_sets'])} feature_sets, "
          f"{len(snapshot['participants'])} participants")
    return 0


if __name__ == "__main__":
    sys.exit(main())
