from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from hagstrust.core.canonical import CanonicalMatchBundle
from hagstrust.core.features import FeatureSet, FingerprintVector
from hagstrust.core.manifest import BatchManifest
from hagstrust.core.validation import ValidationResult


@dataclass(frozen=True, slots=True)
class AdapterCapabilities:
    supports_batch_artifacts: bool
    supports_lazy_fetch: bool
    supported_artifact_types: tuple[str, ...]
    emits_canonical_events: bool
    emits_universal_traits: bool
    accepted_extensions: tuple[str, ...] = ()
    display_name: str = ""


@dataclass(frozen=True, slots=True)
class RawArtifact:
    tenant_id: str
    game_key: str
    platform_key: str
    artifact_external_id: str
    artifact_type: str
    match_external_id: str
    local_path: Path
    sha256: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


class GameAdapter(Protocol):
    game_key: str
    adapter_version: str
    feature_version: str
    capabilities: AdapterCapabilities

    def validate_manifest(self, manifest: BatchManifest) -> ValidationResult:
        ...

    def parse_artifact(self, artifact: RawArtifact) -> CanonicalMatchBundle:
        ...

    def extract_features(self, bundle: CanonicalMatchBundle) -> list[FeatureSet]:
        ...

    def build_game_fingerprint(self, features: list[FeatureSet]) -> FingerprintVector:
        ...

    def map_to_universal_traits(self, features: list[FeatureSet]) -> FingerprintVector:
        ...


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, GameAdapter] = {}

    def register(self, adapter: GameAdapter) -> None:
        self._adapters[adapter.game_key] = adapter

    def get(self, game_key: str) -> GameAdapter:
        return self._adapters[game_key]

    def try_get(self, game_key: str) -> GameAdapter | None:
        return self._adapters.get(game_key)

    def list_adapters(self) -> list[GameAdapter]:
        return [self._adapters[key] for key in sorted(self._adapters)]

    def list_game_keys(self) -> list[str]:
        return sorted(self._adapters)
