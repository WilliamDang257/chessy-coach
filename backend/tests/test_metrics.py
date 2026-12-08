import chess
import pytest

from backend.core.config import load_config
from backend.goals.metrics import (
    PhaseTracker,
    Score,
    classify_move,
    counts_for_metrics,
    initial_time_ms,
    is_missed_tactic,
    is_recapture,
    non_pawn_material,
    time_class_from_control,
    win_probability,
    wp_drop,
)

CFG = load_config()
WP = CFG.winprob
CLS = CFG.classification


# --- xác suất thắng -------------------------------------------------------------------


def test_wp_zero_is_fifty() -> None:
    assert win_probability(Score(cp=0), WP) == pytest.approx(50.0)


def test_wp_symmetric_and_monotonic() -> None:
    for cp in (50, 150, 400, 1200):
        up = win_probability(Score(cp=cp), WP)
        down = win_probability(Score(cp=-cp), WP)
        assert up + down == pytest.approx(100.0)
    values = [win_probability(Score(cp=cp), WP) for cp in range(-1000, 1001, 100)]
    assert values == sorted(values)


def test_wp_lichess_reference_value() -> None:
    # +100 cp ~ 59.1% theo công thức của Lichess
    assert win_probability(Score(cp=100), WP) == pytest.approx(59.1, abs=0.1)


def test_wp_mate() -> None:
    assert win_probability(Score(mate=3), WP) == 100.0
    assert win_probability(Score(mate=-2), WP) == 0.0
    assert win_probability(Score(mate=0), WP) == 0.0  # bên đi đã bị chiếu hết


def test_score_requires_exactly_one_value() -> None:
    with pytest.raises(ValueError):
        Score()
    with pytest.raises(ValueError):
        Score(cp=10, mate=1)
    assert Score(cp=30).flipped() == Score(cp=-30)
    assert Score(mate=2).flipped() == Score(mate=-2)


def test_wp_drop_never_negative() -> None:
    assert wp_drop(60.0, 65.0) == 0.0
    assert wp_drop(60.0, 45.0) == 15.0


# --- phân loại nước -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("wp_best", "wp_played", "expected"),
    [
        (55.0, 54.0, "good"),
        (55.0, 50.0, "inaccuracy"),  # đúng 5 điểm: ranh giới dưới thuộc inaccuracy
        (55.0, 45.1, "inaccuracy"),
        (55.0, 45.0, "mistake"),
        (55.0, 35.1, "mistake"),
        (55.0, 35.0, "blunder"),
        (80.0, 10.0, "blunder"),
    ],
)
def test_classify_thresholds(wp_best: float, wp_played: float, expected: str) -> None:
    assert classify_move(played_is_best=False, wp_best=wp_best, wp_played=wp_played, cfg=CLS) == expected


def test_classify_best_move() -> None:
    assert classify_move(played_is_best=True, wp_best=50.0, wp_played=50.0, cfg=CLS) == "best"


def test_classify_decided_positions_not_penalised() -> None:
    # vẫn thắng chắc
    assert classify_move(played_is_best=False, wp_best=99.0, wp_played=91.0, cfg=CLS) == "good"
    # đã thua chắc
    assert classify_move(played_is_best=False, wp_best=2.0, wp_played=0.0, cfg=CLS) == "good"
    # thắng chắc nhưng tụt xuống dưới 90 thì vẫn bị phạt
    assert classify_move(played_is_best=False, wp_best=99.0, wp_played=60.0, cfg=CLS) == "blunder"


def test_classify_uses_configured_thresholds(tmp_path) -> None:  # type: ignore[no-untyped-def]
    override = tmp_path / "c.toml"
    override.write_text("[classification]\nblunder = 40.0\n", encoding="utf-8")
    cls = load_config(override).classification
    assert classify_move(played_is_best=False, wp_best=60.0, wp_played=35.0, cfg=cls) == "mistake"


# --- missed tactic -------------------------------------------------------------------


