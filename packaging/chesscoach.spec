# PyInstaller spec: bản --onedir, app cửa sổ. Chạy qua packaging/build.ps1 (Windows) hoặc
# packaging/build_macos.sh (macOS: thêm ChessCoach.app).
# Bố cục trong dist/ChessCoach/_internal giữ nguyên đường dẫn tương đối như trong repo
# (backend/…, assets/…), nên APP_ROOT trong backend/core/config.py trỏ đúng vào _internal
# (trong .app: Contents/Frameworks, PyInstaller nối symlink sang Contents/Resources).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
MACOS = sys.platform == "darwin"
ICON = str(ROOT / "packaging" / ("chesscoach.icns" if MACOS else "chesscoach.ico"))
sys.path.insert(0, str(ROOT))
from backend import __version__  # noqa: E402

datas = [
    (str(ROOT / "backend" / "ui"), "backend/ui"),
    (str(ROOT / "backend" / "db" / "migrations"), "backend/db/migrations"),
    (str(ROOT / "backend" / "db" / "store_migrations"), "backend/db/store_migrations"),
    (str(ROOT / "backend" / "core" / "default_config.toml"), "backend/core"),
    (str(ROOT / "backend" / "coach" / "rules"), "backend/coach/rules"),
    (str(ROOT / "assets" / "chess-openings"), "assets/chess-openings"),
    (str(ROOT / "assets" / "study"), "assets/study"),
    (str(ROOT / "assets" / "stockfish" / "Copying.txt"), "assets/stockfish"),
    (str(ROOT / "LICENSES"), "LICENSES"),
    (str(ROOT / "LICENSE"), "."),
]
datas += [(str(f), "backend/coach") for f in (ROOT / "backend" / "coach").glob("*.json")]
if (ROOT / "assets" / "benchmarks.sqlite").exists():  # chuẩn so sánh (tools/benchmark_builder build)
    datas.append((str(ROOT / "assets" / "benchmarks.sqlite"), "assets"))

# Stockfish là file chạy: khai báo là binary để trong .app nó nằm ở Contents/Frameworks và được ký
# cùng app (Mach-O để ở Resources làm codesign báo lỗi).
STOCKFISH = ROOT / "assets" / "stockfish" / ("stockfish" if MACOS else "stockfish.exe")
binaries = [(str(STOCKFISH), "assets/stockfish")]

hiddenimports = (
    collect_submodules("backend", filter=lambda name: not name.startswith("backend.tests"))
    + collect_submodules("uvicorn")  # uvicorn chọn loop/protocol bằng importlib
    + collect_submodules("keyring.backends")
    # Chat trong app nạp SDK bằng importlib khi người dùng hỏi (backend/coach/llm/providers.py).
    + ["anthropic", "openai", "google.genai"]
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["backend.tests", "pytest", "_pytest", "mypy", "ruff", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChessCoach",
    icon=ICON,
    console=False,
    upx=False,
)

# chesscoach-mcp.exe: Claude Desktop chạy qua stdio nên cần console=True; dùng chung _internal với app.
m = Analysis(
    [str(ROOT / "packaging" / "mcp_launcher.py")],
    pathex=[str(ROOT)],
    # Windows: cryptography (mcp cần) liên kết python3t.dll; Python 3.15 để file chuyển tiếp này ở
    # abi3t-compat\ và PyInstaller không tự chép nó.
    binaries=[] if MACOS else [(str(Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"), ".")],
    # mcp.cli cần typer (tùy chọn, không dùng): bỏ qua khi gom module.
    hiddenimports=collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"))
    + collect_submodules("mcp_server"),
    excludes=["backend.tests", "pytest", "_pytest", "mypy", "ruff", "tkinter", "webview", "mcp.cli", "typer",
              "anthropic", "openai", "google.genai"],
    noarchive=False,
)
mcp_exe = EXE(
    PYZ(m.pure),
    m.scripts,
    [],
    exclude_binaries=True,
    name="chesscoach-mcp",
    icon=ICON,
    console=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, mcp_exe, m.binaries, m.datas, name="ChessCoach", upx=False)

if MACOS:
    # ChessCoach.app: cả hai file chạy nằm trong Contents/MacOS (paths.mcp_launch tìm chesscoach-mcp
    # cạnh app). Không có chứng chỉ Apple: PyInstaller ký ad-hoc (Apple Silicon bắt buộc có chữ ký).
    app = BUNDLE(
        coll,
        name="ChessCoach.app",
        icon=ICON,
        bundle_identifier="io.github.williamdang257.chesscoach",
        version=__version__,
        info_plist={
            "CFBundleDisplayName": "ChessCoach",
            "CFBundleShortVersionString": __version__,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
        },
    )
