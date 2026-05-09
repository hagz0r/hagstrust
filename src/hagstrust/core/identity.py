from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class LinkDecision(StrEnum):
    CONFIRMED_LINK = "confirmed_link"
    FALSE_POSITIVE = "false_positive"
    IGNORED = "ignored"
    ESCALATED = "escalated"


@dataclass(frozen=True, slots=True)
class AccountKey:
    tenant_id: str
    game_key: str
    platform_key: str
    external_user_id: str

    def stable_key(self) -> str:
        return (
            f"{self.tenant_id}:{self.game_key}:"
            f"{self.platform_key}:{self.external_user_id}"
        )


@dataclass(frozen=True, slots=True)
class TenantNetworkPolicy:
    tenant_id: str
    opt_in_global_network: bool = False
    allowed_game_keys: tuple[str, ...] = ()
    allow_hashed_identity_signals: bool = False

    def allows_global_search_for_game(self, game_key: str) -> bool:
        return self.opt_in_global_network and (
            not self.allowed_game_keys or game_key in self.allowed_game_keys
        )


@dataclass(frozen=True, slots=True)
class IdentitySignal:
    signal_type: str
    hashed_value: str
    confidence: float
    source: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LinkEvidence:
    kind: str
    score: float
    description: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AccountLinkCandidate:
    source_account: AccountKey
    candidate_account: AccountKey
    similarity_score: float
    link_confidence: float
    evidence: tuple[LinkEvidence, ...]
    model_version: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_cross_tenant(self) -> bool:
        return self.source_account.tenant_id != self.candidate_account.tenant_id

    def is_cross_game(self) -> bool:
        return self.source_account.game_key != self.candidate_account.game_key
