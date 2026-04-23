from __future__ import annotations

import argparse
import gzip
import logging
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from tqdm import tqdm

from config import load_config
from utils.data_io import list_archives, write_parquet
from utils.logging_utils import configure_logging

LOGGER = logging.getLogger("extract_archives")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract CS2 demo archives to .dem.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Path to JSON config file.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite already extracted demos.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser.parse_args()


def _with_suffix_counter(output_dir: Path, filename: str, overwrite: bool) -> Path:
    path = output_dir / filename
    if overwrite:
        return path
    if path.exists():
        return path
    return path


def _extract_dem_gz(
    source_path: Path, output_dir: Path, overwrite: bool
) -> tuple[str, Path, str | None]:
    output_name = source_path.name[:-3]  # remove .gz
    output_path = _with_suffix_counter(output_dir, output_name, overwrite)

    if output_path.exists() and not overwrite:
        return ("skipped_exists", output_path, None)

    with gzip.open(source_path, "rb") as src, output_path.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    return ("extracted", output_path, None)


def _copy_dem(
    source_path: Path, output_dir: Path, overwrite: bool
) -> tuple[str, Path, str | None]:
    output_path = _with_suffix_counter(output_dir, source_path.name, overwrite)
    if output_path.exists() and not overwrite:
        return ("skipped_exists", output_path, None)
    shutil.copy2(source_path, output_path)
    return ("copied", output_path, None)


def _extract_from_zip(
    archive_path: Path, output_dir: Path, overwrite: bool
) -> list[tuple[str, Path | None, str | None, str | None]]:
    rows: list[tuple[str, Path | None, str | None, str | None]] = []
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            member_name = Path(info.filename).name
            if member_name.lower().endswith(".dem"):
                output_path = _with_suffix_counter(output_dir, member_name, overwrite)
                if output_path.exists() and not overwrite:
                    rows.append(("skipped_exists", output_path, info.filename, None))
                    continue
                with zf.open(info, "r") as src, output_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                rows.append(("extracted", output_path, info.filename, None))
                continue

            if member_name.lower().endswith(".dem.gz"):
                dem_name = member_name[:-3]
                output_path = _with_suffix_counter(output_dir, dem_name, overwrite)
                if output_path.exists() and not overwrite:
                    rows.append(("skipped_exists", output_path, info.filename, None))
                    continue
                with zf.open(info, "r") as src:
                    with gzip.GzipFile(fileobj=src) as gz_src, output_path.open(
                        "wb"
                    ) as dst:
                        shutil.copyfileobj(gz_src, dst)
                rows.append(("extracted", output_path, info.filename, None))
                continue

    if not rows:
        rows.append(("skipped_no_dem_members", None, None, None))
    return rows


def main() -> None:
    args = parse_args()
    configure_logging(args.log_level)
    config = load_config(args.config)
    overwrite = bool(args.overwrite or config.download.overwrite)

    archives = list_archives(config.directories.demos_raw)
    if not archives:
        LOGGER.warning("No archives found in %s", config.directories.demos_raw)
        return

    LOGGER.info("Found %d archive files to process.", len(archives))

    manifest_rows: list[dict[str, Any]] = []
    for archive in tqdm(archives, desc="Extracting archives"):
        suffixes = [suffix.lower() for suffix in archive.suffixes]
        now = datetime.now(UTC).isoformat()

        try:
            if suffixes[-1] == ".dem":
                status, output_path, error = _copy_dem(
                    source_path=archive,
                    output_dir=config.directories.demos_extracted,
                    overwrite=overwrite,
                )
                manifest_rows.append(
                    {
                        "timestamp_utc": now,
                        "source_archive": archive.name,
                        "zip_member": None,
                        "demo_file": output_path.name,
                        "status": status,
                        "error": error,
                    }
                )
                continue

            if suffixes[-1] == ".gz" and len(suffixes) >= 2 and suffixes[-2] == ".dem":
                status, output_path, error = _extract_dem_gz(
                    source_path=archive,
                    output_dir=config.directories.demos_extracted,
                    overwrite=overwrite,
                )
                manifest_rows.append(
                    {
                        "timestamp_utc": now,
                        "source_archive": archive.name,
                        "zip_member": None,
                        "demo_file": output_path.name,
                        "status": status,
                        "error": error,
                    }
                )
                continue

            if suffixes[-1] == ".zip":
                zip_rows = _extract_from_zip(
                    archive_path=archive,
                    output_dir=config.directories.demos_extracted,
                    overwrite=overwrite,
                )
                for status, output_path, zip_member, error in zip_rows:
                    manifest_rows.append(
                        {
                            "timestamp_utc": now,
                            "source_archive": archive.name,
                            "zip_member": zip_member,
                            "demo_file": output_path.name if output_path else None,
                            "status": status,
                            "error": error,
                        }
                    )
                continue

            manifest_rows.append(
                {
                    "timestamp_utc": now,
                    "source_archive": archive.name,
                    "zip_member": None,
                    "demo_file": None,
                    "status": "skipped_unsupported",
                    "error": f"Unsupported suffixes: {suffixes}",
                }
            )
        except Exception as err:
            LOGGER.exception("Failed to extract %s", archive)
            manifest_rows.append(
                {
                    "timestamp_utc": now,
                    "source_archive": archive.name,
                    "zip_member": None,
                    "demo_file": None,
                    "status": "error",
                    "error": str(err),
                }
            )

    manifest = pd.DataFrame(manifest_rows)
    manifest_path = config.directories.metadata / "extract_manifest.parquet"
    manifest_csv_path = config.directories.metadata / "extract_manifest.csv"
    write_parquet(manifest, manifest_path)
    manifest.to_csv(manifest_csv_path, index=False)

    extracted_count = int(
        manifest["status"].isin(["extracted", "copied"]).sum()
    ) if not manifest.empty else 0
    LOGGER.info("Extraction completed. New demos: %d", extracted_count)
    LOGGER.info("Saved extract manifest: %s", manifest_path)


if __name__ == "__main__":
    main()
