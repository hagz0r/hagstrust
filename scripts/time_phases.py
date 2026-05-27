"""Clean wall-clock timing of each pipeline phase (no cProfile overhead).

Breaks parse_artifact into its sub-steps so we see exactly which call
eats the ~3 min: awpy parse, participants-from-ticks, events-from-ticks,
or feature extraction.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.adapters.cs2 import CS2Adapter
from hagstrust.adapters.cs2.adapter import PLAYER_PROPS
from hagstrust.adapters.base import RawArtifact

DEMO = ROOT / "data" / "benchmark" / "demos" / "spirit-vs-falcons-m1-dust2.dem"


def t(label: str, fn):
    t0 = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t0
    print(f"  {label:<32} {dt:7.1f}s", flush=True)
    return out, dt


def main() -> int:
    from utils.awpy_adapter import parse_demo_with_awpy

    adapter = CS2Adapter()
    artifact = RawArtifact(
        tenant_id="local",
        game_key="cs2",
        platform_key="local",
        artifact_external_id=DEMO.stem,
        artifact_type="demo",
        match_external_id=DEMO.stem,
        local_path=DEMO,
        metadata={},
    )

    print(f"timing {DEMO.name} ({DEMO.stat().st_size/1024/1024:.0f} MB)\n")

    parsed, _ = t("awpy parse_demo_with_awpy", lambda: parse_demo_with_awpy(
        demo_path=DEMO, parse_ticks=True, tick_player_props=PLAYER_PROPS,
        events=None, verbose=False,
    ))
    print(f"    ticks rows: {len(parsed.ticks)}, kills: {len(parsed.kills)}, shots: {len(parsed.shots)}")

    tickrate = int(parsed.header.get("tick_rate") or parsed.header.get("tickRate") or 128)

    participants, _ = t("_participants_from_frames", lambda: adapter._participants_from_frames(
        artifact=artifact, kills=parsed.kills, shots=parsed.shots, ticks=parsed.ticks,
    ))

    # _events_from_frames internals
    kills_ev, _ = t("_kill_events", lambda: adapter._kill_events(artifact, tickrate, parsed.kills))
    shot_ev, _ = t("_shot_events", lambda: adapter._shot_events(artifact, tickrate, parsed.shots))
    dmg_ev, _ = t("_damage_events", lambda: adapter._damage_events(artifact, tickrate, parsed.damages))
    tick_ev, _ = t("_tick_events", lambda: adapter._tick_events(artifact, tickrate, parsed.ticks))

    print(f"    events: kills={len(kills_ev)} shots={len(shot_ev)} dmg={len(dmg_ev)} tick={len(tick_ev)}")

    # Full bundle + features
    bundle, _ = t("parse_artifact (full)", lambda: adapter.parse_artifact(artifact))
    feats, _ = t("extract_features", lambda: adapter.extract_features(bundle))
    print(f"    feature_sets: {len(feats)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
