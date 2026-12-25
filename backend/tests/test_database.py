import json
import sqlite3
from pathlib import Path

import pytest

from backend.db.database import (
    Migration,
    MigrationError,
    SchemaTooNew,
    check_schema,
    connect,
    connect_store,
    list_migrations,
    migrate,
    open_database,
    schema_version,
    store_path,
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


def test_keeps_only_latest_backup_after_successful_upgrade(tmp_path: Path) -> None:
    mig_dir = tmp_path / "mig"
    mig_dir.mkdir()
    migs = [_write(mig_dir, f"00{i}_t.sql", f"CREATE TABLE t{i} (x INTEGER);") for i in (1, 2, 3, 4)]
    db = tmp_path / "app.db"
    conn = connect(db)
    migrate(conn, db, migs[:3])
    others = ["app.db.bak-1.zip", "app.db.bak-cua-toi", "other.db.bak-1", "app.db.bak-9"]
    for name in ["app.db.bak-1", "app.db.bak-2", *others]:
        (tmp_path / name).write_bytes(b"x")

    bad = _write(mig_dir, "004_bad.sql", "INSERT INTO khong_co VALUES (1);")
    with pytest.raises(MigrationError):
        migrate(conn, db, [*migs[:3], bad])
    assert (tmp_path / "app.db.bak-1").exists() and (tmp_path / "app.db.bak-2").exists()  # lỗi: không xoá gì

    assert migrate(conn, db, migs) == 4
    left = {p.name for p in tmp_path.glob("*.bak-*")}
    assert left == {"app.db.bak-3", *others}  # chỉ xoá đúng bản sao lưu cũ hơn của DB này
    assert schema_version(connect(tmp_path / "app.db.bak-3")) == 3


def test_locked_old_backup_does_not_block_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m1 = _write(tmp_path, "001_a.sql", "CREATE TABLE a (x INTEGER);")
    m2 = _write(tmp_path, "002_b.sql", "CREATE TABLE b (x INTEGER);")
    db = tmp_path / "app.db"
    conn = connect(db)
    migrate(conn, db, [m1])
    (tmp_path / "app.db.bak-0").write_bytes(b"x")

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "unlink", locked)
    assert migrate(conn, db, [m1, m2]) == 2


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


def _db_before_split(db: Path) -> sqlite3.Connection:
    """DB như bản 0.4.0 để lại: schema 16, kho puzzle nằm trong DB chính, chưa có ``puzzles.sqlite``."""
    conn = connect(db)
    migrate(conn, db, list_migrations()[:16])
    conn.execute(
        "INSERT INTO puzzles (id, fen, moves, rating, popularity, nb_plays, themes)"
        " VALUES ('p1', 'f', 'e2e4 e7e5', 1500, 90, 2000, 'fork short')"
    )
    conn.executemany(
        "INSERT INTO puzzle_theme (theme, rating, popularity, nb_plays, puzzle_id)"
        " VALUES (?, 1500, 90, 2000, 'p1')",
        [("fork",), ("short",)],
    )
    conn.execute(
        "INSERT INTO puzzle_attempts (id, puzzle_id, attempted_at, solved, seconds)"
        " VALUES (7, 'p1', 'x', 1, 3.5)"
    )
    state = {"count": 1, "imported_at": "2026-12-18T00:00:00Z", "source": "a.csv"}
    conn.execute("INSERT INTO settings (key, value) VALUES ('puzzle_store', ?)", (json.dumps(state),))
    return conn


def test_puzzle_store_moves_to_its_own_file(tmp_path: Path) -> None:
    db = tmp_path / "chesscoach.db"
    _db_before_split(db).close()
    conn = open_database(db)
    main = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")}
    assert not main & {"puzzles", "puzzle_theme"} and "puzzle_attempts" in main
    store = sqlite3.connect(store_path(db))
    assert store.execute("SELECT id, themes FROM puzzles").fetchall() == [("p1", "fork short")]
    assert store.execute("SELECT theme FROM puzzle_theme").fetchall() == [("fork",), ("short",)]
    assert store.execute("SELECT count, source FROM store_state").fetchall() == [(1, "a.csv")]
    joined = "SELECT a.id, a.seconds, p.rating FROM puzzle_attempts a JOIN puzzles p ON p.id = a.puzzle_id"
    assert [tuple(r) for r in conn.execute(joined)] == [(7, 3.5, 1500)]
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = 'puzzle_store'").fetchone()[0] == 0
    assert conn.execute("PRAGMA store.journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_interrupted_puzzle_move_starts_over(tmp_path: Path) -> None:
    """Lần trước chép xong kho nhưng tắt trước khi migration 017 xong: mở lại không trùng, không mất bài."""
    db = tmp_path / "chesscoach.db"
    old = _db_before_split(db)
    half = connect_store(db)
    half.execute("INSERT INTO puzzles (id, fen, moves, rating, themes) VALUES ('p1', 'cũ', 'm', 1, 't')")
    half.close()
    old.close()
    conn = open_database(db)
    assert [tuple(r) for r in conn.execute("SELECT id, rating FROM puzzles")] == [("p1", 1500)]


def test_failed_puzzle_move_keeps_the_old_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.db import database

    db = tmp_path / "chesscoach.db"
    _db_before_split(db).close()

    def full(_conn: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setitem(database._BEFORE, 17, full)
    with pytest.raises(MigrationError):
        open_database(db)
    monkeypatch.undo()
    raw = sqlite3.connect(db)
    assert schema_version(raw) == 16 and raw.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0] == 1
    raw.close()
    assert schema_version(open_database(db)) == len(list_migrations())


def test_main_database_stays_writable_while_the_store_is_locked(tmp_path: Path) -> None:
    db = tmp_path / "chesscoach.db"
    conn = open_database(db)
    importer = connect_store(db)
    importer.execute("BEGIN IMMEDIATE")
    conn.execute("PRAGMA busy_timeout = 0")
    conn.execute("INSERT INTO settings (key, value) VALUES ('k', '1')")
    importer.execute("ROLLBACK")
