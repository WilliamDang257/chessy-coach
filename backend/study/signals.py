"""Tín hiệu yếu từ ván thật để gợi ý bài học. Dùng đúng cửa sổ ván và số liệu của trang Hồ sơ.

Mỗi tín hiệu có mức yếu và độ tin cậy trong 0..1, kèm số liệu gốc để giao diện nêu lý do.
Số theo loại tàn cuộc (chỉ tốt / xe và tốt) chỉ dùng ở đây, không thuộc danh mục chỉ số có mức chuẩn.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any, Literal

import chess

from backend.core.config import AppConfig
from backend.goals.gap import Benchmarks, gap_value, to_lichess
from backend.goals.skills import window_game_ids
from backend.openings.book import family_of
from backend.profile.overview import ALL_GAMES, SCORE, opening_scores, profile_overview
from backend.study.content import StudyLibrary
from backend.study.grading import san_line
from backend.study.models import Lesson, LineExercise, Topic

EndgameKind = Literal["pawn", "rook"]
KIND_TOPIC: dict[EndgameKind, Topic] = {"pawn": "pawn_endgame", "rook": "rook_endgame"}
TOPIC_KIND: dict[str, EndgameKind] = {"pawn_endgame": "pawn", "rook_endgame": "rook"}
MAX_EXAMPLES = 3
_VALUES = {"Q": 9, "R": 5, "B": 3, "N": 3, "P": 1}

# (chỉ số, giai đoạn) của Hồ sơ -> chủ đề Study
_GENERAL: dict[tuple[str, str], tuple[Topic, ...]] = {
    ("avg_wp_drop", "opening"): ("openings",),
    ("theory_depth", "all"): ("openings",),
    ("wp_end_of_opening", "all"): ("openings",),
    ("avg_wp_drop", "middlegame"): ("middlegame",),
    ("blunders_per_game", "middlegame"): ("middlegame",),
    ("avg_wp_drop", "endgame"): ("pawn_endgame", "rook_endgame"),
    ("blunders_per_game", "endgame"): ("pawn_endgame", "rook_endgame"),
    ("conversion_rate", "all"): ("pawn_endgame", "rook_endgame"),
}


@dataclass(frozen=True)
class Signal:
    kind: str
    severity: float
    confidence: float
    data: dict[str, Any]
    topic: Topic | None = None  # áp dụng cho cả chủ đề
    lesson_ids: frozenset[str] = frozenset()  # hoặc cho đúng các bài này
    games: list[dict[str, int]] = field(default_factory=list)

    @property
    def strength(self) -> float:
        return self.severity * self.confidence

    def applies(self, lesson: Lesson) -> bool:
        return lesson.id in self.lesson_ids or (self.topic is not None and self.topic == lesson.topic)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, **self.data, "examples": self.games}


@dataclass(frozen=True)
class Evidence:
    signals: list[Signal]
    games: int  # số ván trong cửa sổ
    elo: int | None  # thang Lichess


def _clamp(x: float) -> float:
    return min(1.0, max(0.0, x))


def material(epd: str) -> str:
    """Quân mỗi bên không tính vua, bên mạnh trước: xe và tốt chống xe = ``RP-R``."""
    placement = epd.split()[0]
    order = "QRBNP"
    sides = [
        "".join(p * placement.count(p if white else p.lower()) for p in order) for white in (True, False)
    ]
    sides.sort(key=lambda s: (-sum(_VALUES[c] for c in s), s))
    return "-".join(sides)


def endgame_kind(epd: str) -> EndgameKind | None:
    pieces = set(material(epd)) - {"-"}
    if pieces == {"P"}:
        return "pawn"
    if "R" in pieces and pieces <= {"R", "P"}:
        return "rook"
    return None


@lru_cache(maxsize=256)
def _line_epds(moves: str) -> frozenset[str]:
    board = chess.Board()
    out = {board.epd()}
    for move in san_line(moves):
        board.push(move)
        out.add(board.epd())
    return frozenset(out)


def lesson_positions(lesson: Lesson) -> frozenset[str]:
    """Các thế cờ trên các biến khai cuộc của bài, trừ thế ban đầu (có trong mọi bài)."""
    lines = [e.moves for e in lesson.exercises if isinstance(e, LineExercise)]
    lines += [s.moves for s in lesson.sections if s.moves and s.fen is None]
    out: set[str] = set()
    for moves in lines:
        out |= _line_epds(moves)
    return frozenset(out - {chess.Board().epd()})


def _repertoire_rows(conn: sqlite3.Connection, lesson: Lesson) -> list[sqlite3.Row]:
    epds, colors = sorted(lesson_positions(lesson)), {o.color for o in lesson.signals.openings}
    if not epds or not colors:
        return []
    rows = conn.execute(
        f"SELECT * FROM repertoire WHERE epd IN ({','.join('?' * len(epds))})"
        " AND (user_status IS NULL OR user_status != 'removed') ORDER BY times DESC, id",
        epds,
    ).fetchall()
    return [r for r in rows if r["color"] in colors]


def repertoire_times(conn: sqlite3.Connection, library: StudyLibrary) -> dict[str, int]:
    """Số lần người dùng gặp các thế cờ của bài khai cuộc (xếp khai cuộc hay chơi lên đầu)."""
    out = {}
    for lid, x in library.lessons.items():
        if x.lesson.topic == "openings":
            out[lid] = sum(r["times"] for r in _repertoire_rows(conn, x.lesson))
    return out


def _endgame_moves(conn: sqlite3.Connection, ids: list[int]) -> dict[EndgameKind, list[sqlite3.Row]]:
    out: dict[EndgameKind, list[sqlite3.Row]] = {"pawn": [], "rook": []}
    marks = ",".join("?" * len(ids)) or "NULL"
    rows = conn.execute(
        "SELECT ma.game_id, ma.ply, ma.epd_before, ma.wp_drop, m.kind, g.played_at FROM move_analysis ma"
        " JOIN games g ON g.id = ma.game_id"
        " LEFT JOIN mistakes m ON m.game_id = ma.game_id AND m.ply = ma.ply"
        f" WHERE ma.is_user_move = 1 AND ma.phase = 'endgame' AND ma.game_id IN ({marks})"
        " ORDER BY g.played_at DESC, ma.ply",
        ids,
    )
    for r in rows:
        kind = endgame_kind(r["epd_before"])
        if kind is not None:
            out[kind].append(r)
    return out


def _mean_drop(rows: list[sqlite3.Row]) -> float:
    return sum(float(r["wp_drop"] or 0) for r in rows) / len(rows)


def collect(
    conn: sqlite3.Connection, cfg: AppConfig, benchmarks: Benchmarks, library: StudyLibrary
) -> Evidence:
    s = cfg.study
    overview = profile_overview(conn, cfg, benchmarks)
    tc = overview["time_class"]
    size = cfg.profile.default_games or ALL_GAMES
    ids = window_game_ids(conn, platform="all", time_class=tc, size=size)
    signals: list[Signal] = []

    def games_conf(n: float) -> float:
        return n / (n + s.confidence_games)

    # 1. Kết quả từng khai cuộc theo màu quân (đúng số của trang Hồ sơ)
    for o in opening_scores(conn, ids, s.opening_min_games):
        lessons = frozenset(
            lid
            for lid, x in library.lessons.items()
            if any(
                o["family"] in sig.families and o["color"] == sig.color for sig in x.lesson.signals.openings
            )
        )
        if lessons and o["score"] < 0.5:
            data = {k: o[k] for k in ("family", "color", "games", "score")}
            severity = _clamp((0.5 - o["score"]) / s.opening_bad_margin)
            signals.append(
                Signal("opening_result", severity, games_conf(o["games"]), data, lesson_ids=lessons)
            )

    # 2. Nước quen dùng mà engine đánh giá yếu
    for lid, x in library.lessons.items():
        weak = [r for r in _repertoire_rows(conn, x.lesson) if r["engine_ok"] == 0 and r["best_uci"]]
        if weak:
            r = max(weak, key=lambda w: (w["wp_drop"] or 0) * w["times"])
            board = chess.Board(f"{r['epd']} 0 1")
            data = {
                "color": r["color"],
                "ply": r["ply"],
                "move": board.san(chess.Move.from_uci(r["move_uci"])),
                "best": board.san(chess.Move.from_uci(r["best_uci"])),
                "times": r["times"],
            }
            severity = _clamp((r["wp_drop"] or 0) / cfg.classification.blunder)
            signals.append(
                Signal("repertoire", severity, games_conf(r["times"]), data, lesson_ids=frozenset({lid}))
            )

    # 3. Chỉ số của cả giai đoạn so với mức chuẩn. Chỉ số khai cuộc chỉ nói về các khai cuộc người dùng chơi.
    played = frozenset(lid for lid, times in repertoire_times(conn, library).items() if times > 0)
    user_drop: float | None = None
    endgame_ref: float | None = None
    for row in overview["skills"]:
        key = (row["metric"], row["phase"])
        b = row["benchmark"]
        if key == ("avg_wp_drop", "all"):
            user_drop = row["value"]
        if key == ("avg_wp_drop", "endgame") and b:
            endgame_ref = b["median"]
        if key not in _GENERAL or not b:
            continue
        gap = gap_value(row["value"], b["median"], b["p25"], b["p75"], row["dir"], 1.0)
        if gap > 0:
            data = {
                "metric": row["metric"],
                "phase": row["phase"],
                "value": row["value"],
                "median": b["median"],
                "band": overview["benchmark"]["band"],
            }
            conf = games_conf(row["sample_games"])
            for topic in _GENERAL[key]:
                severity = gap * s.general_weight
                if topic == "openings" and played:
                    signals.append(Signal("metric", severity, conf, data, lesson_ids=played))
                else:
                    signals.append(Signal("metric", severity, conf, data, topic=topic))

    # 4. Theo loại tàn cuộc, và đúng thế cờ của từng bài
    by_kind = _endgame_moves(conn, ids)
    reference = endgame_ref if endgame_ref is not None else user_drop
    for kind, rows in by_kind.items():
        if len(rows) >= s.endgame_min_moves and reference:
            value = _mean_drop(rows)
            data = {
                "endgame": kind,
                "value": round(value, 2),
                "reference": round(reference, 2),
                "benchmark": endgame_ref is not None,
                "moves": len(rows),
                "games": len({r["game_id"] for r in rows}),
            }
            severity = _clamp((value - reference) / reference)
            if severity > 0:
                conf = len(rows) / (len(rows) + s.confidence_moves)
                signals.append(Signal("endgame_kind", severity, conf, data, topic=KIND_TOPIC[kind]))
        errors: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for r in rows:
            if r["kind"] in cfg.review.mistake_kinds:
                errors[material(r["epd_before"])].append(r)
        for lid, x in library.lessons.items():
            hits = [r for m in x.lesson.signals.materials for r in errors.get(m, [])]
            if hits:
                games = [{"game_id": r["game_id"], "ply": r["ply"]} for r in hits[:MAX_EXAMPLES]]
                data = {"materials": x.lesson.signals.materials, "count": len(hits)}
                conf = games_conf(len({r["game_id"] for r in hits}))
                signals.append(Signal("positions", 1.0, conf, data, lesson_ids=frozenset({lid}), games=games))

    # 5. Elo puzzle tàn cuộc so với Elo puzzle chung
    ratings = {r["group"]: r for r in overview["puzzle_ratings"]}
    overall = ratings.get("overall")
    for kind, topic in KIND_TOPIC.items():
        group = ratings.get(f"endgame_{kind}")
        if group and overall and group["attempts"] >= s.puzzle_min_attempts:
            severity = _clamp((overall["rating"] - group["rating"]) / s.puzzle_bad_margin)
            if severity > 0:
                data = {
                    "group": group["group"],
                    "rating": group["rating"],
                    "overall": overall["rating"],
                    "attempts": group["attempts"],
                }
                signals.append(Signal("puzzle", severity, games_conf(group["attempts"]), data, topic=topic))

    elos = sorted(overview["elo"], key=lambda e: e["platform"] != "lichess")
    elo = to_lichess(elos[0]["current"], elos[0]["platform"], tc, cfg) if elos else None
    # Chênh lệch quá nhỏ không phải lý do để học.
    return Evidence([x for x in signals if x.strength >= s.min_need], len(ids), elo)


# --- trước/sau khi học --------------------------------------------------------------------------------------


def impact(conn: sqlite3.Connection, cfg: AppConfig, library: StudyLibrary) -> dict[str, dict[str, Any]]:
    """Chỉ số liên quan trong các ván trước và sau ngày học xong; chỉ trả khi mỗi phía đủ ván.

    Đây là so sánh trước/sau, không chứng minh thay đổi là do bài học."""
    out: dict[str, dict[str, Any]] = {}
    rows = conn.execute("SELECT lesson_id, completed_at FROM study_lessons WHERE completed_at IS NOT NULL")
    limit, need = cfg.profile.default_games, cfg.study.impact_min_games
    for r in rows.fetchall():
        x = library.lessons.get(r["lesson_id"])
        if x is None:
            continue
        sides = [
            _side(conn, x.lesson, r["completed_at"], op, order, limit)
            for op, order in (("<", "DESC"), (">=", "ASC"))
        ]
        if all(side["games"] >= need for side in sides):
            metric = "score" if x.lesson.topic == "openings" else "avg_wp_drop"
            out[r["lesson_id"]] = {"metric": metric, "before": sides[0], "after": sides[1]}
    return out


def _side(
    conn: sqlite3.Connection, lesson: Lesson, at: str, op: str, order: str, limit: int
) -> dict[str, Any]:
    datetime.fromisoformat(at)  # mốc do app ghi; hỏng thì báo lỗi thay vì so sánh chuỗi sai
    where = f"counts_for_metrics = 1 AND played_at {op} ? ORDER BY played_at {order}"
    if lesson.topic == "openings":
        wanted = {(f, o.color) for o in lesson.signals.openings for f in o.families}
        scores = [
            SCORE[g["result"]]
            for g in conn.execute(f"SELECT color, result, opening_name FROM games WHERE {where}", (at,))
            if g["opening_name"]
            and g["result"] in SCORE
            and (family_of(g["opening_name"]), g["color"]) in wanted
        ][:limit]
        return {"value": round(sum(scores) / len(scores), 3) if scores else None, "games": len(scores)}
    ids = [
        int(g[0])
        for g in conn.execute(f"SELECT id FROM games WHERE analysis_status = 'done' AND {where}", (at,))
    ][:limit]
    moves = _endgame_moves(conn, ids)[TOPIC_KIND[lesson.topic]]
    return {
        "value": round(_mean_drop(moves), 2) if moves else None,
        "games": len({m["game_id"] for m in moves}),
    }
