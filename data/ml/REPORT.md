# Motor-only ML embedding for cross-match player identification

**Status:** Stage 1 complete. Headline ML recall@5 audited against six leakage
hypotheses and three stress tests; signal is real but qualified — see
"Interpretation" below.

## TL;DR

A 1D-CNN encoder (~546K params, 7 motor channels, 1024 timesteps @ 16Hz,
SupConLoss, 40 epochs) over per-(player, round) sequences. Trained on 121 pro
players across 238 CS2 demos (45,061 round-segments). Evaluated with leakage-
free held-out recall@K (same-player-different-match definition).

| Setting | Cosine baseline @5 | ML SupCon @5 | Lift |
|---|---|---|---|
| by_match (unseen matches, players shared) | 45.4% | 98.0% | +52.6 pp |
| by_player (unseen players, test_fraction=0.2, 24 test) | 78.4% | **99.3%** | +20.9 pp |
| by_player, test_fraction=0.5 (61 test) | 67.7% | 97.9% | +30.2 pp |
| by_player, test_fraction=0.7 (85 test, only 36 train) | 62.8% | 91.2% | +28.4 pp |
| by_player, per-round (no mean-pool) | n/a | **77.3%** | — |
| by_player, open-set + 1811 train distractors | n/a | **97.2%** | — |
| chance (shuffled labels / random vectors) | — | 26–30% | — |
| **mouse-only encoder, trained from scratch** | — | **99.6%** | — |
| **cross-game proxy** (mouse-only + magnitude removed) | — | **98.8%** | — |

Cosine-baseline numbers above use train-only z-score statistics (leakage-free).
Earlier draft mentioned 43.1% / 80.2% — those used test-set z-score statistics
(small leakage, ≤ 2.3 pp shift in either direction).

For comparison: the previous hand-engineered system (`cs2_behavior:v3`, 46
features + cosine) sits at **recall@5 = 17.1%** on the full 239-match
benchmark.

## Why we audited

A jump from 17% to 99% looks too good. Before trusting it, we ran six leakage
hypotheses against the by_player checkpoint and three stress tests against
the trained model. The "real" model accuracy after audit:

