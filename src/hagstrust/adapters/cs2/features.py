from __future__ import annotations

from hagstrust.core.features import FeatureField, FeatureSpec

CS2_FEATURE_SPEC_V1 = FeatureSpec(
    name="cs2_behavior",
    game_key="cs2",
    version="v1",
    fields=(
        FeatureField("combat.kills_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.deaths_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.headshot_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.shots_per_round", "float", 0.0, lower_bound=0.0, upper_bound=30.0),
        FeatureField("combat.estimated_hit_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.rifle_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.sniper_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.pistol_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("aim.yaw_delta_mean", "float", 0.0, lower_bound=0.0, upper_bound=20.0),
        FeatureField("aim.yaw_delta_std", "float", 0.0, lower_bound=0.0, upper_bound=30.0),
        FeatureField("aim.pitch_delta_mean", "float", 0.0, lower_bound=0.0, upper_bound=10.0),
        FeatureField("aim.pitch_delta_std", "float", 0.0, lower_bound=0.0, upper_bound=15.0),
        FeatureField("aim.flick_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("movement.avg_velocity", "float", 0.0, lower_bound=0.0, upper_bound=300.0),
        FeatureField("movement.velocity_std", "float", 0.0, lower_bound=0.0, upper_bound=200.0),
        FeatureField("movement.stop_shoot_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("tempo.first_engagement_timing", "float", 0.0, lower_bound=0.0, upper_bound=60000.0),
        FeatureField("tempo.engagements_per_round", "float", 0.0, lower_bound=0.0, upper_bound=40.0),
        FeatureField("consistency.match_to_match_variance", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
    ),
)

RIFLE_WEAPON_HINTS = ("ak47", "m4a1", "m4a4", "galil", "famas", "aug", "sg556")
SNIPER_WEAPON_HINTS = ("awp", "ssg08", "scar20", "g3sg1")
PISTOL_WEAPON_HINTS = (
    "glock",
    "usp",
    "hkp2000",
    "p250",
    "deagle",
    "elite",
    "tec9",
    "fiveseven",
    "cz75",
)
