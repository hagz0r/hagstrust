"""FACEIT Data API client + demo downloader.

Reads FACEIT_API_KEY from the environment. The dev wrapper
`scripts/_dev-backend.ps1` already loads `deploy/.env.deploy` into env,
so the same key is available to long-running scrapers without a separate
config plumbing step.

Public surface:
    FaceitClient            - thin httpx-based REST wrapper
    PlayerInfo / MatchInfo  - lightweight dataclasses
    download_demo           - fetch + zstd-decompress a single .dem.zst
"""

from hagstrust.sources.faceit.api import FaceitClient, FaceitError
from hagstrust.sources.faceit.demos import download_demo
from hagstrust.sources.faceit.models import MatchInfo, PlayerInfo

__all__ = [
    "FaceitClient",
    "FaceitError",
    "MatchInfo",
    "PlayerInfo",
    "download_demo",
]
