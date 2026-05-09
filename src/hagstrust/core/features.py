from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from hagstrust.core.validation import ValidationResult

FeatureDType = Literal["float", "int", "bool", "category", "distribution"]


class FeatureScope(StrEnum):
    PLAYER_MATCH = "player_match"
    PLAYER_RECENT_WINDOW = "player_recent_window"
    PLAYER_LIFETIME = "player_lifetime"
    TENANT_BASELINE = "tenant_baseline"
    GLOBAL_BASELINE = "global_baseline"


@dataclass(frozen=True, slots=True)
class FeatureField:
    name: str
    dtype: FeatureDType
    default: float | int | bool | str | None = None
    required: bool = True
    lower_bound: float | None = None
    upper_bound: float | None = None
    description: str = ""


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    game_key: str
    version: str
    fields: tuple[FeatureField, ...]

    @property
    def feature_version(self) -> str:
        return f"{self.name}:{self.version}"

    @property
    def ordered_names(self) -> tuple[str, ...]:
        return tuple(field.name for field in self.fields)

    def validate_values(self, values: dict[str, Any]) -> ValidationResult:
        result = ValidationResult()
        seen = set(values)
        known = set(self.ordered_names)
        for unknown in sorted(seen - known):
            result.add_warning(unknown, "feature is not defined by this spec")

        for field_def in self.fields:
            value = values.get(field_def.name, field_def.default)
            if field_def.required and value is None:
                result.add_error(field_def.name, "required feature is missing")
                continue
            if value is None:
                continue
            if field_def.dtype in {"float", "int"}:
                try:
                    numeric = float(value)
                except (TypeError, ValueError):
                    result.add_error(field_def.name, "feature must be numeric")
                    continue
                if (
                    field_def.lower_bound is not None
                    and numeric < field_def.lower_bound
                ):
                    result.add_error(
                        field_def.name,
                        f"feature is below lower bound {field_def.lower_bound}",
                    )
                if (
                    field_def.upper_bound is not None
                    and numeric > field_def.upper_bound
                ):
                    result.add_error(
                        field_def.name,
                        f"feature is above upper bound {field_def.upper_bound}",
                    )
        return result

    def vectorize(self, values: dict[str, Any]) -> list[float]:
        vector: list[float] = []
        for field_def in self.fields:
            value = values.get(field_def.name, field_def.default)
            if value is None:
                value = 0.0
            if isinstance(value, bool):
                vector.append(1.0 if value else 0.0)
                continue
            numeric = float(value)
            lower = field_def.lower_bound
            upper = field_def.upper_bound
            if lower is not None and upper is not None and upper > lower:
                normalized = (numeric - lower) / (upper - lower)
                vector.append(max(0.0, min(1.0, normalized)))
            else:
                vector.append(numeric)
        return vector


@dataclass(frozen=True, slots=True)
class FeatureSet:
    tenant_id: str
    game_key: str
    platform_key: str
    external_user_id: str
    feature_version: str
    scope: FeatureScope
    values: dict[str, Any]
    match_external_id: str | None = None
    completeness_score: float = 1.0
    sample_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FingerprintVector:
    tenant_id: str
    game_key: str
    platform_key: str
    external_user_id: str
    feature_version: str
    vector: tuple[float, ...]
    sample_count: int
    completeness_score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def checksum_input(self) -> str:
        formatted = ",".join(f"{value:.8f}" for value in self.vector)
        return f"{self.feature_version}:{formatted}"


UNIVERSAL_TRAITS_V1 = FeatureSpec(
    name="universal_fps_traits",
    game_key="universal",
    version="v1",
    fields=(
        FeatureField("raw_mechanics", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("aim_stability", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("reaction_tempo", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("movement_control", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon_control", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("aggression", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("consistency", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField(
            "high_pressure_performance",
            "float",
            0.0,
            lower_bound=0.0,
            upper_bound=1.0,
        ),
    ),
)
