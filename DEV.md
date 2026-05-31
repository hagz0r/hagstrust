# Developer Guide

## Retention Policy — `data/uploads/`

Upload directories (`data/uploads/<job_id>/`) accumulate `.dem` files as jobs are processed.
The cleanup script removes terminal jobs (status `done` or `failed`) once they are old enough.

### Defaults

| Flag | Default | Description |
|------|---------|-------------|
| `--max-age-days` | 7 | Delete terminal jobs whose `finished_at` is older than this many days |
| `--max-size-gb` | *(off)* | When set, evict oldest terminal jobs until `data/uploads/` is under this cap |
| `--dry-run` | *(off)* | Print what would be deleted — make no filesystem changes |

### How the decision is made

1. The script lists all UUID-named subdirectories of `data/uploads/`.
2. It queries `processing_jobs` for rows whose `id` matches a directory name **and** whose
   `status` is `done` or `failed`.  
   Directories with no matching DB row (e.g. still being written) are skipped entirely.
3. Among confirmed terminal jobs, those with `finished_at < now() - max_age_days` are queued
   for deletion.
4. If `--max-size-gb` is also given and the total upload directory size exceeds the cap *after*
   age-based deletions, the oldest remaining terminal jobs are removed first until under cap.
5. If Postgres is unreachable the script logs a warning and exits 0 — no files are touched.

`data/ml/` tensors are **never** touched by this script; they are keyed by `match_id` and
are intentionally cumulative.

### Manual run

```powershell
# Preview what would be deleted (no changes)
.venv\Scripts\python.exe scripts\cleanup_uploads.py --dry-run --max-age-days 7

# Actually delete, also cap total size at 20 GB
.venv\Scripts\python.exe scripts\cleanup_uploads.py --max-age-days 7 --max-size-gb 20
```

### Scheduled task (Windows)

```powershell
# Elevated PowerShell — registers a daily 03:00 task (idempotent)
.\deploy\host\install-cleanup-cron.ps1

# Override defaults at install time
.\deploy\host\install-cleanup-cron.ps1 -MaxAgeDays 14 -MaxSizeGb 50
```

The task is named `HagstrustCleanupUploads`. To remove it:

```powershell
Unregister-ScheduledTask -TaskName HagstrustCleanupUploads -Confirm:$false
```
