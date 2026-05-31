"""Core domain contracts shared by SDKs, adapters, workers, and APIs."""

from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.identity import (
    AccountKey,
    AccountLinkCandidate,
    IdentitySignal,
    LinkEvidence,
    TenantNetworkPolicy,
)
from hagstrust.core.manifest import (
    BatchArtifact,
    BatchManifest,
    BatchParticipant,
    OptionalIdentitySignals,
    RankSnapshot,
)
from hagstrust.core.validation import ValidationIssue, ValidationResult

__all__ = [
    "AccountKey",
    "AccountLinkCandidate",
    "BatchArtifact",
    "BatchManifest",
    "BatchParticipant",
    "CanonicalEvent",
    "CanonicalMatchBundle",
    "CanonicalParticipant",
    "IdentitySignal",
    "LinkEvidence",
    "OptionalIdentitySignals",
    "RankSnapshot",
    "TenantNetworkPolicy",
    "ValidationIssue",
    "ValidationResult",
]
