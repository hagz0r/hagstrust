# Background-friendly Kaggle CSDS download.
# Reads the Kaggle API token from KAGGLE_KEY / KAGGLE_USERNAME env vars
# (passed in by the calling shell), so the credential never lands on disk
# in a file this repo can see.
#
# After the dataset arrives, the next steps are run by hand:
#   python scripts/csds_inspect.py D:\hagstrust\datasets\csds_2023-11-23
#   python scripts/csds_to_tensors.py --limit 5
#   python scripts/csds_to_tensors.py

[CmdletBinding()]
param(
    [string]$Dest = "D:\hagstrust\datasets\csds_2023-11-23"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

$kaggle = "C:\Users\hagz0r\Projects\hagstrust\.venv\Scripts\kaggle.exe"
Write-Host "=== CSDS download start $(Get-Date) ==="
Write-Host "  dataset: billpureskillgg/cs2-2023-11-23"
Write-Host "  dest:    $Dest"
Write-Host "  size:    ~50 GB compressed, --unzip auto-extracts"
Write-Host ""

& $kaggle datasets download "billpureskillgg/cs2-2023-11-23" -p $Dest --unzip --force

$ec = $LASTEXITCODE
Write-Host ""
Write-Host "=== CSDS download finished $(Get-Date)  exit=$ec ==="

# Quick size report
$total = (Get-ChildItem $Dest -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1GB
"  Final on disk: {0:N2} GB" -f $total
$files = (Get-ChildItem $Dest -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count
"  File count:    $files"
exit $ec
