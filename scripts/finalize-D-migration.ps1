# Wait for the move-demos-to-D.ps1 background process to exit, then create
# the directory junctions and run a smoke test. Designed to fire as a
# follow-up to the long-running move so the whole D:\ migration completes
# without manual polling.

[CmdletBinding()]
param(
    [int]$MovePid = 757492,
    [string]$RepoRoot = "C:\Users\hagz0r\Projects\hagstrust"
)

$ErrorActionPreference = "Stop"
$log = "$RepoRoot\data\benchmark\finalize-D.log"
function Log($msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$ts  $msg" | Tee-Object -FilePath $log -Append | Out-Null
    Write-Host "$ts  $msg"
}

Log "=== finalize-D-migration start ==="
Log "Waiting for move PID $MovePid to exit..."

# Wait-Process throws if PID is already gone — handle that.
try {
    Wait-Process -Id $MovePid -ErrorAction Stop
    Log "Move process exited."
} catch {
    Log "Move process already exited (or never existed): $($_.Exception.Message)"
}

# Confirm move was clean: source benchmark dir should be near-empty besides
# the files we kept (CSV, JSON, HTML, log).
$leftBytes = (Get-ChildItem "$RepoRoot\data\benchmark" -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch "\\(archives|demos|demos2)\\" } |
    Measure-Object Length -Sum).Sum
$leftBenchmark = if ($leftBytes) { $leftBytes / 1MB } else { 0 }
Log ("Residual on C: data\benchmark (excluding moved subdirs) = {0:N1} MB" -f $leftBenchmark)

# Run link script.
Log "Creating junctions..."
try {
    & "$RepoRoot\scripts\link-demos-to-D.ps1" -RepoRoot $RepoRoot -DestRoot "D:\hagstrust" 2>&1 |
        Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) {
        Log "FAILED: link-demos-to-D.ps1 exit=$LASTEXITCODE"
        exit $LASTEXITCODE
    }
    Log "Junctions created."
} catch {
    Log "FAILED creating junctions: $($_.Exception.Message)"
    exit 1
}

# Smoke test 1: list a demo via the old path, confirm it resolves to D:\.
Log ""
Log "=== smoke tests ==="
$sample = Get-ChildItem "$RepoRoot\data\benchmark\demos\*.dem" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($sample) {
    $sizeMB = $sample.Length / 1MB
    Log ("Sample .dem via old path: {0} -> {1:N1} MB" -f $sample.FullName, $sizeMB)
    Log "  (junction transparent - pathlib sees the file directly)"
} else {
    Log "WARNING: no .dem found under data\benchmark\demos\ (expected 238 files)"
}

# Smoke test 2: confirm each junction points where expected.
$junctions = @(
    "$RepoRoot\data\demos_raw",
    "$RepoRoot\data\demos_extracted",
    "$RepoRoot\data\benchmark\demos2",
    "$RepoRoot\data\uploads",
    "$RepoRoot\data\benchmark\archives",
    "$RepoRoot\data\benchmark\demos"
)
foreach ($j in $junctions) {
    if (Test-Path $j) {
        $i = Get-Item $j -Force
        Log ("  {0} | LinkType={1} | Target={2}" -f $j, $i.LinkType, ($i.Target -join ", "))
    } else {
        Log "  $j  MISSING"
    }
}

# Smoke test 3: D:\ totals
$dTotal = (Get-ChildItem "D:\hagstrust" -Recurse -File -ErrorAction SilentlyContinue |
    Measure-Object Length -Sum).Sum / 1GB
Log ("D:\hagstrust total = {0:N2} GB" -f $dTotal)

Log ""
Log "=== finalize-D-migration finished ==="
