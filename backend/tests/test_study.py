"""Study: chấm bài, playout, điểm và trạng thái vững, lịch ôn, tín hiệu và gợi ý, API, nội dung phát hành."""

import json
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import httpx
import pytest
from fastapi.testclient import TestClient

from backend.core.config import APP_ROOT
from backend.db.database import open_database
from backend.endgame.tablebase import Tablebase, TablebaseUnavailable, TbEntry, TbMove, cache_key, parse
from backend.engine.stockfish import Line
from backend.goals.metrics import Score
from backend.openings.book import OpeningBook
from backend.study import grading, service
from backend.study.content import DEFAULT_DIR, REVIEWS, VERIFIED, StudyLibrary, content_hash, lesson_files
from backend.study.models import TOPICS, Lesson, LineExercise, MoveExercise, PlayoutExercise
from backend.study.openings import character_of, opening_info
from backend.study.quiz import KINDS, QuizBuilder
from backend.study.recommend import rank, recommendations
from backend.study.scoring import Attempt, lesson_progress, lesson_score
from backend.study.signals import Evidence, Signal, endgame_kind, material, repertoire_times
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of
from tools.study_builder.verify import Report, Verifier

T = {"vi": "chữ", "en": "text"}
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
KPK_WIN = "8/3k4/8/8/3PK3/8/8/8 w - - 0 1"


def lesson_raw(lid: str = "les", **over: Any) -> dict[str, Any]:
    base = {"prompt": T, "explanation": T}
    overview: dict[str, Any] = {"about": T, "white": T, "black": T, "principles": [T, T]}
    if over.get("topic") == "openings":
        overview |= {"moves": "e4 e5", "strengths": [T], "weaknesses": [T]}
    return {
        "id": lid,
        "topic": "pawn_endgame",
        "order": 1,
        "level": 1,
        "title": T,
        "intro": T,
        "overview": overview,
        "sources": ["x"],
        "sections": [{"title": T, "body": T}],
        "exercises": [
            {
                "id": "c",
                "type": "choice",
                "choices": [{"id": "a", "text": T}, {"id": "b", "text": T}],
                "answer": "b",
                **base,
            },
            {"id": "m", "type": "move", "key": True, "fen": KPK_WIN, "accept": ["Kd5"], **base},
            {"id": "w", "type": "wdl", "fen": KPK_WIN, "result": "win", **base},
            {
                "id": "p",
                "type": "playout",
                "fen": KPK_WIN,
                "goal": "win",
                "finish": "promotion",
                "max_moves": 20,
                **base,
            },
        ],
        **over,
    }


def lesson(lid: str = "les", **over: Any) -> Lesson:
    return Lesson.model_validate(lesson_raw(lid, **over))


def write_lessons(directory: Path, *raws: dict[str, Any], approved: bool = True) -> StudyLibrary:
    index = {}
    for raw in raws:
        (directory / raw["topic"]).mkdir(parents=True, exist_ok=True)
        text = json.dumps(raw)
        (directory / raw["topic"] / f"{raw['id']}.json").write_text(text, encoding="utf-8")
        index[raw["id"]] = {"hash": content_hash(raw), "checks": {}}
    (directory / VERIFIED).write_text(json.dumps(index), encoding="utf-8")
    if approved:
        (directory / REVIEWS).write_text(json.dumps(index), encoding="utf-8")
    return StudyLibrary.load(directory)


# --- tablebase -------------------------------------------------------------------------------------


def test_parse_flips_moves_and_treats_cursed_win_as_draw() -> None:
    entry = parse(
        {"category": "cursed-win", "moves": [{"uci": "a1a2", "category": "blessed-loss"},
                                             {"uci": "a1b1", "category": "win"}]}
    )  # fmt: skip
    assert entry.result == "draw"
    assert entry.moves == (TbMove("a1a2", "draw"), TbMove("a1b1", "loss"))
    assert entry.keeping() == ["a1a2"]
    with pytest.raises(TablebaseUnavailable):
        parse({"category": "maybe-win", "moves": []})


