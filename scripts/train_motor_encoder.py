"""CLI entry: train the motor encoder, evaluate held-out recall, save report.

Usage:
    python scripts/train_motor_encoder.py --split by_match
    python scripts/train_motor_encoder.py --split by_player --epochs 50

Writes:
    data/ml/checkpoints/motor_encoder_<split>.pt   — best by held-out recall@5
    data/ml/recall_motor_<split>.json              — full metrics + history
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hagstrust.ml.dataset import scan_tensor_dir_with_store, split_by_match, split_by_player
from hagstrust.ml.encoder import MotorEncoder
from hagstrust.ml.train import TrainConfig, motor_cosine_baseline, train_encoder

TENSOR_ROOT = ROOT / "data" / "ml" / "tensors"
CHECKPOINT_DIR = ROOT / "data" / "ml" / "checkpoints"
REPORT_DIR = ROOT / "data" / "ml"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["by_match", "by_player"], default="by_match")
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--m-per-class", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--margin", type=float, default=0.2)
    parser.add_argument("--embed-dim", type=int, default=128)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    parser.add_argument(
        "--loss",
        choices=["supcon", "triplet"],
        default="supcon",
        help="supcon (supervised contrastive, robust default) or triplet (margin-loss + BatchHardMiner)",
    )
    parser.add_argument("--temperature", type=float, default=0.1, help="supcon temperature")
    args = parser.parse_args()

    _has_tensors = TENSOR_ROOT.exists() and (
        any(TENSOR_ROOT.glob("*.npz")) or any(TENSOR_ROOT.glob("v*/*.npz"))
    )
    if not _has_tensors:
        print(f"no tensors in {TENSOR_ROOT}. Run extract_motor_tensors.py first.")
        return 1

    print(f"=== loading segments from {TENSOR_ROOT} ===")
    t0 = time.perf_counter()
    segments, store = scan_tensor_dir_with_store(TENSOR_ROOT)
    print(f"  {len(segments)} segments across "
          f"{len({s.match_id for s in segments})} matches, "
          f"{len({s.steamid for s in segments})} players  "
          f"[{time.perf_counter() - t0:.1f}s]")

    splitter = split_by_match if args.split == "by_match" else split_by_player
    train, test = splitter(segments, test_fraction=args.test_fraction, seed=args.seed)
    print(
        f"  split={args.split!r}: train={len(train)}  test={len(test)}  "
        f"(train players={len({s.steamid for s in train})}, "
        f"test players={len({s.steamid for s in test})})"
    )

    # Distribution sanity.
    by_player_train = Counter(s.steamid for s in train)
    print(
        f"  train: median segments/player={int(np.median(list(by_player_train.values()))):>3}  "
        f"min={min(by_player_train.values())}  max={max(by_player_train.values())}"
    )
    by_player_test = Counter(s.steamid for s in test)
    if by_player_test:
        print(
            f"  test:  median segments/player={int(np.median(list(by_player_test.values()))):>3}  "
            f"min={min(by_player_test.values())}  max={max(by_player_test.values())}"
        )

    print("\n=== motor-only cosine baseline (no training) ===")
    baseline = motor_cosine_baseline(test, tensor_root=TENSOR_ROOT, train_segments=train, store=store)
    print(
        f"  recall@1={baseline['@1']:.3f}  @3={baseline['@3']:.3f}  "
        f"@5={baseline['@5']:.3f}  @10={baseline['@10']:.3f}  "
        f"(n_queries={baseline['n_queries']})"
    )

    print(f"\n=== training motor encoder on {args.device} ===")
    config = TrainConfig(
        epochs=args.epochs,
        batch_size=args.batch_size,
        m_per_class=args.m_per_class,
        learning_rate=args.lr,
        margin=args.margin,
        embed_dim=args.embed_dim,
        loss=args.loss,
        supcon_temperature=args.temperature,
    )
    model, history = train_encoder(
        train_segments=train,
        test_segments=test,
        tensor_root=TENSOR_ROOT,
        config=config,
        device=args.device,
        store=store,
    )

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    # Include seed + test-fraction in the filename when they deviate from the
    # canonical (seed=0, test=0.2) — otherwise stress-test runs clobber the
    # canonical checkpoint.
    tag_extra = ""
    if args.seed != 0 or abs(args.test_fraction - 0.2) > 1e-9:
        tag_extra = f"_seed{args.seed}_test{args.test_fraction:g}"
    ckpt_path = CHECKPOINT_DIR / f"motor_encoder_{args.split}{tag_extra}.pt"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "config": config.__dict__,
            "split": args.split,
            "best_epoch": history["best_epoch"],
            "best_recall@5": history["best_recall@5"],
        },
        ckpt_path,
    )
    print(f"\nsaved checkpoint -> {ckpt_path}")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "split": args.split,
        "seed": args.seed,
        "test_fraction": args.test_fraction,
        "n_train_segments": len(train),
        "n_test_segments": len(test),
        "n_train_players": len({s.steamid for s in train}),
        "n_test_players": len({s.steamid for s in test}),
        "baseline_motor_cosine": baseline,
        "ml_history": history,
        "ml_final": history["recall_per_epoch"][-1] if history["recall_per_epoch"] else None,
        "ml_best": {
            "epoch": history["best_epoch"],
            "recall@5": history["best_recall@5"],
        },
    }
    report_path = REPORT_DIR / f"recall_motor_{args.split}{tag_extra}.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"saved report      -> {report_path}")

    print("\n=== final ===")
    if history["recall_per_epoch"]:
        last = history["recall_per_epoch"][-1]
        print(
            f"  final epoch recall@5={last['@5']:.3f}, best epoch {history['best_epoch']} "
            f"recall@5={history['best_recall@5']:.3f}"
        )
        print(f"  baseline cosine recall@5={baseline['@5']:.3f}")
        lift = history["best_recall@5"] - baseline["@5"]
        print(f"  ML lift over baseline @5: {lift:+.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
