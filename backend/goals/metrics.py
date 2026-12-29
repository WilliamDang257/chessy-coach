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


# --- Chỉ số kỹ năng (docs/technical-design.md, "Danh mục chỉ số") ----------------------------------

PHASES: tuple[Phase, ...] = ("opening", "middlegame", "endgame")
MetricKey = tuple[str, str]  # (mã chỉ số, giai đoạn hoặc "all")

# Chiều tốt của chỉ số: +1 càng cao càng tốt, -1 càng thấp càng tốt.
METRIC_DIR: dict[str, int] = {
    "blunders_per_game": -1,
    "missed_tactic_rate": -1,
    "avg_wp_drop": -1,
    "theory_depth": 1,
    "wp_end_of_opening": 1,
    "conversion_rate": 1,
    "timeout_loss_rate": -1,
    "low_time_blunder_rate": -1,
}
PHASED_METRICS = frozenset({"blunders_per_game", "missed_tactic_rate", "avg_wp_drop"})


@dataclass(frozen=True)
class MoveStat:
    """Một nước đã chấm điểm, đủ để tính chỉ số (xác suất thắng từ góc nhìn bên đi nước đó)."""

    is_user: bool
    phase: Phase
    move_class: str
    wp_best: float
    wp_played: float
    wp_drop: float
    missed_tactic: bool  # có cơ hội đòn và không đi nước tốt nhất
    tactic_chance: bool  # có cơ hội đòn (dù đi đúng hay không)
    clock_ms: int | None


def tactic_chance(
    board: chess.Board, best: chess.Move, wp_best: float, wp_second: float | None, cfg: ClassificationConfig
) -> bool:
    """Thế cờ có cơ hội đòn: nước tốt nhất hơn hẳn nước thứ hai và không chỉ là ăn lại quân."""
    if wp_second is None or wp_best - wp_second < cfg.missed_tactic:
        return False
    return not is_recapture(board, best)


@dataclass
class GameStats:
    """Số liệu một ván từ góc nhìn một người chơi; chỉ số của cửa sổ ván gộp từ các số liệu này."""

    moves: dict[str, int]  # số nước của người chơi theo giai đoạn
    wp_drop_sum: dict[str, float]
    blunders: dict[str, int]
    tactic_chances: dict[str, int]
    tactics_missed: dict[str, int]
    theory_plies: int | None
    wp_end_of_opening: float | None
    had_advantage: bool
    won: bool
    lost_on_time: bool
    low_time_moves: int
    low_time_blunders: int


def game_stats(
    moves: list[MoveStat],
    *,
    result: str,  # win/loss/draw từ góc nhìn người chơi
    termination: str | None,
    left_theory_ply: int | None,
    initial_ms: int | None,
    cfg: MetricsConfig,
) -> GameStats:
    by_phase: dict[str, int] = {p: 0 for p in PHASES}
    drop: dict[str, float] = {p: 0.0 for p in PHASES}
    blunders: dict[str, int] = {p: 0 for p in PHASES}
    chances: dict[str, int] = {p: 0 for p in PHASES}
    missed: dict[str, int] = {p: 0 for p in PHASES}
    had_advantage = False
    wp_end_opening: float | None = None
    low_time = initial_ms * cfg.low_time_fraction if initial_ms else None
    low_moves = low_blunders = 0
    for k, m in enumerate(moves):
        # Xác suất thắng của người chơi ở thế cờ trước nước này.
        wp_user_before = m.wp_best if m.is_user else 100.0 - m.wp_best
        had_advantage = had_advantage or wp_user_before >= cfg.conversion_wp
        if m.phase == "opening" and (k + 1 == len(moves) or moves[k + 1].phase != "opening"):
            wp_end_opening = m.wp_played if m.is_user else 100.0 - m.wp_played
        if not m.is_user:
            continue
        by_phase[m.phase] += 1
        drop[m.phase] += m.wp_drop
        blunders[m.phase] += m.move_class == "blunder"
        chances[m.phase] += m.tactic_chance
        missed[m.phase] += m.missed_tactic
        if low_time is not None and m.clock_ms is not None and m.clock_ms < low_time:
            low_moves += 1
            low_blunders += m.move_class == "blunder"
    if moves and moves[-1].phase == "opening":
        wp_end_opening = None  # ván kết thúc ngay trong khai cuộc: không có "hết khai cuộc"
    theory = (left_theory_ply - 1) if left_theory_ply is not None else len(moves)
    return GameStats(
        moves=by_phase,
        wp_drop_sum=drop,
        blunders=blunders,
        tactic_chances=chances,
        tactics_missed=missed,
        theory_plies=theory,
        wp_end_of_opening=wp_end_opening,
        had_advantage=had_advantage,
        won=result == "win",
        lost_on_time=result == "loss" and termination == "timeout",
        low_time_moves=low_moves,
        low_time_blunders=low_blunders,
    )


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


