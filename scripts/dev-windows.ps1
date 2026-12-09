$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$expectedExe = [System.IO.Path]::GetFullPath(
    (Join-Path $repoRoot "apps/windows/src-tauri/target/debug/windows.exe")
)

# Cargo cannot replace a running Windows executable. Only target the exact
# Dwani debug binary from this checkout; never stop unrelated windows.exe apps.
$lockedProcesses = @(
    Get-CimInstance Win32_Process -Filter "Name = 'windows.exe'" |
        Where-Object {
            $_.ExecutablePath -and
            [System.IO.Path]::GetFullPath($_.ExecutablePath) -ieq $expectedExe
        }
)

if ($lockedProcesses.Count -gt 0) {
    Write-Host "A previous Dwani development instance is locking the debug executable:" -ForegroundColor Yellow
    $lockedProcesses | ForEach-Object {
        Write-Host ("  PID {0}  {1}" -f $_.ProcessId, $_.ExecutablePath)
    }
    $answer = Read-Host "Close only these Dwani development processes and continue? [y/N]"
    if ($answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Cancelled. No processes were stopped."
        exit 2
    }

    foreach ($processInfo in $lockedProcesses) {
        Stop-Process -Id ([int]$processInfo.ProcessId) -Force
    }
    Start-Sleep -Milliseconds 700
}

Push-Location (Join-Path $repoRoot "apps/windows")
try {
    & pnpm tauri dev
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