async def test_tablebase_caches_sends_only_fen_and_backs_off(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if len(calls) > 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"category": "win", "moves": [{"uci": "e4d5", "category": "loss"}]})

    conn = open_database(tmp_path / "a.db")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        tb = Tablebase(conn, http, CFG.tablebase)
        board = chess.Board(KPK_WIN)
        assert (await tb.probe(board)).keeping() == ["e4d5"]
        assert (await tb.probe(board)).result == "win" and len(calls) == 1  # lần hai lấy từ cache
        assert dict(calls[0].url.params) == {"fen": cache_key(board)}
        other = chess.Board("8/3k4/8/8/3PK3/8/8/8 b - - 0 1")
        for _ in range(2):  # 429 rồi ngừng gọi, không dội thêm yêu cầu
            with pytest.raises(TablebaseUnavailable):
                await tb.probe(other)
        assert len(calls) == 2
        with pytest.raises(TablebaseUnavailable):
            await tb.probe(chess.Board())  # quá 7 quân: không gọi mạng
        assert len(calls) == 2


# --- chấm từng dạng --------------------------------------------------------------------------------


def test_grade_answer() -> None:
    choice, move, wdl, _ = lesson().exercises
    assert grading.grade_answer(choice, "b") and not grading.grade_answer(choice, "a")  # type: ignore[arg-type]
    assert grading.grade_answer(move, "e4d5") and not grading.grade_answer(move, "d4d5")  # type: ignore[arg-type]
    assert grading.grade_answer(wdl, "win") and not grading.grade_answer(wdl, None)  # type: ignore[arg-type]


def test_every_accepted_move_is_correct() -> None:
    raw = lesson_raw()
    raw["exercises"][1]["accept"] = ["Kd5", "Kf4"]
    move = Lesson.model_validate(raw).exercises[1]
    assert all(grading.grade_answer(move, u) for u in ("e4d5", "e4f4"))  # type: ignore[arg-type]


class FakeTb:
    """Tra kết quả theo hàm; ``down=True`` giả lập mất mạng."""

    def __init__(self, judge: Any, down: bool = False) -> None:
        self.judge, self.down = judge, down

    def supports(self, board: chess.Board) -> bool:
        return True

    async def probe(self, board: chess.Board) -> TbEntry:
        if self.down:
            raise TablebaseUnavailable("network")
        flip = {"win": "loss", "draw": "draw", "loss": "win"}
        moves = []
        for m in board.legal_moves:
            board.push(m)
            moves.append(TbMove(m.uci(), flip[self.judge(board)]))  # type: ignore[arg-type]
            board.pop()
        order = {"win": 0, "draw": 1, "loss": 2}
        return TbEntry(self.judge(board), tuple(sorted(moves, key=lambda x: order[x.result])))


class FakeEngine:
    def __init__(self, cp: int | None) -> None:
        self.cp = cp

    async def analyse(self, board: chess.Board, **_: Any) -> list[Line]:
        if self.cp is None:
            raise RuntimeError("chưa cài engine")
        return [Line(Score(cp=self.cp), (next(iter(board.legal_moves)),))]


def white_wins_unless(bad: str) -> Any:
    """Trắng thắng ở mọi thế, trừ khi nước gần nhất là ``bad``."""

    def judge(board: chess.Board) -> str:
        if bad in [m.uci() for m in board.move_stack]:
            return "draw"
        return "win" if board.turn == chess.WHITE else "loss"

    return judge


def playout(**over: Any) -> PlayoutExercise:
    return PlayoutExercise.model_validate(lesson_raw()["exercises"][3] | over)


async def step(e: PlayoutExercise, moves: list[str], move: str, tb: Any, engine: Any = None) -> grading.Step:
    return await grading.playout_step(e, moves, move, tb=tb, engine=engine or FakeEngine(None), cfg=CFG)


async def test_playout_continue_then_lose_the_win() -> None:
    tb = FakeTb(white_wins_unless("d4d5"))
    ok = await step(playout(), [], "e4d5", tb)
    assert ok.status == "continue" and ok.reply is not None and ok.method == "tablebase" and not ok.recorded
    bad = await step(playout(), [], "d4d5", tb)
    assert (bad.status, bad.reason) == ("failed", "result_lost") and bad.recorded
    assert bad.good_moves and "d5" not in bad.good_moves


