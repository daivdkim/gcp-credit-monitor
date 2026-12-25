# Build standalone Windows executable: dist\GCP-Credit-Monitor.exe
param(
    [string]$LogFile = ""
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PyInstaller..."
    python -m pip install pyinstaller
}

$argsList = @("--clean", "--noconfirm", "GCP-Credit-Monitor.spec")
if ($LogFile) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        python -m PyInstaller @argsList 2>&1 | Out-File -FilePath $LogFile -Encoding utf8
        $rc = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($rc -ne 0) {
        Get-Content $LogFile -Tail 40
        throw "PyInstaller build failed (exit code $rc)"
    }
} else {
    python -m PyInstaller @argsList
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed (exit code $LASTEXITCODE)"
    }
}

$exePath = Join-Path $PSScriptRoot "dist\GCP-Credit-Monitor.exe"
if (-not (Test-Path $exePath)) {
    throw "Expected executable not found: $exePath"
}

$sizeMb = [math]::Round((Get-Item $exePath).Length / 1MB, 2)
$hash = (Get-FileHash $exePath -Algorithm SHA256).Hash.ToLower()
Write-Output "BUILD_OK: $exePath"
Write-Output "SIZE_MB: $sizeMb"
Write-Output "SHA256: $hash"