# Mỗi ván quy về một vector đếm; chỉ số của cửa sổ là tỷ số giữa các tổng. Nhờ vậy bootstrap chỉ cần
# cộng vector, không phải duyệt lại từng ván cho mỗi lần lấy mẫu.
_PHASE_FIELDS = ("blunders", "reached", "wp_drop_sum", "moves", "tactics_missed", "tactic_chances")
_GAME_FIELDS = (
    "theory_sum", "theory_n", "end_wp_sum", "end_wp_n", "adv", "adv_won", "lost_on_time", "games",
    "low_time_blunders", "low_time_moves",
)  # fmt: skip
_INDEX: dict[tuple[str, str], int] = {
    **{(f, p): i * len(PHASES) + k for i, f in enumerate(_PHASE_FIELDS) for k, p in enumerate(PHASES)},
    **{(f, ""): len(_PHASE_FIELDS) * len(PHASES) + i for i, f in enumerate(_GAME_FIELDS)},
}


def game_vector(g: GameStats) -> list[float]:
    v = [0.0] * len(_INDEX)
    for p in PHASES:
        v[_INDEX[("blunders", p)]] = g.blunders[p]
        v[_INDEX[("reached", p)]] = 1.0 if g.moves[p] > 0 else 0.0
        v[_INDEX[("wp_drop_sum", p)]] = g.wp_drop_sum[p]
        v[_INDEX[("moves", p)]] = g.moves[p]
        v[_INDEX[("tactics_missed", p)]] = g.tactics_missed[p]
        v[_INDEX[("tactic_chances", p)]] = g.tactic_chances[p]
    game = {
        "theory_sum": g.theory_plies or 0,
        "theory_n": g.theory_plies is not None,
        "end_wp_sum": g.wp_end_of_opening or 0.0,
        "end_wp_n": g.wp_end_of_opening is not None,
        "adv": g.had_advantage,
        "adv_won": g.had_advantage and g.won,
        "lost_on_time": g.lost_on_time,
        "games": 1,
        "low_time_blunders": g.low_time_blunders,
        "low_time_moves": g.low_time_moves,
    }
    for f, value in game.items():
        v[_INDEX[(f, "")]] = float(value)
    return v