async def test_playout_promotion_mate_and_move_limit() -> None:
    tb = FakeTb(white_wins_unless("-"))
    promo = playout(fen="7k/3P4/4K3/8/8/8/8/8 w - - 0 1")
    assert (await step(promo, [], "d7d8q", tb)).reason == "promotion"
    mate = playout(fen="7k/8/6K1/8/8/8/8/Q7 w - - 0 1", finish="mate")
    assert (await step(mate, [], "a1a8", FakeTb(white_wins_unless("-")))).reason == "checkmate"
    slow = await step(playout(max_moves=1), [], "e4d5", tb)
    assert (slow.status, slow.reason) == ("failed", "too_slow")


async def test_playout_hold_follows_plan_and_finishes() -> None:
    tb = FakeTb(lambda b: "draw")
    e = playout(fen="8/8/3k4/8/3PK3/8/8/8 b - - 0 1", goal="draw", finish="hold", max_moves=2, plan=["d4d5"])
    first = await step(e, [], "d6e6", tb)
    assert first.status == "continue" and first.reply == {"uci": "d4d5", "san": "d5+"}
    assert (await step(e, ["d6e6", "d4d5"], "e6d6", tb)).reason == "held"


async def test_playout_offline_uses_engine_and_reports_when_none() -> None:
    tb = FakeTb(None, down=True)
    won = await step(playout(), [], "e4d5", tb, FakeEngine(-900))  # đối thủ (bên phải đi) thua
    assert won.status == "continue" and won.method == "engine"
    lost = await step(playout(), [], "e4d5", tb, FakeEngine(0))
    assert lost.status == "failed"
    with pytest.raises(Exception, match="thiếu tablebase và engine"):
        await step(playout(), [], "e4d5", tb)


async def test_playout_rejects_illegal_moves() -> None:
    with pytest.raises(Exception, match="không hợp lệ"):
        await step(playout(), ["e4d5"], "a2a4", FakeTb(white_wins_unless("-")))


def italian(**over: Any) -> LineExercise:
    return LineExercise.model_validate(
        {"id": "l", "type": "line", "color": "white", "moves": "e4 e5 Nf3 Nc6 Bc4", "name": "Italian Game",
         "prompt": T, "explanation": T, **over}
    )  # fmt: skip


def _outside_book(board: chess.Board, move: chess.Move, book: Any) -> bool:
    after = board.copy()
    after.push(move)
    return book.lookup(after) is None


def test_line_step(client: TestClient) -> None:  # noqa: F811
    book = ctx_of(client).book
    e = italian()
    first = grading.line_step(e, [], "e2e4", book)
    assert first.status == "continue" and first.reply == {"uci": "e7e5", "san": "e5"}
    other = grading.line_step(e, ["e2e4", "e7e5"], "b1c3", book)  # Vienna: vẫn là lý thuyết
    assert other.status == "other_theory" and not other.recorded
    board = chess.Board()
    for san in ("e4", "e5"):
        board.push_san(san)
    unknown = next(m for m in board.legal_moves if _outside_book(board, m, book))
    wrong = grading.line_step(e, ["e2e4", "e7e5"], unknown.uci(), book)
    assert wrong.status == "failed" and wrong.good_moves == ["Nf3"]
    last = grading.line_step(e, ["e2e4", "e7e5", "g1f3", "b8c6"], "f1c4", book)
    assert last.status == "done" and last.reply is None
    black = italian(color="black", moves="e4 e5 Nf3 Nc6")
    assert grading.line_lead(black) == ["e2e4"]
    assert grading.line_step(black, ["e2e4"], "e7e5", book).reply == {"uci": "g1f3", "san": "Nf3"}


# --- điểm và "đã vững" -----------------------------------------------------------------------------


def attempts(scores: dict[str, float], at: datetime = NOW) -> dict[str, Attempt]:
    return {f"les.{k}": Attempt(f"les.{k}", v, at) for k, v in scores.items()}


def test_lesson_score_uses_weights() -> None:
    les = lesson()  # trọng số 1 + 1 + 1 + 3
    assert lesson_score(les, attempts({"c": 1, "m": 1, "w": 1}), CFG.study) == 50
    assert lesson_score(les, attempts({"p": 0.5}), CFG.study) == 25


