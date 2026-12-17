"""Kiểm tra M6 bản thô trên ván thật (giai đoạn 2, cổng quyết định).

``report``: lấy các ván gần nhất của người dùng (tính chỉ số), phân tích lại ván nào chưa có nhãn tư duy,
rồi ghi
  - báo cáo markdown cho ``--blunders`` blunder gần nhất: tầng 1-3 của ``explain_move`` và nhãn tư duy,
    câu chữ lấy từ mẫu i18n của UI (``frontend/src/i18n/<lang>.json``);
  - bảng CSV ``--sheet-size`` nước sai gần nhất để gắn nhãn tay (cột ``human_label``).

``score``: đọc bảng đã gắn nhãn, tính tỷ lệ đúng của từng quy tắc và gợi ý ``disabled``/``medium_only``
cho mục ``[mindset]`` của config (quy tắc đúng dưới 70% thì tắt hoặc hạ xuống medium).

Chạy (app có thể đang mở; DB dùng WAL):
  python -m backend.tools.mindset_eval report --out reports/m6
  python -m backend.tools.mindset_eval score reports/m6/mindset_sheet.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from backend.api.games_query import game_explain
from backend.core.config import AppConfig, get_config
from backend.core.events import EventBus
from backend.core.jobs import JobQueue
from backend.core.paths import data_dir
from backend.db.database import open_database
from backend.engine.service import AnalysisService
from backend.engine.stockfish import StockfishProcess
from backend.openings.book import OpeningBook
from backend.tactics.mindset import LABELS

REPO = Path(__file__).resolve().parents[2]
I18N_DIR = REPO / "frontend" / "src" / "i18n"
SHEET_COLUMNS = [
    "mistake_id",
    "played_at",
    "game_url",
    "move",
    "kind",
    "fen",
    "best",
    "auto_label",
    "confidence",
    "matched",
    "auto_text",
    "human_label",
    "note",
]
ACCURACY_MIN = 0.70  # docs: quy tắc đúng dưới 70% thì tắt hoặc hạ xuống medium
MEDIUM_MIN = 0.50
MIN_SAMPLES = 5


# --- Câu theo mẫu i18n (bản Python của frontend/src/lib/explain.ts, chỉ dùng cho báo cáo) ---

FIGURINE = {
    "K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
    "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟",
}  # fmt: skip


class I18n:
    def __init__(self, lang: str) -> None:
        self.data = json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))

    def t(self, key: str, **params: Any) -> str:
        node: Any = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return key
            node = node[part]
        if not isinstance(node, str):
            return key
        return re.sub(r"\{\{(\w+)\}\}", lambda m: str(params.get(m.group(1), m.group(0))), node)


def piece_label(piece: str, square: str) -> str:
    return f"{FIGURINE.get(piece, piece)}{square}"


def _ref(value: Any) -> str:
    return piece_label(value["piece"], value["square"]) if isinstance(value, dict) else "?"


def line_text(tr: I18n, fact: dict[str, Any]) -> str:
    san = fact.get("pv_san") or []
    motifs = fact.get("motifs") or []
    has_n = any(m.startswith("mateIn") for m in motifs)
    names = [tr.t(f"motif.{m}") for m in motifs if not (m == "mate" and has_n)]
    text = " ".join(san)
    return f"{text} ({', '.join(names)})" if names else text


def render_fact(tr: I18n, fact: dict[str, Any], is_user_move: bool) -> str | None:
    kind = fact["type"]
    params: dict[str, Any] = {
        "piece": piece_label(fact["piece"], str(fact.get("to", "")))
        if isinstance(fact.get("piece"), str)
        else ""
    }
    key = f"explain.fact.{kind}"
    if kind == "capture":
        n = int(fact.get("see") or 0)
        key = "explain.fact." + ("capture_gain" if n > 0 else "capture_loss" if n < 0 else "capture_even")
        params["n"] = abs(n)
        params["captured"] = piece_label(str(fact.get("captured")), str(fact.get("to")))
    elif kind == "moves_into_attack":
        params["n"] = abs(int(fact.get("see") or 0))
    elif kind in {"attacks", "leaves_hanging", "defends"}:
        params["target"] = _ref(fact.get("target"))
    elif kind in {"refutation_line", "best_line"}:
        params["line"] = line_text(tr, fact)
    elif kind == "file_opened":
        params["files"] = ", ".join(fact.get("files") or [])
    else:
        own = fact.get("side") == "own"
        you = own if is_user_move else not own
        params["who"] = tr.t("explain.you") if you else tr.t("explain.opponent")
        params["squares"] = ", ".join(fact.get("squares") or [])
        params["before"] = fact.get("before", 0)
        params["after"] = fact.get("after", 0)
    text = tr.t(key, **params)
    return None if text == key else text


def mindset_text(tr: I18n, label: str | None, confidence: str | None) -> str:
    if not label:
        return ""
    text = tr.t("mindset.hint", text=tr.t(f"mindset.{label}"))
    return f"{text} {tr.t('mindset.unsure')}" if confidence == "medium" else text


# --- Chọn ván, phân tích lại khi cần ---


def needs_analysis(conn: sqlite3.Connection, game_id: int, status: str) -> bool:
    """Chưa phân tích, hoặc phân tích bằng bản trước nhãn tư duy (``motifs`` thiếu khóa ``threat``)."""
    if status != "done":
        return True
    for (motifs,) in conn.execute(
        "SELECT motifs FROM move_analysis WHERE game_id = ? AND motifs IS NOT NULL", (game_id,)
    ):
        if "threat" not in json.loads(motifs):
            return True
    return False


@dataclass
class Collected:
    blunders: list[sqlite3.Row]
    sheet: list[sqlite3.Row]
    games_seen: int
    games_analysed: int


MISTAKE_SQL = """
SELECT m.id, m.game_id, m.ply, m.kind, m.motif, m.mindset, m.mindset_confidence, m.mindset_matched,
       m.comment, a.best_uci, a.motifs,
       g.played_at, g.pgn, g.time_class, g.color, g.white_name, g.black_name, g.result
