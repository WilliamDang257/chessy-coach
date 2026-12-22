# Đóng gói ChessCoach: dist\ChessCoach\ChessCoach.exe (PyInstaller --onedir) rồi trình cài
# dist\ChessCoach-Setup-<phiên bản>.exe (Inno Setup 6, nếu có trên máy).
# Chạy từ thư mục gốc repo: powershell -ExecutionPolicy Bypass -File packaging\build.ps1
param([switch]$NoInstaller)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'

$version = (& $py -c 'import backend; print(backend.__version__)').Trim()
if ($LASTEXITCODE -ne 0) { throw 'Không đọc được phiên bản (backend/__init__.py)' }
Write-Host "ChessCoach $version"

if (-not (Test-Path 'assets\stockfish\stockfish.exe')) {
    & $py -m tools.fetch_assets
    if ($LASTEXITCODE -ne 0) { throw 'Không tải được Stockfish' }
}
if (-not (Test-Path 'assets\benchmarks.sqlite')) {
    Write-Warning 'Thiếu assets\benchmarks.sqlite: bản cài sẽ không có bảng mức chuẩn'
}

Push-Location frontend
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'npm run build lỗi' }
} finally { Pop-Location }

# Giấy phép thư viện bên thứ ba: nằm trong backend\ui để app phục vụ ở /THIRD_PARTY_NOTICES.txt.
& $py -m tools.third_party_notices backend\ui\THIRD_PARTY_NOTICES.txt
if ($LASTEXITCODE -ne 0) { throw 'Không tạo được THIRD_PARTY_NOTICES.txt' }

& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\chesscoach.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller lỗi' }
Copy-Item LICENSE, backend\ui\THIRD_PARTY_NOTICES.txt dist\ChessCoach\
Write-Host "Xong: $(Join-Path $root 'dist\ChessCoach\ChessCoach.exe')"

if ($NoInstaller) { return }
$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Warning 'Không thấy Inno Setup 6 (winget install JRSoftware.InnoSetup): bỏ qua bước tạo trình cài'
    return
}
& $iscc /Qp "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup lỗi' }
Write-Host "Trình cài: $(Join-Path $root "dist\ChessCoach-Setup-$version.exe")"
