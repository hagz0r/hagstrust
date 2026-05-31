"""Retention cleanup for data/uploads/.

Walks data/uploads/<job_id>/ directories and deletes those whose
corresponding processing_jobs row is terminal (status 'done' or 'failed')
AND whose finished_at is older than --max-age-days (default 7).

Safety rules
------------
- Directories with no matching DB row are skipped (in-flight work).
- If Postgres is unreachable, the script logs a warning and exits 0.
- --dry-run prints candidates without touching the filesystem.
- --max-size-gb triggers size-based eviction of oldest terminal jobs
  regardless of age, until total is under the cap.
- data/ml/ is never touched.

Usage
-----
    python scripts/cleanup_uploads.py [--dry-run] [--max-age-days N] [--max-size-gb G]
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import psycopg

ROOT = Path(__file__).resolve().parents[1]
UPLOADS_DIR = ROOT / "data" / "uploads"

TERMINAL_STATUSES = frozenset({"done", "failed"})

log = logging.getLogger("cleanup_uploads")


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class JobInfo(NamedTuple):
    job_id: str
    status: str
    finished_at: datetime | None
    dir_size_bytes: int


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _get_db_url() -> str:
    return os.environ.get(
        "HAGSTRUST_DB_URL",
        "postgresql://hagstrust:hagstrust@localhost:5432/hagstrust",
    )


def _query_terminal_jobs(
    job_ids: list[str],
) -> dict[str, tuple[str, datetime | None]]:
    """Return {job_id: (status, finished_at)} for terminal jobs only."""
    if not job_ids:
        return {}
    url = _get_db_url()
    results: dict[str, tuple[str, datetime | None]] = {}
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, status, finished_at
                FROM processing_jobs
                WHERE id = ANY(%s)
                  AND status = ANY(%s)
                """,
                (job_ids, list(TERMINAL_STATUSES)),
            )
            for row in cur.fetchall():
                jid, status, finished_at = row
                results[jid] = (status, finished_at)
    return results


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _collect_upload_dirs() -> list[Path]:
    if not UPLOADS_DIR.exists():
        return []
    return [p for p in UPLOADS_DIR.iterdir() if p.is_dir()]


def _is_valid_uuid(s: str) -> bool:
    try:
        uuid.UUID(s)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def _build_candidates(
    dirs: list[Path],
    db_rows: dict[str, tuple[str, datetime | None]],
    cutoff: datetime,
) -> list[JobInfo]:
    """Return jobs that are terminal and finished before cutoff."""
    candidates: list[JobInfo] = []
    for d in dirs:
        row = db_rows.get(d.name)
        if row is None:
            log.debug("Skipping %s — no matching DB row", d.name)
            continue
        status, finished_at = row
        if finished_at is None:
            log.debug("Skipping %s — finished_at is NULL", d.name)
            continue
        if finished_at.tzinfo is None:
            finished_at = finished_at.replace(tzinfo=timezone.utc)
        if finished_at < cutoff:
            candidates.append(
                JobInfo(
                    job_id=d.name,
                    status=status,
                    finished_at=finished_at,
                    dir_size_bytes=_dir_size(d),
                )
            )
    return candidates


def _delete_jobs(
    candidates: list[JobInfo],
    dry_run: bool,
    uploads_dir: Path,
) -> tuple[int, int]:
    """Delete directories. Returns (count_deleted, bytes_freed)."""
    count = 0
    freed = 0
    for job in candidates:
        target = uploads_dir / job.job_id
        if dry_run:
            log.info(
                "[DRY-RUN] would delete %s (status=%s finished_at=%s size=%s B)",
                target,
                job.status,
                job.finished_at,
                job.dir_size_bytes,
            )
            count += 1
            freed += job.dir_size_bytes
        else:
            log.info(
                "Deleting %s (status=%s finished_at=%s size=%s B)",
                target,
                job.status,
                job.finished_at,
                job.dir_size_bytes,
            )
            try:
                shutil.rmtree(target)
                count += 1
                freed += job.dir_size_bytes
            except OSError as exc:
                log.warning("Could not delete %s (%s) — skipping.", target, exc)
    return count, freed


