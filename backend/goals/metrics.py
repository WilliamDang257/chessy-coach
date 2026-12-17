"""Quy ước tính chỉ số: nguồn duy nhất cho nhận xét trong ván, chỉ số và benchmark builder.

Xem docs/technical-design.md, mục "Quy ước tính chỉ số". Đổi bất kỳ quy ước nào ở đây thì
phải tăng ``METRICS_VERSION`` và dựng lại bảng mức chuẩn.

Mọi ngưỡng lấy từ cấu hình (``ClassificationConfig``, ``PhaseConfig``...), không hard-code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import chess

from backend.core.config import (
    ClassificationConfig,
    MetricsConfig,
    PhaseConfig,
    TimeClassConfig,
    WinProbConfig,
)

METRICS_VERSION = 1

MoveClass = Literal["best", "good", "inaccuracy", "mistake", "blunder"]
Phase = Literal["opening", "middlegame", "endgame"]
TimeClass = Literal["ultrabullet", "bullet", "blitz", "rapid", "classical", "daily"]

_PIECE_KEYS: dict[chess.PieceType, str] = {
    chess.QUEEN: "queen",
    chess.ROOK: "rook",
    chess.BISHOP: "bishop",
    chess.KNIGHT: "knight",
}


@dataclass(frozen=True)
class Score:
    """Điểm engine từ góc nhìn bên đi: ``cp`` (centipawn) hoặc ``mate`` (số nước tới chiếu hết,
    dương = bên đi chiếu hết đối thủ, âm = bên đi bị chiếu hết)."""

    cp: int | None = None
    mate: int | None = None

    def __post_init__(self) -> None:
        if (self.cp is None) == (self.mate is None):
            raise ValueError("Score cần đúng một trong cp hoặc mate")

    def flipped(self) -> Score:
        """Điểm từ góc nhìn bên kia."""
        if self.mate is not None:
            return Score(mate=-self.mate)
        assert self.cp is not None
        return Score(cp=-self.cp)


def win_probability(score: Score, cfg: WinProbConfig) -> float:
    """Xác suất thắng 0..100 từ góc nhìn bên đi (công thức của Lichess).

    Chiếu hết cho bên đi = 100, bị chiếu hết = 0. ``mate = 0`` nghĩa là bên đi đã bị chiếu hết.
    """
    if score.mate is not None:
        return 100.0 if score.mate > 0 else 0.0
    assert score.cp is not None
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-cfg.k * score.cp)) - 1.0)


def wp_drop(wp_best: float, wp_played: float) -> float:
    """Mức giảm xác suất thắng, đơn vị điểm %, không âm."""
    return max(0.0, wp_best - wp_played)


def classify_move(
    *, played_is_best: bool, wp_best: float, wp_played: float, cfg: ClassificationConfig
) -> MoveClass:
    """Phân loại nước theo mức giảm xác suất thắng.

    Thế cờ đã quyết định (vẫn thắng chắc, hoặc đã thua chắc) thì không phạt: xếp ``good``.
    """
    if played_is_best:
        return "best"
    if wp_best >= cfg.decided_win_best and wp_played >= cfg.decided_win_played:
        return "good"
    if wp_best <= cfg.decided_loss_best:
        return "good"
    drop = wp_drop(wp_best, wp_played)
    if drop >= cfg.blunder:
        return "blunder"
    if drop >= cfg.mistake:
        return "mistake"
    if drop >= cfg.inaccuracy:
        return "inaccuracy"
    return "good"


def is_recapture(board: chess.Board, move: chess.Move) -> bool:
    """``move`` ăn lại quân ngay trên ô mà đối thủ vừa ăn ở nước trước."""
    if not board.move_stack or not board.is_capture(move):
        return False
    prev = board.move_stack[-1]
    board.pop()
    try:
        prev_was_capture = board.is_capture(prev)
    finally:
        board.push(prev)
    return prev_was_capture and move.to_square == prev.to_square


def is_missed_tactic(
    *,
    wp_best: float,
    wp_second: float | None,
    best_is_recapture: bool,
    played_is_best: bool,
    cfg: ClassificationConfig,
) -> bool:
    """Có đòn bị bỏ lỡ: nước tốt nhất hơn hẳn nước tốt thứ hai, không phải chỉ là ăn lại quân,
    và người chơi không đi nước đó."""
    if played_is_best or wp_second is None or best_is_recapture:
        return False
    return wp_best - wp_second >= cfg.missed_tactic


def non_pawn_material(board: chess.Board, cfg: PhaseConfig) -> int:
    """Tổng giá trị quân không phải tốt và vua của cả hai bên."""
    total = 0
    for piece_type, key in _PIECE_KEYS.items():
        count = len(board.pieces(piece_type, chess.WHITE)) + len(board.pieces(piece_type, chess.BLACK))
        total += count * cfg.piece_values[key]
    return total


class PhaseTracker:
    """Gắn giai đoạn cho từng nước theo thứ tự trong ván.

    - Tàn cuộc: từ nước đầu tiên mà thế cờ trước nước đó có ``non_pawn_material`` <= ngưỡng;
      đã vào tàn cuộc thì không quay lại.
    - Khai cuộc: các nước đến hết nước ``opening_last_move``, trừ khi đã vào tàn cuộc.
    - Trung cuộc: phần còn lại.
    """

    def __init__(self, cfg: PhaseConfig) -> None:
        self._cfg = cfg
        self._in_endgame = False

    def phase_for(self, board_before: chess.Board) -> Phase:
        if not self._in_endgame and non_pawn_material(board_before, self._cfg) <= self._cfg.endgame_material:
            self._in_endgame = True
        if self._in_endgame:
            return "endgame"
        if board_before.fullmove_number <= self._cfg.opening_last_move:
            return "opening"
        return "middlegame"


def time_class_from_control(time_control: str | None, cfg: TimeClassConfig) -> TimeClass | None:
    """Suy ra thể thức từ tag PGN ``TimeControl`` (ví dụ ``600+5``, ``1/86400``, ``-``)."""
    if not time_control or time_control in {"?", "-"}:
        return "daily" if time_control == "-" else None
    if "/" in time_control:  # dạng "1/86400" = số nước / giây: cờ thư
        return "daily"
    base_str, _, inc_str = time_control.partition("+")
    try:
        base = int(base_str)
        inc = int(inc_str) if inc_str else 0
    except ValueError:
        return None
    total = base + cfg.estimated_moves * inc
    if total <= cfg.ultrabullet_max:
        return "ultrabullet"
    if total <= cfg.bullet_max:
        return "bullet"
    if total <= cfg.blitz_max:
        return "blitz"
    if total <= cfg.rapid_max:
        return "rapid"
    return "classical"


def initial_time_ms(time_control: str | None) -> int | None:
    """Thời gian ban đầu (ms) từ ``TimeControl``; None nếu không xác định."""
    if not time_control or "/" in time_control or time_control in {"?", "-"}:
        return None
    try:
        return int(time_control.partition("+")[0]) * 1000
    except ValueError:
        return None


def increment_ms(time_control: str | None) -> int:
    """Thời gian cộng thêm mỗi nước (ms) từ ``TimeControl``; 0 nếu không có."""
    if not time_control or "+" not in time_control:
        return 0
    try:
        return int(time_control.partition("+")[2]) * 1000
    except ValueError:
        return 0


def counts_for_metrics(time_class: str | None, full_moves: int, cfg: MetricsConfig) -> bool:
    """Ván có được tính vào chỉ số không: loại bullet, daily và ván quá ngắn."""
    if time_class is None or time_class in cfg.excluded_time_classes:
        return False
    return full_moves >= cfg.min_moves_for_metrics
