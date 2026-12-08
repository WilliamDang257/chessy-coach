"""Response mẫu của Chess.com và Lichess (theo định dạng API công khai), dùng trong test."""

import json

RUY = (
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7"
)


def chesscom_pgn(game_id: str, white: str, black: str, result: str, date: str, time: str) -> str:
    return (
        f'[Event "Live Chess"]\n[Site "Chess.com"]\n[Date "{date}"]\n[White "{white}"]\n[Black "{black}"]\n'
        f'[Result "{result}"]\n[ECO "C84"]\n[UTCDate "{date}"]\n[UTCTime "{time}"]\n'
        f'[TimeControl "600"]\n[Link "https://www.chess.com/game/live/{game_id}"]\n\n'
        f"1. e4 {{[%clk 0:10:00]}} 1... e5 {{[%clk 0:09:59]}} {RUY[9:]} {result}\n"
    )


def _cc_game(game_id: str, white: dict, black: dict, end_time: int, **extra: object) -> dict:
    result = "1-0" if white["result"] == "win" else ("0-1" if black["result"] == "win" else "1/2-1/2")
    return {
        "url": f"https://www.chess.com/game/live/{game_id}",
        "pgn": chesscom_pgn(game_id, white["username"], black["username"], result, "2026.11.20", "10:00:00"),
        "time_control": "600",
        "end_time": end_time,
        "rated": True,
        "uuid": f"uuid-{game_id}",
        "time_class": "rapid",
        "rules": "chess",
        "white": white,
        "black": black,
        **extra,
    }


CC_ARCHIVES = {
    "archives": [
        "https://api.chess.com/pub/player/willy/games/2026/11",
        "https://api.chess.com/pub/player/willy/games/2026/12",
    ]
}
CC_NOV = {
    "games": [
        _cc_game(
            "1001",
            {"username": "Willy", "rating": 1500, "result": "win"},
            {"username": "opp1", "rating": 1480, "result": "resigned"},
            1795600000,
            accuracies={"white": 81.2, "black": 64.0},
        ),
        {
            **_cc_game(
                "1002",
                {"username": "Willy", "rating": 1500, "result": "win"},
                {"username": "opp2", "rating": 1480, "result": "checkmated"},
                1795600100,
            ),
            "rules": "chess960",
        },
    ]
}
CC_DEC = {
    "games": [
        _cc_game(
            "1003",
            {"username": "opp3", "rating": 1510, "result": "timeout", "@id": "x"},
            {"username": "willy", "rating": 1495, "result": "win"},
            1796200000,
        ),
        _cc_game(
            "1004",
            {"username": "opp4", "rating": 1490, "result": "agreed"},
            {"username": "willy", "rating": 1497, "result": "agreed"},
            1796300000,
        ),
    ]
}
CC_STATS = {
    "chess_rapid": {"last": {"rating": 1497, "date": 1796300000, "rd": 45}},
    "chess_blitz": {"last": {"rating": 1320, "date": 1796000000, "rd": 60}},
    "tactics": {"highest": {"rating": 1900}},
}


def _li_game(
    gid: str, *, winner: str | None, status: str = "mate", variant: str = "standard", created: int
) -> dict:
    return {
        "id": gid,
        "rated": True,
        "variant": variant,
        "speed": "rapid",
        "perf": "rapid",
        "createdAt": created,
        "lastMoveAt": created + 600_000,
        "status": status,
        "players": {
            "white": {"user": {"name": "Willy", "id": "willy"}, "rating": 1600, "analysis": {"acpl": 40}},
            "black": {"user": {"name": "Rival", "id": "rival"}, "rating": 1620},
        },
        **({"winner": winner} if winner else {}),
        "opening": {"eco": "C84", "name": "Ruy Lopez: Closed", "ply": 10},
        "clock": {"initial": 600, "increment": 5, "totalTime": 800},
        "pgn": f'[Event "Rated Rapid game"]\n[Site "https://lichess.org/{gid}"]\n[White "Willy"]\n'
        f'[Black "Rival"]\n[Result "*"]\n\n{RUY} *\n',
    }


LI_GAMES = [
    _li_game("AAAA1111", winner="white", created=1_795_000_000_000),
    _li_game("BBBB2222", winner=None, status="aborted", created=1_795_100_000_000),
    _li_game("CCCC3333", winner="black", variant="chess960", created=1_795_200_000_000),
    _li_game("DDDD4444", winner=None, status="draw", created=1_795_300_000_000),
]
LI_NDJSON = "\n".join(json.dumps(g) for g in LI_GAMES) + "\n"
LI_RATING_HISTORY = [
    {"name": "Bullet", "points": []},
    {"name": "Rapid", "points": [[2026, 10, 1, 1580], [2026, 11, 3, 1600]]},  # tháng đánh số từ 0
    {"name": "Puzzles", "points": [[2026, 11, 3, 1900]]},
]
