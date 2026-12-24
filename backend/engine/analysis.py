"""Phân tích nền một ván: chấm điểm từng nước theo quy ước tính chỉ số.

Mỗi thế cờ P_k được phân tích một lần ở độ sâu đo (MultiPV=2). Điểm của nước đã đi tại P_k là
điểm của P_{k+1} lật góc nhìn (như Lichess), trừ khi nước đã đi trùng một trong hai biến của P_k.
Các nước sai của người dùng được phân tích lại ở độ sâu hiển thị để lưu top 3 biến.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import chess
import chess.pgn

from backend.core.config import AppConfig
from backend.engine.stockfish import Line
from backend.goals.metrics import (
    MoveClass,
    Phase,
    PhaseTracker,
    Score,
    classify_move,
    increment_ms,
    initial_time_ms,
    is_missed_tactic,
    is_recapture,
    win_probability,
    wp_drop,
)
from backend.tactics.explain import primary_motif, tactical_annotation
from backend.tactics.mindset import MindsetInput, MindsetResult, Threat, label_mistake, think_times
from backend.tactics.motifs import detect_motifs

MistakeKind = Literal["inaccuracy", "mistake", "blunder", "missed_tactic"]
ERROR_CLASSES: frozenset[str] = frozenset({"inaccuracy", "mistake", "blunder"})
MAX_PV_PLIES = 8

Analyse = Callable[[chess.Board, int, int], Awaitable[list[Line]]]
"""(board, depth, multipv) -> các biến, điểm từ góc nhìn bên đi."""

OnProgress = Callable[[str, int, int], None]
"""(giai đoạn, đã xong, tổng): ``positions`` = thế cờ ở độ sâu đo, ``mistakes`` = phân tích thêm nước sai."""


@dataclass(frozen=True)
class PositionEval:
    best: Line
    second: Line | None


@dataclass
class MoveRow:
    ply: int
    is_user_move: bool
    phase: Phase
    epd_before: str
    move: chess.Move
    san: str
    best: chess.Move
    best_san: str
    score_best: Score
    score_second: Score | None
    score_played: Score
    wp_best: float
    wp_second: float | None
    wp_played: float
    wp_drop: float
    move_class: MoveClass
    missed_tactic: bool
    clock_ms: int | None
    top_lines: list[dict[str, Any]] | None = None
    motifs: dict[str, Any] | None = None  # {"best", "refutation", "threat"}: {pv_uci, pv_san, motifs}
    think_ms: int | None = None
    mindset: MindsetResult | None = None

    @property
    def motif(self) -> str | None:
        return primary_motif(self.motifs, self.mistake_kind)

    @property
    def mistake_kind(self) -> MistakeKind | None:
        if not self.is_user_move:
            return None
        if self.move_class in ERROR_CLASSES:
            return self.move_class  # type: ignore[return-value]
        if self.missed_tactic:
            return "missed_tactic"
        return None


@dataclass
class GameAnalysis:
    rows: list[MoveRow]
    engine_version: str
    depth: int
    final_score: Score | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def terminal_score(board: chess.Board) -> Score | None:
    """Điểm của thế cờ đã kết thúc, từ góc nhìn bên đi; None nếu ván chưa kết thúc."""
    if board.is_checkmate():
        return Score(mate=0)
    if board.is_game_over(claim_draw=False):
        return Score(cp=0)
    return None


def score_to_text(score: Score) -> str:
    """Hiển thị điểm theo kiểu bàn cờ: +1.2, -0.4, #3, #-2."""
    if score.mate is not None:
        return f"#{score.mate}"
    assert score.cp is not None
    return f"{score.cp / 100:+.1f}"


