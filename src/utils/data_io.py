from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd

SUPPORTED_ARCHIVE_SUFFIXES = {".dem", ".gz", ".zip"}


def normalize_filename(name: str, fallback: str = "demo.dem.gz") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    if not cleaned:
        return fallback
    return cleaned


def filename_from_url(url: str, default_ext: str = ".dem.gz") -> str:
    parsed = urlparse(url)
    basename = Path(parsed.path).name
    if basename:
        return normalize_filename(basename)

    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    return f"demo_{digest}{default_ext}"


def read_records_file(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".csv":
        frame = pd.read_csv(path)
        return frame.where(frame.notna(), None).to_dict(orient="records")

    if suffix == ".json":
        with path.open("r", encoding="utf-8") as fp:
            payload = json.load(fp)
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        if isinstance(payload, dict):
            entries = payload.get("items", payload.get("records", []))
            if isinstance(entries, list):
                return [row for row in entries if isinstance(row, dict)]
        raise ValueError(f"Unsupported JSON structure in {path}")

    raise ValueError(f"Unsupported file type: {path.suffix}. Use CSV or JSON.")


def list_archives(directory: Path) -> list[Path]:
    files: list[Path] = []
    for path in directory.iterdir():
        if not path.is_file():
            continue
        suffixes = [suffix.lower() for suffix in path.suffixes]
        if not suffixes:
            continue
        if suffixes[-1] == ".zip":
            files.append(path)
        elif suffixes[-1] == ".dem":
            files.append(path)
        elif suffixes[-1] == ".gz" and len(suffixes) >= 2 and suffixes[-2] == ".dem":
            files.append(path)
    return sorted(files)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, engine="pyarrow")


def read_parquet_if_exists(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_parquet(path)

