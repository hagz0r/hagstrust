from __future__ import annotations

from hagstrust.core.features import FeatureField, FeatureSpec

CS2_FEATURE_SPEC_V2 = FeatureSpec(
    name="cs2_behavior",
    game_key="cs2",
    version="v2",
    fields=(
        # combat split by side
        FeatureField("combat.ct.kills_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.t.kills_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.ct.deaths_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.t.deaths_per_round", "float", 0.0, lower_bound=0.0, upper_bound=2.0),
        FeatureField("combat.ct.headshot_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.t.headshot_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.ct.shots_per_round", "float", 0.0, lower_bound=0.0, upper_bound=30.0),
        FeatureField("combat.t.shots_per_round", "float", 0.0, lower_bound=0.0, upper_bound=30.0),
        # combat misc
        FeatureField("combat.estimated_hit_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.avg_engagement_distance", "float", 0.0, lower_bound=0.0, upper_bound=2500.0),
        FeatureField("combat.first_blood_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.solo_kill_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("combat.trade_kill_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        # weapon split by side
        FeatureField("weapon.ct.rifle_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.t.rifle_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.ct.sniper_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.t.sniper_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.ct.pistol_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("weapon.t.pistol_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        # aim mechanics (side-agnostic)
        FeatureField("aim.yaw_delta_mean", "float", 0.0, lower_bound=0.0, upper_bound=20.0),
        FeatureField("aim.yaw_delta_std", "float", 0.0, lower_bound=0.0, upper_bound=30.0),
        FeatureField("aim.pitch_delta_mean", "float", 0.0, lower_bound=0.0, upper_bound=10.0),
        FeatureField("aim.pitch_delta_std", "float", 0.0, lower_bound=0.0, upper_bound=15.0),
        FeatureField("aim.flick_rate", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        # movement core (side-agnostic)
        FeatureField("movement.avg_velocity", "float", 0.0, lower_bound=0.0, upper_bound=300.0),
        FeatureField("movement.velocity_std", "float", 0.0, lower_bound=0.0, upper_bound=200.0),
        FeatureField("movement.ct.stop_shoot_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        FeatureField("movement.t.stop_shoot_ratio", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
        # spatial / macro positioning
        FeatureField("movement.position_radius", "float", 0.0, lower_bound=0.0, upper_bound=2000.0),
        FeatureField("movement.distance_traveled_per_round", "float", 0.0, lower_bound=0.0, upper_bound=10000.0),
        FeatureField("movement.avg_distance_to_teammates", "float", 0.0, lower_bound=0.0, upper_bound=3000.0),
        # tempo split by side
        FeatureField("tempo.ct.first_engagement_timing", "float", 0.0, lower_bound=0.0, upper_bound=60000.0),
        FeatureField("tempo.t.first_engagement_timing", "float", 0.0, lower_bound=0.0, upper_bound=60000.0),
        FeatureField("tempo.ct.engagements_per_round", "float", 0.0, lower_bound=0.0, upper_bound=40.0),
        FeatureField("tempo.t.engagements_per_round", "float", 0.0, lower_bound=0.0, upper_bound=40.0),
        # cross-match
        FeatureField("consistency.match_to_match_variance", "float", 0.0, lower_bound=0.0, upper_bound=1.0),
    ),
)

# v3 = v2 + aim distribution-shape features.
# Hypothesis: the *shape* of a player's mouse-movement distribution (long
# tails from occasional flicks, wide spread, etc.) is more individual than
# mean+std alone. Each player's percentile profile is biometric-like — your
# 99th-percentile flick magnitude is a stable habit. Adds 10 dims (5
# percentiles × yaw + pitch) on top of v2's 36 → 46 dims total.
CS2_FEATURE_SPEC_V3 = FeatureSpec(
    name="cs2_behavior",
    game_key="cs2",
    version="v3",
    fields=(
        *CS2_FEATURE_SPEC_V2.fields,
        FeatureField("aim.yaw_delta_p25", "float", 0.0, lower_bound=0.0, upper_bound=10.0),
        FeatureField("aim.yaw_delta_p50", "float", 0.0, lower_bound=0.0, upper_bound=20.0),
        FeatureField("aim.yaw_delta_p75", "float", 0.0, lower_bound=0.0, upper_bound=40.0),
        FeatureField("aim.yaw_delta_p90", "float", 0.0, lower_bound=0.0, upper_bound=80.0),
        FeatureField("aim.yaw_delta_p99", "float", 0.0, lower_bound=0.0, upper_bound=180.0),
        FeatureField("aim.pitch_delta_p25", "float", 0.0, lower_bound=0.0, upper_bound=5.0),
        FeatureField("aim.pitch_delta_p50", "float", 0.0, lower_bound=0.0, upper_bound=10.0),
        FeatureField("aim.pitch_delta_p75", "float", 0.0, lower_bound=0.0, upper_bound=20.0),
        FeatureField("aim.pitch_delta_p90", "float", 0.0, lower_bound=0.0, upper_bound=45.0),
        FeatureField("aim.pitch_delta_p99", "float", 0.0, lower_bound=0.0, upper_bound=90.0),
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
