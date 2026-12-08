param(
    [ValidateSet("debug", "release")]
    [string]$Profile = "release"
)

$ErrorActionPreference = "Stop"
$appDir = Split-Path -Parent $PSScriptRoot
$tauriDir = Join-Path $appDir "src-tauri"
$manifest = Join-Path $tauriDir "Cargo.toml"

$cargoArgs = @("build", "--manifest-path", $manifest, "--bin", "dwani_indic_worker")
if ($Profile -eq "release") {
    $cargoArgs += "--release"
}

Write-Host "[prepare-indic-worker] Building dwani_indic_worker ($Profile)..."
& cargo @cargoArgs
if ($LASTEXITCODE -ne 0) {
    throw "cargo build failed with exit code $LASTEXITCODE"
}

$builtExe = Join-Path $tauriDir "target\$Profile\dwani_indic_worker.exe"
if (-not (Test-Path $builtExe)) {
    throw "Expected worker binary not found at $builtExe"
}
Write-Host "[prepare-indic-worker] Built $builtExe"
