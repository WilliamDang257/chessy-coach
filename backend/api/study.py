"""REST của trang Study. Đáp án và lời giải chỉ trả về sau khi người học trả lời."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from backend.api.common import AppError, get_ctx, require_token
from backend.context import AppContext
from backend.goals import service as goals_service
from backend.study import grading, service, signals
from backend.study.models import Exercise, Lesson, LineExercise, PlayoutExercise
from backend.study.recommend import recommendations

router = APIRouter(prefix="/api/study", dependencies=[Depends(require_token)])
Ctx = Annotated[AppContext, Depends(get_ctx)]
UCI = r"^[a-h][1-8][a-h][1-8][qrbn]?$"


class _AttemptIn(BaseModel):
    tries: int = Field(default=1, ge=1)  # lần thử thứ mấy trong lượt làm này
    hint: bool = False
    source: Literal["lesson", "review"] = "lesson"
    seconds: float | None = Field(default=None, ge=0)


class AnswerIn(_AttemptIn):
    answer: str | None = Field(default=None, max_length=50)  # None = xem đáp án


class MoveIn(_AttemptIn):
    moves: list[Annotated[str, Field(pattern=UCI)]] = Field(default_factory=list, max_length=200)
    move: str = Field(pattern=UCI)


def _record(
    ctx: AppContext, lesson: Lesson, e: Exercise, body: _AttemptIn, correct: bool, detail: dict[str, Any]
) -> dict[str, Any]:
    return service.record_attempt(
        ctx.conn,
        ctx.cfg,
        lesson,
        e,
        correct=correct,
        tries=body.tries,
        hint=body.hint,
        source=body.source,
        seconds=body.seconds,
        detail=detail,
    )


@router.get("")
async def study(ctx: Ctx) -> dict[str, Any]:
    """Chủ đề, bài học kèm tiến độ, số bài đến hạn ôn, hoạt động gần đây."""
    return await ctx.db.read(
        lambda conn: service.summary(
            conn,
            ctx.cfg,
            ctx.study,
            repertoire_times=signals.repertoire_times(conn, ctx.study),
            impact=signals.impact(conn, ctx.cfg, ctx.study),
        )
    )


@router.get("/recommendations")
async def study_recommendations(
    ctx: Ctx, limit: Annotated[int | None, Query(ge=1, le=10)] = None
) -> dict[str, Any]:
    bench = goals_service.benchmarks(ctx.cfg, ctx.engine_bg.version)
    return await ctx.db.read(lambda conn: recommendations(conn, ctx.cfg, bench, ctx.study, limit=limit))


@router.get("/due")
async def study_due(ctx: Ctx) -> dict[str, Any]:
    return await ctx.db.read(lambda conn: service.due_exercises(conn, ctx.cfg, ctx.study))


@router.get("/lessons/{lesson_id}")
async def study_lesson(ctx: Ctx, lesson_id: str) -> dict[str, Any]:
    return await ctx.db.read(lambda conn: service.lesson_view(conn, ctx.cfg, ctx.study, lesson_id))


@router.post("/lessons/{lesson_id}/dismiss")
async def study_dismiss(ctx: Ctx, lesson_id: str) -> dict[str, Any]:
    service.find_lesson(ctx.study, lesson_id)
    return {"lesson_id": lesson_id, "dismissed_until": service.dismiss(ctx.conn, ctx.cfg, lesson_id)}


@router.post("/exercises/{exercise_id}/answer")
async def study_answer(ctx: Ctx, exercise_id: str, body: AnswerIn) -> dict[str, Any]:
    """Trả lời choice/move/wdl; ``answer = null`` là xem đáp án (mọi dạng bài).

    Bài đi nước trả lời sai thì chưa lộ đáp án để người học thử lại."""
    lesson, e = service.find_exercise(ctx.study, exercise_id)
    if isinstance(e, PlayoutExercise | LineExercise):
        if body.answer is not None:
            raise AppError("invalid_params", "Dạng bài này trả lời qua /move")
        correct = False
    else:
        correct = grading.grade_answer(e, body.answer)
    result = _record(ctx, lesson, e, body, correct, {"answer": body.answer})
    final = correct or body.answer is None or e.type != "move"
    return {
        "correct": correct,
        "final": final,
        "solution": grading.solution(e) if final else None,
        "explanation": e.explanation.model_dump() if final else None,
        **result,
    }


@router.post("/exercises/{exercise_id}/move")
async def study_move(ctx: Ctx, exercise_id: str, body: MoveIn) -> dict[str, Any]:
    """Một nước của playout hoặc line. ``moves`` = mọi nước đã đi từ thế xuất phát, gồm cả nước của máy."""
    lesson, e = service.find_exercise(ctx.study, exercise_id)
    if isinstance(e, PlayoutExercise):
        step = await grading.playout_step(
            e, body.moves, body.move, tb=ctx.tablebase, engine=ctx.engine_live, cfg=ctx.cfg
        )
        notes = []
    elif isinstance(e, LineExercise):
        step = grading.line_step(e, body.moves, body.move, ctx.book)
        notes = [e.notes[p].model_dump() for p in step.note_ply if p in e.notes]
    else:
        raise AppError("invalid_params", "Dạng bài này trả lời qua /answer")
    out = {**step.to_json(), "notes": notes, "explanation": None}
    if step.recorded:
        detail = {"reason": step.reason, "ply": len(body.moves) + 1, "move": body.move}
        out |= _record(ctx, lesson, e, body, step.status == "done", detail)
    if step.status == "done":
        out["explanation"] = e.explanation.model_dump()
    return out
