# Tạo lối tắt ChessCoach trên Desktop trỏ tới bản build dist\ChessCoach\ChessCoach.exe.
# Chạy sau packaging\build.ps1: powershell -ExecutionPolicy Bypass -File packaging\shortcut.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root 'dist\ChessCoach\ChessCoach.exe'
if (-not (Test-Path $exe)) { throw "Chưa có $exe - hãy chạy packaging\build.ps1 trước" }

$desktop = [Environment]::GetFolderPath('Desktop')  # đúng cả khi Desktop nằm trong OneDrive
$link = Join-Path $desktop 'ChessCoach.lnk'
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($link)
$sc.TargetPath = $exe
$sc.WorkingDirectory = Split-Path -Parent $exe
$sc.IconLocation = "$exe,0"
$sc.Description = 'ChessCoach - huấn luyện viên cờ vua'
$sc.Save()
Write-Host "Đã tạo $link"
