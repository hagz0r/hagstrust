"""1D-CNN motor encoder. Takes (B, C=7, L=1024) -> L2-normalised (B, D=128).

Tiny by deep-learning standards (~350K params) which is intentional:

  - 122 identities x ~60K segments is small for deep learning. A big
    model overfits within a few epochs; a small one is forced to find
    actually-individual structure.
  - The five strided convs reduce 1024 -> 32 timesteps, then global
    average pool. This bakes in the prior that an individual's motor
    signature is shift-invariant within a round (it doesn't matter
    WHEN they micro-corrected, only THAT they did it this way).
  - L2-normalisation on the output is the standard FaceNet/triplet
    convention so the loss operates on the unit hypersphere.
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


def _conv_block(in_ch: int, out_ch: int, kernel: int, stride: int) -> nn.Sequential:
    pad = kernel // 2
    return nn.Sequential(
        nn.Conv1d(in_ch, out_ch, kernel_size=kernel, stride=stride, padding=pad),
        nn.BatchNorm1d(out_ch),
        nn.GELU(),
    )


class MotorEncoder(nn.Module):
    def __init__(self, in_channels: int = 7, embed_dim: int = 128) -> None:
        super().__init__()
        self.stem = _conv_block(in_channels, 64, kernel=7, stride=2)   # 1024 -> 512
        self.block2 = _conv_block(64, 128, kernel=5, stride=2)         # 512  -> 256
        self.block3 = _conv_block(128, 192, kernel=5, stride=2)        # 256  -> 128
        self.block4 = _conv_block(192, 256, kernel=3, stride=2)        # 128  -> 64
        self.block5 = _conv_block(256, 256, kernel=3, stride=2)        # 64   -> 32
        self.pool = nn.AdaptiveAvgPool1d(1)                            # 32   -> 1
        self.head = nn.Sequential(
            nn.Flatten(),
            nn.Linear(256, embed_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.stem(x)
        x = self.block2(x)
        x = self.block3(x)
        x = self.block4(x)
        x = self.block5(x)
        x = self.pool(x)
        x = self.head(x)
        return F.normalize(x, p=2, dim=1)

    @property
    def num_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters())
