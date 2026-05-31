"""Build a steamid -> nickname mapping over all benchmark demos.

The atlas (data/ml/atlas.json) stores steamids only; the frontend shows
"sid 80703143" instead of "malbsMd" which makes the embedding atlas hard
to read. This script does a cheap header-only awpy parse on every .dem
in data/benchmark/demos/, harvests (steamid, name) pairs from event
frames (kills / shots / damages), and writes the result to
data/ml/player_nicknames.json:

    {
      "76561198080703143": {
        "name": "malbsMd",
        "matches": 33,
        "aliases": ["malbsMd"]
      },
      ...
    }

Designed to be re-runnable as new demos land. ProcessPoolExecutor with
~4 workers parses ~238 demos in ~5-10 minutes (parse_ticks=False).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMOS_DIR = ROOT / "data" / "benchmark" / "demos"
OUT_PATH = ROOT / "data" / "ml" / "player_nicknames.json"


def _harvest_pairs(demo_path: Path) -> list[tuple[str, str]]:
    """Header-only awpy parse, collect (steamid, name) pairs from events."""
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "src"))

    from utils.awpy_adapter import parse_demo_with_awpy

    parsed = parse_demo_with_awpy(
        demo_path=demo_path,
        parse_ticks=False,
        verbose=False,
    )
    pairs: list[tuple[str, str]] = []
    # awpy v2 event frames use {role}_steamid + {role}_name column pairs.
    # Walk each event frame and emit every (sid, name) we find.
    for frame_name in ("kills", "shots", "damages"):
        frame = getattr(parsed, frame_name, None)
        if frame is None or frame.empty:
            continue
        cols = list(frame.columns)
        role_pairs: list[tuple[str, str]] = []
        for col in cols:
            if col.endswith("_steamid"):
                role = col[: -len("_steamid")]
                if f"{role}_name" in cols:
                    role_pairs.append((f"{role}_steamid", f"{role}_name"))
        for sid_col, name_col in role_pairs:
            for sid_raw, name_raw in zip(frame[sid_col], frame[name_col]):
                try:
                    sid = str(int(sid_raw))
                except (TypeError, ValueError):
                    continue
                if not name_raw or str(name_raw).strip() in {"", "nan", "None"}:
                    continue
                if sid == "0":
                    continue
                pairs.append((sid, str(name_raw).strip()))
    return pairs


def _worker(demo_path_str: str) -> dict:
    t0 = time.perf_counter()
    try:
        pairs = _harvest_pairs(Path(demo_path_str))
    except Exception as err:
        return {
            "demo": demo_path_str,
            "ok": False,
            "error": f"{type(err).__name__}: {err}",
            "elapsed": time.perf_counter() - t0,
        }
    # Per-demo: count name frequency per steamid, keep mode.
    by_sid: dict[str, Counter[str]] = defaultdict(Counter)
    for sid, name in pairs:
        by_sid[sid][name] += 1
    return {
        "demo": demo_path_str,
        "ok": True,
        "elapsed": time.perf_counter() - t0,
        "n_pairs": len(pairs),
        "per_sid": {sid: dict(names) for sid, names in by_sid.items()},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    demos = sorted(DEMOS_DIR.glob("*.dem"))
    if args.limit:
        demos = demos[: args.limit]
    if not demos:
        print(f"no demos in {DEMOS_DIR}", file=sys.stderr)
        return 1

    print(f"=== extracting nicknames from {len(demos)} demos, {args.workers} workers ===")
    t_start = time.time()
    # Aggregate across all demos.
    global_counts: dict[str, Counter[str]] = defaultdict(Counter)
    matches_per_sid: Counter[str] = Counter()
    fails: list[dict] = []

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(_worker, str(p)): p for p in demos}
        done = 0
        for fut in as_completed(futures):
            res = fut.result()
            done += 1
            if not res["ok"]:
                print(
                    f"[{done}/{len(demos)}] FAIL {Path(res['demo']).name}: {res['error']}",
                    flush=True,
                )
                fails.append(res)
                continue
            for sid, names in res["per_sid"].items():
                for name, count in names.items():
                    global_counts[sid][name] += count
                matches_per_sid[sid] += 1
            rate = done / max(time.time() - t_start, 1e-6) * 60
            print(
                f"[{done}/{len(demos)}] OK  {Path(res['demo']).name:<48} "
                f"sids={len(res['per_sid']):>2}  pairs={res['n_pairs']:>4}  "
                f"{res['elapsed']:.1f}s  ({rate:.0f}/min)",
                flush=True,
            )

    out: dict[str, dict] = {}
    for sid, name_counts in global_counts.items():
        # Use the most common name as canonical; keep the list of distinct
        # aliases sorted by frequency (descending) for transparency.
        ranked = name_counts.most_common()
        canonical, _ = ranked[0]
        out[sid] = {
            "name": canonical,
            "matches": int(matches_per_sid[sid]),
            "aliases": [name for name, _ in ranked],
        }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, indent=2, sort_keys=True), encoding="utf-8")
    elapsed = time.time() - t_start
    print(
        f"\n=== done in {elapsed / 60:.1f} min ==="
        f"\n  {len(out)} unique steamids"
        f"\n  {sum(matches_per_sid.values())} (player, match) appearances"
        f"\n  {len(fails)} failed demos"
        f"\n  -> {OUT_PATH}"
    )
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
