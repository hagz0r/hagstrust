"""Curate batch3 match URLs: filter to tier-1/tier-2 rosters and dedupe."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"

# Match URLs we already have in batch1/batch2 (don't re-scrape).
EXISTING_MATCH_IDS = {
    # batch1
    "2388128", "2388102", "2388093", "2387504", "2387408", "2384156",
    "2384813", "2383833", "2382249", "2380127", "2387395", "2382618",
    # batch2
    "2388130", "2388124", "2380002", "2378915", "2384385", "2382619",
    "2380076", "2383824", "2384304", "2388123", "2381332", "2381760",
    "2384150", "2388126", "2384388", "2386808", "2382244", "2382428",
    "2382687", "2383839", "2387349", "2387320",
}

TIER1_TIER2_TEAMS = {
    "vitality", "spirit", "navi", "natus-vincere", "faze", "mouz", "g2",
    "falcons", "the-mongolz", "mongolz", "astralis", "heroic",
    "liquid", "furia", "gamerlegion", "pain", "aurora", "ence", "virtuspro",
    "big", "3dmax", "eternal-fire", "flyquest", "fnatic", "complexity",
    "cloud9", "tyloo", "metizport",
}

# Slug patterns that flag non-pro academy / tier-3 events we don't want.
SKIP_SLUG_PATTERNS = [
    "junior",
    "academy",
    "talent",
    "ks-vs",
    "vs-ks",
    "ec-banga",
    "juliecie",
    "oramond",
    "lavked",
    "phantom",
    "rune-eaters",
    "bebop",
    "ursa",
    "ex-ruby",
    "100-thieves-vs-state",
    "alternate-attax",
    "kubix",
    "madness",
    "suspect",
    "the-suspect",
    "plusw",
    "618",
    "m1x",
    "galorys",
    "lp-betboom",
    "sinners",
    "algo",
    "challenger-championship",
    "closed-qualifier",
    "open-qualifier",
]

# Slug words that suggest playoff/main bracket — keep preferentially.
TIER1_EVENT_KEYWORDS = {
    "iem-katowice", "iem-cologne", "iem-chengdu", "iem-dallas", "iem-melbourne",
    "blast-premier", "blast-bounty", "blast-rivals", "blast-open",
    "starladder-budapest-major", "blasttv-austin-major",
    "esports-world-cup", "esl-pro-league", "pgl-astana", "pgl-bucharest",
    "pgl-cluj", "thunderpick", "iem-rio", "fissure", "blast",
}


def main() -> int:
    inputs = [
        BENCH / "match_urls_extra2.txt",
    ]
    # Also treat previously-emitted batch3 picks as "already known" so the
    # rerun captures only the brand-new event picks. Batch1/2 IDs are
    # already in EXISTING_MATCH_IDS at module level.
    prev_batch = BENCH / "match_urls_batch3.txt"
    if prev_batch.exists():
        for line in prev_batch.read_text(encoding="utf-8").splitlines():
            m = re.search(r"/matches/(\d+)/", line)
            if m:
                EXISTING_MATCH_IDS.add(m.group(1))
    candidates: list[str] = []
    for path in inputs:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                candidates.append(line)

    seen_ids: set[str] = set()
    kept: list[str] = []
    for url in candidates:
        m = re.search(r"/matches/(\d+)/([a-z0-9\-]+)", url)
        if not m:
            continue
        match_id, slug = m.group(1), m.group(2)
        if match_id in EXISTING_MATCH_IDS:
            continue
        if match_id in seen_ids:
            continue
        slug_l = slug.lower()
        if any(p in slug_l for p in SKIP_SLUG_PATTERNS):
            continue
        # Must contain at least one tier-1/tier-2 team.
        parts = set(slug_l.split("-"))
        # Some teams are multi-word ("the-mongolz", "eternal-fire", "natus-vincere"):
        has_team = any(t in slug_l for t in TIER1_TIER2_TEAMS)
        if not has_team:
            continue
        # Must be from a tier-1 event we recognise.
        if not any(k in slug_l for k in TIER1_EVENT_KEYWORDS):
            continue
        seen_ids.add(match_id)
        kept.append(url)

    out = BENCH / "match_urls_batch4.txt"
    out.write_text("\n".join(kept) + "\n", encoding="utf-8")
    print(f"kept {len(kept)} matches -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
