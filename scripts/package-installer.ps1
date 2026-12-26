# Package GCP Credit Monitor Windows installer (Inno Setup 6)
# Reads version from version.py, builds dist\GCP-Credit-Monitor.exe (unless -SkipExeBuild),
# compiles installer\GCPCreditMonitor.iss into dist\GCP-Credit-Monitor-vX.Y.Z-setup.exe,
# audits packed contents, and prints SHA-256 checksums.
param(
    [string]$LogDir = "",
    [switch]$SkipExeBuild
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

if ($LogDir) {
    if (-not (Test-Path $LogDir)) {
        New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    }
}

# 1. Read __version__ strictly from version.py
$version = python -c "import ast, pathlib; tree = ast.parse(pathlib.Path('version.py').read_text(encoding='utf-8')); print(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__version__' for t in n.targets)))"
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($version)) {
    throw "Failed to read __version__ from version.py"
}
$version = $version.Trim()
Write-Output "VERSION: $version"

# 2. Build fresh standalone executable
$exePath = Join-Path $repoRoot "dist\GCP-Credit-Monitor.exe"
if (-not $SkipExeBuild) {
    $buildScript = Join-Path $repoRoot "build_exe.ps1"
    if ($LogDir) {
        $pyiLog = Join-Path $LogDir "pyinstaller_build.log"
        & $buildScript -LogFile $pyiLog
    } else {
        & $buildScript
    }
} else {
    Write-Output "SKIP_EXE_BUILD: reusing $exePath"
}

if (-not (Test-Path $exePath)) {
    throw "Executable not found: $exePath"
}

# 3. Audit PyInstaller TOC for accidental secrets / user data
$tocPath = Join-Path $repoRoot "build\GCP-Credit-Monitor\EXE-00.toc"
if (Test-Path $tocPath) {
    $auditOutput = python -c @'
import pathlib, sys
toc_path = pathlib.Path(sys.argv[1])
text = toc_path.read_text(encoding='utf-8')
bad = []
for line in text.splitlines():
    s = line.strip()
    if not (s.startswith('(') and ',' in s):
        continue
    low = s.lower()
    if any(k in low for k in ('config.json', 'gen-lang-client', 'ui/fonts', 'ui\\fonts', 'service-account', 'service_account')):
        if 'config.example.json' not in low:
            bad.append(s)
    elif 'data' in low.split(',')[-2:] and ('.csv' in low or '.log' in low):
        bad.append(s)
print('TOC_BAD_COUNT=' + str(len(bad)))
for item in bad[:20]:
    print('TOC_BAD: ' + item)
sys.exit(1 if bad else 0)
'@ $tocPath
    $auditRc = $LASTEXITCODE
    Write-Output $auditOutput
    if ($auditRc -ne 0) {
        throw "PyInstaller TOC audit failed! Forbidden file detected."
    }
} else {
    Write-Output "TOC_AUDIT: skipped ($tocPath not found)"
}

# 4. Locate Inno Setup 6 ISCC.exe
$isccCandidates = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) }

$isccPath = $isccCandidates | Select-Object -First 1
if (-not $isccPath) {
    throw "Inno Setup 6 ISCC.exe not found. Please install Inno Setup 6 first."
}
Write-Output "ISCC: $isccPath"

# 5. Compile Inno Setup script
$issPath = Join-Path $repoRoot "installer\GCPCreditMonitor.iss"
if (-not (Test-Path $issPath)) {
    throw "Installer script not found: $issPath"
}

$cleanupLog = $false
if ($LogDir) {
    $isccLog = Join-Path $LogDir "iscc_build.log"
} else {
    $isccLog = Join-Path $env:TEMP ("gcp_iscc_" + [guid]::NewGuid().ToString("N") + ".log")
    $cleanupLog = $true
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $isccPath "/DMyAppVersion=$version" $issPath 2>&1 | Out-File -FilePath $isccLog -Encoding utf8
    $isccRc = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $prevEap
}

if ($isccRc -ne 0) {
    if (Test-Path $isccLog) {
        Get-Content $isccLog -Tail 40
    }
    throw "ISCC compile failed (exit code $isccRc)"
}

# 6. List exact packed files from ISCC output and guard against private files
$compressedFiles = @()
if (Test-Path $isccLog) {
    $compressedFiles = Get-Content $isccLog -Encoding utf8 | Where-Object { $_ -match '^\s*Compressing:' } | ForEach-Object { $_.Trim() }
}

if ($cleanupLog -and (Test-Path $isccLog)) {
    Remove-Item $isccLog -Force -ErrorAction SilentlyContinue
}

Write-Output "PACKED_FILES:"
$badPacked = @()
foreach ($entry in $compressedFiles) {
    Write-Output "  $entry"
    $low = $entry.ToLower()
    if ($low -match 'config\.json|gen-lang-client|\.csv(\s|$)|\.log(\s|$)|service[_-]account') {
        $badPacked += $entry
    }
}
if ($badPacked.Count -gt 0) {
    throw "Forbidden file(s) packed into installer: $($badPacked -join '; ')"
}

# 7. Output summary & SHA-256 checksums
$setupPath = Join-Path $repoRoot "dist\GCP-Credit-Monitor-v$version-setup.exe"
if (-not (Test-Path $setupPath)) {
    throw "Expected setup executable not found: $setupPath"
}

$exeSizeMb = [math]::Round((Get-Item $exePath).Length / 1MB, 2)
$exeHash = (Get-FileHash -Path $exePath -Algorithm SHA256).Hash.ToLower()

$setupSizeMb = [math]::Round((Get-Item $setupPath).Length / 1MB, 2)
$setupHash = (Get-FileHash -Path $setupPath -Algorithm SHA256).Hash.ToLower()

Write-Output "EXE_PATH: $exePath"
Write-Output "EXE_SIZE_MB: $exeSizeMb"
Write-Output "EXE_SHA256: $exeHash"
Write-Output "SETUP_PATH: $setupPath"
Write-Output "SETUP_SIZE_MB: $setupSizeMb"
Write-Output "SETUP_SHA256: $setupHash"
