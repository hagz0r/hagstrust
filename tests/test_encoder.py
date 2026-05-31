"""Tests for hagstrust.ml.encoder — MotorEncoder 1D-CNN."""
from __future__ import annotations

import pytest

torch = pytest.importorskip("torch")
import torch.nn as nn

from hagstrust.ml.encoder import MotorEncoder


def test_forward_output_shape(tiny_encoder):
    """Forward pass (B, 7, 1024) -> (B, embed_dim) shape check."""
    batch_size = 8
    x = torch.randn(batch_size, 7, 1024)
    with torch.no_grad():
        out = tiny_encoder(x)
    # tiny_encoder has embed_dim=32 (set in conftest)
    assert out.shape == (batch_size, 32), f"unexpected shape: {out.shape}"


def test_output_unit_norm(tiny_encoder):
    """Output rows must be L2-unit-norm (FaceNet convention)."""
    x = torch.randn(16, 7, 1024)
    with torch.no_grad():
        out = tiny_encoder(x)
    norms = torch.linalg.norm(out, dim=1)
    assert torch.allclose(norms, torch.ones_like(norms), atol=1e-5), (
        f"Row norms not unit: min={norms.min():.6f} max={norms.max():.6f}"
    )


def test_encoder_has_gelu_and_bn():
    """Encoder must contain GELU and BatchNorm1d modules (architecture smoke check)."""
    model = MotorEncoder(in_channels=7, embed_dim=64)
    module_types = {type(m) for m in model.modules()}
    assert nn.GELU in module_types, "MotorEncoder missing GELU activation"
    assert nn.BatchNorm1d in module_types, "MotorEncoder missing BatchNorm1d"
