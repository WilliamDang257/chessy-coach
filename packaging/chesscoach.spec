# PyInstaller spec: bản --onedir, app cửa sổ. Chạy qua packaging/build.ps1.
# Bố cục trong dist/ChessCoach/_internal giữ nguyên đường dẫn tương đối như trong repo
# (backend/…, assets/…), nên APP_ROOT trong backend/core/config.py trỏ đúng vào _internal.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "backend" / "ui"), "backend/ui"),
    (str(ROOT / "backend" / "db" / "migrations"), "backend/db/migrations"),
    (str(ROOT / "backend" / "core" / "default_config.toml"), "backend/core"),
    (str(ROOT / "assets" / "chess-openings"), "assets/chess-openings"),
    (str(ROOT / "assets" / "stockfish"), "assets/stockfish"),
    (str(ROOT / "LICENSES"), "LICENSES"),
]

hiddenimports = (
    collect_submodules("backend", filter=lambda name: not name.startswith("backend.tests"))
    + collect_submodules("uvicorn")  # uvicorn chọn loop/protocol bằng importlib
    + collect_submodules("keyring.backends")
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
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
    icon=str(ROOT / "packaging" / "chesscoach.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ChessCoach", upx=False)