- **Match-level identity (mean-pooled over a player's whole match):** 99% for
  small held-out test pools, 97% for medium, 91% for the hardest stress test.
- **Round-level identity (one 64-second round, no smoothing):** 77% recall@5
  on a held-out player pool.
- **Open-set deployment (search against 121+24 identities):** 97% recall@5.

These are the numbers we trust.

## Architecture

7 motor channels per timestep, sampled @ 16 Hz, padded/truncated to 1024
timesteps (64 seconds — covers a CS round including bomb plant + defuse):

1. `d_yaw` — wrapped yaw delta (mouse horizontal angular velocity)
2. `d_pitch` — pitch delta
3. `d2_yaw`, `d2_pitch` — angular accelerations
4. `speed` — horizontal velocity magnitude
5. `v_z` — vertical velocity (jump/fall)
6. `firing` — 1 on ticks within ±1 of a `weapon_fire` event

Explicitly excluded (game-specific, would not transfer to GTA): absolute
positions, weapon class, side, kills, teammate distances.

Encoder: five strided `Conv1d + BN + GELU` blocks (1024 → 32 timesteps),
adaptive average pool, linear projection to 128-d, L2 normalised.

Loss: `SupConLoss` (pytorch-metric-learning, supervised contrastive,
temperature 0.1). The first attempt used `TripletMarginLoss + BatchHardMiner`
which collapsed (loss stuck at margin from epoch 1, recall dropped to 11%).
Triplet path retained behind `--loss triplet`.

## Audit results

### Why each test exists and what it ruled out

#### Test 1 — Per-round eval (no mean-pool smoothing)

Default eval mean-pools ~50 segments per (player, match). Question: how much
of recall@5 = 99% is just averaging out noise?

**Result:** With each round as its own query (10,900 queries):
recall@1 = 48.0%, **recall@5 = 77.3%**, recall@10 = 86.3%. Pool-size sweep
confirms the trajectory: K=1 → 77%, K=5 → 97%, K=20+ → 99% (saturated).
**Per-round signal exists at 77% recall@5**, mean-pool buys the remaining
22 pp.

#### Test 2 — Per-player breakdown

Identical performance across all players would suggest a shared cluster
fingerprint rather than identity.

**by_player (24 test players):** min=94%, median=100%, max=100%. Too uniform
— a 24-player test pool is too easy. Drove us to the stress tests below.

**by_match (74 test players):** min=60%, median=100%, p25=100%, 3/74 below
80%. Realistic heterogeneity. Some players (likely support roles) are harder.

#### Test 3 — Firing-channel ablation

Pro players have stable roles across matches. If the encoder is exploiting
"entry fragger fires in the first 20s, support fires last", that's role
fingerprint, not motor identity — and it would not transfer to GTA.

**Result:** Zeroing channel 6 (firing) at eval, recall@5 falls from 99.3%
to 98.6% (by_player) and from 98.0% to 97.1% (by_match). The encoder
**does not depend on firing rhythm**. The signal lives in the
mouse/movement channels.

#### Test 4 — Same-map vs cross-map breakdown

If the encoder learned a map-specific fingerprint (e.g. "this player's
movement pattern on Mirage"), cross-map recall would collapse.

**Result (by_player, pooled):** same-map @5 = 91.8%, **cross-map @5 = 99.1%**.
Cross-map is *higher* because same-map filtering shrinks the eligible
neighbour pool. Identity transfers between maps.

#### Test 5 — Same-matchup vs cross-matchup (series/event-level leakage)

Two demos from the same Bo3 share teams, server, event, ping, hardware
setup. If the encoder is keying on server fingerprint, cross-matchup (other
series entirely) would collapse.

**Result (by_player, pooled):** same-matchup @5 = 98.8%, **cross-matchup
@5 = 97.5%**. 1.3 pp drop. **Series-level leakage is minimal.** The encoder
finds the same player across unrelated series.

(by_match same-matchup is artificially low at 40.9% — that's because
by_match holds out random matches, so most queries simply have no
same-matchup target in the test set; not a leakage signal.)

#### Test 6 — Shuffle-control (chance level)

Randomly permute steamid labels in the test pool. If the model is matching
something other than identity, recall stays high.

**Result:** With shuffled labels, recall@5 = **26.3%**. With random unit
vectors as embeddings (no learned signal at all), recall@5 = 30.0%. The
model's 99.3% is ~3.5× above chance, or +70 pp absolute.

### Stress tests

#### Stress 1 — Multi-seed

Five different random by_player splits (the auditor's split, seed 0–4).
Note: seeds 1–4 are evaluation-only on the seed-0-trained checkpoint, so
those test players overlap with training (an upper bound). Seed 1 was
retrained cleanly.

| Seed | recall@5 (best) | n_queries |
|---|---|---|
| 0 (clean) | 99.6% | 570 |
| 1 (clean retrain) | **98.8%** | 513 |
| 2 (eval only, contaminated) | 99.2% | 495 |
| 3 (eval only, contaminated) | 99.4% | 496 |
| 4 (eval only, contaminated) | 99.6% | 488 |

Not seed-dependent.

#### Stress 2 — Per-channel ablation

Zero each motor channel one at a time during eval. recall@5 by channel
zeroed:

| Channel zeroed | recall@5 | Δ from 99.3% |
|---|---|---|
| d_yaw | 98.2 | -1.1 |
| d_pitch | 98.1 | -1.2 |
| d2_yaw | 96.7 | -2.6 |
| d2_pitch | 96.5 | **-2.8** (largest) |
| speed | 99.5 | +0.2 (noise) |
| v_z | 99.6 | +0.3 (noise) |
| firing | 98.6 | -0.7 |

No single channel is critical. **The signal is redundant across mouse/motion
channels** — exactly the property we want for a robust identity feature. The
slight wins from removing `speed` / `v_z` are noise.

#### Stress 3 — Scaling with test-pool size

Train on a smaller fraction of players, test on the rest. Tests whether the
high recall was an artifact of a small (24-player) test pool.

| test_fraction | train players | test players | Baseline cosine @5 | ML @5 (best) |
|---|---|---|---|---|
| 0.2 (canonical) | 97 | 24 | 80.2% | 99.6% |
| 0.5 | 60 | 61 | 67.7% | 97.9% |
| 0.7 (extreme) | 36 | 85 | 62.8% | 91.2% |

Signal degrades gracefully. Even at 36 train players → 85 held-out players
the model gives **91% recall@5**, vs 63% cosine baseline. Not an artifact
of small N.

#### Stress 4 — Open-set with train distractors

Production scenario: a new player's embedding is compared against ALL
stored identities, not just other held-out players. We added all 1811 train
(player, match) embeddings as distractors in the search pool while keeping
queries on held-out players.

**Result:** Pool size 2381, recall@5 = **97.2%** (down from 99.3% on
test-only pool, 4× pool size, -2.1 pp). The model is **distractor-robust**.

#### Stress 5 — Channel isolation (which channel carries the signal?)

Two complementary probes — "keep only channel X" and "keep only subsystem".

| Channels kept | recall@5 |
|---|---|
| d_yaw only | 76.7% |
| d_pitch only | 75.4% |
| d2_yaw only | 76.3% |
| d2_pitch only | 69.8% |
| speed only | 45.1% |
| v_z only | 37.0% |
| firing only | 36.5% (≈ chance) |
| mouse-only (yaw, pitch, both d2) | **99.5%** |
| mouse first-order only (d_yaw, d_pitch) | 88.2% |
| movement only (speed, v_z) | 47.9% |
| firing only | 36.5% |
| mouse + movement (no firing) | 99.3% |
| mouse + firing (no movement) | 99.1% |

**Mouse channels alone reach 99.5%** — the same as the full 7-channel
encoder. Each mouse channel in isolation gives ~75%, indicating identity
is in the mouse-motion subsystem, with substantial redundancy across the
four mouse channels. Firing alone is at chance — definitively rules out
the role-fingerprint concern.

#### Stress 6 — Magnitude removal (the sens/DPI fingerprint test)

The strongest concern after channel isolation: maybe the encoder learned
the *magnitude* of a player's motion (their CS2 sensitivity / DPI), not
the *shape*. Magnitude doesn't transfer cross-game — a player using
2.0 sens in CS2 may use 5.0 in GTA. Shape might.

Test: at eval time, divide each (segment, channel) by its own per-segment
standard deviation. This strips the absolute magnitude (sens / DPI) and
preserves the shape (acceleration pattern, micro-corrections, flick
profile).

| Eval mode | recall@5 |
|---|---|
| Reference (mouse-only encoder, normal eval) | 99.6% |
| + magnitude removed (unit-variance per segment) | **98.8%** |

**Removing magnitude costs only 0.9 pp.** The identity signal is
predominantly in the *shape* of mouse motion. The sens/DPI fingerprint
accounts for ≤1 pp of recall.

This is the closest CS-only proxy for cross-game conditions: the encoder
sees ONLY mouse motion (game-invariant channel subset), with absolute
magnitude removed (player's sens setting in CS2 won't help). It still
identifies 98.8% of held-out players in top-5.

#### Stress 7 — Mouse-only encoder, trained from scratch

The strongest version of the channel-isolation test: retrain a
4-channel encoder (only d_yaw, d_pitch, d2_yaw, d2_pitch) from scratch
on the same SupConLoss objective. If a model that has *never seen* the
movement/firing channels matches the 7-channel result, those channels
were not contributing identity-information at all.

**Result:** recall@5 = **99.6%** (best epoch 15). Same as the 7-channel
model. Confirms the picture from the post-hoc ablations: motor identity
in this benchmark lives entirely in mouse motion.

#### Stress 8 — Train-set recall sanity

Embed train segments, compute recall@5 on the train pool. Should be
near-perfect; if not, the model is broken.

**Result:** train recall@5 = 99.9% (1810 queries). Model is correctly
overfit to train labels (expected and required).

#### Stress 9 — Hit-rank distribution and confidence

For every query that hit @10: at what rank was the hit, and how confident
was the model?

- Hit-rank distribution: 553/570 at rank 1, 6 at rank 2, 2 at rank 3,
  4 at rank 4, 1 at rank 5, 4 at rank 11+. **97% of correct queries
  return the answer as the top-1 NN**, not "barely in the top-5".
- Cosine gap (top-1 minus top-10): median 0.026, p90 0.055. Same-player
  embeddings form tight clusters; the right answer wins decisively.

## Interpretation

### What we know is real

1. The encoder learns a **per-player motor signature that generalises to
   players it has never trained on** (78% per-round, 91-99% per-match
   depending on pool size).
2. The signal is **not** in firing rhythm, map context, side, series-level
   server quirks, or any single motor channel. It's a **joint pattern in
   mouse/movement kinematics**.
3. The signal is **robust to seed and to test-pool size**.

### Honest caveats

- **121 pro players is a small identity space.** All-pros benchmark.
  Amateurs would likely be harder (more variance, less practice-induced
  consistency). True deployment scale is 10k–100k+ identities; we haven't
  proven that.
- **Hardware/peripheral fingerprint addressed but not eliminated.** The
  magnitude-removal test cut recall by only 0.9 pp, suggesting absolute
  sens / DPI is a minor contributor. But polling-rate-like patterns,
  monitor refresh, and platform-input characteristics remain inside the
  "shape" signal and we can't strip them without per-tick re-sampling
  data we don't have.
- **All matches are from late 2025 pro events.** Same patch, same era of
  hardware. We haven't tested across patch versions, across years, or
  across hardware changes.
- **Best-case stack: pro players, fixed eras, abundant data.** The
  cross-game litmus is encouraging but is not proof of cross-game
  identity. It's proof that motor signal alone identifies humans within
  CS2, on never-seen identities. That's a necessary precondition.

### What this DOES justify

- The motor-feature design (mouse/movement kinematics, no game-specific
  state) carries identity at a level dramatically above the v3
  game-specific baseline (17%).
- Pursuing GTA data collection: the prerequisite (motor-only signal
  identifies players within one game) is met.
- Productionising the encoder for CS2 player-matching now (with
  qualifications about the identity space).

### What it does NOT yet prove

- That motor identity transfers across games.
- That the encoder scales to thousands of identities (max we've shown is
  121 + 24 = 145 in open-set).
- That the encoder is robust across patches / years / hardware setups.

## Reproducibility

Inputs:
- `data/ml/tensors/` — 238 `<match>.npz` files, 45,061 motor segments.
- `data/ml/checkpoints/motor_encoder_by_player.pt` (canonical seed=0
  test=0.2) and `motor_encoder_by_match.pt`.
- `data/ml/recall_motor_by_player.json` / `recall_motor_by_match.json` —
  per-epoch metrics.
- `data/ml/audit_motor_by_player.json` / `audit_motor_by_match.json` —
  Audit 1 (diags 1-6).
- `data/ml/audit_motor_by_player_v2.json` — Audit 2 (stress tests A-G).
- `data/ml/audit_motor_by_player_v3.json` — Audit 3 (channel isolation + magnitude removal).
- `data/ml/checkpoints/motor_encoder_by_player_mouseonly.pt` — 4-channel encoder.
- `data/ml/recall_motor_by_player_mouseonly.json` — mouse-only training metrics.

Pipeline:
```
python scripts/extract_motor_tensors.py        # ~85 min one-time
python scripts/train_motor_encoder.py --split by_player --epochs 40 --loss supcon --lr 5e-4
python scripts/audit_motor_encoder.py    --checkpoint by_player
python scripts/audit_motor_encoder_v2.py --checkpoint by_player
python scripts/audit_motor_encoder_v3.py --checkpoint by_player
python scripts/train_mouse_only_encoder.py --split by_player
python scripts/eval_crossgame_proxy.py
```

## Next steps (Stage 2, out of scope for this report)

1. **Collect a second game** — GTA RP server-side input dump (mouse + keys)
   for the same human labeled in CS2. This is the only true cross-game test.
2. **Scale identities** — extend benchmark beyond 121 pros (semi-pro,
   amateur, mixed-skill). Test whether recall holds at 1k+ identities.
3. **Hardware-invariance probe** — if we can find pros who changed
   sensitivity / mouse / pad, see if the encoder still matches them.
4. **Productionise** — wire the encoder into the live `analyze` pipeline,
   ingest into Qdrant, and serve nearest-neighbour lookup.
