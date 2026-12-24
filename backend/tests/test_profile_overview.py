"""Trang Hồ sơ: độ chính xác kiểu Lichess, chất lượng nước theo giai đoạn, kết quả, bộ lọc."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.profile.overview import game_accuracy, move_accuracy, volatility_weights
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)


def test_move_accuracy_follows_lichess_curve() -> None:
    assert move_accuracy(0.0) == pytest.approx(99.9999, abs=1e-3)
    assert move_accuracy(10.0) == pytest.approx(103.1668 * 2.718281828 ** (-0.4354) - 3.1669, abs=1e-3)
    assert move_accuracy(100.0) == 0.0
    assert move_accuracy(-5.0) == move_accuracy(0.0)  # wp_drop âm (dữ liệu lỗi) coi như 0


def test_volatility_weights_one_per_move_and_clamped() -> None:
    assert volatility_weights([50.0]) == []
    # 4 nước, cửa sổ cỡ 2: độ lệch chuẩn của từng cặp thế cờ liền nhau
    assert volatility_weights([50.0, 50.0, 60.0, 0.0]) == [0.5, 5.0, 12.0]
    # 30 nước: cửa sổ cỡ 3, nước đầu dùng cửa sổ đầu tiên
    flat = [50.0] * 31
    assert volatility_weights(flat) == [0.5] * 30


def test_game_accuracy_punishes_blunders_harder_than_mean() -> None:
    assert game_accuracy([]) is None
    assert game_accuracy([(0.0, 1.0)] * 5) == pytest.approx(100.0)
    moves = [(0.0, 1.0)] * 9 + [(30.0, 1.0)]
    mean = sum(min(100.0, move_accuracy(d) + 1) for d, _ in moves) / 10
    acc = game_accuracy(moves)
    assert acc is not None and acc < mean
    # nước sai ở đoạn biến động mạnh nặng ký hơn trong trung bình có trọng số
    calm = game_accuracy([(0.0, 12.0), (30.0, 0.5)])
    wild = game_accuracy([(0.0, 0.5), (30.0, 12.0)])
    assert calm is not None and wild is not None and wild < calm


def _counted(c: TestClient, game_id: int) -> None:
    ctx_of(c).conn.execute("UPDATE games SET counts_for_metrics = 1 WHERE id = ?", (game_id,))


def test_profile_summarises_analyzed_window(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    _counted(c, game_id)
    conn = ctx_of(c).conn
    conn.execute(
        "INSERT INTO rating_history (platform, time_class, date, rating)"
        " VALUES ('lichess', 'rapid', '2026-12-01', 1500)"
    )
    data: dict[str, Any] = c.get("/api/profile", params={"platform": "lichess", "time_class": "rapid"}).json()

    assert data["window"] == {"games": 1, "from": "2026-12-01", "to": "2026-12-01"}
    assert data["games_requested"] == 100

    user_moves = conn.execute(
        "SELECT class, wp_drop FROM move_analysis WHERE game_id = ? AND is_user_move = 1", (game_id,)
    ).fetchall()
    q = data["move_quality"]["all"]
    assert q["moves"] == len(user_moves) == 3
    assert q["blunder"] == sum(r["class"] == "blunder" for r in user_moves)
    assert q["blunder_rate"] == round(q["blunder"] / 3, 4)
    rows = conn.execute(
        "SELECT is_user_move, wp_best, wp_played, wp_drop FROM move_analysis WHERE game_id = ? ORDER BY ply",
        (game_id,),
    ).fetchall()
    # người dùng cầm Đen: nước của đối thủ là nước của Trắng
    wp_white = [r["wp_best"] if not r["is_user_move"] else 100 - r["wp_best"] for r in rows]
    wp_white.append(rows[-1]["wp_played"] if not rows[-1]["is_user_move"] else 100 - rows[-1]["wp_played"])
    weights = volatility_weights(wp_white)
    mine = [(r["wp_drop"], w) for r, w in zip(rows, weights, strict=True) if r["is_user_move"]]
    expected = game_accuracy(mine)
    assert expected is not None
    assert data["accuracy"]["all"] == round(expected, 1) == data["accuracy"]["opening"]
    # có blunder: thấp hơn trung bình cộng từng nước (cách gộp cũ làm số bị cao)
    assert expected < sum(move_accuracy(r["wp_drop"]) for r in user_moves) / 3
    assert data["accuracy"]["endgame"] is None and data["move_quality"]["endgame"] is None

    assert data["results"]["black"] == {"win": 0, "draw": 0, "loss": 1}
    assert data["elo"][0]["platform"] == "lichess" and data["elo"][0]["current"] == 1500
    assert {s["metric"] for s in data["skills"]} >= {"blunders_per_game", "avg_wp_drop"}
    assert data["benchmark"]["status"] in {"missing", "benchmark_mismatch", "ok"}


def test_profile_filters_and_validation(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    _counted(c, game_id)
    everything = c.get("/api/profile", params={"games": "all"}).json()
    assert everything["games_requested"] is None and everything["window"]["games"] == 1
    assert everything["time_class"] == "rapid"  # thể thức có nhiều ván đã phân tích nhất
    # platform=all nhưng mọi ván đều từ Lichess: so với mức chuẩn theo Lichess
    assert everything["benchmark"]["platform"] == "lichess"
    assert everything["benchmark"]["status"] != "unsupported"

    other = c.get("/api/profile", params={"platform": "chesscom", "time_class": "blitz"}).json()
    assert other["window"]["games"] == 0 and other["accuracy"]["all"] is None and other["skills"] == []
    assert other["benchmark"]["status"] != "unsupported"  # blitz có mức chuẩn (từ 1500)

    # Ván không thuộc nền tảng nào (nhập tay) thì không biết dùng thang Elo nào
    ctx_of(c).conn.execute(
        "UPDATE games SET platform = 'local', platform_game_id = NULL, fingerprint = 'x' WHERE id = ?",
        (game_id,),
    )
    local = c.get("/api/profile", params={"games": "all"}).json()
    assert local["benchmark"]["status"] == "unsupported" and local["benchmark"]["platform"] is None

    bad = c.get("/api/profile", params={"games": "7"})
    assert bad.status_code in (400, 422)