def _evict_for_cap(
    all_dirs: list[Path],
    db_rows: dict[str, tuple[str, datetime | None]],
    max_size_bytes: int,
    already_queued: set[str],
    dry_run: bool,
    uploads_dir: Path,
    already_freed_bytes: int = 0,
) -> tuple[int, int]:
    """Delete oldest terminal jobs until total size is under cap.

    ``already_freed_bytes`` accounts for space freed in the same run by the
    age-based pass so the cap check is not over-conservative.
    """
    total = sum(_dir_size(d) for d in all_dirs) - already_freed_bytes
    if total <= max_size_bytes:
        return 0, 0

    terminal: list[JobInfo] = []
    for d in all_dirs:
        if d.name in already_queued:
            continue
        row = db_rows.get(d.name)
        if row is None:
            continue
        status, finished_at = row
        if finished_at is None:
            continue
        if finished_at.tzinfo is None:
            finished_at = finished_at.replace(tzinfo=timezone.utc)
        terminal.append(
            JobInfo(
                job_id=d.name,
                status=status,
                finished_at=finished_at,
                dir_size_bytes=_dir_size(d),
            )
        )

    terminal.sort(key=lambda j: j.finished_at or datetime.min.replace(tzinfo=timezone.utc))

    count = 0
    freed = 0
    for job in terminal:
        if total <= max_size_bytes:
            break
        target = uploads_dir / job.job_id
        if dry_run:
            log.info(
                "[DRY-RUN] cap-evict %s (size=%s B, total=%s B)",
                target,
                job.dir_size_bytes,
                total,
            )
            total -= job.dir_size_bytes
            count += 1
            freed += job.dir_size_bytes
        else:
            log.info(
                "Cap-evict %s (size=%s B, total=%s B)",
                target,
                job.dir_size_bytes,
                total,
            )
            try:
                shutil.rmtree(target)
                total -= job.dir_size_bytes
                count += 1
                freed += job.dir_size_bytes
            except OSError as exc:
                log.warning("Could not delete %s (%s) — skipping.", target, exc)
    return count, freed


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Delete terminal data/uploads/<job_id>/ directories past their TTL."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be deleted without making any changes.",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=7,
        metavar="N",
        help="Delete terminal jobs older than N days (default: 7).",
    )
    parser.add_argument(
        "--max-size-gb",
        type=float,
        default=None,
        metavar="G",
        help="If uploads/ exceeds G GB, evict oldest terminal jobs until under cap.",
    )
    parser.add_argument(
        "--uploads-dir",
        type=Path,
        default=UPLOADS_DIR,
        help=f"Override uploads directory (default: {UPLOADS_DIR}).",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    uploads_dir: Path = args.uploads_dir

    if not uploads_dir.exists():
        log.info("Uploads directory %s does not exist — nothing to clean.", uploads_dir)
        _print_summary(0, 0, 0, args.dry_run)
        return 0

    all_dirs = [p for p in uploads_dir.iterdir() if p.is_dir()]
    uuid_dirs = [d for d in all_dirs if _is_valid_uuid(d.name)]
    non_uuid = len(all_dirs) - len(uuid_dirs)
    if non_uuid:
        log.debug("Skipping %d non-UUID directories", non_uuid)

    if not uuid_dirs:
        log.info("No UUID-named job directories found under %s.", uploads_dir)
        _print_summary(0, 0, 0, args.dry_run)
        return 0

    job_ids = [d.name for d in uuid_dirs]
    try:
        db_rows = _query_terminal_jobs(job_ids)
    except Exception as exc:
        log.warning("Postgres unreachable (%s) — skipping cleanup.", exc)
        return 0

    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=args.max_age_days)
    age_candidates = _build_candidates(uuid_dirs, db_rows, cutoff)

    count, freed = _delete_jobs(age_candidates, dry_run=args.dry_run, uploads_dir=uploads_dir)
    queued = {j.job_id for j in age_candidates}

    cap_count = 0
    cap_freed = 0
    if args.max_size_gb is not None:
        max_bytes = int(args.max_size_gb * 1024 ** 3)
        cap_count, cap_freed = _evict_for_cap(
            uuid_dirs,
            db_rows,
            max_bytes,
            queued,
            dry_run=args.dry_run,
            uploads_dir=uploads_dir,
            already_freed_bytes=freed,
        )

    _print_summary(count + cap_count, freed + cap_freed, len(uuid_dirs), args.dry_run)
    return 0


def _print_summary(deleted: int, freed_bytes: int, total_dirs: int, dry_run: bool) -> None:
    prefix = "[DRY-RUN] " if dry_run else ""
    freed_mb = freed_bytes / (1024 ** 2)
    log.info(
        "%sCleanup complete: %d/%d directories %s, %.1f MB freed.",
        prefix,
        deleted,
        total_dirs,
        "would be deleted" if dry_run else "deleted",
        freed_mb,
    )


if __name__ == "__main__":
    sys.exit(main())
