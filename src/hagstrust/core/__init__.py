"""Core domain contracts shared by SDKs, adapters, workers, and APIs."""

from hagstrust.core.canonical import (
    CanonicalEvent,
    CanonicalMatchBundle,
    CanonicalParticipant,
)
from hagstrust.core.features import (
    FeatureField,
    FeatureSet,
    FeatureSpec,
    FeatureScope,
    FingerprintVector,
    UNIVERSAL_TRAITS_V1,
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
    "FeatureField",
    "FeatureScope",
    "FeatureSet",
    "FeatureSpec",
    "FingerprintVector",
    "IdentitySignal",
    "LinkEvidence",
    "OptionalIdentitySignals",
    "RankSnapshot",
    "TenantNetworkPolicy",
    "UNIVERSAL_TRAITS_V1",
    "ValidationIssue",
    "ValidationResult",
]
