"""Nhập ván từ file PGN (một hoặc nhiều ván).

- Nhận ID gốc từ tag ``[Link]``/``[Site]`` (chess.com/game/..., lichess.org/...) để chống trùng
  với ván đồng bộ; không có ID thì dùng ``fingerprint``.
- Màu quân của người dùng: theo username đã cấu hình, hoặc tham số ``color`` khi nhập.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Literal

import chess
import chess.pgn

from backend.core.config import AppConfig
from backend.goals.metrics import counts_for_metrics, time_class_from_control
from backend.sync.games_repo import GameRecord, Platform, fingerprint

CHESSCOM_RE = re.compile(r"chess\.com/(?:[a-z]{2}/)?game/(?:live/|daily/)?(\d+)", re.IGNORECASE)
LICHESS_RE = re.compile(r"lichess\.org/([A-Za-z0-9]{8})(?:[A-Za-z0-9]{4})?(?:/|$|\?|#)", re.IGNORECASE)

Color = Literal["white", "black"]


class PgnImportError(ValueError):
    """Lỗi nhập một ván; ``code`` dùng cho thông báo i18n."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ParsedImport:
    record: GameRecord
    index: int  # thứ tự ván trong file


def detect_platform_id(headers: chess.pgn.Headers) -> tuple[Platform, str | None]:
    for tag in ("Link", "Site"):
        value = headers.get(tag, "")
        if m := CHESSCOM_RE.search(value):
            return "chesscom", m.group(1)
        if m := LICHESS_RE.search(value + "/"):
            return "lichess", m.group(1)
    return "local", None


def _played_at(headers: chess.pgn.Headers) -> str:
    date = headers.get("UTCDate") or headers.get("Date") or "????.??.??"
    time = headers.get("UTCTime") or headers.get("StartTime") or "00:00:00"
    date = date.replace(".", "-")
    if "?" in date:
        return date
    return f"{date}T{time}Z"


def _termination(board: chess.Board, headers: chess.pgn.Headers) -> str | None:
    if board.is_checkmate():
        return "checkmate"
    if board.is_stalemate():
        return "stalemate"
    text = (headers.get("Termination") or "").lower()
    if "time" in text:
        return "timeout"
    if "resign" in text:
        return "resign"
    if "abandon" in text:
        return "abandoned"
    if "agree" in text or "repetition" in text or "insufficient" in text:
        return "draw"
    return text or None


def _result_for(color: Color, result_tag: str) -> Literal["win", "loss", "draw"] | None:
    if result_tag == "1/2-1/2":
        return "draw"
    if result_tag == "1-0":
        return "win" if color == "white" else "loss"
    if result_tag == "0-1":
        return "win" if color == "black" else "loss"
    return None


def _int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None


def resolve_color(headers: chess.pgn.Headers, usernames: list[str], override: Color | None) -> Color:
    if override is not None:
        return override
    names = {u.lower() for u in usernames if u}
    white = headers.get("White", "").lower()
    black = headers.get("Black", "").lower()
    if white in names and black not in names:
        return "white"
    if black in names and white not in names:
        return "black"
    raise PgnImportError("user_color_unknown", "Không xác định được bạn cầm quân màu nào trong ván này")


def parse_pgn_file(
    text: str, *, usernames: list[str], color: Color | None, cfg: AppConfig
) -> tuple[list[ParsedImport], list[tuple[int, PgnImportError]]]:
    """Đọc mọi ván trong file; trả về ván hợp lệ và lỗi theo thứ tự ván."""
    ok: list[ParsedImport] = []
    errors: list[tuple[int, PgnImportError]] = []
    stream = io.StringIO(text)
    index = 0
    while True:
        offset = stream.tell()
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        index += 1
        try:
            ok.append(
                ParsedImport(_to_record(game, text, offset, stream.tell(), usernames, color, cfg), index)
            )
        except PgnImportError as exc:
            errors.append((index, exc))
    if index == 0:
        errors.append((0, PgnImportError("pgn_empty", "File không có ván cờ nào")))
    return ok, errors


def _to_record(
    game: chess.pgn.Game,
    text: str,
    start: int,
    end: int,
    usernames: list[str],
    color_override: Color | None,
    cfg: AppConfig,
) -> GameRecord:
    if game.errors:
        raise PgnImportError("pgn_invalid", f"PGN lỗi: {game.errors[0]}")
    variant = game.headers.get("Variant", "Standard")
    if variant.lower() not in {"standard", "from position"} or game.headers.get("SetUp") == "1":
        raise PgnImportError("variant_unsupported", "Chỉ hỗ trợ cờ tiêu chuẩn từ thế ban đầu")
    moves = list(game.mainline_moves())
    if not moves:
        raise PgnImportError("pgn_no_moves", "Ván không có nước đi")
    headers = game.headers
    color = resolve_color(headers, usernames, color_override)
    result = _result_for(color, headers.get("Result", "*"))
    if result is None:
        raise PgnImportError("game_unfinished", "Ván chưa có kết quả")

    board = game.end().board()
    platform, pid = detect_platform_id(headers)
    time_class = time_class_from_control(headers.get("TimeControl"), cfg.time_class)
    white, black = headers.get("White", "?"), headers.get("Black", "?")
    full_moves = (len(moves) + 1) // 2
    user_elo = _int_or_none(headers.get("WhiteElo" if color == "white" else "BlackElo"))
    opp_elo = _int_or_none(headers.get("BlackElo" if color == "white" else "WhiteElo"))
    fp = None
    if platform == "local":
        fp = fingerprint(headers.get("Date", "?"), white, black, [m.uci() for m in moves])

    return GameRecord(
        platform=platform,
        platform_game_id=pid,
        source="import",
        pgn=text[start:end].strip(),
        played_at=_played_at(headers),
        time_class=time_class or "unknown",
        color=color,
        result=result,
        termination=_termination(board, headers),
        eco=headers.get("ECO") or None,
        opening_name=headers.get("Opening") or None,
        white_name=white,
        black_name=black,
        user_elo=user_elo,
        opp_elo=opp_elo,
        platform_eval=None,
        counts_for_metrics=counts_for_metrics(time_class, full_moves, cfg.metrics),
        fingerprint=fp,
    )
