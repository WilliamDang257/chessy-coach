"""Nhóm chủ đề cho Elo puzzle (gộp từ nhãn Lichess) và nhãn giai đoạn.

Nhãn Lichess: https://github.com/lichess-org/lila/blob/master/translation/source/puzzleTheme.xml
"""

from __future__ import annotations

OVERALL = "overall"

THEME_GROUPS: dict[str, tuple[str, ...]] = {
    "mate": (
        "mate",
        "mateIn1",
        "mateIn2",
        "mateIn3",
        "mateIn4",
        "mateIn5",
        "backRankMate",
        "smotheredMate",
        "anastasiaMate",
        "arabianMate",
        "bodenMate",
        "doubleBishopMate",
        "dovetailMate",
        "hookMate",
        "killBoxMate",
        "vukovicMate",
        "balestraMate",
        "blindSwineMate",
        "cornerMate",
        "morphysMate",
        "operaMate",
        "pillsburysMate",
        "triangleMate",
    ),
    "fork": ("fork",),
    "pin": ("pin",),
    "skewer": ("skewer",),
    "discovered": ("discoveredAttack", "doubleCheck", "discoveredCheck"),
    "hanging": ("hangingPiece",),
    "trapped": ("trappedPiece",),
    "removal": ("capturingDefender", "deflection", "attraction", "interference", "clearance", "xRayAttack"),
    "intermezzo": ("intermezzo",),
    "sacrifice": ("sacrifice",),
    "defense": ("defensiveMove", "equality"),
    "quiet": ("quietMove", "zugzwang"),
    "attack": ("kingsideAttack", "queensideAttack", "exposedKing", "attackingF2F7"),
    "promotion": ("advancedPawn", "promotion", "underPromotion"),
    "endgame_pawn": ("pawnEndgame",),
    "endgame_rook": ("rookEndgame",),
    "endgame_minor": ("bishopEndgame", "knightEndgame"),
    "endgame_queen": ("queenEndgame", "queenRookEndgame"),
}
PHASE_THEMES = ("opening", "middlegame", "endgame")
# Nhãn Lichess không thuộc nhóm nào: mức lợi thế, độ dài lời giải, nguồn ván, nước đặc biệt.
OTHER_THEMES = (
    "advantage", "crushing", "equality", "mate", "oneMove", "short", "long", "veryLong",
    "master", "masterVsMaster", "superGM", "castling", "enPassant",
)  # fmt: skip

_GROUP_OF = {theme: group for group, themes in THEME_GROUPS.items() for theme in themes}


def group_of(theme: str) -> str | None:
    return _GROUP_OF.get(theme)


def groups_of(themes: list[str] | tuple[str, ...]) -> list[str]:
    """Các nhóm mà puzzle thuộc về (giữ thứ tự, không lặp); luôn kèm ``overall`` ở đầu."""
    out = [OVERALL]
    for t in themes:
        g = _GROUP_OF.get(t)
        if g is not None and g not in out:
            out.append(g)
    return out


KNOWN_THEMES = frozenset(
    [t for themes in THEME_GROUPS.values() for t in themes] + list(PHASE_THEMES) + list(OTHER_THEMES)
)