def test_mastery_needs_a_correct_review_after_a_week() -> None:
    les = lesson()
    full = {"c": 1.0, "m": 1.0, "w": 1.0, "p": 1.0}
    state = lambda latest: lesson_progress(les, latest, NOW, CFG.study).state  # noqa: E731
    assert lesson_progress(les, {}, None, CFG.study).state == "new"
    assert state(attempts({"c": 1})) == "learning"
    assert state(attempts(full)) == "completed"  # điểm 100 nhưng chưa ôn lại
    days = CFG.study.mastery_days
    early = attempts(full) | attempts({"m": 1}, NOW + timedelta(days=days - 0.1))
    assert state(early) == "completed"
    later = NOW + timedelta(days=days)
    assert state(attempts(full) | attempts({"m": 1}, later)) == "mastered"
    assert state(attempts(full) | attempts({"m": 0}, later)) == "completed"  # ôn sai: mất trạng thái


def test_record_attempt_schedules_wrong_and_key_exercises(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "a.db")
    les = lesson()
    ex = {e.id: e for e in les.exercises}

    def do(
        name: str, correct: bool = True, tries: int = 1, source: Any = "lesson", now: datetime = NOW
    ) -> Any:
        return service.record_attempt(
            conn,
            CFG,
            les,
            ex[name],
            correct=correct,
            tries=tries,
            hint=False,
            source=source,
            seconds=5,
            now=now,
        )

    def cards() -> dict[str, Any]:
        return {r["exercise_id"]: r for r in conn.execute("SELECT * FROM study_cards")}

    assert do("c", correct=False)["score"] == 0
    assert do("c", tries=2)["score"] == 0.5  # thử lại đúng: nửa điểm, lịch ôn không đổi
    assert set(cards()) == {"les.c"} and cards()["les.c"]["reps"] == 1
    assert service.parse_iso(cards()["les.c"]["due"]) >= NOW + timedelta(hours=12)  # không đến hạn ngay
    do("m"), do("w")
    assert set(cards()) == {"les.c"}
    out = do("p")
    assert out["progress"]["state"] == "completed"
    assert set(cards()) == {"les.c", "les.m"}  # học xong: bài cốt lõi vào lịch
    do("m", source="review", now=NOW + timedelta(days=8))
    assert cards()["les.m"]["reps"] == 2
    latest = {a.exercise_id: a for a in service._attempts(conn)}
    assert lesson_progress(les, latest, NOW, CFG.study).state == "mastered"
    assert lesson_score(les, latest, CFG.study) == 92


# --- tín hiệu và gợi ý -----------------------------------------------------------------------------


def test_material_and_endgame_kind() -> None:
    assert material("3k4/3P4/3K4/8/8/8/2r5/5R2 w - -") == "RP-R"
    assert material("8/8/8/3k4/8/3K4/3p4/8 w - -") == "P-"
    assert endgame_kind("8/8/8/3k4/8/3K4/3p4/8 w - -") == "pawn"
    assert endgame_kind("3k4/3P4/3K4/8/8/8/2r5/5R2 w - -") == "rook"
    assert endgame_kind("3k4/3P4/3K4/8/8/8/2r5/5B2 w - -") is None
    assert endgame_kind("3k4/8/3K4/8/8/8/8/8 w - -") is None


def library(*lessons: Lesson) -> StudyLibrary:
    from backend.study.content import Loaded

    return StudyLibrary({x.id: Loaded(x, "approved", {}) for x in lessons})


def rank_with(lib: StudyLibrary, signals: list[Signal], latest: Any = None, **kw: Any) -> dict[str, Any]:
    done = kw.get("done", {})
    progress = {
        lid: lesson_progress(x.lesson, latest or {}, done.get(lid), CFG.study)
        for lid, x in lib.lessons.items()
    }
    ev = Evidence(signals, 30, kw.get("elo"))
    return rank(ev, lib, progress, kw.get("dismissed", set()), CFG, 3)


def test_rank_prefers_stronger_signal_and_gives_reason() -> None:
    lib = library(lesson("a"), lesson("b", order=2), lesson("r", topic="rook_endgame"))
    sig = Signal("positions", 1.0, 0.5, {"count": 4}, lesson_ids=frozenset({"b"}))
    out = rank_with(lib, [sig])
    assert out["personalized"] and out["items"][0]["lesson_id"] == "b"
    assert out["items"][0]["reasons"] == [{"kind": "positions", "count": 4, "examples": []}]
    assert [i["reasons"][0]["kind"] for i in out["items"][1:]] == ["path", "path"]