def metrics_from_totals(t: list[float]) -> dict[MetricKey, float]:
    """Chỉ số từ tổng vector đếm của một cửa sổ. Chỉ số có mẫu số 0 thì không có trong kết quả."""

    def tot(field: str, phases: tuple[str, ...]) -> float:
        return sum(t[_INDEX[(field, p)]] for p in phases)

    def g(field: str) -> float:
        return t[_INDEX[(field, "")]]

    out: dict[MetricKey, float | None] = {}
    if g("games") == 0:
        return {}
    for phase in (*PHASES, "all"):
        ps: tuple[str, ...] = PHASES if phase == "all" else (phase,)
        # Blunder / ván: theo giai đoạn thì chia cho số ván có nước của người chơi ở giai đoạn đó.
        reached = g("games") if phase == "all" else tot("reached", ps)
        out[("blunders_per_game", phase)] = _ratio(tot("blunders", ps), reached)
        out[("avg_wp_drop", phase)] = _ratio(tot("wp_drop_sum", ps), tot("moves", ps))
        out[("missed_tactic_rate", phase)] = _ratio(tot("tactics_missed", ps), tot("tactic_chances", ps))
    out[("theory_depth", "all")] = _ratio(g("theory_sum"), g("theory_n"))
    out[("wp_end_of_opening", "all")] = _ratio(g("end_wp_sum"), g("end_wp_n"))
    out[("conversion_rate", "all")] = _ratio(g("adv_won"), g("adv"))
    out[("timeout_loss_rate", "all")] = g("lost_on_time") / g("games")
    out[("low_time_blunder_rate", "all")] = _ratio(g("low_time_blunders"), g("low_time_moves"))
    return {k: v for k, v in out.items() if v is not None}


def metric_samples(games: list[GameStats]) -> dict[MetricKey, int]:
    """Số mẫu (mẫu số) của từng chỉ số trong cửa sổ: ván, nước đi hoặc cơ hội tactic tùy chỉ số."""
    t = _totals(games)

    def tot(field: str, phases: tuple[str, ...]) -> int:
        return int(sum(t[_INDEX[(field, p)]] for p in phases))

    def g(field: str) -> int:
        return int(t[_INDEX[(field, "")]])

    out: dict[MetricKey, int] = {}
    for phase in (*PHASES, "all"):
        ps: tuple[str, ...] = PHASES if phase == "all" else (phase,)
        out[("blunders_per_game", phase)] = g("games") if phase == "all" else tot("reached", ps)
        out[("avg_wp_drop", phase)] = tot("moves", ps)
        out[("missed_tactic_rate", phase)] = tot("tactic_chances", ps)
    out[("theory_depth", "all")] = g("theory_n")
    out[("wp_end_of_opening", "all")] = g("end_wp_n")
    out[("conversion_rate", "all")] = g("adv")
    out[("timeout_loss_rate", "all")] = g("games")
    out[("low_time_blunder_rate", "all")] = g("low_time_moves")
    return out


def _totals(games: list[GameStats]) -> list[float]:
    totals = [0.0] * len(_INDEX)
    for gs in games:
        totals = [a + b for a, b in zip(totals, game_vector(gs), strict=True)]
    return totals


def window_metrics(games: list[GameStats]) -> dict[MetricKey, float]:
    """Chỉ số của một cửa sổ ván. Chỉ số không tính được (mẫu số 0) thì không có trong kết quả."""
    return metrics_from_totals(_totals(games))


def bootstrap(
    games: list[GameStats], *, size: int, draws: int, quantiles: tuple[float, ...], seed: int = 0
) -> dict[MetricKey, list[float]]:
    """Phân phối chỉ số trên các cửa sổ ``size`` ván lấy lại có hoàn lại từ ``games``.

    Người dùng: ``size = len(games)``, phân vị 10/90 = khoảng tin cậy 80%. Bảng mức chuẩn: ``size`` =
    cửa sổ chỉ số (``metrics.window_games``), phân vị 25/50/75, để cùng thang với chỉ số người dùng.
    """
    import random

    if not games:
        return {}
    rng = random.Random(seed)
    vectors = [game_vector(gs) for gs in games]
    width = len(_INDEX)
    samples: dict[MetricKey, list[float]] = {}
    for _ in range(draws):
        totals = [0.0] * width
        for vec in (vectors[rng.randrange(len(vectors))] for _ in range(size)):
            for i in range(width):
                totals[i] += vec[i]
        for key, value in metrics_from_totals(totals).items():
            samples.setdefault(key, []).append(value)
    return {key: [_quantile(sorted(vals), q) for q in quantiles] for key, vals in samples.items()}


def _quantile(sorted_vals: list[float], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)
