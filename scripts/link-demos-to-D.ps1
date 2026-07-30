# Create directory junctions at the original repo paths that point at D:\hagstrust\*.
# Run this AFTER move-demos-to-D.ps1 has finished (sources must be empty/missing).
#
# Junctions are transparent to Python pathlib, robocopy, and most Windows tools.
# Removable later with: Remove-Item <junction-path> (does NOT touch target).

[CmdletBinding()]
param(
    [string]$RepoRoot = "C:\Users\hagz0r\Projects\hagstrust",
    [string]$DestRoot = "D:\hagstrust"
)

$ErrorActionPreference = "Stop"

$pairs = @(
    @{ link = "$RepoRoot\data\demos_raw";          target = "$DestRoot\demos_raw" },
    @{ link = "$RepoRoot\data\demos_extracted";    target = "$DestRoot\demos_extracted" },
    @{ link = "$RepoRoot\data\benchmark\demos2";   target = "$DestRoot\benchmark\demos2" },
    @{ link = "$RepoRoot\data\uploads";            target = "$DestRoot\uploads" },
    @{ link = "$RepoRoot\data\benchmark\archives"; target = "$DestRoot\benchmark\archives" },
    @{ link = "$RepoRoot\data\benchmark\demos";    target = "$DestRoot\benchmark\demos" }
)

foreach ($p in $pairs) {
    $link = $p.link
    $target = $p.target

    if (-not (Test-Path $target)) {
        Write-Host "SKIP (target missing): $target" -ForegroundColor Yellow
        continue
    }

    # If $link exists, it MUST be an empty leftover dir (robocopy /MOVE empties it)
    # OR an already-created junction (idempotent re-run). Otherwise bail.
    if (Test-Path $link) {
        $item = Get-Item $link -Force
        if ($item.LinkType -eq "Junction") {
            $existingTarget = $item.Target
            if ($existingTarget -eq $target -or $existingTarget -contains $target) {
                Write-Host "OK already linked: $link -> $target" -ForegroundColor DarkGray
                continue
            } else {
                Write-Host "ERROR: $link is a junction but points to $existingTarget, not $target" -ForegroundColor Red
                exit 1
            }
        }
        # Real directory: must be empty.
        $contents = Get-ChildItem $link -Force -ErrorAction SilentlyContinue
        if ($contents) {
            Write-Host "ERROR: $link is a non-empty real dir (not safe to replace with junction)" -ForegroundColor Red
            Write-Host "       contents: $($contents.Count) items"
            exit 1
        }
        Remove-Item $link -Force
    }

    # Parent must exist.
    $linkParent = Split-Path $link -Parent
    if (-not (Test-Path $linkParent)) {
        New-Item -ItemType Directory -Force -Path $linkParent | Out-Null
    }

    # /J = directory junction. No admin required, no dev mode needed.
    & cmd.exe /c mklink /J "$link" "$target" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED mklink /J $link $target (exit $LASTEXITCODE)" -ForegroundColor Red
        exit $LASTEXITCODE
    }
    Write-Host "LINK $link -> $target" -ForegroundColor Green
}

Write-Host ""
Write-Host "Verifying junctions..."
foreach ($p in $pairs) {
    if (Test-Path $p.link) {
        $item = Get-Item $p.link -Force
        "  {0}  type={1}  target={2}" -f $p.link, $item.LinkType, $item.Target
    } else {
        "  $($p.link)  MISSING"
    }
}