def test_rank_without_data_falls_back_to_the_basic_path() -> None:
    lib = library(*(lesson(f"p{i}", order=i) for i in range(4)), lesson("r", topic="rook_endgame"))
    out = rank_with(lib, [])
    assert not out["personalized"]
    assert [i["lesson_id"] for i in out["items"]] == ["p0", "r", "p1"]  # tối đa 2 bài mỗi chủ đề


def test_rank_skips_mastered_and_dismissed_and_asks_prerequisite_first() -> None:
    sig = Signal("endgame_kind", 1.0, 0.8, {}, topic="pawn_endgame")
    full = attempts({"c": 1, "m": 1, "w": 1, "p": 1}, NOW + timedelta(days=8))
    out = rank_with(library(lesson()), [sig], full, done={"les": NOW})
    assert out["items"] == []
    assert rank_with(library(lesson()), [sig], dismissed={"les"})["items"] == []
    lib = library(lesson("base", topic="rook_endgame"), lesson("adv", requires=["base"]))
    first = rank_with(lib, [sig])["items"][0]
    assert first["lesson_id"] == "base" and first["prerequisite_for"] == T


def test_rank_level_fit() -> None:
    sig = Signal("endgame_kind", 1.0, 0.8, {}, topic="pawn_endgame")
    lib = library(lesson("hard", level=3), lesson("easy", order=2))
    assert rank_with(lib, [sig], elo=1000)["items"][0]["lesson_id"] == "easy"


def seed_games(conn: Any, n: int, score: str, *, opening: str = "Italian Game", start: int = 0) -> None:
    for i in range(start, start + n):
        conn.execute(
            "INSERT INTO games (platform, platform_game_id, source, pgn, played_at, time_class, color,"
            " result, opening_name, counts_for_metrics, analysis_status, created_at)"
            " VALUES ('lichess', ?, 'sync', '', ?, 'rapid', 'white', ?, ?, 1, 'done', '')",
            (f"g{i}", f"2026-11-{1 + i % 28:02d}T10:00:00Z", score, opening),
        )


def opening_lesson() -> dict[str, Any]:
    raw = lesson_raw(
        "it", topic="openings", signals={"openings": [{"families": ["Italian Game"], "color": "white"}]}
    )
    raw["exercises"].append(
        {"id": "l", "type": "line", "color": "white", "moves": "e4 e5 Nf3 Nc6 Bc4", "name": "Italian Game",
         "prompt": T, "explanation": T}
    )  # fmt: skip
    return raw