def test_missed_tactic_detected() -> None:
    assert is_missed_tactic(wp_best=90, wp_second=50, best_is_recapture=False, played_is_best=False, cfg=CLS)


def test_missed_tactic_not_when_played_or_small_gap_or_recapture() -> None:
    kw = {"wp_best": 90.0, "wp_second": 50.0, "best_is_recapture": False, "played_is_best": False}
    assert not is_missed_tactic(**{**kw, "played_is_best": True}, cfg=CLS)
    assert not is_missed_tactic(**{**kw, "wp_second": 70.0}, cfg=CLS)
    assert not is_missed_tactic(**{**kw, "best_is_recapture": True}, cfg=CLS)
    assert not is_missed_tactic(**{**kw, "wp_second": None}, cfg=CLS)


def test_is_recapture() -> None:
    board = chess.Board()
    for san in ["e4", "d5", "exd5", "Qxd5"]:
        board.push_san(san)
    # Đen vừa ăn ở d5 (Qxd5); Nc3 không ăn quân nên không phải ăn lại.
    assert not is_recapture(board, chess.Move.from_uci("b1c3"))

    board = chess.Board()
    for san in ["e4", "d5", "exd5"]:
        board.push_san(san)
    assert is_recapture(board, chess.Move.from_uci("d8d5"))  # Qxd5 ăn lại trên d5
    assert not is_recapture(board, chess.Move.from_uci("g8f6"))
    assert not is_recapture(chess.Board(), chess.Move.from_uci("e2e4"))


# --- giai đoạn ván -------------------------------------------------------------------


def test_non_pawn_material_start() -> None:
    # mỗi bên: 9 + 2*5 + 2*3 + 2*3 = 31
    assert non_pawn_material(chess.Board(), CFG.phases) == 62


def test_phase_opening_then_middlegame() -> None:
    tracker = PhaseTracker(CFG.phases)
    board = chess.Board()
    assert tracker.phase_for(board) == "opening"
    board.fullmove_number = CFG.phases.opening_last_move
    assert tracker.phase_for(board) == "opening"
    board.fullmove_number = CFG.phases.opening_last_move + 1
    assert tracker.phase_for(board) == "middlegame"


def test_phase_endgame_is_sticky_and_overrides_opening() -> None:
    tracker = PhaseTracker(CFG.phases)
    # Xe + Tượng vs Xe = 13 => tàn cuộc, kể cả khi mới nước 5
    endgame = chess.Board("4k3/pp3r2/8/8/8/8/PP3B2/4K2R w - - 0 5")
    assert non_pawn_material(endgame, CFG.phases) == 13
    assert tracker.phase_for(endgame) == "endgame"
    # thế cờ nhiều quân hơn sau đó (không thể trong ván thật) vẫn giữ tàn cuộc
    assert tracker.phase_for(chess.Board()) == "endgame"


# --- thể thức và ván được tính ----------------------------------------------------------


@pytest.mark.parametrize(
    ("tc", "expected"),
    [
        ("15+0", "ultrabullet"),
        ("60+0", "bullet"),
        ("120+1", "bullet"),
        ("180+2", "blitz"),
        ("300+0", "blitz"),
        ("600+0", "rapid"),
        ("900+10", "rapid"),
        ("1800+0", "classical"),
        ("1/86400", "daily"),
        ("-", "daily"),
        ("?", None),
        (None, None),
        ("abc", None),
    ],
)
def test_time_class_from_control(tc: str | None, expected: str | None) -> None:
    assert time_class_from_control(tc, CFG.time_class) == expected


def test_initial_time_ms() -> None:
    assert initial_time_ms("600+5") == 600_000
    assert initial_time_ms("1/86400") is None
    assert initial_time_ms(None) is None


def test_counts_for_metrics() -> None:
    m = CFG.metrics
    assert counts_for_metrics("rapid", 30, m)
    assert not counts_for_metrics("bullet", 30, m)
    assert not counts_for_metrics("daily", 30, m)
    assert not counts_for_metrics("rapid", m.min_moves_for_metrics - 1, m)
    assert not counts_for_metrics(None, 30, m)
