"""Endpoints that back the heatmap UI.

`GET /v1/matches/{match_id}/positions` returns the downsampled tick
positions for every participant of a match, suitable for client-side
canvas rendering. The first call for any match re-parses the underlying
.dem (slow — minutes); subsequent calls read from a parquet cache.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hagstrust.api.dependencies import get_session
from hagstrust.api.positions import load_or_extract
from hagstrust.storage.db.models import Account, Match, MatchParticipant

router = APIRouter(prefix="/v1", tags=["heatmap"])


@router.get("/matches")
async def list_matches(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """List every parsed match the heatmap UI can render.

    Only matches whose metadata still references an existing source_path
    are exposed; otherwise the positions endpoint would 410 anyway.
    """
    rows = (await session.execute(select(Match).order_by(Match.external_match_id))).scalars().all()
    items: list[dict[str, Any]] = []
    for match in rows:
        meta = dict(match.metadata_ or {})
        source_path = meta.get("source_path")
        has_demo = bool(source_path and Path(source_path).exists())
        items.append(
            {
                "match_id": str(match.id),
                "external_match_id": match.external_match_id,
                "map_name": match.map_name,
                "total_rounds": meta.get("total_rounds"),
                "started_at": match.started_at.isoformat() if match.started_at else None,
                "has_source_demo": has_demo,
            }
        )
    return {"matches": items, "count": len(items)}


@router.get("/matches/{match_id}/positions")
async def get_match_positions(
    match_id: uuid.UUID,
    downsample_every: int = 64,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    match = (
        await session.execute(select(Match).where(Match.id == match_id))
    ).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail=f"match {match_id} not found")

    metadata = dict(match.metadata_ or {})
    source_path_raw = metadata.get("source_path")
    if not source_path_raw:
        raise HTTPException(
            status_code=409,
            detail=(
                "match has no source_path metadata; can't extract positions. "
                "Re-run the analyze pipeline so the demo source path is recorded."
            ),
        )
    source_path = Path(source_path_raw)

    # Build name→account lookup so we can return the canonical account_id /
    # display name alongside each player's positions instead of opaque
    # steamids from the demo.
    participants = (
        await session.execute(
            select(MatchParticipant, Account)
            .join(Account, Account.id == MatchParticipant.account_id)
            .where(MatchParticipant.match_id == match_id)
        )
    ).all()
    by_steamid: dict[str, dict[str, Any]] = {}
    for participant, account in participants:
        by_steamid[account.external_user_id] = {
            "account_id": str(account.id),
            "canonical_name": account.canonical_name,
            "external_user_id": account.external_user_id,
            "team_name": participant.team_name,
        }

    try:
        positions_df = await asyncio.to_thread(
            load_or_extract,
            match_external_id=match.external_match_id,
            demo_path=source_path,
            downsample_every=downsample_every,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=410, detail=str(err)) from err
    except Exception as err:
        raise HTTPException(
            status_code=500, detail=f"position extraction failed: {err}"
        ) from err

    # Group rows by steamid and emit a per-player payload.
    players: list[dict[str, Any]] = []
    grouped = positions_df.groupby("steamid", dropna=True)
    for steamid_raw, frame in grouped:
        steamid = str(steamid_raw)
        meta = by_steamid.get(steamid) or {
            "account_id": None,
            "canonical_name": None,
            "external_user_id": steamid,
            "team_name": None,
        }
        # Sort by tick so the client can draw trajectories without re-sorting.
        frame = frame.sort_values("tick")
        points = []
        for tick, round_num, side, x, y in zip(
            frame["tick"], frame["round_num"], frame["side"], frame["x"], frame["y"]
        ):
            points.append(
                {
                    "tick": int(tick),
                    "round": None if round_num is None or _is_na(round_num) else int(round_num),
                    "side": side,
                    "x": float(x),
                    "y": float(y),
                }
            )
        players.append(
            {
                **meta,
                "display_name_from_demo": (
                    frame["name"].dropna().iloc[0] if not frame["name"].dropna().empty else None
                ),
                "points": points,
            }
        )

    total_rounds = metadata.get("total_rounds")

    # Compute per-round start ticks from the positions frame so the
    # frontend can render "time within round" without re-deriving it.
    round_start_ticks: dict[str, int] = {}
    round_end_ticks: dict[str, int] = {}
    if not positions_df.empty and "round_num" in positions_df.columns:
        by_round = positions_df.dropna(subset=["round_num"]).groupby("round_num")["tick"]
        for round_num, ticks in by_round:
            try:
                rkey = str(int(round_num))
            except (TypeError, ValueError):
                continue
            round_start_ticks[rkey] = int(ticks.min())
            round_end_ticks[rkey] = int(ticks.max())

    return {
        "match_id": str(match.id),
        "external_match_id": match.external_match_id,
        "map_name": match.map_name,
        "total_rounds": total_rounds,
        "downsample_every": downsample_every,
        # CS2 GOTV demos are 64-tick by default; expose so the client can
        # convert ticks <-> seconds without baking it into JS.
        "tickrate": 64,
        "round_start_ticks": round_start_ticks,
        "round_end_ticks": round_end_ticks,
        "players": players,
    }


def _is_na(value: Any) -> bool:
    try:
        import pandas as pd

        return bool(pd.isna(value))
    except Exception:
        return value is None
