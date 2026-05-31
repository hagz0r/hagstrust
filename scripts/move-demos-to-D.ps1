# Move heavy demo/archive/upload directories from the repo root to D:\hagstrust\.
# Uses robocopy /MOVE (file is copied, verified, then deleted from source).
# Robocopy is resumable: re-running skips files already present at the
# destination with matching size+mtime. Safe to retry on interruption.

[CmdletBinding()]
param(
    [string]$RepoRoot = "C:\Users\hagz0r\Projects\hagstrust",
    [string]$DestRoot = "D:\hagstrust"
)

$ErrorActionPreference = "Stop"

# (source, destination) pairs. Order matters: smallest first to fail fast on
# bad config, biggest last so most of the wall-clock is spent on the heavy one.
$pairs = @(
    @{ src = "$RepoRoot\data\demos_raw";           dst = "$DestRoot\demos_raw" },
    @{ src = "$RepoRoot\data\demos_extracted";     dst = "$DestRoot\demos_extracted" },
    @{ src = "$RepoRoot\data\benchmark\demos2";    dst = "$DestRoot\benchmark\demos2" },
    @{ src = "$RepoRoot\data\uploads";             dst = "$DestRoot\uploads" },
    @{ src = "$RepoRoot\data\benchmark\archives";  dst = "$DestRoot\benchmark\archives" },
    @{ src = "$RepoRoot\data\benchmark\demos";     dst = "$DestRoot\benchmark\demos" }
)

# Create parent dirs on D:\.
foreach ($p in $pairs) {
    $parent = Split-Path $p.dst -Parent
    if (-not (Test-Path $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
}

$started = Get-Date
Write-Host "=== move-demos-to-D start $started ===" -ForegroundColor Cyan

foreach ($p in $pairs) {
    $src = $p.src
    $dst = $p.dst
    if (-not (Test-Path $src)) {
        Write-Host "SKIP (missing source): $src" -ForegroundColor Yellow
        continue
    }
    $srcSize = (Get-ChildItem $src -Recurse -File -ErrorAction SilentlyContinue |
        Measure-Object Length -Sum).Sum / 1GB
    Write-Host ""
    Write-Host ("--- {0,8:N2} GB :: {1} -> {2}" -f $srcSize, $src, $dst) -ForegroundColor Cyan

    # robocopy returns 0-7 for success (with different semantics), >=8 for errors.
    # /E recurse incl empty, /MOVE move (delete after copy), /R retries, /W wait,
    # /NFL no file list, /NDL no dir list, /NJH no job header, /NJS no job summary,
    # /NP no per-file progress, /R:3 /W:5 quick fail on locked files.
    & robocopy $src $dst /E /MOVE /R:3 /W:5 /NFL /NDL /NJH /NJS /NP
    $rc = $LASTEXITCODE
    if ($rc -ge 8) {
        Write-Host "FAILED robocopy exit=$rc on $src" -ForegroundColor Red
        exit $rc
    }
    Write-Host "OK robocopy exit=$rc"
}

$finished = Get-Date
$elapsed = ($finished - $started).TotalMinutes
Write-Host ""
Write-Host ("=== move-demos-to-D finished {0} ({1:N1} min) ===" -f $finished, $elapsed) -ForegroundColor Green

# Show what's left at the source paths (should be empty dirs ready for junction).
Write-Host ""
Write-Host "Source path residue (should be empty):"
foreach ($p in $pairs) {
    if (Test-Path $p.src) {
        $left = Get-ChildItem $p.src -Recurse -ErrorAction SilentlyContinue | Measure-Object | Select-Object -ExpandProperty Count
        "  $($p.src) -> $left entries remaining"
    } else {
        "  $($p.src) -> source dir removed by robocopy"
    }
}
