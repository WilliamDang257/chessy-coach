#!/usr/bin/env bash
# Đóng gói ChessCoach cho macOS: dist/ChessCoach.app (PyInstaller) rồi dist/ChessCoach-macOS-<phiên bản>.dmg.
# Chạy trên máy Mac (hoặc GitHub Actions, xem .github/workflows/release-macos.yml), từ thư mục gốc repo:
#   bash packaging/build_macos.sh
# Cần: Python 3.15 với `pip install -e ".[package]"`, Node.js + `npm ci` trong frontend/.
# Bản build theo kiến trúc của Python đang chạy (runner GitHub macos-15: Apple Silicon/arm64).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

version="$("$PY" -c 'import backend; print(backend.__version__)')"
echo "ChessCoach $version (macOS $(uname -m))"

if [[ ! -f assets/stockfish/stockfish ]]; then
  "$PY" -m tools.fetch_assets
fi
if [[ ! -f assets/benchmarks.sqlite ]]; then
  echo "::warning::Thiếu assets/benchmarks.sqlite: bản cài sẽ không có bảng mức chuẩn"
fi

(cd frontend && npm run build)

# Giấy phép thư viện bên thứ ba: nằm trong backend/ui để app phục vụ ở /THIRD_PARTY_NOTICES.txt.
"$PY" -m tools.third_party_notices backend/ui/THIRD_PARTY_NOTICES.txt

"$PY" -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/chesscoach.spec

app="dist/ChessCoach.app"
# Kiểm tra chữ ký ad-hoc của cả bundle (Stockfish, chesscoach-mcp, thư viện): thiếu thì ký lại.
if ! codesign --verify --deep --strict "$app" 2>/dev/null; then
  codesign --force --deep --sign - "$app"
  codesign --verify --deep --strict "$app"
fi
test -x "$app/Contents/MacOS/ChessCoach"
test -x "$app/Contents/MacOS/chesscoach-mcp"

# Ảnh đĩa: ChessCoach.app + lối tắt Applications để kéo thả, kèm giấy phép.
stage="build/dmg"
rm -rf "$stage"
mkdir -p "$stage"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"
cp LICENSE backend/ui/THIRD_PARTY_NOTICES.txt "$stage/"
dmg="dist/ChessCoach-macOS-$version.dmg"
rm -f "$dmg"
hdiutil create -volname "ChessCoach $version" -srcfolder "$stage" -fs HFS+ -format UDZO -ov "$dmg"
echo "Xong: $dmg"
