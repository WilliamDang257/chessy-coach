"""Kết nối SQLite và chạy migration.

- File ``chesscoach.db`` ở chế độ WAL, bật ``foreign_keys``.
- Phiên bản schema lưu trong ``PRAGMA user_version``; mỗi file ``migrations/NNN_ten.sql``
  chạy trong một transaction.
- Trước khi migrate một DB đã có dữ liệu, sao lưu thành ``chesscoach.db.bak-<phiên bản>``;
  migration lỗi thì rollback, khôi phục từ bản sao lưu và báo lỗi.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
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


WAL_SIZE_LIMIT = 64 * 1024 * 1024  # byte; file -wal được cắt về cỡ này sau mỗi checkpoint


def connect(path: Path | str) -> sqlite3.Connection:
    """Mở kết nối; transaction do mã gọi tự quản lý (``with conn:`` hoặc BEGIN/COMMIT)."""
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(f"PRAGMA journal_size_limit = {WAL_SIZE_LIMIT}")
    conn.execute("PRAGMA busy_timeout = 5000")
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


def migrate(
    conn: sqlite3.Connection,
    db_path: Path | None = None,
    migrations: list[Migration] | None = None,
) -> int:
    """Chạy các migration còn thiếu; trả về phiên bản schema sau khi chạy."""
    pending_all = migrations if migrations is not None else list_migrations()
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
    if not db_path.is_file():
        return
    conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
    try:
        current = schema_version(conn)
    finally:
        conn.close()
    known = max((m.version for m in list_migrations()), default=0)
    if current > known:
        raise SchemaTooNew(current, known)


def open_database(db_path: Path) -> sqlite3.Connection:
    """Mở DB của app và đưa schema lên phiên bản mới nhất."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    migrate(conn, db_path)
    # File -wal không tự co lại; nạp puzzle có thể để lại hàng trăm MB làm chậm mọi lần đọc.
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return conn
