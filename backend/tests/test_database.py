import sqlite3
from pathlib import Path

import pytest

from backend.db.database import (
    Migration,
    MigrationError,
    SchemaTooNew,
    check_schema,
    connect,
    list_migrations,
    migrate,
    open_database,
    schema_version,
)


def _write(dir_: Path, name: str, sql: str) -> Migration:
    path = dir_ / name
    path.write_text(sql, encoding="utf-8")
    return Migration(int(name[:3]), path)


def test_real_migrations_apply_cleanly(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "chesscoach.db")
    assert schema_version(conn) == len(list_migrations())
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"games", "move_analysis", "mistakes", "jobs", "sync_state", "opening_nodes"} <= tables
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "chesscoach.db"
    v1 = schema_version(open_database(db))
    assert migrate(connect(db), db) == v1
    assert not list(tmp_path.glob("*.bak-*"))  # không có gì để chạy thì không sao lưu


def test_refuses_db_from_newer_app(tmp_path: Path) -> None:
    db = tmp_path / "chesscoach.db"
    check_schema(db)  # chưa có DB: không sao
    conn = open_database(db)
    check_schema(db)  # đúng phiên bản: không sao
    newer = len(list_migrations()) + 1
    conn.execute(f"PRAGMA user_version = {newer}")
    conn.close()
    with pytest.raises(SchemaTooNew) as exc:
        check_schema(db)
    assert exc.value.found == newer and "mới hơn" in str(exc.value)
    with pytest.raises(SchemaTooNew):
        open_database(db)
    assert schema_version(connect(db)) == newer  # không đụng vào dữ liệu
    assert not list(tmp_path.glob("*.bak-*"))


def test_backup_before_upgrade_and_restore_on_failure(tmp_path: Path) -> None:
    mig_dir = tmp_path / "mig"
    mig_dir.mkdir()
    m1 = _write(mig_dir, "001_init.sql", "CREATE TABLE t (x INTEGER);")
    db = tmp_path / "app.db"
    conn = connect(db)
    migrate(conn, db, [m1])
    conn.execute("INSERT INTO t VALUES (42)")

    bad = _write(mig_dir, "002_bad.sql", "ALTER TABLE t ADD COLUMN y TEXT;\nINSERT INTO khong_co VALUES (1);")
    with pytest.raises(MigrationError):
        migrate(conn, db, [m1, bad])

    assert (tmp_path / "app.db.bak-1").is_file()
    assert schema_version(conn) == 1
    cols = [r[1] for r in conn.execute("PRAGMA table_info(t)")]
    assert cols == ["x"]  # cột y của migration lỗi đã bị rollback
    assert conn.execute("SELECT x FROM t").fetchone()[0] == 42


def test_migration_numbering_must_be_contiguous(tmp_path: Path) -> None:
    (tmp_path / "001_a.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "003_c.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError):
        list_migrations(tmp_path)


def test_games_unique_keys(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    row = (
        "INSERT INTO games (platform, platform_game_id, source, fingerprint, pgn, played_at, time_class,"
        " color, result, created_at) VALUES (?, ?, 'sync', ?, '1. e4 *', '2026-01-01', 'rapid', 'white',"
        " 'win', '2026-01-01')"
    )
    conn.execute(row, ("lichess", "abc", None))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(row, ("lichess", "abc", None))
    # ván nhập tay: platform_game_id NULL được phép nhiều lần, nhưng fingerprint là duy nhất
    conn.execute(row, ("local", None, "fp1"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(row, ("local", None, "fp1"))
