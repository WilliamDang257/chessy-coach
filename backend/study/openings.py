"""Xếp nhóm bài khai cuộc: họ khai cuộc, nước đầu và kiểu thế cờ, suy ra từ nội dung bài.

Kiểu thế cờ theo cách phân loại quen dùng dựa trên nước đầu của hai bên: Open Game (1.e4 e5), Semi-Open Game
(1.e4, Đen đáp khác), Closed Game (1.d4 d5), Semi-Closed Game (1.d4, Đen đáp khác). Đây là nhãn của khai cuộc,
không phải đánh giá thế cờ sau đó đóng hay mở.
"""

from __future__ import annotations

from typing import Literal, get_args

from backend.study.models import Lesson

Character = Literal["open", "semi_open", "closed", "semi_closed"]
CHARACTERS: tuple[Character, ...] = get_args(Character)
# Họ khai cuộc học chung một nhóm dù chess-openings đặt tên khác nhau.
_GROUP = {"Queen's Gambit Declined": "Queen's Gambit", "Queen's Pawn Game": "London System"}


def group_of(lesson: Lesson) -> str:
    """Các bài cùng nhóm đứng cạnh nhau, ví dụ Ruy Lopez cầm Trắng và cầm Đen."""
    family = lesson.signals.openings[0].families[0] if lesson.signals.openings else lesson.id
    return _GROUP.get(family, family)


def first_moves(lesson: Lesson) -> list[str]:
    return lesson.overview.moves.split()[:2]


def character_of(lesson: Lesson) -> Character | None:
    moves = first_moves(lesson)
    if len(moves) < 2 or moves[0] not in ("e4", "d4"):
        return None
    if moves[0] == "e4":
        return "open" if moves[1] == "e5" else "semi_open"
    return "closed" if moves[1] == "d5" else "semi_closed"


def opening_info(lesson: Lesson) -> dict[str, str | None] | None:
    if lesson.topic != "openings":
        return None
    return {
        "group": group_of(lesson),
        "first_move": next(iter(first_moves(lesson)), None),
        "character": character_of(lesson),
    }