def test_opening_signal_matches_profile_numbers(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ctx = ctx_of(client)
    ctx.study = write_lessons(tmp_path / "s", opening_lesson())
    seed_games(ctx.conn, CFG.study.opening_min_games - 1, "loss")
    assert client.get("/api/study/recommendations").json()["personalized"] is False  # chưa đủ ván
    seed_games(ctx.conn, 5, "loss", start=50)
    seed_games(ctx.conn, 1, "win", start=90)
    out = client.get("/api/study/recommendations").json()
    reason = out["items"][0]["reasons"][0]
    worst = client.get("/api/profile").json()["openings"]["worst"][0]
    assert out["personalized"] and reason["kind"] == "opening_result"
    assert {k: reason[k] for k in ("family", "color", "games", "score")} == worst
    client.post("/api/study/lessons/it/dismiss")
    assert client.get("/api/study/recommendations").json()["items"] == []


def test_no_games_gives_basic_path(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ctx = ctx_of(client)
    ctx.study = write_lessons(tmp_path / "s", lesson_raw())
    out = client.get("/api/study/recommendations").json()
    assert out == {"personalized": False, "games": 0, "items": out["items"]}
    assert out["items"][0]["reasons"][0]["kind"] == "path"


def test_repertoire_orders_openings(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ctx = ctx_of(client)
    other = lesson_raw("aa", topic="openings", order=0)
    ctx.study = write_lessons(tmp_path / "s", opening_lesson(), other)
    board = chess.Board()
    for san in ("e4", "e5"):
        board.push_san(san)
    ctx.conn.execute(
        "INSERT INTO repertoire (color, epd, ply, move_uci, times, share, engine_ok, wp_drop, best_uci,"
        " updated_at) VALUES ('white', ?, 3, 'g1f3', 9, 1, 0, 12, 'b1c3', '')",
        (board.epd(),),
    )
    assert repertoire_times(ctx.conn, ctx.study) == {"it": 9, "aa": 0}
    lessons = client.get("/api/study").json()["lessons"]
    assert [x["id"] for x in lessons] == ["it", "aa"]
    bench: Any = type("B", (), {"status": "missing", "get": lambda *a: None})()
    top = recommendations(ctx.conn, CFG, bench, ctx.study)["items"][0]
    assert top["lesson_id"] == "it" and top["reasons"][0]["move"] == "Nf3"


# --- API -------------------------------------------------------------------------------------------


def test_api_hides_answers_until_answered(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ctx = ctx_of(client)
    ctx.study = write_lessons(tmp_path / "s", opening_lesson())
    body = client.get("/api/study/lessons/it").json()
    hidden = {"answer", "accept", "result", "explanation", "claim", "moves", "plan", "notes"}
    for e in body["exercises"]:
        assert not hidden & set(e), e["type"]

    wrong = client.post("/api/study/exercises/it.m/answer", json={"answer": "d4d5"}).json()
    assert wrong["correct"] is False and wrong["final"] is False and wrong["solution"] is None
    right = client.post("/api/study/exercises/it.m/answer", json={"answer": "e4d5", "tries": 2}).json()
    assert right["score"] == 0.5 and right["solution"] == [{"uci": "e4d5", "san": "Kd5"}]
    shown = client.post("/api/study/exercises/it.l/answer", json={"answer": None}).json()
    assert shown["solution"] == "e4 e5 Nf3 Nc6 Bc4" and shown["score"] == 0
    moved = client.post("/api/study/exercises/it.l/move", json={"move": "e2e4"}).json()
    assert moved["status"] == "continue" and moved["reply"]["san"] == "e5"
    assert client.post("/api/study/exercises/it.m/move", json={"move": "e2e4"}).status_code == 400
    assert client.get("/api/study/lessons/khong-co").status_code == 404
    assert client.post("/api/study/exercises/it.zz/answer", json={"answer": "a"}).status_code == 404

    summary = client.get("/api/study").json()
    assert summary["lessons"][0]["progress"]["state"] == "learning"
    assert summary["activity"]["week_exercises"] == 2 and summary["history"]


def test_due_lists_only_known_exercises(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ctx = ctx_of(client)
    ctx.study = write_lessons(tmp_path / "s", lesson_raw())
    for eid in ("les.m", "da-xoa.x"):
        ctx.conn.execute(
            "INSERT INTO study_cards (exercise_id, lesson_id, due) VALUES (?, 'les', '2026-01-01T00:00:00Z')",
            (eid,),
        )
    due = client.get("/api/study/due").json()
    assert due["due_count"] == 1 and due["exercises"][0]["id"] == "les.m"


# --- nội dung phát hành ----------------------------------------------------------------------------


def test_only_reviewed_unchanged_lessons_are_released(tmp_path: Path) -> None:
    raw = lesson_raw()
    assert not write_lessons(tmp_path, raw, approved=False).lessons  # chưa duyệt
    assert StudyLibrary.load(tmp_path, drafts=True).lessons["les"].status == "draft"
    assert write_lessons(tmp_path, raw).lessons["les"].status == "approved"
    raw["title"] = {"vi": "đã sửa", "en": "edited"}
    (tmp_path / "pawn_endgame" / "les.json").write_text(json.dumps(raw), encoding="utf-8")
    assert not StudyLibrary.load(tmp_path).lessons  # sửa sau khi duyệt: thành nháp


def test_shipped_content_is_valid_and_verified() -> None:
    verified = json.loads((DEFAULT_DIR / VERIFIED).read_text(encoding="utf-8"))
    files = lesson_files(DEFAULT_DIR)
    assert files
    for path in files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        les = Lesson.model_validate(raw)
        assert les.id == path.stem and les.topic == path.parent.name
        assert verified[les.id]["hash"] == content_hash(raw), f"{les.id}: chạy lại study_builder verify"
        assert set(verified[les.id]["checks"]) == {e.id for e in les.exercises}


def test_spec_bundles_study_assets() -> None:
    assert '"assets" / "study"' in (APP_ROOT / "packaging" / "chesscoach.spec").read_text(encoding="utf-8")


SOURCE = {"title": "s", "url": "https://example.org"}


def section_raw(**over: Any) -> dict[str, Any]:
    branch = {"moves": "Kd5", "also": ["d5"], "result": "win", "body": T}
    aside = {"kind": "story", "title": T, "body": T, "sources": [{**SOURCE, "quote": "q"}]}
    base = {"title": T, "body": T, "fen": KPK_WIN, "moves": "Kd5", "notes": {"1": T}}
    return {**base, "branches": [branch], "asides": [aside], **over}


@pytest.mark.parametrize(
    "bad",
    [
        {"asides": [{"kind": "story", "title": T, "body": T, "sources": []}]},
        {"asides": [{"kind": "tip", "title": T, "body": T, "sources": [{"title": "s", "url": "http://x"}]}]},
        {"notes": {"2": T}},
        {"fen": None},
    ],
)
def test_section_rejects_unsourced_asides_and_dangling_notes(bad: dict[str, Any]) -> None:
    Lesson.model_validate(lesson_raw(sections=[section_raw()]))
    with pytest.raises(ValueError):
        Lesson.model_validate(lesson_raw(sections=[section_raw(**bad)]))


def test_section_json_has_branches_notes_and_sources() -> None:
    out = service._section_json(Lesson.model_validate(lesson_raw(sections=[section_raw()])).sections[0])
    assert out["steps"][0]["note"] == T
    assert out["branches"][0]["moves"] == ["Kd5", "d5"]
    assert out["branches"][0]["outcome"] == "white"
    assert out["branches"][0]["steps"][0]["san"] == "Kd5"
    assert out["asides"][0]["sources"] == [SOURCE]  # đoạn trích chỉ dành cho trang duyệt
    assert service._outcome(KPK_WIN.replace(" w ", " b "), "loss") == "white"


async def test_verify_catches_wrong_branch_result() -> None:
    verifier = Verifier.__new__(Verifier)
    verifier.tb = FakeTb(white_wins_unless("d4d5"))  # type: ignore[assignment]
    section = Lesson.model_validate(lesson_raw(sections=[section_raw()])).sections[0]
    report = Report("les")
    await verifier._branch(chess.Board(KPK_WIN), section.branches[0], "phần 1", report)
    assert len(report.errors) == 1 and "d5" in report.errors[0]


def test_overview_needs_principles_and_opening_details() -> None:
    base = lesson_raw()["overview"]
    with pytest.raises(ValueError):
        Lesson.model_validate(lesson_raw(overview=base | {"principles": [T]}))
    with pytest.raises(ValueError):  # khai cuộc phải có thế cờ minh họa, điểm mạnh và điểm yếu
        Lesson.model_validate(lesson_raw(topic="openings", overview=base))
    opening = Lesson.model_validate(lesson_raw(topic="openings"))
    out = service._overview_json(opening)
    assert out["fen"].startswith("rnbqkbnr/pppp1ppp/8/4p3/4P3/")
    assert "moves" not in out
    # tàn cuộc không ghi moves: lấy thế cờ của phần giảng đầu tiên có bàn cờ
    endgame = Lesson.model_validate(lesson_raw(sections=[section_raw()]))
    assert service._overview_json(endgame)["fen"] == section_raw()["fen"]


# --- trắc nghiệm tổng hợp và luyện nhanh ------------------------------------------------------------


def test_quiz_questions_are_sound_and_rebuild_from_their_id() -> None:
    builder = QuizBuilder(StudyLibrary.load(drafts=True), OpeningBook.from_files())
    questions = builder.pick(30, set(TOPICS), random.Random(1))
    assert len(questions) == 30 and {q.lesson.topic for q in questions} == set(TOPICS)
    assert {q.kind for q in questions} == set(KINDS)
    for q in questions:
        texts = [c["text"]["vi"] for c in q.choices]
        assert 3 <= len(texts) <= 5 and len(set(texts)) == len(texts), q.id
        assert "answer" not in q.to_json() and "explanation" not in q.to_json()
        again = builder.rebuild(q.id)
        assert again.answer == q.answer and again.choices == q.choices
        if q.kind == "next_move":
            board = chess.Board(q.fen)
            right = next(c["text"]["vi"] for c in q.choices if c["id"] == q.answer)
            for san in texts:
                after = board.copy()
                after.push_san(san)
                assert san == right or builder.book.lookup(after) is None, f"{q.id}: {san} cũng là lý thuyết"


def _loaded(lid: str) -> Lesson:
    return StudyLibrary.load(drafts=True).lessons[lid].lesson


def test_openings_are_grouped_by_family_and_labelled() -> None:
    info = {x: opening_info(_loaded(f"opening-{x}")) for x in ("ruy-lopez", "french", "qgd-black", "slav")}
    assert info["ruy-lopez"] == {"group": "Ruy Lopez", "first_move": "e4", "character": "open"}
    assert info["french"] == {"group": "French Defense", "first_move": "e4", "character": "semi_open"}
    assert info["qgd-black"] == {"group": "Queen's Gambit", "first_move": "d4", "character": "closed"}
    assert character_of(_loaded("opening-kings-indian")) == "semi_closed"
    assert opening_info(_loaded("pawn-square")) is None


def test_lessons_of_one_family_stay_together(client: TestClient) -> None:  # noqa: F811
    ctx = ctx_of(client)
    ctx.study = StudyLibrary.load(drafts=True)
    lessons = [x for x in client.get("/api/study").json()["lessons"] if x["topic"] == "openings"]
    groups = [x["opening"]["group"] for x in lessons]
    runs = [g for i, g in enumerate(groups) if i == 0 or groups[i - 1] != g]
    assert len(runs) == len(set(groups)), "nhóm bị tách rời"
    assert {x["id"] for x in lessons if x["opening"]["group"] == "Ruy Lopez"} == {
        "opening-ruy-lopez",
        "opening-ruy-lopez-black",
    }


@pytest.mark.parametrize("kind", ["best_move", "moves_of", "plan", "character"])
def test_new_quiz_kinds_have_one_right_answer(kind: str) -> None:
    builder = QuizBuilder(StudyLibrary.load(drafts=True), OpeningBook.from_files())
    spots = [s for s in builder.spots(set(TOPICS)) if s.kind == kind]
    assert spots
    seen = 0
    for spot in random.Random(3).sample(spots, min(12, len(spots))):
        q = builder._try(spot, 5)
        if q is None:
            continue
        seen += 1
        texts = {c["id"]: c["text"]["vi"] for c in q.choices}
        if kind == "best_move":
            e = spot.lesson.exercises[int(spot.where[1:])]
            assert isinstance(e, MoveExercise)
            assert [i for i, san in texts.items() if san in e.accept] == [q.answer], q.id
        elif kind == "character":
            assert q.answer == character_of(spot.lesson) and len(texts) == 4
        elif kind == "plan":
            assert texts[q.answer] == getattr(spot.lesson.overview, spot.where).vi and q.side == spot.where
        else:
            sans = re.sub(r"\d+\.+", "", texts[q.answer]).split()
            assert builder.book.tag(grading.san_line(" ".join(sans))).name == q.params["name"], q.id
    assert seen >= 3


def test_quiz_api(client: TestClient) -> None:  # noqa: F811
    ctx_of(client).study = StudyLibrary.load(drafts=True)
    body = client.get("/api/study/quiz", params={"topics": ["pawn_endgame"], "count": 4}).json()
    assert len(body["questions"]) == 4 and {q["topic"] for q in body["questions"]} == {"pawn_endgame"}
    q = body["questions"][0]
    shown = client.post("/api/study/quiz/answer", json={"id": q["id"], "choice": None}).json()
    assert shown["correct"] is False and shown["answer"] in {c["id"] for c in q["choices"]}
    right = client.post("/api/study/quiz/answer", json={"id": q["id"], "choice": shown["answer"]}).json()
    assert right["correct"] is True
    for bad in ("x", "why~pawn-square~s9.9~1", "to_json~pawn-square~s0.1~1"):
        assert client.post("/api/study/quiz/answer", json={"id": bad, "choice": "0"}).status_code == 404


def test_drills_keep_the_best_score(client: TestClient) -> None:  # noqa: F811
    base = {"kind": "coords", "variant": "30-white", "total": 20, "seconds": 30}
    results = [client.post("/api/study/drills", json={**base, "correct": n}).json() for n in (10, 15, 12)]
    assert results == [
        {"best": 10, "record": False},
        {"best": 15, "record": True},
        {"best": 15, "record": False},
    ]
    stats = client.get("/api/study/drills").json()["stats"]
    assert stats == [
        {"kind": "coords", "variant": "30-white", "plays": 3, "best": 15, "correct": 37, "total": 60}
    ]
    assert client.post("/api/study/drills", json={**base, "correct": 21}).status_code == 400