FROM mistakes m
JOIN games g ON g.id = m.game_id
JOIN move_analysis a ON a.game_id = m.game_id AND a.ply = m.ply
WHERE m.game_id = ? ORDER BY m.ply DESC
"""


async def collect(conn: sqlite3.Connection, cfg: AppConfig, *, blunders: int, sheet_size: int,
                  max_games: int, log: Any, analysed_only: bool = False) -> Collected:  # fmt: skip
    engine: StockfishProcess | None = None
    service: AnalysisService | None = None
    out = Collected(blunders=[], sheet=[], games_seen=0, games_analysed=0)
    games = conn.execute(
        "SELECT id, analysis_status FROM games WHERE counts_for_metrics = 1 ORDER BY played_at DESC LIMIT ?",
        (max_games,),
    ).fetchall()
    try:
        for game in games:
            if len(out.blunders) >= blunders and len(out.sheet) >= sheet_size:
                break
            stale = needs_analysis(conn, game["id"], game["analysis_status"])
            if stale and analysed_only:
                continue  # chỉ dùng ván đã phân tích bằng bản có nhãn tư duy
            out.games_seen += 1
            if stale:
                if service is None:
                    engine = StockfishProcess(
                        cfg.engine.resolved_path(),
                        threads=cfg.engine.background_threads(),
                        hash_mb=cfg.engine.hash_mb,
                        timeout_s=cfg.engine.request_timeout_s,
                        name="eval",
                    )
                    await engine.start()
                    queue = JobQueue(conn, retry_delays_s=cfg.sync.retry_delays_s)
                    service = AnalysisService(conn, engine, queue, EventBus(), cfg, OpeningBook.from_db(conn))
                log(f"Phân tích ván {game['id']} ({out.games_seen}/{len(games)})…")
                await service.analyze(game["id"])
                out.games_analysed += 1
            for m in conn.execute(MISTAKE_SQL, (game["id"],)).fetchall():
                if m["kind"] == "blunder" and len(out.blunders) < blunders:
                    out.blunders.append(m)
                # Bảng nhãn tay: mọi mistake/blunder/missed_tactic, inaccuracy chỉ khi có nhãn (no_plan).
                if len(out.sheet) < sheet_size and (m["kind"] != "inaccuracy" or m["mindset"]):
                    out.sheet.append(m)
    finally:
        if engine is not None:
            await engine.stop()
    return out


# --- Ghi báo cáo, bảng nhãn ---


def _game_of(m: sqlite3.Row) -> tuple[chess.pgn.Game, chess.Board, chess.Move]:
    game = chess.pgn.read_game(io.StringIO(m["pgn"]))
    assert game is not None
    board = game.board()
    moves = list(game.mainline_moves())
    for mv in moves[: m["ply"] - 1]:
        board.push(mv)
    return game, board, moves[m["ply"] - 1]


def move_label(board: chess.Board, move: chess.Move) -> str:
    dots = "." if board.turn == chess.WHITE else "..."
    return f"{board.fullmove_number}{dots} {board.san(move)}"


def game_url(game: chess.pgn.Game) -> str:
    link = game.headers.get("Link") or game.headers.get("Site") or ""
    return link if link.startswith("http") else ""


def comment_text(tr: I18n, comment_json: str) -> str:
    c = json.loads(comment_json)
    text = tr.t(c["template"], **c["params"])
    motif = c["params"].get("motif")
    return f"{text} [{tr.t(f'motif.{motif}')}]" if motif else text


def write_report(path: Path, conn: sqlite3.Connection, cfg: AppConfig, tr: I18n, col: Collected) -> None:
    labels = Counter(m["mindset"] or "—" for m in col.blunders)
    out: list[str] = [
        "# M6 bản thô: giải thích và nhãn tư duy trên blunder thật",
        "",
        f"{len(col.blunders)} blunder gần nhất từ {col.games_seen} ván "
        f"(phân tích lại {col.games_analysed} ván), "
        f"Stockfish độ sâu {cfg.engine.metric_depth}/{cfg.engine.display_depth}. Tầng 1–3 đúng như bảng "
        "Giải thích ở độ sâu *sâu* (có so với nước tốt nhất). Nhãn tư duy là giả thuyết.",
        "",
        "| Nhãn tư duy | Số blunder |",
        "| --- | --- |",
        *[f"| {label} | {n} |" for label, n in labels.most_common()],
        "",
    ]
    for i, m in enumerate(col.blunders, 1):
        game, board, move = _game_of(m)
        url = game_url(game)
        head = f"## {i}. {move_label(board, move)} — {m['white_name']} vs {m['black_name']}"
        out += [
            head,
            "",
            f"{m['played_at'][:10]} · {m['time_class']} · bạn cầm {m['color']} · {m['result']}"
            + (f" · [mở ván]({url})" if url else ""),
            "",
            f"FEN: `{board.fen()}`",
            "",
            f"**Nhận xét:** {comment_text(tr, m['comment'])}",
            "",
        ]
        exp = game_explain(
            conn, m["game_id"], m["ply"], depth="deep", mobility_delta=cfg.explain.mobility_delta
        )
        assert exp is not None
        for layer in ("direct", "direct_best", "tactical", "positional", "positional_best"):
            facts = exp["layers"].get(layer)
            if not isinstance(facts, list) or not facts:
                continue
            out.append(f"**{tr.t(f'explain.layer.{layer}')}**")
            out.append("")
            for fact in facts:
                text = render_fact(tr, fact, exp["is_user_move"])
                out.append(f"- {text}" if text else f"- `{fact['type']}` (chưa có mẫu câu)")
            out.append("")
        ann = json.loads(m["motifs"]) if m["motifs"] else {}
        threat = ann.get("threat")
        if threat:
            out += [
                f"**Đe dọa trước nước đi** (bỏ lượt mất {threat['wp_loss']} điểm %): {line_text(tr, threat)}",
                "",
            ]
        matched = matched_text(m)
        out += [
            "**Nhãn tư duy:** "
            + (
                f"{mindset_text(tr, m['mindset'], m['mindset_confidence'])} — `{m['mindset']}`"
                if m["mindset"]
                else "— (không quy tắc nào khớp)"
            ),
            "",
            *([f"Các quy tắc khớp: {matched}", ""] if matched else []),
            "Đúng / sai / ghi chú: …",
            "",
        ]
    path.write_text("\n".join(out), encoding="utf-8")


def matched_text(m: sqlite3.Row) -> str:
    matched: dict[str, str] = json.loads(m["mindset_matched"]) if m["mindset_matched"] else {}
    return ", ".join(f"{label} ({conf})" for label, conf in matched.items())


def write_sheet(path: Path, tr: I18n, rows: list[sqlite3.Row]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:  # BOM: Excel đọc đúng tiếng Việt
        w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        for m in rows:
            game, board, move = _game_of(m)
            w.writerow(
                {
                    "mistake_id": m["id"],
                    "played_at": m["played_at"][:10],
                    "game_url": game_url(game),
                    "move": move_label(board, move),
                    "kind": m["kind"],
                    "fen": board.fen(),
                    "best": board.san(chess.Move.from_uci(m["best_uci"])),
                    "auto_label": m["mindset"] or "",
                    "confidence": m["mindset_confidence"] or "",
                    "matched": matched_text(m),
                    "auto_text": mindset_text(tr, m["mindset"], m["mindset_confidence"]),
                    "human_label": "",
                    "note": "",
                }
            )


# --- Chấm bảng nhãn tay ---


@dataclass(frozen=True)
class RuleScore:
    rule: str
    n: int
    correct: int

    @property
    def accuracy(self) -> float:
        return self.correct / self.n if self.n else 0.0

    def suggestion(self) -> str | None:
        if self.n < MIN_SAMPLES or self.accuracy >= ACCURACY_MIN:
            return None
        return "medium_only" if self.accuracy >= MEDIUM_MIN else "disabled"


def score_sheet(path: Path) -> tuple[list[RuleScore], int, int]:
    """Tỷ lệ đúng của từng nhãn tự động (nhãn chính) so với ``human_label``.

    ``human_label`` để trống: bỏ qua dòng. ``none``: người gắn cho rằng không nhãn nào đúng.
    Trả (điểm từng quy tắc, số dòng đã chấm, số dòng không có nhãn tự động nhưng người gắn có nhãn).
    """
    per: dict[str, list[bool]] = {}
    scored = missed = 0
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            human = (row.get("human_label") or "").strip()
            if not human:
                continue
            if human != "none" and human not in LABELS:
                raise ValueError(f"mistake {row['mistake_id']}: nhãn không hợp lệ {human!r}")
            scored += 1
            auto = (row.get("auto_label") or "").strip()
            if not auto:
                missed += human != "none"
                continue
            per.setdefault(auto, []).append(auto == human)
    scores = [RuleScore(rule=r, n=len(v), correct=sum(v)) for r, v in sorted(per.items())]
    return scores, scored, missed


def score_report(path: Path) -> str:
    scores, scored, missed = score_sheet(path)
    lines = [f"Đã chấm {scored} dòng. Không có nhãn tự động nhưng người gắn có nhãn: {missed}.", ""]
    lines.append(f"{'quy tắc':<18}{'n':>4}{'đúng':>6}{'tỷ lệ':>8}  gợi ý")
    for s in scores:
        hint = s.suggestion() or ("(ít mẫu)" if s.n < MIN_SAMPLES else "giữ")
        lines.append(f"{s.rule:<18}{s.n:>4}{s.correct:>6}{s.accuracy:>8.0%}  {hint}")
    disabled = [s.rule for s in scores if s.suggestion() == "disabled"]
    medium = [s.rule for s in scores if s.suggestion() == "medium_only"]
    lines += [
        "",
        "Gợi ý cho config.toml:",
        "[mindset]",
        f"disabled = {json.dumps(disabled)}",
        f"medium_only = {json.dumps(medium)}",
    ]
    return "\n".join(lines)


# --- CLI ---


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.tools.mindset_eval", description=__doc__.split("\n")[0]
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    rep = sub.add_parser("report", help="phân tích ván cần thiết, ghi báo cáo và bảng nhãn tay")
    rep.add_argument("--db", type=Path, default=data_dir() / "chesscoach.db")
    rep.add_argument("--out", type=Path, default=REPO / "reports" / "m6")
    rep.add_argument("--blunders", type=int, default=20)
    rep.add_argument("--sheet-size", type=int, default=50)
    rep.add_argument("--max-games", type=int, default=60)
    rep.add_argument("--lang", choices=["vi", "en"], default="vi")
    rep.add_argument(
        "--analysed-only", action="store_true", help="không chạy Stockfish: chỉ dùng ván đã có nhãn tư duy"
    )
    sc = sub.add_parser("score", help="chấm bảng nhãn tay đã điền")
    sc.add_argument("sheet", type=Path)
    args = parser.parse_args(argv)

    if args.cmd == "score":
        print(score_report(args.sheet))
        return 0

    if not args.db.is_file():
        print(f"Không thấy DB: {args.db}", file=sys.stderr)
        return 1
    cfg = get_config()
    conn = open_database(args.db)
    col = asyncio.run(
        collect(
            conn,
            cfg,
            blunders=args.blunders,
            sheet_size=args.sheet_size,
            max_games=args.max_games,
            log=lambda msg: print(msg, flush=True),
            analysed_only=args.analysed_only,
        )
    )
    tr = I18n(args.lang)
    args.out.mkdir(parents=True, exist_ok=True)
    report = args.out / "mindset_report.md"
    sheet = args.out / "mindset_sheet.csv"
    write_report(report, conn, cfg, tr, col)
    write_sheet(sheet, tr, col.sheet)
    print(
        f"{len(col.blunders)} blunder, {len(col.sheet)} dòng nhãn tay; "
        f"phân tích lại {col.games_analysed} ván."
    )
    print(f"Báo cáo: {report}")
    print(f"Bảng nhãn tay: {sheet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