def build_rows(
    moves: Sequence[chess.Move],
    evals: Sequence[PositionEval | Score],
    *,
    user_color: chess.Color,
    clocks_ms: Sequence[int | None],
    cfg: AppConfig,
    start: chess.Board | None = None,
) -> list[MoveRow]:
    """Ghép đánh giá từng thế cờ thành dòng chấm điểm cho từng nước.

    ``evals[k]`` là đánh giá thế cờ trước nước thứ k (k = 0..len(moves)): ``PositionEval`` nếu
    thế cờ còn nước đi, hoặc ``Score`` nếu là thế cờ kết thúc (chỉ có thể ở vị trí cuối).
    """
    if len(evals) != len(moves) + 1:
        raise ValueError("Cần đánh giá cho mọi thế cờ, kể cả thế cuối")
    board = start.copy() if start else chess.Board()
    tracker = PhaseTracker(cfg.phases)
    wp_cfg = cfg.winprob
    rows: list[MoveRow] = []

    for k, move in enumerate(moves):
        ev = evals[k]
        if not isinstance(ev, PositionEval):
            raise ValueError(f"Thế cờ trước nước {k + 1} không có biến phân tích")
        best_move = ev.best.move
        assert best_move is not None
        phase = tracker.phase_for(board)
        mover = board.turn

        score_best = ev.best.score
        score_second = ev.second.score if ev.second else None
        wp_best = win_probability(score_best, wp_cfg)
        wp_second = win_probability(score_second, wp_cfg) if score_second else None

        played_is_best = move == best_move
        if played_is_best:
            score_played = score_best
        elif ev.second is not None and move == ev.second.move:
            assert score_second is not None
            score_played = score_second
        else:
            nxt = evals[k + 1]
            next_score = nxt.best.score if isinstance(nxt, PositionEval) else nxt
            score_played = next_score.flipped()
        wp_played = wp_best if played_is_best else win_probability(score_played, wp_cfg)

        move_class = classify_move(
            played_is_best=played_is_best, wp_best=wp_best, wp_played=wp_played, cfg=cfg.classification
        )
        missed = is_missed_tactic(
            wp_best=wp_best,
            wp_second=wp_second,
            best_is_recapture=is_recapture(board, best_move),
            played_is_best=played_is_best,
            cfg=cfg.classification,
        )
        rows.append(
            MoveRow(
                ply=k + 1,
                is_user_move=mover == user_color,
                phase=phase,
                epd_before=board.epd(),
                move=move,
                san=board.san(move),
                best=best_move,
                best_san=board.san(best_move),
                score_best=score_best,
                score_second=score_second,
                score_played=score_played,
                wp_best=wp_best,
                wp_second=wp_second,
                wp_played=wp_played,
                wp_drop=0.0 if played_is_best else wp_drop(wp_best, wp_played),
                move_class=move_class,
                missed_tactic=missed,
                clock_ms=clocks_ms[k] if k < len(clocks_ms) else None,
            )
        )
        board.push(move)
    return rows


