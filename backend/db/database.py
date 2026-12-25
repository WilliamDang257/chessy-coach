"""Kết nối SQLite và chạy migration.

- File ``chesscoach.db`` ở chế độ WAL, bật ``foreign_keys``.
- Phiên bản schema lưu trong ``PRAGMA user_version``; mỗi file ``migrations/NNN_ten.sql``
  chạy trong một transaction.
- Trước khi migrate một DB đã có dữ liệu, sao lưu thành ``chesscoach.db.bak-<phiên bản>``;
  migration lỗi thì rollback, khôi phục từ bản sao lưu và báo lỗi.
- Migrate xong hết thì chỉ giữ bản sao lưu vừa tạo, xoá các bản của phiên bản thấp hơn (mỗi bản lớn
  bằng cả DB).
- Kho puzzle (hơn 2 GB, tải lại được) nằm ở file riêng ``puzzles.sqlite`` cạnh DB chính, có dãy migration
  riêng và không sao lưu. ``connect`` gắn nó dưới tên ``store``; truy vấn dùng thẳng tên bảng ``puzzles``,
  ``puzzle_theme`` vì DB chính không có bảng trùng tên.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
STORE_MIGRATIONS_DIR = Path(__file__).with_name("store_migrations")
STORE_FILE = "puzzles.sqlite"
_MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    pass


class SchemaTooNew(MigrationError):
    """DB do bản app mới hơn tạo (schema cao hơn migration cuối cùng bản này biết): không mở để tránh hỏng
    dữ liệu, ví dụ khi người dùng cài lại bản cũ sau khi đã cập nhật."""

    def __init__(self, found: int, known: int) -> None:
        super().__init__(
            f"Dữ liệu được tạo bởi bản ChessCoach mới hơn (schema {found}, bản này chỉ biết tới {known})."
            " Hãy cài bản mới nhất."
        )
        self.found = found
        self.known = known


@dataclass(frozen=True)
class Migration:
    version: int
    path: Path


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def list_migrations(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    found: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        m = _MIGRATION_NAME.match(path.name)
        if not m:
            raise MigrationError(f"Tên migration không hợp lệ: {path.name}")
        found.append(Migration(int(m.group(1)), path))
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise MigrationError(f"Migration phải đánh số liên tục từ 001, đang có: {versions}")
    return found


SHRINK_MIN_BYTES = 50 * 1024 * 1024
WAL_SIZE_LIMIT = 64 * 1024 * 1024  # byte; file -wal được cắt về cỡ này sau mỗi checkpoint


def store_path(db_path: Path) -> Path:
    return db_path.with_name(STORE_FILE)


def connect(path: Path) -> sqlite3.Connection:
    """Mở kết nối, gắn kho puzzle nếu có; transaction do mã gọi tự quản lý (``with conn:`` hoặc
    BEGIN/COMMIT). Không dùng ``BEGIN IMMEDIATE`` ở đây: nó khóa ghi cả hai file."""
    conn = _open(path)
    store = store_path(path)
    if store != path and store.is_file():
        conn.execute("ATTACH DATABASE ? AS store", (str(store),))
        conn.execute(f"PRAGMA store.journal_size_limit = {WAL_SIZE_LIMIT}")
    return conn


def connect_store(db_path: Path) -> sqlite3.Connection:
    """Kết nối chỉ tới kho puzzle (tạo file nếu chưa có), để nạp kho mà không khóa DB chính."""
    conn = _open(store_path(db_path))
    migrate(conn, migrations=list_migrations(STORE_MIGRATIONS_DIR))
    return conn


def _open(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(f"PRAGMA journal_size_limit = {WAL_SIZE_LIMIT}")
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _backup(conn: sqlite3.Connection, target: Path) -> None:
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()


def _restore(conn: sqlite3.Connection, source: Path) -> None:
    src = sqlite3.connect(source)
    try:
        src.backup(conn)
    finally:
        src.close()


def _prune_backups(db_path: Path, keep: int) -> None:
    """Xoá bản sao lưu của các phiên bản thấp hơn ``keep``. Không xoá được thì bỏ qua, không chặn mở app."""
    prefix = f"{db_path.name}.bak-"
    for path in db_path.parent.iterdir():
        suffix = path.name.removeprefix(prefix)
        if not path.name.startswith(prefix) or not re.fullmatch(r"[0-9]+", suffix) or int(suffix) >= keep:
            continue
        try:
            path.unlink()
            log.info("db_backup_pruned", extra={"version": int(suffix)})
        except OSError:
            log.warning("db_backup_prune_failed", extra={"version": int(suffix)})


def _move_puzzles(conn: sqlite3.Connection) -> None:
    """Chép kho puzzle từ DB chính sang ``store`` ngay trước migration 017 (migration này xóa bảng cũ). Bị
    ngắt giữa chừng thì DB chính vẫn ở phiên bản 16, lần sau chép lại từ đầu."""
    if not conn.execute("SELECT EXISTS (SELECT 1 FROM main.puzzles)").fetchone()[0]:
        return
    started = time.monotonic()
    # Nhật ký kiểu DELETE: file đích trống nên gần như không phải ghi nhật ký, WAL thì ghi mọi trang hai lần.
    conn.execute("PRAGMA store.journal_mode = DELETE")
    conn.execute("BEGIN")
    try:
        for table in ("store_state", "puzzle_theme", "puzzles"):
            conn.execute(f"DELETE FROM store.{table}")
        # Cấu trúc hai bên giống hệt và bảng đích trống: SQLite chép thẳng bản ghi, kể cả chỉ mục.
        conn.execute("INSERT INTO store.puzzles SELECT * FROM main.puzzles")
        conn.execute("INSERT INTO store.puzzle_theme SELECT * FROM main.puzzle_theme")
        row = conn.execute("SELECT value FROM settings WHERE key = 'puzzle_store'").fetchone()
        if row is not None:
            state = json.loads(row["value"])
            conn.execute(
                "INSERT INTO store.store_state (id, count, imported_at, source) VALUES (1, ?, ?, ?)",
                (state["count"], state["imported_at"], state["source"]),
            )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("PRAGMA store.journal_mode = WAL")
    log.info("puzzle_store_moved", extra={"seconds": round(time.monotonic() - started)})


# Việc phải làm ngoài transaction, ngay trước một migration của DB chính.
_BEFORE: dict[int, Callable[[sqlite3.Connection], None]] = {17: _move_puzzles}


def migrate(
    conn: sqlite3.Connection,
    db_path: Path | None = None,
    migrations: list[Migration] | None = None,
) -> int:
    """Chạy các migration còn thiếu; trả về phiên bản schema sau khi chạy."""
    pending_all = migrations if migrations is not None else list_migrations()
    before = _BEFORE if migrations is None else {}
    current = schema_version(conn)
    known = max((m.version for m in pending_all), default=0)
    if current > known:
        raise SchemaTooNew(current, known)
    pending = [m for m in pending_all if m.version > current]
    if not pending:
        return current

    backup_path: Path | None = None
    if db_path is not None and current > 0:
        backup_path = db_path.with_name(f"{db_path.name}.bak-{current}")
        _backup(conn, backup_path)
        log.info("db_backup", extra={"path": str(backup_path), "version": current})

    for m in pending:
        sql = m.path.read_text(encoding="utf-8")
        try:
            if m.version in before:
                before[m.version](conn)
            conn.execute("BEGIN")
            for statement in _split_sql(sql):
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {m.version}")
            conn.execute("COMMIT")
            log.info("db_migrated", extra={"version": m.version, "file": m.path.name})
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            if backup_path is not None:
                _restore(conn, backup_path)
            raise MigrationError(f"Migration {m.path.name} lỗi: {exc}") from exc
    if db_path is not None and backup_path is not None:
        _prune_backups(db_path, current)
    return schema_version(conn)


def _split_sql(sql: str) -> list[str]:
    """Tách script thành từng câu lệnh hoàn chỉnh (hỗ trợ trigger có BEGIN...END)."""
    statements: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            stripped = _strip_comments(buf)
            if stripped:
                statements.append(stripped)
            buf = ""
    if _strip_comments(buf):
        raise MigrationError("Câu lệnh SQL cuối chưa kết thúc bằng dấu ;")
    return statements


def _strip_comments(sql: str) -> str:
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    return "\n".join(lines).strip()


def check_schema(db_path: Path) -> None:
    """Ném ``SchemaTooNew`` nếu DB có sẵn do bản app mới hơn tạo. Gọi trước khi khởi động server để
    lỗi hiện lên cửa sổ app (lỗi trong lifespan của uvicorn chỉ được ghi log)."""
    for path, directory in ((db_path, MIGRATIONS_DIR), (store_path(db_path), STORE_MIGRATIONS_DIR)):
        if not path.is_file():
            continue
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            current = schema_version(conn)
        finally:
            conn.close()
        known = max((m.version for m in list_migrations(directory)), default=0)
        if current > known:
            raise SchemaTooNew(current, known)


def _shrink(conn: sqlite3.Connection) -> None:
    """Trả đĩa lại cho hệ điều hành khi quá nửa DB chính là trang trống (sau khi chuyển kho puzzle đi)."""
    pages, free, size = (
        int(conn.execute(f"PRAGMA main.{name}").fetchone()[0])
        for name in ("page_count", "freelist_count", "page_size")
    )
    if free * 2 < pages or free * size < SHRINK_MIN_BYTES:
        return
    try:
        conn.execute("VACUUM main")
        log.info("db_shrunk", extra={"freed_mb": free * size // 2**20})
    except sqlite3.Error as exc:  # thiếu đĩa: DB vẫn dùng được, lần mở sau thử lại
        log.warning("db_shrink_failed", extra={"error": str(exc)})


def open_database(db_path: Path) -> sqlite3.Connection:
    """Mở DB của app (kèm kho puzzle) và đưa schema lên phiên bản mới nhất."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connect_store(db_path).close()
    conn = connect(db_path)
    try:
        migrate(conn, db_path)
    except BaseException:
        conn.close()
        raise
    _shrink(conn)
    # File -wal không tự co lại; nạp puzzle có thể để lại hàng trăm MB làm chậm mọi lần đọc.
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return conn
