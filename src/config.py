from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

PipelineMode = Literal[
    "download", "extract", "parse", "extract-micro-events", "build-dataset"
]


def _resolve_path(base_dir: Path, value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (base_dir / path).resolve()


@dataclass(slots=True)
class DirectoryConfig:
    data_root: Path = Path("data")
    demos_raw: Path = Path("data/demos_raw")
    demos_extracted: Path = Path("data/demos_extracted")
    parsed: Path = Path("data/parsed")
    parsed_micro: Path = Path("data/parsed_micro")
    datasets: Path = Path("data/datasets")
    metadata: Path = Path("data/metadata")

    @classmethod
    def from_dict(cls, cfg_dir: Path, data: dict[str, Any]) -> "DirectoryConfig":
        return cls(
            data_root=_resolve_path(cfg_dir, data.get("data_root", "data")),
            demos_raw=_resolve_path(cfg_dir, data.get("demos_raw", "data/demos_raw")),
            demos_extracted=_resolve_path(
                cfg_dir, data.get("demos_extracted", "data/demos_extracted")
            ),
            parsed=_resolve_path(cfg_dir, data.get("parsed", "data/parsed")),
            parsed_micro=_resolve_path(
                cfg_dir, data.get("parsed_micro", "data/parsed_micro")
            ),
            datasets=_resolve_path(cfg_dir, data.get("datasets", "data/datasets")),
            metadata=_resolve_path(cfg_dir, data.get("metadata", "data/metadata")),
        )

    def all_paths(self) -> list[Path]:
        return [
            self.data_root,
            self.demos_raw,
            self.demos_extracted,
            self.parsed,
            self.parsed_micro,
            self.datasets,
            self.metadata,
            self.parsed / "ticks",
        ]


@dataclass(slots=True)
class DownloadConfig:
    timeout_seconds: int = 120
    chunk_size_bytes: int = 1_048_576
    max_retries: int = 2
    overwrite: bool = False
    user_agent: str = "cs2-behavioral-fingerprint-mvp/0.1"
    source_file: Path | None = Path("data/metadata/demo_sources.csv")
    enable_optional_match_scraping: bool = False

    @classmethod
    def from_dict(cls, cfg_dir: Path, data: dict[str, Any]) -> "DownloadConfig":
        source_file_raw = data.get("source_file")
        source_file = (
            _resolve_path(cfg_dir, source_file_raw) if source_file_raw else None
        )
        return cls(
            timeout_seconds=int(data.get("timeout_seconds", 120)),
            chunk_size_bytes=int(data.get("chunk_size_bytes", 1_048_576)),
            max_retries=int(data.get("max_retries", 2)),
            overwrite=bool(data.get("overwrite", False)),
            user_agent=str(
                data.get("user_agent", "cs2-behavioral-fingerprint-mvp/0.1")
            ),
            source_file=source_file,
            enable_optional_match_scraping=bool(
                data.get("enable_optional_match_scraping", False)
            ),
        )


@dataclass(slots=True)
class ParseConfig:
    overwrite: bool = False
    parse_ticks: bool = True
    tick_player_props: list[str] = field(
        default_factory=lambda: ["X", "Y", "Z", "health", "armor_value"]
    )
    events: list[str] | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParseConfig":
        events_raw = data.get("events")
        events: list[str] | None = None
        if isinstance(events_raw, list):
            events = [str(event) for event in events_raw]
        return cls(
            overwrite=bool(data.get("overwrite", False)),
            parse_ticks=bool(data.get("parse_ticks", True)),
            tick_player_props=[
                str(prop)
                for prop in data.get(
                    "tick_player_props", ["X", "Y", "Z", "health", "armor_value"]
                )
            ],
            events=events,
        )


@dataclass(slots=True)
class AppConfig:
    players: list[str] = field(default_factory=list)
    demo_urls: list[str] = field(default_factory=list)
    match_urls: list[str] = field(default_factory=list)
    per_player_demo_limit: int = 20
    modes: list[PipelineMode] = field(
        default_factory=lambda: [
            "download",
            "extract",
            "parse",
            "extract-micro-events",
            "build-dataset",
        ]
    )
    directories: DirectoryConfig = field(default_factory=DirectoryConfig)
    download: DownloadConfig = field(default_factory=DownloadConfig)
    parse: ParseConfig = field(default_factory=ParseConfig)

    @classmethod
    def from_dict(cls, cfg_dir: Path, data: dict[str, Any]) -> "AppConfig":
        return cls(
            players=[str(player) for player in data.get("players", [])],
            demo_urls=[str(url) for url in data.get("demo_urls", [])],
            match_urls=[str(url) for url in data.get("match_urls", [])],
            per_player_demo_limit=int(data.get("per_player_demo_limit", 20)),
            modes=[str(mode) for mode in data.get("modes", [])]
            or ["download", "extract", "parse", "extract-micro-events", "build-dataset"],
            directories=DirectoryConfig.from_dict(
                cfg_dir, data.get("directories", {})
            ),
            download=DownloadConfig.from_dict(cfg_dir, data.get("download", {})),
            parse=ParseConfig.from_dict(data.get("parse", {})),
        )

    def ensure_directories(self) -> None:
        for path in self.directories.all_paths():
            path.mkdir(parents=True, exist_ok=True)


def default_config() -> AppConfig:
    return AppConfig()


def load_config(config_path: str | Path | None = None) -> AppConfig:
    if config_path is None:
        config_path = Path("config.json")
    config_path = Path(config_path).resolve()

    if not config_path.exists():
        cfg = default_config()
        cfg.ensure_directories()
        return cfg

    with config_path.open("r", encoding="utf-8") as fp:
        raw_data = json.load(fp)

    cfg = AppConfig.from_dict(config_path.parent, raw_data)
    cfg.ensure_directories()
    return cfg


def write_default_config(path: str | Path = "config.example.json") -> Path:
    out_path = Path(path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "players": ["donk", "m0NESY"],
        "demo_urls": [],
        "match_urls": [],
        "per_player_demo_limit": 10,
        "modes": [
            "download",
            "extract",
            "parse",
            "extract-micro-events",
            "build-dataset",
        ],
        "directories": {
            "data_root": "data",
            "demos_raw": "data/demos_raw",
            "demos_extracted": "data/demos_extracted",
            "parsed": "data/parsed",
            "parsed_micro": "data/parsed_micro",
            "datasets": "data/datasets",
            "metadata": "data/metadata",
        },
        "download": {
            "timeout_seconds": 120,
            "chunk_size_bytes": 1048576,
            "max_retries": 2,
            "overwrite": False,
            "source_file": "data/metadata/demo_sources.csv",
            "enable_optional_match_scraping": False,
        },
        "parse": {
            "overwrite": False,
            "parse_ticks": True,
            "tick_player_props": ["X", "Y", "Z", "health", "armor_value"],
            "events": None,
        },
    }
    with out_path.open("w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=True, indent=2)
    return out_path