def lines_to_json(board: chess.Board, lines: Sequence[Line]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in lines:
        pv = list(line.pv[:MAX_PV_PLIES])
        b = board.copy()
        san: list[str] = []
        for mv in pv:
            san.append(b.san(mv))
            b.push(mv)
        out.append(
            {
                "cp": line.score.cp,
                "mate": line.score.mate,
                "pv_uci": [m.uci() for m in pv],
                "pv_san": san,
            }
        )
    return out


@dataclass(frozen=True)
class ParsedGame:
    moves: list[chess.Move]
    clocks_ms: list[int | None]
    headers: dict[str, str]
    start: chess.Board


def parse_pgn(pgn_text: str) -> ParsedGame:
    import io

    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("PGN không hợp lệ")
    if game.errors:
        raise ValueError(f"PGN lỗi: {game.errors[0]}")
    moves: list[chess.Move] = []
    clocks: list[int | None] = []
    for node in game.mainline():
        moves.append(node.move)
        clk = node.clock()
        clocks.append(round(clk * 1000) if clk is not None else None)
    return ParsedGame(moves=moves, clocks_ms=clocks, headers=dict(game.headers), start=game.board())


async def evaluate_positions(
    parsed: ParsedGame, *, analyse: Analyse, cfg: AppConfig, on_progress: OnProgress | None = None
) -> tuple[list[PositionEval | Score], list[chess.Board], int]:
    """Đánh giá mọi thế cờ của ván ở độ sâu đo (lượt đo chỉ số, dùng chung cho người dùng và benchmark).

    Trả (đánh giá từng thế cờ, các thế cờ, độ sâu thấp nhất thực đạt).
    """
    ecfg = cfg.engine
    n_positions = len(parsed.moves) + 1
    if on_progress is not None:
        on_progress("positions", 0, n_positions)
    board = parsed.start.copy()
    evals: list[PositionEval | Score] = []
    positions: list[chess.Board] = []
    reached = ecfg.metric_depth  # độ sâu thấp nhất thực đạt (giới hạn thời gian trên máy chậm)
    for move in [*parsed.moves, None]:
        positions.append(board.copy(stack=True))
        terminal = terminal_score(board)
        if terminal is not None:
            if move is not None:
                raise ValueError("PGN có nước đi sau khi ván đã kết thúc")
            evals.append(terminal)
        else:
            lines = await analyse(board, ecfg.metric_depth, ecfg.metric_multipv)
            if not lines:
                raise RuntimeError("Engine không trả về biến nào")
            if lines[0].depth is not None:
                reached = min(reached, lines[0].depth)
            evals.append(PositionEval(best=lines[0], second=lines[1] if len(lines) > 1 else None))
        if move is not None:
            board.push(move)
        if on_progress is not None:
            on_progress("positions", len(positions), n_positions)
    return evals, positions, reached


async def analyse_game(
    parsed: ParsedGame,
    *,
    user_color: chess.Color,
    analyse: Analyse,
    engine_version: str,
    cfg: AppConfig,
    on_progress: OnProgress | None = None,
    analyse_display: Analyse | None = None,
) -> GameAnalysis:
    """Phân tích cả ván: một lần mỗi thế cờ ở độ sâu đo, rồi phân tích lại các nước sai.

    ``analyse_display`` (mặc định = ``analyse``) chạy lượt phụ: biến hiển thị của nước sai và thế bỏ lượt.
    Lượt này không vào chỉ số nên được giới hạn thời gian chặt hơn (``engine.display_time_per_position_s``).
    """
    display = analyse_display or analyse

    def progress(stage: str, done: int, total: int) -> None:
        if on_progress is not None:
            on_progress(stage, done, total)

    ecfg = cfg.engine
    evals, positions, reached = await evaluate_positions(
        parsed, analyse=analyse, cfg=cfg, on_progress=on_progress
    )

    rows = build_rows(
        parsed.moves,
        evals,
        user_color=user_color,
        clocks_ms=parsed.clocks_ms,
        cfg=cfg,
        start=parsed.start,
    )
    to_check = [row for row in rows if row.mistake_kind is not None]
    progress("mistakes", 0, len(to_check))
    for done, row in enumerate(to_check, 1):
        pos = positions[row.ply - 1]
        lines = await display(pos, ecfg.display_depth, ecfg.display_multipv)
        row.top_lines = lines_to_json(pos, lines)
        after = evals[row.ply]  # thế cờ sau nước đã đi: biến tốt nhất của đối phương là biến phạt
        row.motifs = tactical_annotation(
            pos,
            row.move,
            best_pv=lines[0].pv if lines else (row.best,),
            refutation_pv=after.best.pv if isinstance(after, PositionEval) else (),
            max_plies=cfg.explain.line_plies,
        )
        # Luôn có khóa "threat" (None khi đang bị chiếu): phân biệt với kết quả phân tích bản cũ.
        row.motifs["threat"] = await _threat(pos, row.wp_best, display, cfg)
        progress("mistakes", done, len(to_check))
    assign_mindsets(rows, positions, parsed.headers.get("TimeControl"), cfg)

    last = evals[-1]
    final = last if isinstance(last, Score) else last.best.score
    return GameAnalysis(rows=rows, engine_version=engine_version, depth=reached, final_score=final)


def null_move_board(board: chess.Board) -> chess.Board | None:
    """Thế cờ như thể bên đi bỏ lượt; None nếu đang bị chiếu (bỏ lượt không hợp lệ)."""
    if board.is_check():
        return None
    null = chess.Board(board.fen())  # không giữ lịch sử: Stockfish không nhận nước rỗng
    null.turn = not null.turn
    null.ep_square = None
    return null if null.is_valid() else None


async def _threat(
    board: chess.Board, wp_best: float, analyse: Analyse, cfg: AppConfig
) -> dict[str, Any] | None:
    """Đe dọa của đối thủ ở thế cờ trước nước sai: phân tích thế bỏ lượt ở độ sâu đo."""
    null = null_move_board(board)
    if null is None:
        return None
    lines = await analyse(null, cfg.engine.metric_depth, 1)
    if not lines or not lines[0].pv:
        return None
    wp_if_pass = 100.0 - win_probability(lines[0].score, cfg.winprob)
    pv = list(lines[0].pv[: cfg.explain.line_plies])
    san: list[str] = []
    b = null.copy()
    for mv in pv:
        san.append(b.san(mv))
        b.push(mv)
    return {
        "wp_loss": round(max(0.0, wp_best - wp_if_pass), 2),
        "pv_uci": [m.uci() for m in pv],
        "pv_san": san,
        "motifs": detect_motifs(null, pv, max_plies=cfg.explain.line_plies),
    }


def assign_mindsets(
    rows: Sequence[MoveRow], positions: Sequence[chess.Board], time_control: str | None, cfg: AppConfig
) -> None:
    """Gắn thời gian nghĩ và nhãn tư duy cho các nước sai của người dùng (cần ``row.motifs``)."""
    initial = initial_time_ms(time_control)
    thinks = think_times(
        [r.clock_ms for r in rows], initial_ms=initial, increment_ms=increment_ms(time_control)
    )
    for row, think in zip(rows, thinks, strict=True):
        row.think_ms = think
    samples = [r.think_ms for r in rows if r.is_user_move and r.phase != "opening" and r.think_ms is not None]
    avg = sum(samples) / len(samples) if len(samples) >= cfg.mindset.min_think_samples else None
    low_time = initial * cfg.metrics.low_time_fraction if initial else None

    streak = 0
    for row in rows:
        if not row.is_user_move:
            continue
        if row.move_class == "inaccuracy" and row.phase == "middlegame" and not row.missed_tactic:
            streak += 1
        else:
            streak = 0
        if row.mistake_kind is None:
            continue
        ann = row.motifs or {}
        refutation = ann.get("refutation") or {}
        threat = ann.get("threat")
        ref_uci = refutation.get("pv_uci") or []
        row.mindset = label_mistake(
            MindsetInput(
                board=positions[row.ply - 1],
                move=row.move,
                best=row.best,
                kind=row.mistake_kind,
                move_class=row.move_class,
                phase=row.phase,
                missed_tactic=row.missed_tactic,
                wp_best=row.wp_best,
                wp_second=row.wp_second,
                refutation_first=chess.Move.from_uci(ref_uci[0]) if ref_uci else None,
                refutation_motifs=tuple(refutation.get("motifs") or ()),
                threat=(
                    Threat(wp_loss=threat["wp_loss"], move=chess.Move.from_uci(threat["pv_uci"][0]))
                    if threat and threat.get("pv_uci")
                    else None
                ),
                think_ms=row.think_ms,
                avg_think_ms=avg,
                clock_ms=row.clock_ms,
                low_time_ms=low_time,
                inaccuracy_streak=streak,
            ),
            cfg.mindset,
        )


def mistake_comment(row: MoveRow) -> dict[str, Any]:
    """Nhận xét theo mẫu (khóa i18n + tham số), render ở UI theo ngôn ngữ người dùng.

    Điểm hiển thị lấy từ góc nhìn người đi nước đó. Tên đòn (motif) bổ sung ở giai đoạn 2.
    """
    kind = row.mistake_kind
    return {
        "template": f"comment.{kind}",
        "params": {
            "played": row.san,
            "best": row.best_san,
            "best_eval": score_to_text(row.score_best),
            "played_eval": score_to_text(row.score_played),
            "wp_drop": round(row.wp_drop, 1),
            **({"motif": row.motif} if row.motif else {}),
        },
    }


def comment_json(row: MoveRow) -> str:
    return json.dumps(mistake_comment(row), ensure_ascii=False)
