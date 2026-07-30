"""Lightweight dataclasses for the FACEIT Data API responses we actually use.

Only the fields we need - not a full schema. FACEIT's payloads have many
optional fields and tend to evolve; storing the raw JSON elsewhere if you
need more is cheaper than tracking every field here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class PlayerInfo:
    """Resolved player identity from /players?nickname=<name>."""

    player_id: str
    nickname: str
    cs2_game_player_id: str | None  # steamid64 as a string
    cs2_elo: int | None
    cs2_skill_level: int | None
    country: str | None

    @classmethod
    def from_payload(cls, body: dict[str, Any]) -> "PlayerInfo":
        games = body.get("games") or {}
        cs2 = games.get("cs2") or {}
        return cls(
            player_id=body["player_id"],
            nickname=body.get("nickname", ""),
            cs2_game_player_id=cs2.get("game_player_id"),
            cs2_elo=cs2.get("faceit_elo"),
            cs2_skill_level=cs2.get("skill_level"),
            country=body.get("country"),
        )


@dataclass(slots=True, frozen=True)
class MatchInfo:
    """Minimal match summary.  Demos are NOT included here; fetched on demand
    by FaceitClient.get_match_detail() because the listing endpoint omits them.
    """

    match_id: str
    started_at: int | None  # unix epoch seconds
    finished_at: int | None
    region: str | None
    competition_type: str | None  # 'matchmaking' | 'championship' | 'hub' | ...
    status: str | None  # 'FINISHED', 'CANCELLED', etc.
    map_name: str | None
    demo_urls: tuple[str, ...]  # >=1 url for bo1, more for bo3

    @classmethod
    def from_history_item(cls, item: dict[str, Any]) -> "MatchInfo":
        """Build from /players/{id}/history items (no demo_url here)."""
        return cls(
            match_id=item.get("match_id", ""),
            started_at=item.get("started_at"),
            finished_at=item.get("finished_at"),
            region=item.get("region"),
            competition_type=item.get("competition_type"),
            status=item.get("status"),
            map_name=None,
            demo_urls=(),
        )

    @classmethod
    def from_match_detail(cls, item: dict[str, Any]) -> "MatchInfo":
        """Build from /matches/{id} - has demo_url and map pick."""
        voting = item.get("voting") or {}
        map_block = voting.get("map") or {}
        picks = map_block.get("pick") or []
        map_name = picks[0] if picks else None

        raw = item.get("demo_url") or []
        if isinstance(raw, str):
            demos = (raw,)
        else:
            demos = tuple(raw)

        return cls(
            match_id=item.get("match_id", ""),
            started_at=item.get("started_at"),
            finished_at=item.get("finished_at"),
            region=item.get("region"),
            competition_type=item.get("competition_type"),
            status=item.get("status"),
            map_name=map_name,
            demo_urls=demos,
        )
