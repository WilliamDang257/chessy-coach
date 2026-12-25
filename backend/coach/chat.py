"""Chat trong app (M12): vòng lặp gọi công cụ bằng API key riêng của người dùng.

- Cùng tool registry với Claude Desktop; system prompt = bộ quy tắc đầy đủ + ``in_app_chat``.
- Câu trả lời được ``validator`` kiểm tra trước khi hiển thị nên không phát từng chữ: khung chat chỉ nhận
  tiến độ. Sai thì
  yêu cầu viết lại một lần; vẫn sai thì hiển thị kèm nhãn "chưa kiểm chứng" và ghi ``tool_log``
  (``answer_check``).
- Chi phí cộng vào ``llm_usage`` sau mỗi lượt gọi và so với giới hạn tháng trước mỗi lượt gọi.
- Câu hỏi chạy trong task riêng: rời trang giữa chừng thì câu trả lời (đã tốn tiền) vẫn được lưu.
- Không ghi API key, câu hỏi hay câu trả lời vào log.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

import chess

from backend.coach.llm import providers
from backend.coach.llm.base import PROVIDERS, ChatRequest, Conversation, Provider, Turn, cost_usd
from backend.coach.questions import Lang
from backend.coach.rules import chat_system_prompt
from backend.coach.validator import Evidence, check_answer, retry_prompt
from backend.core.config import ChatModel
from backend.core.errors import AppError
from backend.core.settings_store import get_setting, set_setting
from backend.db.database import utcnow
from backend.engine.analysis import parse_pgn
from backend.profile.prefs import coach_prefs

if TYPE_CHECKING:
    from backend.context import AppContext

log = logging.getLogger(__name__)

Mode = Literal["desktop", "in_app", "none"]
SETTINGS_KEY = "chat"
_CONTEXT = {"vi": "Ngữ cảnh", "en": "Context"}


def secret_name(provider: Provider) -> str:
    return f"llm_key_{provider}"


@dataclass(frozen=True)
class ChatSettings:
    mode: Mode
    provider: Provider
    model: str
    monthly_limit_usd: float


@dataclass
class _Run:
    """Câu hỏi đang được trả lời; ``events`` cho khung chat đang mở đọc tiến độ."""

    game_id: int
    session_id: str
    question: str
    events: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    stop: bool = False
    task: asyncio.Task[None] | None = None


class ChatService:
    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._cfg = ctx.cfg.chat
        self._run: _Run | None = None
        self.base_url: str | None = None  # test trỏ SDK vào máy chủ giả

    # --- cài đặt, chi phí ---------------------------------------------------------------

    def model(self, provider: str, model_id: str | None) -> ChatModel:
        """Model đã lưu; không còn trong danh sách thì về model mặc định (đầu tiên) của hãng."""
        own = [m for m in self._cfg.models if m.provider == provider]
        return next((m for m in own if m.id == model_id), own[0])

    def settings(self) -> ChatSettings:
        raw = get_setting(self._ctx.conn, SETTINGS_KEY, {})
        provider: Provider = raw.get("provider") if raw.get("provider") in PROVIDERS else "anthropic"
        return ChatSettings(
            mode=raw.get("mode", "desktop"),
            provider=provider,
            model=self.model(provider, raw.get("model")).id,
            monthly_limit_usd=float(raw.get("monthly_limit_usd", self._cfg.monthly_limit_usd)),
        )

    def update_settings(self, changes: dict[str, Any]) -> None:
        raw = get_setting(self._ctx.conn, SETTINGS_KEY, {})
        if "provider" in changes and changes["provider"] != raw.get("provider"):
            raw.pop("model", None)  # model thuộc về hãng cũ
        raw.update(changes)
        known = {(m.provider, m.id) for m in self._cfg.models}
        if "model" in changes and (raw.get("provider", "anthropic"), changes["model"]) not in known:
            raise AppError("unknown_model", f"Không có model {changes['model']}")
        set_setting(self._ctx.conn, SETTINGS_KEY, raw)

    def month_usage(self) -> dict[str, Any]:
        """Tổng của tháng hiện tại (UTC, cùng múi giờ với ``llm_usage.ts``)."""
        month = datetime.now(UTC).strftime("%Y-%m")
        row = self._ctx.conn.execute(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(cost_usd), 0) AS cost FROM llm_usage WHERE ts >= ?",
            (month,),
        ).fetchone()
        return {"month": month, "calls": row["calls"], "cost_usd": round(row["cost"], 6)}

    def view(self) -> dict[str, Any]:
        s = self.settings()
        return {
            "mode": s.mode,
            "provider": s.provider,
            "model": s.model,
            "monthly_limit_usd": s.monthly_limit_usd,
            "has_key": {p: bool(self._ctx.secrets.get(secret_name(p))) for p in PROVIDERS},
            "usage": self.month_usage(),
            "models": [
                m.model_dump(include={"provider", "id", "label", "input", "output"}) for m in self._cfg.models
            ],
        }

    async def check_key(self) -> None:
        s = self.settings()
        await providers.check_key(
            s.provider, self._key(s.provider), s.model, self._cfg.request_timeout_s, self.base_url
        )

    def _key(self, provider: Provider) -> str:
        key = self._ctx.secrets.get(secret_name(provider))
        if not key:
            raise AppError("llm_no_key", "Chưa có API key; thêm trong Cài đặt", status=409)
        return key

    def _check_budget(self, limit: float) -> None:
        if self.month_usage()["cost_usd"] >= limit:
            raise AppError(
                "llm_budget_exceeded",
                "Đã chạm giới hạn chi phí tháng; nâng giới hạn trong Cài đặt hoặc tắt chat trong app",
                status=409,
                details={"limit_usd": limit},
            )

    # --- lịch sử --------------------------------------------------------------------------

    def sessions(self, game_id: int) -> dict[str, Any]:
        rows = self._ctx.conn.execute(
            "SELECT id, session_id, role, content, tool_calls, verified, model, ts FROM chat_messages"
            " WHERE game_id = ? ORDER BY id",
            (game_id,),
        ).fetchall()
        sessions: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            sessions.setdefault(r["session_id"], []).append(
                {
                    "id": r["id"],
                    "role": r["role"],
                    "content": r["content"],
                    "tools": [c["name"] for c in json.loads(r["tool_calls"])],
                    "verified": None if r["verified"] is None else bool(r["verified"]),
                    "model": r["model"],
                    "ts": r["ts"],
                }
            )
        run = self._run
        return {
            "sessions": [{"id": k, "messages": v} for k, v in reversed(sessions.items())],
            "running": {"session_id": run.session_id, "question": run.question}
            if run and run.game_id == game_id
            else None,
        }

    def delete_session(self, session_id: str) -> bool:
        if self._run and self._run.session_id == session_id:
            raise AppError("chat_busy", "Đang trả lời trong cuộc chat này", status=409)
        cur = self._ctx.conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
        return cur.rowcount > 0

    # --- hỏi -------------------------------------------------------------------------------

    def ask(
        self, game_id: int, question: str, *, session_id: str | None, ply: int | None
    ) -> AsyncIterator[dict[str, Any]]:
        """Kiểm tra điều kiện rồi chạy câu hỏi trong task riêng; trả luồng sự kiện tiến độ."""
        ctx = self._ctx
        s = self.settings()
        if s.mode != "in_app":
            raise AppError("chat_disabled", "Chat trong app đang tắt; bật trong Cài đặt", status=409)
        if self._run is not None:
            raise AppError("chat_busy", "Đang trả lời câu trước", status=409)
        question = question.strip()
        if not question or len(question) > self._cfg.max_question_chars:
            raise AppError("invalid_question", f"Câu hỏi dài 1–{self._cfg.max_question_chars} ký tự")
        game = ctx.conn.execute("SELECT id, pgn FROM games WHERE id = ?", (game_id,)).fetchone()
        if game is None:
            raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
        if session_id is not None:
            owner = ctx.conn.execute(
                "SELECT game_id FROM chat_messages WHERE session_id = ? LIMIT 1", (session_id,)
            ).fetchone()
            if owner is None or owner["game_id"] != game_id:
                raise AppError("chat_session_not_found", "Không có cuộc chat này", status=404)
        key = self._key(s.provider)
        self._check_budget(s.monthly_limit_usd)
        run = _Run(game_id, session_id or uuid.uuid4().hex, question)
        self._run = run
        run.task = asyncio.create_task(self._answer(run, s, key, game["pgn"], ply), name="chat")
        return _events(run)

    def stop_answer(self) -> bool:
        """Dừng sau lượt gọi model đang chạy (lượt đó đã tính tiền nên vẫn được ghi vào chi phí)."""
        if self._run is None:
            return False
        self._run.stop = True
        return True

    async def shutdown(self) -> None:
        if self._run and self._run.task:
            self._run.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._run.task

    async def _answer(self, run: _Run, s: ChatSettings, key: str, pgn: str, ply: int | None) -> None:
        final: dict[str, Any]
        try:
            final = {"type": "done", "session_id": run.session_id, **await self._loop(run, s, key, pgn, ply)}
        except AppError as exc:
            log.warning("chat_failed", extra={"code": exc.code, "provider": s.provider, "model": s.model})
            final = {"type": "error", "code": exc.code, "message": exc.message}
        except Exception as exc:
            # Chỉ ghi loại lỗi: nội dung lỗi của SDK có thể chứa câu hỏi hoặc một phần API key.
            log.error("chat_crashed", extra={"error": type(exc).__name__, "provider": s.provider})
            final = {"type": "error", "code": "internal_error", "message": "Chat gặp lỗi bên trong"}
        finally:
            self._run = None
        run.events.put_nowait(final)

    async def _loop(self, run: _Run, s: ChatSettings, key: str, pgn: str, ply: int | None) -> dict[str, Any]:
        ctx, cfg = self._ctx, self._cfg
        prefs = coach_prefs(ctx.conn, ctx.cfg)
        lang: Lang = "en" if prefs["language"] == "en" else "vi"
        context = {"game_id": run.game_id, "ply": ply, "coach_prefs": prefs}
        evidence, history = self._history(run.session_id)
        evidence.add(context)
        evidence.add(run.question)
        boards = _boards(pgn)
        evidence.add(_moves_text(boards))  # các nước đã đi của ván: người dùng thấy ngay trên bàn cờ
        model = self.model(s.provider, s.model)
        convo = await providers.open_conversation(
            s.provider,
            key,
            ChatRequest(
                model=model.id,
                system=chat_system_prompt(lang),
                tools=ctx.tools.schemas(),
                history=history,
                question=f"[{_CONTEXT[lang]}] {json.dumps(context, ensure_ascii=False)}\n\n{run.question}",
                max_output_tokens=cfg.max_output_tokens,
                timeout_s=cfg.request_timeout_s,
                effort=cfg.effort,
            ),
            self.base_url,
        )
        used: list[dict[str, Any]] = []
        try:
            turn = await self._until_answer(run, s, model, convo, used, evidence)
            run.events.put_nowait({"type": "checking"})
            issues = check_answer(turn.text, evidence, boards, cfg)
            if issues:
                log.info(
                    "chat_answer_retry",
                    extra={"kinds": sorted({i.kind for i in issues}), "count": len(issues)},
                )
                convo.add_user(retry_prompt(issues, lang))
                turn = await self._until_answer(run, s, model, convo, used, evidence)
                issues = check_answer(turn.text, evidence, boards, cfg)
        finally:
            await convo.close()
        if issues:
            ctx.conn.execute(
                "INSERT INTO tool_log (ts, tool, caller, est_tokens, ms, error_code, truncated)"
                " VALUES (?, 'answer_check', 'chat', 0, 0, 'unverified', 0)",
                (utcnow(),),
            )
        self._save(run, turn.text, used, verified=not issues, s=s)
        return {
            "text": turn.text,
            "verified": not issues,
            "unverified_items": [i.text for i in issues],
            "tools": [c["name"] for c in used],
            "usage": self.month_usage(),
        }

    async def _until_answer(
        self,
        run: _Run,
        s: ChatSettings,
        model: ChatModel,
        convo: Conversation,
        used: list[dict[str, Any]],
        evidence: Evidence,
    ) -> Turn:
        """Gọi model và chạy công cụ tới khi có câu trả lời bằng chữ."""
        ctx = self._ctx
        over_limit = False
        while True:
            if run.stop:
                raise AppError("chat_stopped", "Đã dừng", status=409)
            self._check_budget(s.monthly_limit_usd)
            run.events.put_nowait({"type": "thinking"})
            turn = await convo.step()
            self._record(s, model, turn)
            if turn.stop == "refusal":
                raise AppError(
                    "llm_refused", "Model từ chối trả lời câu này; thử diễn đạt lại hoặc đổi model"
                )
            if turn.stop == "max_tokens" or (turn.stop == "end" and not turn.text.strip()):
                raise AppError(
                    "llm_incomplete", "Câu trả lời bị ngắt giữa chừng; thử hỏi ngắn hơn hoặc hỏi lại"
                )
            if turn.stop == "end":
                return turn
            if over_limit:
                raise AppError(
                    "llm_too_many_tools", "Model gọi quá nhiều công cụ cho một câu hỏi; thử hỏi hẹp hơn"
                )
            results = []
            for call in turn.calls:
                if len(used) >= self._cfg.max_tool_calls:
                    over_limit = True
                    results.append((call, _LIMIT_REACHED))
                    continue
                run.events.put_nowait({"type": "tool", "name": call.name})
                result = await ctx.tools.call(ctx, call.name, call.args, caller="chat")
                used.append({"name": call.name, "args": call.args, "result": result})
                evidence.add(result)
                results.append((call, result))
            convo.add_tool_results(results)

    def _record(self, s: ChatSettings, model: ChatModel, turn: Turn) -> None:
        u = turn.usage
        self._ctx.conn.execute(
            "INSERT INTO llm_usage (ts, provider, model, input_tokens, cached_tokens, cache_write_tokens,"
            " output_tokens, cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (utcnow(), s.provider, model.id, u.input_tokens, u.cached_tokens, u.cache_write_tokens,
             u.output_tokens, cost_usd(model, u)),
        )  # fmt: skip

    def _history(self, session_id: str) -> tuple[Evidence, list[tuple[Literal["user", "assistant"], str]]]:
        rows = self._ctx.conn.execute(
            "SELECT role, content, tool_calls FROM chat_messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        evidence = Evidence()
        for r in rows:
            for call in json.loads(r["tool_calls"]):
                evidence.add(call["result"])
            if r["role"] == "user":
                evidence.add(r["content"])
        n = self._cfg.history_messages // 2 * 2  # luôn bắt đầu bằng câu hỏi
        return evidence, [(r["role"], r["content"]) for r in (rows[-n:] if n else [])]

    def _save(
        self, run: _Run, text: str, used: list[dict[str, Any]], *, verified: bool, s: ChatSettings
    ) -> None:
        """Lưu cả cặp hỏi–đáp một lần, chỉ khi đã có câu trả lời: lịch sử luôn xen kẽ đúng thứ tự."""
        now = utcnow()
        self._ctx.conn.executemany(
            "INSERT INTO chat_messages (session_id, game_id, role, content, tool_calls, verified, provider,"
            " model, ts)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (run.session_id, run.game_id, "user", run.question, "[]", None, None, None, now),
                (run.session_id, run.game_id, "assistant", text, json.dumps(used, ensure_ascii=False),
                 int(verified), s.provider, s.model, now),
            ],
        )  # fmt: skip


_LIMIT_REACHED = {
    "error": {
        "code": "tool_limit",
        "message": "Đã hết số lần gọi công cụ cho câu hỏi này; dùng số liệu đang có và nói rõ phần thiếu",
    }
}


async def _events(run: _Run) -> AsyncIterator[dict[str, Any]]:
    yield {"type": "started", "session_id": run.session_id}
    while True:
        event = await run.events.get()
        yield event
        if event["type"] in ("done", "error"):
            return


def _moves_text(boards: list[chess.Board]) -> str:
    return " ".join(before.san(after.peek()) for before, after in pairwise(boards))


def _boards(pgn: str) -> list[chess.Board]:
    """Bàn cờ sau 0, 1, 2… nửa nước của ván."""
    try:
        parsed = parse_pgn(pgn)
    except ValueError:
        return []
    board = parsed.start.copy()
    boards = [board.copy()]
    for move in parsed.moves:
        board.push(move)
        boards.append(board.copy())
    return boards
