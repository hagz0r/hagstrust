"""Robust benchmark downloader.

Reads demo URLs from a CSV (output of `collect_hltv_demos.py`), pulls
each via curl_cffi with Chrome impersonation, extracts the .rar / .zip
into per-match .dem files, and tracks state per-demo so the whole thing
is restart-safe.

State machine per (demo_id, url):

  pending     -> nothing on disk yet
  downloading -> .partial file exists, may resume via Range
  downloaded  -> archive file exists at expected size, SHA256 recorded
  extracted   -> .dem files written to demos/
  done        -> verified end-to-end on this run
  failed      -> ran out of retries; manual inspection needed

The state file `data/benchmark/download_status.json` is the source of
truth. On restart we walk it, verify on-disk artifacts (file exists,
size matches, optional hash matches), and only re-do work that's
actually missing.

Each demo gets up to MAX_ATTEMPTS download attempts with exponential
backoff between failures. HLTV throttles aggregate bandwidth to about
1.5 MB/s, so a 100-demo run is roughly 15-20 hours of wall time and the
robustness here matters: any single mid-download TCP drop or
Cloudflare hiccup gets retried instead of poisoning the run.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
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

CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB
HEAD_TIMEOUT = 30
GET_TIMEOUT = 60 * 30  # 30 min per archive
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (0, 15, 60)  # delay before each attempt
STATE_VERSION = 2


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

_log_lock = threading.Lock()


def _log(line: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    msg = f"[{stamp}] {line}"
    print(msg, flush=True)
    with _log_lock:
        with LOG_PATH.open("a", encoding="utf-8") as fp:
            fp.write(msg + "\n")


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class ItemState:
    demo_id: str
    url: str
    stage: str = "pending"  # pending|downloading|downloaded|extracted|done|failed
    archive_filename: str | None = None
    expected_size: int | None = None
    sha256: str | None = None
    extracted: list[str] = field(default_factory=list)
    attempts: int = 0
    last_error: str | None = None
    elapsed_seconds: float | None = None


def _load_state() -> dict[str, ItemState]:
    if not STATUS_PATH.exists():
        return {}
    try:
        blob = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    except Exception:
        _log(f"warning: cannot parse {STATUS_PATH}; starting fresh")
        return {}
    if blob.get("version") != STATE_VERSION:
        # Older v1 schema kept a flat `results` list. We don't try to
        # migrate — operator can `mv download_status.json status.v1.json`
        # if they care about the old run.
        _log(
            f"state file is version {blob.get('version')!r}, expected "
            f"{STATE_VERSION}; ignoring and starting fresh"
        )
        return {}
    out: dict[str, ItemState] = {}
    for demo_id, raw in blob.get("items", {}).items():
        out[demo_id] = ItemState(**raw)
    return out


_state_lock = threading.Lock()


def _save_state(items: dict[str, ItemState]) -> None:
    payload = {
        "version": STATE_VERSION,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "items": {k: asdict(v) for k, v in items.items()},
    }
    with _state_lock:
        tmp = STATUS_PATH.with_suffix(STATUS_PATH.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(STATUS_PATH)


# ---------------------------------------------------------------------------
# Filename / hash helpers
# ---------------------------------------------------------------------------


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


def _sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Verification — can we skip this item?
# ---------------------------------------------------------------------------


def _archive_path(item: ItemState) -> Path | None:
    if item.archive_filename is None:
        return None
    return ARCHIVES_DIR / item.archive_filename


def _archive_is_valid(item: ItemState) -> bool:
    """A previously-recorded archive is still on disk and still matches."""
    path = _archive_path(item)
    if path is None or not path.exists():
        return False
    if item.expected_size is not None and path.stat().st_size != item.expected_size:
        return False
    if item.sha256:
        # Trust the hash for the strongest skip signal — only re-hash if
        # the file size matches what we already recorded.
        actual = _sha256_of_file(path)
        if actual != item.sha256:
            _log(
                f"  archive {path.name}: hash mismatch "
                f"(have {actual[:12]}.., want {item.sha256[:12]}..); re-downloading"
            )
            return False
    return True


def _extracted_is_valid(item: ItemState) -> bool:
    if not item.extracted:
        return False
    for name in item.extracted:
        if not (DEMOS_DIR / name).exists():
            return False
    return True


# ---------------------------------------------------------------------------
# HEAD pre-check (cheap)
# ---------------------------------------------------------------------------


def _head(session: Session, url: str) -> tuple[int | None, str | None]:
    """Return (expected_size, filename_hint) from a HEAD-ish probe.

    curl_cffi does support HEAD, but HLTV is happier with a GET that we
    close immediately after reading headers.
    """
    try:
        r = session.get(
            url,
            impersonate="chrome124",
            timeout=HEAD_TIMEOUT,
            stream=True,
            allow_redirects=True,
        )
    except Exception:
        return None, None
    try:
        size = r.headers.get("content-length")
        filename = _filename_from_response(r, url)
        return (int(size) if size and str(size).isdigit() else None, filename)
    finally:
        r.close()


# ---------------------------------------------------------------------------
# Download (with resume + atomic rename)
# ---------------------------------------------------------------------------


def _download_with_resume(
    url: str,
    target: Path,
    expected_size: int | None,
    log_prefix: str,
) -> int:
    """Download `url` to `target`, supporting Range-resume.

    Returns total bytes written on disk. Raises on unrecoverable error.
    """
    partial = target.with_suffix(target.suffix + ".partial")
    existing = partial.stat().st_size if partial.exists() else 0

    headers = {}
    if existing > 0:
        if expected_size is not None and existing >= expected_size:
            # Partial somehow already complete — promote and return.
            partial.replace(target)
            return existing
        headers["Range"] = f"bytes={existing}-"
        _log(f"{log_prefix} resuming at {existing / 1024 / 1024:.1f} MB")

    open_mode = "ab" if existing > 0 else "wb"

    with Session() as session:
        r = session.get(
            url,
            impersonate="chrome124",
            timeout=GET_TIMEOUT,
            stream=True,
            allow_redirects=True,
            headers=headers or None,
        )
        if r.status_code not in (200, 206):
            r.close()
            raise RuntimeError(f"HTTP {r.status_code}")
        # If we asked for Range but the server replied 200 (ignored the
        # range), the response body restarts from byte 0 — overwrite.
        if existing > 0 and r.status_code == 200:
            _log(f"{log_prefix} server ignored Range; restarting from 0")
            open_mode = "wb"
            existing = 0

        total_bytes = r.headers.get("content-length")
        already_known = int(total_bytes) + existing if total_bytes and str(total_bytes).isdigit() else None
        loaded = existing
        last_log = time.time()
        try:
            with partial.open(open_mode) as fp:
                for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    fp.write(chunk)
                    loaded += len(chunk)
                    now = time.time()
                    if now - last_log >= 30:
                        last_log = now
                        if already_known:
                            pct = loaded / already_known * 100
                            _log(
                                f"{log_prefix} {loaded / 1024 / 1024:.0f} MB / "
                                f"{already_known / 1024 / 1024:.0f} MB ({pct:.0f}%)"
                            )
                        else:
                            _log(
                                f"{log_prefix} {loaded / 1024 / 1024:.0f} MB downloaded"
                            )
        finally:
            r.close()

    partial.replace(target)
    return loaded


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------


def _extract(archive: Path) -> list[Path]:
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
            raise RuntimeError(f"7z not available — cannot extract {archive.name}")
        # First list the archive so we know which .dem entries we expect
        # in DEMOS_DIR. The "before/after diff" approach we used previously
        # falls apart on re-runs: 7z overwrites in-place and the file set
        # stays identical, leaving the diff empty.
        expected = _list_dem_entries(binary, archive)
        if not expected:
            raise RuntimeError(f"{archive.name} has no .dem entries")

        # Fast path: every expected entry already on disk → skip the
        # extract subprocess entirely.
        if all((DEMOS_DIR / name).exists() for name in expected):
            return [DEMOS_DIR / name for name in expected]

        proc = subprocess.run(
            [binary, "e", str(archive), f"-o{DEMOS_DIR}", "-y", "-bd"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"7z failed on {archive.name}: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        out = [DEMOS_DIR / name for name in expected]
        missing = [p for p in out if not p.exists()]
        if missing:
            raise RuntimeError(
                f"7z reported success but missing: {[p.name for p in missing]}"
            )
        return out
    raise RuntimeError(f"unknown archive suffix for {archive.name}")


def _list_dem_entries(binary: str, archive: Path) -> list[str]:
    """Return the .dem filenames inside `archive` according to `7z l`."""
    proc = subprocess.run(
        [binary, "l", "-slt", str(archive)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return []
    names: list[str] = []
    current: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("Path = "):
            current = {"path": line[len("Path = "):]}
        elif line.startswith("Folder = "):
            current["folder"] = line[len("Folder = "):].strip()
        elif line.strip() == "":
            path = current.get("path", "")
            folder = current.get("folder", "")
            if folder == "-" and path.lower().endswith(".dem"):
                names.append(Path(path).name)
            current = {}
    return names


# ---------------------------------------------------------------------------
# Per-item orchestration
# ---------------------------------------------------------------------------


def process_item(item: ItemState, idx: int, total: int, state: dict, save_now) -> ItemState:
    log_prefix = f"[{idx}/{total}] demo_id={item.demo_id}"

    # Fast path 1: we previously verified end-to-end.
    if item.stage == "done" and _archive_is_valid(item) and _extracted_is_valid(item):
        _log(f"{log_prefix} skip (already done; {len(item.extracted)} dem files)")
        return item

    # Fast path 2: archive on disk + valid hash, but extraction missing.
    if item.stage in ("downloaded", "extracted", "done"):
        if _archive_is_valid(item):
            try:
                extracted = _extract(_archive_path(item))
                item.extracted = [p.name for p in extracted]
                item.stage = "done"
                item.last_error = None
                save_now()
                _log(f"{log_prefix} re-extracted ({len(item.extracted)} dem files)")
                return item
            except Exception as err:
                _log(f"{log_prefix} extract failed: {err}")
                item.last_error = f"extract: {err}"
                # Fall through and try a fresh download.

    started = time.time()
    last_error: str | None = None
    for attempt in range(MAX_ATTEMPTS):
        if attempt > 0:
            delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
            _log(f"{log_prefix} retry {attempt + 1}/{MAX_ATTEMPTS} in {delay}s")
            time.sleep(delay)
        item.attempts = attempt + 1
        item.stage = "downloading"
        save_now()
        try:
            # HEAD probe so we know the expected size and the canonical
            # filename, then download with resume.
            with Session() as session:
                expected, filename_hint = _head(session, item.url)
            if filename_hint:
                item.archive_filename = filename_hint
            if expected is not None:
                item.expected_size = expected

            if item.archive_filename is None:
                raise RuntimeError("could not resolve archive filename")

            target = ARCHIVES_DIR / item.archive_filename
            # If the final archive is already on disk and matches size+hash,
            # skip the download body entirely.
            if _archive_is_valid(item):
                _log(f"{log_prefix} archive on disk matches; skipping download")
            else:
                # If size matches but no hash yet, trust size and compute.
                if (
                    target.exists()
                    and item.expected_size is not None
                    and target.stat().st_size == item.expected_size
                ):
                    item.sha256 = _sha256_of_file(target)
                else:
                    _log(
                        f"{log_prefix} downloading {item.archive_filename} "
                        f"({(item.expected_size or 0) / 1024 / 1024:.0f} MB)"
                    )
                    _download_with_resume(item.url, target, item.expected_size, log_prefix)
                    item.expected_size = target.stat().st_size
                    item.sha256 = _sha256_of_file(target)

            item.stage = "downloaded"
            save_now()

            extracted = _extract(target)
            item.extracted = [p.name for p in extracted]
            item.stage = "done"
            item.last_error = None
            item.elapsed_seconds = time.time() - started
            save_now()
            _log(
                f"{log_prefix} done elapsed={item.elapsed_seconds:.0f}s "
                f"extracted={len(item.extracted)}"
            )
            return item
        except Exception as err:
            last_error = f"{type(err).__name__}: {err}"
            _log(f"{log_prefix} attempt {attempt + 1} failed: {last_error}")
            item.last_error = last_error
            save_now()

    item.stage = "failed"
    item.elapsed_seconds = time.time() - started
    item.last_error = last_error
    save_now()
    _log(f"{log_prefix} GIVE UP after {MAX_ATTEMPTS} attempts: {last_error}")
    return item


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=BENCH / "demo_links.csv")
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=3,
        help="HLTV throttles aggregate bandwidth; 2-4 parallel is the sweet spot.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process at most N rows from the CSV (for smoke tests).",
    )
    parser.add_argument(
        "--force-redownload",
        action="store_true",
        help="Ignore the existing state file; re-download everything.",
    )
    args = parser.parse_args()

    ARCHIVES_DIR.mkdir(parents=True, exist_ok=True)
    DEMOS_DIR.mkdir(parents=True, exist_ok=True)
    BENCH.mkdir(parents=True, exist_ok=True)

    with args.input.open("r", encoding="utf-8") as fp:
        rows = list(csv.DictReader(fp))
    if args.limit is not None:
        rows = rows[: args.limit]

    state = {} if args.force_redownload else _load_state()
    # Seed any rows that aren't in state yet.
    for row in rows:
        if row["demo_id"] not in state:
            state[row["demo_id"]] = ItemState(
                demo_id=row["demo_id"], url=row["demo_url"]
            )

    total = len(rows)
    already_done = sum(
        1 for r in rows if state[r["demo_id"]].stage == "done"
        and _archive_is_valid(state[r["demo_id"]])
        and _extracted_is_valid(state[r["demo_id"]])
    )
    _log(
        f"=== run start: {total} archives, {args.max_parallel} parallel, "
        f"{already_done} already done (will skip) ==="
    )

    save_now = lambda: _save_state(state)  # noqa: E731 — closure on state

    with ThreadPoolExecutor(max_workers=args.max_parallel) as executor:
        futures = []
        for i, row in enumerate(rows):
            item = state[row["demo_id"]]
            futures.append(
                executor.submit(process_item, item, i + 1, total, state, save_now)
            )
        for fut in as_completed(futures):
            try:
                fut.result()
            except Exception as err:
                _log(f"  worker crashed: {err}")
            save_now()

    ok = sum(1 for r in rows if state[r["demo_id"]].stage == "done")
    failed = sum(1 for r in rows if state[r["demo_id"]].stage == "failed")
    extracted_total = sum(
        len(state[r["demo_id"]].extracted) for r in rows
    )
    _log(
        f"=== run finished: ok={ok} failed={failed} total={total}; "
        f"{extracted_total} .dem files in {DEMOS_DIR} ==="
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
