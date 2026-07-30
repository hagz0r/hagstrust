"""Pydantic request/response models for the analyze + similarity API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AnalyzeJobCreatedResponse(BaseModel):
    job_id: uuid.UUID
    status: str
    demos_uploaded: int


class AnalyzeFromUrlsRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=64)
    game_key: str = "cs2"


class JobStatusResponse(BaseModel):
    job_id: uuid.UUID
    status: str
    current_stage: str | None = None
    total_demos: int | None = None
    parsed_demos: int | None = None
    feature_sets: int | None = None
    fingerprints: int | None = None
    total_urls: int | None = None
    downloaded_urls: int | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MatchItem(BaseModel):
    match_id: uuid.UUID
    external_match_id: str
    map_name: str | None = None
    started_at: datetime | None = None
    team_name: str | None = None


class PlayerItem(BaseModel):
    account_id: uuid.UUID
    external_user_id: str
    canonical_name: str | None = None
    matches: list[MatchItem]


class JobPlayersResponse(BaseModel):
    job_id: uuid.UUID
    players: list[PlayerItem]


class SimilaritySearchRequest(BaseModel):
    account_id: uuid.UUID
    match_id: uuid.UUID | None = None
    feature_version: str = "cs2_behavior:v1"
    scope: Literal["per_match", "aggregated"] = "aggregated"
    top_n: int = Field(default=10, ge=1, le=50)


class SimilarityCandidate(BaseModel):
    account_id: uuid.UUID
    external_user_id: str
    canonical_name: str | None = None
    match_id: uuid.UUID | None = None
    external_match_id: str | None = None
    map_name: str | None = None
    similarity: float
    confidence: float
    sample_count: int | None = None
    completeness_score: float | None = None
    same_player: bool = False


class SimilaritySearchResponse(BaseModel):
    source_account_id: uuid.UUID
    source_external_user_id: str
    source_match_id: uuid.UUID | None = None
    feature_version: str
    scope: str
    candidates: list[SimilarityCandidate]
