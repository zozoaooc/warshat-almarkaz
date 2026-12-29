# Build Warshat AlMarkaz on Windows: tests -> PyInstaller -> Inno Setup -> SHA-256
# Usage:  powershell -ExecutionPolicy Bypass -File build\build_windows.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Version = (Select-String -Path "app\__init__.py" -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Building Warshat AlMarkaz $Version"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3 -m venv .venv
}
$Py = ".venv\Scripts\python.exe"
& $Py -m pip install --upgrade pip
& $Py -m pip install PySide6 pyinstaller

Write-Host "Running tests..."
& $Py tests\test_cycles.py
if ($LASTEXITCODE -ne 0) { throw "Cycle tests failed" }
$env:QT_QPA_PLATFORM = "offscreen"
& $Py tests\test_ui_smoke.py
if ($LASTEXITCODE -ne 0) { throw "UI smoke tests failed" }

Write-Host "Packaging with PyInstaller..."
& $Py -m PyInstaller --noconfirm --clean --windowed --name WarshatAlMarkaz `
    --icon build\icon.ico --distpath dist --workpath build\pyi-work run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$Iscc = @(
    "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    throw "Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php then re-run."
}
Write-Host "Building installer with Inno Setup..."
& $Iscc "/DAppVersion=$Version" build\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

$Setup = "dist\WarshatAlMarkaz-Setup-$Version.exe"
$Hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower()
"$Hash  WarshatAlMarkaz-Setup-$Version.exe" | Set-Content "$Setup.sha256" -Encoding ascii
Write-Host "Done: $Setup"
Write-Host "SHA-256: $Hash"
