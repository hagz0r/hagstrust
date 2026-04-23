from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from tqdm import tqdm

from config import AppConfig, load_config
from utils.data_io import filename_from_url, list_archives, normalize_filename, write_parquet
from utils.demo_sources import (
    DemoSource,
    add_inline_urls,
    apply_per_player_limit,
    load_demo_sources,
)
from utils.logging_utils import configure_logging

LOGGER = logging.getLogger("download_demos")

MANIFEST_COLUMNS = [
    "timestamp_utc",
    "mode",
    "status",
    "source_url",
    "archive_file",
    "player",
    "match_id",
    "bytes",
    "error",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download CS2 demo archives.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to JSON config file. If missing, defaults are used.",
    )
    parser.add_argument(
        "--source-file",
        type=Path,
        default=None,
        help="CSV/JSON with demo links. Overrides config.download.source_file.",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "manual", "urls"],
        default="auto",
        help="manual: only index files in data/demos_raw. urls: download from links.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser.parse_args()


def optional_extract_demo_urls_from_match_page(match_url: str) -> list[str]:
    """Optional placeholder for match-page scraping.

    This project intentionally does not rely on fragile HTML scraping by default.
    If you really need this in your environment, implement it explicitly and
    keep it isolated from the stable direct-URL flow.
    """
    raise NotImplementedError(f"Optional scraping is not implemented for: {match_url}")


def _resolve_sources(
    config: AppConfig, source_file_override: Path | None
) -> list[DemoSource]:
    source_file = source_file_override or config.download.source_file
    sources: list[DemoSource] = []

    if source_file and source_file.exists():
        LOGGER.info("Loading sources from %s", source_file)
        sources.extend(load_demo_sources(source_file))

    sources = add_inline_urls(sources, config.demo_urls)

    if config.download.enable_optional_match_scraping and config.match_urls:
        for match_url in config.match_urls:
            try:
                urls = optional_extract_demo_urls_from_match_page(match_url)
                sources = add_inline_urls(sources, urls)
            except NotImplementedError as err:
                LOGGER.warning("%s", err)

    sources = apply_per_player_limit(sources, config.per_player_demo_limit)
    return sources


def _download_single(
    source: DemoSource,
    output_path: Path,
    timeout_seconds: int,
    chunk_size_bytes: int,
    max_retries: int,
    user_agent: str,
) -> tuple[str, int, str | None]:
    headers = {"User-Agent": user_agent}
    for attempt in range(max_retries + 1):
        try:
            with httpx.stream(
                "GET",
                source.url,
                follow_redirects=True,
                timeout=timeout_seconds,
                headers=headers,
            ) as response:
                response.raise_for_status()
                total = int(response.headers.get("Content-Length", "0"))
                bytes_written = 0
                with output_path.open("wb") as fp:
                    with tqdm(
                        total=total if total > 0 else None,
                        unit="B",
                        unit_scale=True,
                        desc=output_path.name[:40],
                        leave=False,
                    ) as progress:
                        for chunk in response.iter_bytes(chunk_size=chunk_size_bytes):
                            if not chunk:
                                continue
                            fp.write(chunk)
                            chunk_len = len(chunk)
                            bytes_written += chunk_len
                            progress.update(chunk_len)
                return ("downloaded", bytes_written, None)
        except Exception as err:
            LOGGER.warning(
                "Attempt %d/%d failed for %s: %s",
                attempt + 1,
                max_retries + 1,
                source.url,
                err,
            )
            if output_path.exists():
                output_path.unlink(missing_ok=True)
            if attempt == max_retries:
                return ("error", 0, str(err))
    return ("error", 0, "unreachable retry branch")


def _build_archive_name(source: DemoSource) -> str:
    if source.demo_filename:
        return normalize_filename(source.demo_filename, fallback="demo.dem.gz")
    return filename_from_url(source.url)


def run_manual_mode(config: AppConfig) -> pd.DataFrame:
    archives = list_archives(config.directories.demos_raw)
    now = datetime.now(UTC).isoformat()
    rows: list[dict[str, Any]] = []
    for archive in archives:
        rows.append(
            {
                "timestamp_utc": now,
                "mode": "manual",
                "status": "found",
                "source_url": None,
                "archive_file": archive.name,
                "player": None,
                "match_id": None,
                "bytes": archive.stat().st_size,
                "error": None,
            }
        )

    if not rows:
        LOGGER.warning("No files found in %s", config.directories.demos_raw)
    else:
        LOGGER.info("Found %d local archive files.", len(rows))
    return pd.DataFrame(rows, columns=MANIFEST_COLUMNS)


def run_urls_mode(
    config: AppConfig,
    source_file_override: Path | None,
) -> pd.DataFrame:
    sources = _resolve_sources(config=config, source_file_override=source_file_override)
    if not sources:
        LOGGER.warning("No URL sources found; nothing to download.")
        return pd.DataFrame(columns=MANIFEST_COLUMNS)

    LOGGER.info("Resolved %d source URLs.", len(sources))

    rows: list[dict[str, Any]] = []
    for source in tqdm(sources, desc="Downloading demos"):
        archive_name = _build_archive_name(source)
        output_path = config.directories.demos_raw / archive_name

        if output_path.exists() and not config.download.overwrite:
            LOGGER.info("Skipping existing file %s", output_path.name)
            rows.append(
                {
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                    "mode": "urls",
                    "status": "skipped_exists",
                    "source_url": source.url,
                    "archive_file": output_path.name,
                    "player": source.player,
                    "match_id": source.match_id,
                    "bytes": output_path.stat().st_size,
                    "error": None,
                }
            )
            continue

        status, bytes_written, error = _download_single(
            source=source,
            output_path=output_path,
            timeout_seconds=config.download.timeout_seconds,
            chunk_size_bytes=config.download.chunk_size_bytes,
            max_retries=config.download.max_retries,
            user_agent=config.download.user_agent,
        )
        rows.append(
            {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "mode": "urls",
                "status": status,
                "source_url": source.url,
                "archive_file": output_path.name,
                "player": source.player,
                "match_id": source.match_id,
                "bytes": bytes_written,
                "error": error,
            }
        )
    return pd.DataFrame(rows, columns=MANIFEST_COLUMNS)


def main() -> None:
    args = parse_args()
    configure_logging(args.log_level)
    config = load_config(args.config)

    mode = args.mode
    if mode == "auto":
        sources = _resolve_sources(config=config, source_file_override=args.source_file)
        mode = "urls" if sources else "manual"

    if mode == "manual":
        manifest = run_manual_mode(config)
    else:
        manifest = run_urls_mode(config=config, source_file_override=args.source_file)

    manifest_path = config.directories.metadata / "download_manifest.parquet"
    manifest_csv_path = config.directories.metadata / "download_manifest.csv"
    if manifest.empty:
        LOGGER.warning("Download manifest is empty.")
    write_parquet(manifest, manifest_path)
    manifest.to_csv(manifest_csv_path, index=False)
    LOGGER.info("Saved download manifest: %s", manifest_path)
    LOGGER.info("Saved download manifest CSV: %s", manifest_csv_path)


if __name__ == "__main__":
    main()
