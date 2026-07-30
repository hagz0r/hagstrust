"""PureSkill.gg CSDS dataset reader + tensor converter.

The CSDS dataset (Kaggle: billpureskillgg/cs2-2023-11-23) ships ~1,300
CS2 matches as pre-parsed Parquet across 33 channels. We don't re-parse —
we read player_vector / player_personal / weapon_fire / header directly
and emit the same .npz tensors our motor v1 / rich v2 model consumes.

Public surface:
    iter_matches(root)              - yield (match_id, channels) per match
    build_v1_tensors(channels)      - 7-channel motor v1 tensors
    build_v2_tensors(channels)      - 15-channel rich v2 tensors
"""

from hagstrust.sources.csds.reader import MatchChannels, iter_matches
from hagstrust.sources.csds.tensors import build_v1_tensors, build_v2_tensors

__all__ = ["MatchChannels", "iter_matches", "build_v1_tensors", "build_v2_tensors"]
