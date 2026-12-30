"""Hồ sơ tư duy, phản hồi nhãn, chế độ luyện tư duy, coach_prefs trong Cài đặt."""

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db.database import MIGRATIONS_DIR
from backend.profile.cards import sync_mistake_cards
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)


def card_id(c: TestClient) -> int:
    conn = ctx_of(c).conn
    sync_mistake_cards(conn, CFG.review)
    return int(conn.execute("SELECT id FROM review_cards WHERE kind = 'mistake'").fetchone()[0])


def test_drill_grades_each_step_from_stored_analysis(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    cid = card_id(c)
    # 3...Nf6?? cho phép Qxf7#: đe dọa là Qxf7 (mũi tên vẽ lệch ô xuất phát vẫn đúng vì cùng ô đích).
    out = c.post(
        f"/api/training/{cid}/drill",
        json={"threat": "c4f7", "candidates": ["g7g6", "g8f6"], "move": "g8f6", "safety": "h5f7"},
    ).json()
    steps = out["steps"]
    assert steps["threat"] == {"ok": True, "expected": "h5f7", "expected_san": "Qxf7#"}
    assert steps["candidates"]["ok"] is True and "g7g6" in steps["candidates"]["good"]
    assert steps["move"]["ok"] is False and steps["move"]["best_san"] == "g6"
    assert steps["safety"]["ok"] is True and steps["safety"]["expected_san"] == "Qxf7#"
    assert out["card"]["rating"] == "again"

    # Không thấy đe dọa, ứng viên sai, nhưng chọn đúng nước tốt nhất và thấy an toàn.
    second = c.post(
        f"/api/training/{cid}/drill", json={"threat": None, "candidates": ["a7a6"], "move": "g7g6"}
    ).json()["steps"]
    assert second["threat"]["ok"] is False and second["candidates"]["ok"] is False
    assert second["move"]["ok"] is True and second["safety"]["ok"] is True
    assert c.post("/api/training/999/drill", json={"move": "g7g6"}).status_code == 404
    assert c.post(f"/api/training/{cid}/drill", json={"move": "zz"}).status_code == 422

    profile = c.get("/api/mindset/profile").json()
    assert profile["drills"]["count"] == 2 and profile["drills"]["threat"] == {"ok": 1, "total": 2}
    by_label = {x["label"]: x for x in profile["labels"]}
    assert by_label["no_cct"]["drill_failures"] == 1
    assert by_label["no_cct"]["evidence"] == CFG.mindset.drill_weight
    assert "no_threat_check" not in by_label  # bước đe dọa chỉ có trong thống kê lượt luyện
    assert all(x["enough"] is False for x in profile["labels"])  # dưới mindset.profile_min_count
    assert game_id == 1


def test_mindset_feedback_changes_profile(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, _ = scholar
    conn = ctx_of(c).conn
    m = conn.execute("SELECT id, mindset FROM mistakes WHERE mindset IS NOT NULL").fetchone()
    assert m is not None
    before = {x["label"]: x["from_games"] for x in c.get("/api/mindset/profile").json()["labels"]}
    assert before[m["mindset"]] == 1

    bad = c.post(f"/api/mistakes/{m['id']}/mindset-feedback", json={"verdict": "relabel", "label": "lazy"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_label"
    relabel = c.post(
        f"/api/mistakes/{m['id']}/mindset-feedback",
        json={"verdict": "relabel", "label": "rushed", "note": "tôi đã thấy nhưng đi vội"},
    ).json()
    assert relabel["mindset_user_label"] == "rushed" and relabel["mindset_feedback"] == "relabel"
    profile = c.get("/api/mindset/profile").json()
    after = {x["label"]: x["from_games"] for x in profile["labels"]}
    assert after == {"rushed": 1}
    assert profile["rule_feedback"] == [
        {"label": m["mindset"], "confirmed": 0, "rejected": 0, "relabelled": 1, "wrong_rate": 1.0}
    ]
    game = c.get("/api/games/1").json()
    assert game["mistakes"][0]["mindset_user_note"] == "tôi đã thấy nhưng đi vội"

    c.post(f"/api/mistakes/{m['id']}/mindset-feedback", json={"verdict": "reject"})
    assert c.get("/api/mindset/profile").json()["labels"] == []
    assert c.post("/api/mistakes/999/mindset-feedback", json={"verdict": "confirm"}).status_code == 404
    assert "mindset" in c.get("/api/improve").json()


def test_coach_prefs_in_settings(client: TestClient) -> None:  # noqa: F811
    prefs = client.get("/api/settings").json()["coach_prefs"]
    assert prefs == {
        "explain_depth": CFG.coach.explain_depth,
        "show_mindset": CFG.coach.show_mindset,
        "training_style": CFG.coach.training_style,
        "tone": CFG.coach.tone,
    }
    out = client.put("/api/settings", json={"coach_prefs": {"tone": "encouraging", "training_style": "fast"}})
    assert out.json()["coach_prefs"]["tone"] == "encouraging"
    client.put("/api/settings", json={"coach_prefs": {"explain_depth": "deep"}})
    tool = client.post("/api/tools/get_player_profile", json={}).json()["coach_prefs"]
    assert (
        tool["tone"] == "encouraging" and tool["training_style"] == "fast" and tool["explain_depth"] == "deep"
    )
    assert client.put("/api/settings", json={"coach_prefs": {"tone": "rude"}}).status_code == 422


def test_migration_drops_threat_label(tmp_path: Path) -> None:
    """Nhãn no_threat_check chuyển sang nhãn kế tiếp đã khớp; phản hồi về nhãn đó bị xóa, ghi chú còn."""
    sql = (MIGRATIONS_DIR / "020_drop_threat_label.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(tmp_path / "m.db")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE mistakes (id INTEGER PRIMARY KEY, mindset TEXT, mindset_confidence TEXT,"
        " mindset_matched TEXT, mindset_feedback TEXT, mindset_user_label TEXT, mindset_user_note TEXT)"
    )
    old = "no_threat_check"
    conn.executemany(
        "INSERT INTO mistakes VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (1, old, "medium", f'{{"{old}": "high", "greedy": "high"}}', "confirm", None, "ghi chú"),
            (2, old, "high", f'{{"{old}": "high"}}', None, None, None),
            (3, old, "medium", f'{{"{old}":"high","rushed":"medium","let_go":"high"}}', None, None, None),
            (4, "greedy", "high", '{"greedy": "high"}', "relabel", old, None),
            (5, "time_panic", "medium", f'{{"time_panic":"high","{old}":"high"}}', "confirm", None, None),
        ],
    )
    conn.executescript(sql)
    rows = [tuple(r)[1:] for r in conn.execute("SELECT * FROM mistakes ORDER BY id")]
    assert rows == [
        ("greedy", "high", '{"greedy":"high"}', None, None, "ghi chú"),
        (None, None, None, None, None, None),
        ("rushed", "medium", '{"rushed":"medium","let_go":"high"}', None, None, None),
        ("greedy", "high", '{"greedy": "high"}', None, None, None),
        ("time_panic", "medium", '{"time_panic":"high"}', "confirm", None, None),
    ]
