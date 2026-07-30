from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from utils.data_io import read_records_file


@dataclass(slots=True)
class DemoSource:
    url: str
    player: str | None = None
    match_id: str | None = None
    demo_filename: str | None = None
    match_url: str | None = None

    @classmethod
    def from_record(cls, record: dict) -> "DemoSource":
        url = str(record.get("url", "")).strip()
        if not url:
            raise ValueError("Missing required 'url' field in demo source row.")
        player = record.get("player")
        match_id = record.get("match_id")
        demo_filename = record.get("demo_filename")
        match_url = record.get("match_url")
        return cls(
            url=url,
            player=str(player).strip() if player else None,
            match_id=str(match_id).strip() if match_id else None,
            demo_filename=str(demo_filename).strip() if demo_filename else None,
            match_url=str(match_url).strip() if match_url else None,
        )


def load_demo_sources(path: Path) -> list[DemoSource]:
    records = read_records_file(path)
    sources: list[DemoSource] = []
    for record in records:
        try:
            sources.append(DemoSource.from_record(record))
        except ValueError:
            continue
    return sources


def add_inline_urls(sources: list[DemoSource], urls: list[str]) -> list[DemoSource]:
    merged = sources.copy()
    for url in urls:
        url = str(url).strip()
        if url:
            merged.append(DemoSource(url=url))
    return merged


def apply_per_player_limit(sources: list[DemoSource], limit: int) -> list[DemoSource]:
    if limit <= 0:
        return []

    counters: dict[str, int] = {}
    limited: list[DemoSource] = []
    for source in sources:
        key = source.player or "__unknown__"
        current = counters.get(key, 0)
        if current >= limit:
            continue
        counters[key] = current + 1
        limited.append(source)
    return limited


def demo_sources_to_frame(sources: list[DemoSource]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "url": source.url,
                "player": source.player,
                "match_id": source.match_id,
                "demo_filename": source.demo_filename,
                "match_url": source.match_url,
            }
            for source in sources
        ]
    )

