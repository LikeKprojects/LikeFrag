param(
    [switch]$SkipTests,
    [switch]$NoIcon
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$root = $PSScriptRoot

if (-not $SkipTests) {
    Write-Host "[1/3] tests" -ForegroundColor Cyan
    python -m unittest discover -s tests
    if ($LASTEXITCODE -ne 0) { throw "tests failed" }
}

if (-not $NoIcon) {
    Write-Host "[2/3] icon" -ForegroundColor Cyan
    python tools/make_icon.py
}

$work = Join-Path ([System.IO.Path]::GetTempPath()) "likefrag-pyinstaller"
if (Test-Path $work) { try { [System.IO.Directory]::Delete($work, $true) } catch { } }

Write-Host "[3/3] building LikeFrag.exe" -ForegroundColor Cyan
python -m PyInstaller --noconfirm --onefile --windowed `
    --name LikeFrag `
    --workpath $work --specpath $work `
    --icon "$root\likefrag\assets\likefrag.ico" `
    --add-data "$root\likefrag\assets;likefrag/assets" `
    --version-file "$root\build\version_info.txt" `
    --exclude-module numpy --exclude-module pandas --exclude-module matplotlib `
    --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 --exclude-module PySide6 `
    --exclude-module PIL --exclude-module scipy --exclude-module pytest `
    "$root\LikeFrag.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $root "dist/LikeFrag.exe"
if (-not (Test-Path $exe)) { throw "exe not found" }
$size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host "done: $exe ($size MB)" -ForegroundColor Green