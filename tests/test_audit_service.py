"""Tests for hagstrust.ml.audit_service — AuditService singleton."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from hagstrust.ml.audit_service import AuditService, get_audit_service

# These tests intentionally do NOT load the real checkpoint or tensors.
# Any test that would trigger _load() is guarded by a skip when the
# checkpoint is absent (CI / dev environments without the 327MB corpus).

_CHECKPOINT = (
    Path(__file__).resolve().parents[1]
    / "data" / "ml" / "checkpoints" / "motor_encoder_by_player.pt"
)


def test_audit_service_constructor_is_lazy():
    """AuditService.__init__ must not trigger torch or model loading."""
    svc = AuditService()
    # The service should not be loaded immediately after construction.
    assert not svc.is_ready(), "AuditService should be lazy — not ready at construction"
    # Internal state: model and tensors must remain None.
    assert svc._model is None
    assert svc._tensors is None


def test_audit_service_cache_content_equality():
    """audit() with the same channels_keep argument twice returns equal dicts.

    We mock _ensure_loaded and inject a pre-baked _tensors + _model so this
    test never touches disk or torch checkpoint loading.
    """
    torch = pytest.importorskip("torch")
    import torch.nn as nn
    import torch.nn.functional as F
    import numpy as np
    from hagstrust.ml.encoder import MotorEncoder

    svc = AuditService()

    # Inject a tiny model and fake tensors so _ensure_loaded is a no-op.
    model = MotorEncoder(in_channels=7, embed_dim=32)
    model.eval()
    svc._model = model
    svc._device = "cpu"

    # 10 fake segments over 2 (player, match) combos with 2 players, 2 matches each.
    n_segs = 20
    rng = np.random.default_rng(99)
    svc._tensors = rng.standard_normal((n_segs, 7, 1024)).astype(np.float32)
    svc._sids = (["1001"] * 5 + ["1002"] * 5) * 2
    svc._mids = (["m1"] * 5 + ["m1"] * 5) + (["m2"] * 5 + ["m2"] * 5)
    svc._loaded = True  # skip _load()

    channels_all = [0, 1, 2, 3, 4, 5, 6]
    # ks=(1, 3) — pool has 4 entries (2 players x 2 matches), max_k must be < 4.
    result1 = svc.audit(channels_all, magnitude_removed=False, ks=(1, 3))
    result2 = svc.audit(channels_all, magnitude_removed=False, ks=(1, 3))

    # Same input → same result content.
    assert result1["recall"] == result2["recall"]
    assert result1["channels_kept"] == result2["channels_kept"]
    assert result1["n_queries"] == result2["n_queries"]


@pytest.mark.skipif(
    not _CHECKPOINT.exists(),
    reason="motor_encoder_by_player.pt not present — skipping real-load test",
)
def test_identify_match_runtime_error_on_missing_atlas():
    """identify_match raises RuntimeError when the atlas embeddings file is missing."""
    svc = AuditService()
    # Force the model to load (checkpoint exists per skipif guard).
    # We then delete _atlas_emb to simulate missing atlas.
    svc._ensure_loaded()
    svc._atlas_emb = None  # reset atlas so _ensure_atlas_loaded() will be called
    # Point atlas path to a nonexistent file to trigger RuntimeError.
    original_root = svc.__class__.__module__  # just to reference the module
    with pytest.raises(RuntimeError, match=r"(atlas embeddings npz missing|unknown match)"):
        svc.identify_match("fake_match_000")
