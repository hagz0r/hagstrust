from __future__ import annotations

from dataclasses import dataclass

from hagstrust.adapters.base import GameAdapter
from hagstrust.core.features import FeatureSet, FingerprintVector


@dataclass(frozen=True, slots=True)
class FeatureGroupKey:
    tenant_id: str
    game_key: str
    platform_key: str
    external_user_id: str
    feature_version: str


def group_feature_sets(
    feature_sets: list[FeatureSet],
) -> dict[FeatureGroupKey, list[FeatureSet]]:
    grouped: dict[FeatureGroupKey, list[FeatureSet]] = {}
    for feature_set in feature_sets:
        key = FeatureGroupKey(
            tenant_id=feature_set.tenant_id,
            game_key=feature_set.game_key,
            platform_key=feature_set.platform_key,
            external_user_id=feature_set.external_user_id,
            feature_version=feature_set.feature_version,
        )
        grouped.setdefault(key, []).append(feature_set)
    return grouped


def build_fingerprints(
    adapter: GameAdapter,
    feature_sets: list[FeatureSet],
    include_universal: bool = True,
) -> list[FingerprintVector]:
    fingerprints: list[FingerprintVector] = []
    for _, account_features in sorted(
        group_feature_sets(feature_sets).items(),
        key=lambda item: (
            item[0].tenant_id,
            item[0].game_key,
            item[0].platform_key,
            item[0].external_user_id,
            item[0].feature_version,
        ),
    ):
        fingerprints.append(adapter.build_game_fingerprint(account_features))
        if include_universal and adapter.capabilities.emits_universal_traits:
            fingerprints.append(adapter.map_to_universal_traits(account_features))
    return fingerprints
