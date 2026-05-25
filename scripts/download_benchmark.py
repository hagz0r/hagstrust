"""Standalone benchmark downloader: parallel curl_cffi downloads + extract.

Reads data/benchmark/demo_links.csv (produced by collect_hltv_demos.py),
downloads each archive to data/benchmark/archives/, then extracts every .dem
file inside to data/benchmark/demos/. .rar archives are delegated to 7z.

Designed to be run in the background while the rest of the pipeline work
continues; progress is appended to data/benchmark/download.log.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from curl_cffi.requests import Session

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "data" / "benchmark"
ARCHIVES_DIR = BENCH / "archives"
DEMOS_DIR = BENCH / "demos"
LOG_PATH = BENCH / "download.log"
STATUS_PATH = BENCH / "download_status.json"


def _log(line: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    msg = f"[{stamp}] {line}"
    print(msg, flush=True)
    with LOG_PATH.open("a", encoding="utf-8") as fp:
        fp.write(msg + "\n")


def _filename_from_response(response, fallback_url: str) -> str:
    disp = response.headers.get("content-disposition", "")
    if "filename=" in disp:
        token = disp.split("filename=", 1)[1].strip().strip('";')
        token = unquote(token)
        if token:
            return token
    final_url = str(getattr(response, "url", "") or fallback_url)
    name = Path(urlparse(final_url).path).name
    return name or "download.bin"


def download_one(idx: int, total: int, demo_id: str, url: str) -> dict:
    started = time.time()
    target_archive: Path | None = None
    with Session() as session:
        try:
            r = session.get(
                url,
                impersonate="chrome124",
                timeout=60 * 30,
                stream=True,
                allow_redirects=True,
            )
        except Exception as err:
            return {
                "demo_id": demo_id,
                "url": url,
                "status": "error",
                "error": f"connect: {err}",
                "elapsed_seconds": time.time() - started,
            }
        if r.status_code != 200:
            r.close()
            return {
                "demo_id": demo_id,
                "url": url,
                "status": "error",
                "error": f"http {r.status_code}",
                "elapsed_seconds": time.time() - started,
            }
        filename = _filename_from_response(r, url)
        target_archive = ARCHIVES_DIR / filename
        total_bytes = r.headers.get("content-length")
        total_bytes_int = int(total_bytes) if total_bytes and str(total_bytes).isdigit() else 0
        _log(
            f"[{idx}/{total}] start demo_id={demo_id} file={filename} "
            f"size={total_bytes_int / 1024 / 1024:.1f} MB"
        )
        loaded = 0
        last_log = time.time()
        try:
            with target_archive.open("wb") as fp:
                for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                    if not chunk:
                        continue
                    fp.write(chunk)
                    loaded += len(chunk)
                    now = time.time()
                    if now - last_log >= 30:
                        last_log = now
                        pct = (loaded / total_bytes_int * 100) if total_bytes_int else 0
                        _log(
                            f"[{idx}/{total}] {filename}: "
                            f"{loaded / 1024 / 1024:.0f} MB / "
                            f"{total_bytes_int / 1024 / 1024:.0f} MB ({pct:.0f}%)"
                        )
        except Exception as err:
            return {
                "demo_id": demo_id,
                "url": url,
                "status": "error",
                "error": f"stream: {err}",
                "elapsed_seconds": time.time() - started,
            }
        finally:
            r.close()

    extracted = _extract(target_archive)
    return {
        "demo_id": demo_id,
        "url": url,
        "archive": target_archive.name,
        "extracted": [p.name for p in extracted],
        "status": "ok",
        "elapsed_seconds": time.time() - started,
        "size_bytes": loaded,
    }


def _extract(archive: Path) -> list[Path]:
    """Pull every .dem out of a .rar / .zip / .gz / .dem archive into DEMOS_DIR."""
    suffix = archive.suffix.lower()
    if suffix == ".dem":
        target = DEMOS_DIR / archive.name
        if target != archive:
            shutil.copy2(archive, target)
        return [target]
    if suffix == ".zip":
        extracted = []
        with zipfile.ZipFile(archive, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.filename.lower().endswith(".dem"):
                    target = DEMOS_DIR / Path(info.filename).name
                    with zf.open(info) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted.append(target)
        return extracted
    if suffix == ".rar":
        binary = shutil.which("7z") or shutil.which("7z.exe")
        if not binary:
            _log(f"  7z not available — cannot extract {archive.name}")
            return []
        before = {p for p in DEMOS_DIR.iterdir() if p.suffix.lower() == ".dem"}
        proc = subprocess.run(
            [binary, "e", str(archive), f"-o{DEMOS_DIR}", "-y", "-bd"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            _log(f"  7z failed on {archive.name}: {proc.stderr.strip() or proc.stdout.strip()}")
            return []
        after = {p for p in DEMOS_DIR.iterdir() if p.suffix.lower() == ".dem"}
        return sorted(after - before)
    _log(f"  unknown archive suffix for {archive.name}")
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        default=BENCH / "demo_links.csv",
    )
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=3,
        help="How many archives to download in parallel.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process at most N rows from the CSV (for smoke tests).",
    )
    args = parser.parse_args()

    ARCHIVES_DIR.mkdir(parents=True, exist_ok=True)
    DEMOS_DIR.mkdir(parents=True, exist_ok=True)

    with args.input.open("r", encoding="utf-8") as fp:
        reader = csv.DictReader(fp)
        rows = list(reader)
    if args.limit is not None:
        rows = rows[: args.limit]

    total = len(rows)
    _log(f"=== starting benchmark download: {total} archives, {args.max_parallel} parallel ===")
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.max_parallel) as executor:
        futures = [
            executor.submit(download_one, i + 1, total, row["demo_id"], row["demo_url"])
            for i, row in enumerate(rows)
        ]
        for fut in as_completed(futures):
            try:
                result = fut.result()
            except Exception as err:
                _log(f"  worker crashed: {err}")
                continue
            results.append(result)
            status_word = result["status"]
            _log(
                f"  done demo_id={result['demo_id']} status={status_word} "
                f"elapsed={result['elapsed_seconds']:.0f}s "
                f"extracted={len(result.get('extracted', []))}"
            )
            with STATUS_PATH.open("w", encoding="utf-8") as fp:
                json.dump({"results": results}, fp, indent=2)

    ok = sum(1 for r in results if r["status"] == "ok")
    extracted_total = sum(len(r.get("extracted", [])) for r in results)
    _log(
        f"=== finished: {ok}/{total} archives ok, "
        f"{extracted_total} .dem files in {DEMOS_DIR} ==="
    )
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
