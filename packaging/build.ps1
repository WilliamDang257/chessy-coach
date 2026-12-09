# Đóng gói ChessCoach thành dist\ChessCoach\ChessCoach.exe (PyInstaller --onedir).
# Chạy từ thư mục gốc repo: powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path 'assets\stockfish\stockfish.exe')) {
    & $py -m tools.fetch_assets
    if ($LASTEXITCODE -ne 0) { throw 'Không tải được Stockfish' }
}

Push-Location frontend
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'npm run build lỗi' }
} finally { Pop-Location }

& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\chesscoach.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller lỗi' }
Write-Host "Xong: $(Join-Path $root 'dist\ChessCoach\ChessCoach.exe')"
