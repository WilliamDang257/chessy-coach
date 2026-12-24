# Phát hành bản mới lên GitHub Releases: tăng phiên bản, kiểm tra, build, commit + tag, đăng trình cài.
# App của người dùng thấy bản mới ở lần mở kế tiếp (backend/core/updates.py).
# Bản macOS: đăng Release xong, GitHub Actions (.github/workflows/release-macos.yml) tự build trên runner
# Mac và đính kèm ChessCoach-macOS-<phiên bản>.dmg vào cùng Release (~15-20 phút).
#
#   powershell -ExecutionPolicy Bypass -File packaging\release.ps1 -Version 0.2.0 -Notes "Sửa lỗi ..."
#   (-NotesFile CHANGES.md thay cho -Notes; -SkipTests để bỏ bước kiểm tra)
#
# Cần: GitHub CLI đã đăng nhập (gh auth login), Inno Setup 6, cây làm việc sạch trên nhánh main.
param(
    [Parameter(Mandatory)][string]$Version,
    [string]$Notes = '',
    [string]$NotesFile = '',
    [switch]$SkipTests
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'

if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Phiên bản phải dạng x.y.z, nhận '$Version'" }
$tag = "v$Version"
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw 'Thiếu GitHub CLI: winget install GitHub.cli rồi gh auth login' }
if ((git branch --show-current) -ne 'main') { throw 'Phát hành từ nhánh main' }
if (git status --porcelain) { throw 'Cây làm việc còn thay đổi chưa commit' }
if (git tag --list $tag) { throw "Tag $tag đã có" }

$current = (& $py -c 'import backend; print(backend.__version__)').Trim()
$parse = { param($v) [version]$v }
if ((& $parse $Version) -le (& $parse $current)) { throw "Phiên bản mới ($Version) phải lớn hơn bản hiện tại ($current)" }

if (-not $SkipTests) {
    & $py -m pytest backend\tests -q; if ($LASTEXITCODE -ne 0) { throw 'pytest lỗi' }
    & $py -m ruff check backend tools; if ($LASTEXITCODE -ne 0) { throw 'ruff lỗi' }
    & $py -m mypy backend; if ($LASTEXITCODE -ne 0) { throw 'mypy lỗi' }
    Push-Location frontend
    try {
        npx tsc -b; if ($LASTEXITCODE -ne 0) { throw 'tsc lỗi' }
        npx eslint src; if ($LASTEXITCODE -ne 0) { throw 'eslint lỗi' }
        npm test; if ($LASTEXITCODE -ne 0) { throw 'npm test lỗi' }
    } finally { Pop-Location }
}

$init = 'backend\__init__.py'
# Ghi UTF-8 không BOM (Set-Content -Encoding utf8 của PowerShell 5.1 thêm BOM).
$initPath = Join-Path $root $init
$text = [IO.File]::ReadAllText($initPath).TrimStart([char]0xFEFF) -replace '__version__ = "[^"]+"', "__version__ = `"$Version`""
[IO.File]::WriteAllText($initPath, $text, (New-Object Text.UTF8Encoding $false))

& (Join-Path $PSScriptRoot 'build.ps1')
$setup = "dist\ChessCoach-Setup-$Version.exe"
if (-not (Test-Path $setup)) { git checkout -- $init; throw "Không thấy $setup (Inno Setup đã cài chưa?)" }

git add $init
git commit -m "Phát hành $tag"
git tag -a $tag -m "ChessCoach $Version"
git push origin main $tag
if ($LASTEXITCODE -ne 0) { throw 'git push lỗi' }

# Mã nguồn tương ứng (GPL): GitHub tự đính kèm Source code (zip/tar.gz) của tag vào Release.
$ghArgs = @('release', 'create', $tag, $setup, '--title', "ChessCoach $Version")
if ($NotesFile) { $ghArgs += @('--notes-file', $NotesFile) }
elseif ($Notes) { $ghArgs += @('--notes', $Notes) }
else { $ghArgs += '--generate-notes' }
& gh @ghArgs
if ($LASTEXITCODE -ne 0) { throw 'gh release create lỗi' }
Write-Host "Đã phát hành $tag (Windows). Bản macOS đang build trên GitHub Actions: gh run list --workflow release-macos.yml"
