"""Chat trong app (M12): ba adapter chạy SDK thật với máy chủ giả, vòng lặp công cụ, kiểm tra câu trả lời."""

import json
import threading
import zipfile
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from backend.coach.chat import _boards
from backend.coach.llm.base import Usage, cost_usd
from backend.coach.rules import RULES_DIR, chat_system_prompt, file_version
from backend.coach.validator import Evidence, Issue, check_answer, retry_prompt
from backend.core import mcpb
from backend.core.logs import redact
from backend.tests.test_analysis import CFG, SCHOLAR
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)

KEY = "sk-test-0123456789"
Reply = dict[str, Any]  # {"text": ...} | {"calls": [(name, args)]} | {"status": 401} | {"refusal": True}


# --- máy chủ giả nói giao thức của ba hãng ------------------------------------------------------------


def _sse(events: list[dict[str, Any]], *, named: bool) -> bytes:
    out = ""
    for e in events:
        out += (f"event: {e['type']}\n" if named else "") + f"data: {json.dumps(e)}\n\n"
    return out.encode()


def _anthropic(r: Reply) -> bytes:
    usage = {"input_tokens": 100, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200}
    blocks: list[dict[str, Any]] = [{"type": "thinking", "thinking": "", "signature": "sig-1"}]
    stop = "end_turn"
    if "calls" in r:
        stop = "tool_use"
        blocks += [
            {"type": "tool_use", "id": f"tu_{i}", "name": n, "input": a}
            for i, (n, a) in enumerate(r["calls"])
        ]
    elif r.get("refusal"):
        stop = "refusal"
    else:
        blocks.append({"type": "text", "text": r["text"]})
    message = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {**usage, "output_tokens": 1},
    }  # fmt: skip
    events: list[dict[str, Any]] = [{"type": "message_start", "message": message}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            start, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": b["text"]}
        elif b["type"] == "tool_use":
            start = {**b, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}
        else:
            start = {"type": "thinking", "thinking": "", "signature": ""}
            delta = {"type": "signature_delta", "signature": b["signature"]}
        events += [
            {"type": "content_block_start", "index": i, "content_block": start},
            {"type": "content_block_delta", "index": i, "delta": delta},
            {"type": "content_block_stop", "index": i},
        ]
    events += [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 50},
        },
        {"type": "message_stop"},
    ]
    return _sse(events, named=True)


def _openai(r: Reply) -> bytes:
    output: list[dict[str, Any]] = [
        {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "enc-1"}
    ]
    if "calls" in r:
        output += [
            {"type": "function_call", "id": f"fc_{i}", "call_id": f"call_{i}", "name": n,
             "arguments": json.dumps(a), "status": "completed"}
            for i, (n, a) in enumerate(r["calls"])
        ]  # fmt: skip
    else:
        part = (
            {"type": "refusal", "refusal": "no"}
            if r.get("refusal")
            else {"type": "output_text", "text": r["text"], "annotations": []}
        )
        output.append(
            {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "content": [part]}
        )
    response = {
        "id": "resp_1", "object": "response", "created_at": 0, "model": "m", "status": "completed",
        "output": output, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
        "usage": {
            "input_tokens": 1300, "input_tokens_details": {"cached_tokens": 1000, "cache_write_tokens": 200},
            "output_tokens": 50, "output_tokens_details": {"reasoning_tokens": 10}, "total_tokens": 1350,
        },
    }  # fmt: skip
    return _sse([{"type": "response.completed", "sequence_number": 1, "response": response}], named=True)


def _gemini(r: Reply) -> bytes:
    if r.get("refusal"):
        return _sse([{"candidates": [{"index": 0, "finishReason": "SAFETY"}]}], named=False)
    if "calls" in r:
        parts: list[dict[str, Any]] = [
            {"functionCall": {"name": n, "args": a, "id": f"g_{i}"}, "thoughtSignature": "c2ln"}
            for i, (n, a) in enumerate(r["calls"])
        ]
    else:
        parts = [{"text": r["text"]}]
    meta = {
        "promptTokenCount": 1300, "cachedContentTokenCount": 1000, "candidatesTokenCount": 40,
        "thoughtsTokenCount": 10, "totalTokenCount": 1350,
    }  # fmt: skip
    chunks = [{"candidates": [{"index": 0, "content": {"role": "model", "parts": [p]}}]} for p in parts]
    chunks.append({"candidates": [{"index": 0, "finishReason": "STOP"}], "usageMetadata": meta})  # type: ignore[dict-item]
    return _sse(chunks, named=False)


class FakeLLM:
    def __init__(self) -> None:
        self.script: list[Reply] = []
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None: ...

            def _send(self, status: int, body: bytes, kind: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _error(self, status: int) -> None:
                body = {
                    "type": "error",
                    "error": {"type": "x", "code": status, "message": f"bad {KEY}", "status": "X"},
                }
                self._send(status, json.dumps(body).encode(), "application/json")

            def do_GET(self) -> None:
                fake.headers.append(dict(self.headers))
                if fake.script and "status" in fake.script[0]:
                    return self._error(fake.script.pop(0)["status"])
                body = {"id": "m", "type": "model", "display_name": "m", "created_at": "2026-01-01T00:00:00Z",
                        "object": "model", "created": 0, "owned_by": "x", "name": "models/m"}  # fmt: skip
                self._send(200, json.dumps(body).encode(), "application/json")

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(json.loads(raw))
                fake.headers.append(dict(self.headers))
                reply = fake.script.pop(0)
                if "status" in reply:
                    return self._error(reply["status"])
                make: Callable[[Reply], bytes] = (
                    _openai
                    if "/responses" in self.path
                    else _gemini
                    if "GenerateContent" in self.path
                    else _anthropic
                )
                self._send(200, make(reply), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def llm(scholar: tuple[TestClient, int]) -> Iterator[tuple[TestClient, int, FakeLLM]]:  # noqa: F811
    c, game_id = scholar
    fake = FakeLLM()
    ctx_of(c).chat.base_url = fake.url
    c.put("/api/chat/settings", json={"mode": "in_app"})
    for p in ("anthropic", "openai", "gemini"):
        c.put("/api/chat/key", json={"provider": p, "api_key": KEY})
    yield c, game_id, fake
    fake.server.shutdown()
    fake.server.server_close()


def ask(c: TestClient, game_id: int, text: str = "Vì sao thua?", **extra: Any) -> list[dict[str, Any]]:
    resp = c.post(f"/api/games/{game_id}/chat", json={"text": text, **extra})
    assert resp.status_code == 200, resp.text
    return [json.loads(line) for line in resp.text.splitlines()]


# --- vòng lặp qua SDK thật ------------------------------------------------------------------------------


@pytest.mark.parametrize("provider", ["anthropic", "openai", "gemini"])
def test_question_runs_tools_and_answers(llm: tuple[TestClient, int, FakeLLM], provider: str) -> None:
    c, game_id, fake = llm
    c.put("/api/chat/settings", json={"provider": provider})
    fake.script = [
        {
            "calls": [
                ("list_mistakes", {"game_id": game_id}),
                ("compare_openings", {"openings": ["B12", "C50"]}),
            ]
        },
        {"text": "Bạn thua vì 3...Nf6, cho phép 4.Qxf7#."},
        {"text": "Không có gì."},
    ]
    events = ask(c, game_id, ply=6)
    kinds = [e["type"] for e in events]
    assert kinds == ["started", "thinking", "tool", "tool", "thinking", "checking", "done"], events
    done = events[-1]
    assert done["verified"] and done["tools"] == ["list_mistakes", "compare_openings"]

    first, second = fake.requests
    assert "[Ngữ cảnh]" in json.dumps(first, ensure_ascii=False) and "coach_prefs" in json.dumps(first)
    sent = json.dumps(second)
    assert "not_implemented" in sent and "Nf6" in sent  # kết quả công cụ quay lại model
    # Phần suy nghĩ của model phải được gửi lại nguyên vẹn; phần đầu hội thoại không đổi.
    assert {"anthropic": "sig-1", "openai": "enc-1", "gemini": "c2ln"}[provider] in sent
    messages = {"anthropic": "messages", "openai": "input", "gemini": "contents"}[provider]
    assert second[messages][: len(first[messages])] == first[messages]
    assert not any(k in first for k in ("temperature", "top_p"))

    rows = [tuple(r) for r in ctx_of(c).conn.execute(
        "SELECT provider, input_tokens, cached_tokens, cache_write_tokens, output_tokens FROM llm_usage"
    )]  # fmt: skip
    write = 0 if provider == "gemini" else 200
    assert rows == [(provider, 1300, 1000, write, 50)] * 2
    assert done["usage"]["calls"] == 2 and done["usage"]["cost_usd"] > 0

    # Câu sau trong cùng cuộc chat: gửi lại hỏi–đáp dạng chữ, không gửi lại số liệu.
    ask(c, game_id, "Cảm ơn", session_id=done["session_id"])
    third = json.dumps(fake.requests[-1][messages], ensure_ascii=False)
    assert "Vì sao thua?" in third and "4.Qxf7#" in third and "not_implemented" not in third
    history = c.get(f"/api/games/{game_id}/chat").json()
    assert [m["role"] for m in history["sessions"][0]["messages"]] == ["user", "assistant"] * 2
    assert history["running"] is None
    callers = {r[0] for r in ctx_of(c).conn.execute("SELECT caller FROM tool_log")}
    assert callers == {"chat"}


@pytest.mark.parametrize("provider", ["anthropic", "openai", "gemini"])
def test_provider_errors_are_mapped_without_leaking_the_key(
    llm: tuple[TestClient, int, FakeLLM], provider: str, caplog: pytest.LogCaptureFixture
) -> None:
    c, game_id, fake = llm
    c.put("/api/chat/settings", json={"provider": provider})
    fake.script = [{"status": 401}, {"refusal": True}, {"status": 401}, {"status": 404}]
    events = ask(c, game_id)
    assert events[-1]["code"] == "llm_auth"
    assert ask(c, game_id)[-1]["code"] == "llm_refused"
    checked = c.post("/api/chat/key/check")
    assert checked.status_code == 400 and checked.json()["error"]["code"] == "llm_auth"
    assert c.post("/api/chat/key/check").json()["error"]["code"] == "llm_model_not_found"
    assert c.post("/api/chat/key/check").json() == {"ok": True}
    assert KEY not in json.dumps(events) + checked.text + caplog.text + c.get("/api/chat/settings").text
    assert c.get(f"/api/games/{game_id}/chat").json()["sessions"] == []  # câu hỏi lỗi không vào lịch sử


def test_unreachable_provider(llm: tuple[TestClient, int, FakeLLM], monkeypatch: pytest.MonkeyPatch) -> None:
    c, game_id, _ = llm
    ctx_of(c).chat.base_url = "http://127.0.0.1:9"  # cổng đóng
    for provider in ("anthropic", "gemini"):
        c.put("/api/chat/settings", json={"provider": provider})
        assert ask(c, game_id)[-1]["code"] == "llm_unreachable"


# --- kiểm tra câu trả lời, giới hạn -----------------------------------------------------------------------


def test_invented_move_is_retried_then_flagged(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, fake = llm
    fake.script = [{"text": "Nên đi 3...Bb4."}, {"text": "Câu trả lời đúng ý."}]
    events = ask(c, game_id)
    assert events[-1]["verified"] and events[-1]["text"] == "Câu trả lời đúng ý."
    assert "Bb4: không có trong kết quả công cụ" in json.dumps(
        fake.requests[-1]["messages"][-1], ensure_ascii=False
    )

    fake.script = [{"text": "Nên đi 3...Bb4."}, {"text": "Vẫn là 3...Bb4."}]
    done = ask(c, game_id)[-1]
    assert not done["verified"] and done["unverified_items"] == ["Bb4"]
    log = ctx_of(c).conn.execute("SELECT error_code FROM tool_log WHERE tool = 'answer_check'").fetchall()
    assert [r[0] for r in log] == ["unverified"]
    messages = c.get(f"/api/games/{game_id}/chat").json()["sessions"][0]["messages"]
    assert messages[-1]["verified"] is False


def test_tool_call_cap(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, fake = llm
    cap = ctx_of(c).cfg.chat.max_tool_calls
    many = {"calls": [("get_current_view", {})] * (cap + 1)}
    fake.script = [many, {"text": "Xong."}]
    assert len(ask(c, game_id)[-1]["tools"]) == cap
    assert "tool_limit" in json.dumps(fake.requests[-1])
    fake.script = [many, many]
    assert ask(c, game_id)[-1]["code"] == "llm_too_many_tools"


def test_monthly_limit_blocks_new_questions(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, fake = llm
    conn = ctx_of(c).conn
    conn.execute(
        "INSERT INTO llm_usage (ts, provider, model, input_tokens, cached_tokens, cache_write_tokens,"
        " output_tokens, cost_usd) VALUES ('2020-01-01T00:00:00Z', 'anthropic', 'm', 1, 0, 0, 1, 99)"
    )
    fake.script = [{"text": "Tháng cũ không tính."}]
    assert ask(c, game_id)[-1]["type"] == "done"
    c.put("/api/chat/settings", json={"monthly_limit_usd": 0.00001})
    blocked = c.post(f"/api/games/{game_id}/chat", json={"text": "x"})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "llm_budget_exceeded"
    assert len(fake.requests) == 1


def test_ask_preconditions(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, _ = llm

    def code(game: int = game_id, **body: Any) -> str:
        return str(c.post(f"/api/games/{game}/chat", json={"text": "x", **body}).json()["error"]["code"])

    assert code(text="  ") == "invalid_question"
    assert code(game=999) == "game_not_found"
    assert code(session_id="khong-co") == "chat_session_not_found"
    c.put("/api/chat/key", json={"provider": "anthropic", "api_key": ""})
    assert code() == "llm_no_key"
    c.put("/api/chat/settings", json={"mode": "none"})
    assert code() == "chat_disabled"


def test_settings_view_and_model_choice(client: TestClient) -> None:  # noqa: F811
    s = client.get("/api/chat/settings").json()
    assert s["mode"] == "desktop" and s["monthly_limit_usd"] == 5.0 and s["model"] == "claude-haiku-5-5"
    assert s["has_key"] == {"anthropic": False, "openai": False, "gemini": False}
    client.put("/api/chat/settings", json={"model": "claude-opus-5-6"})
    s = client.put("/api/chat/settings", json={"provider": "openai"}).json()
    assert s["model"] == "gpt-6.1-terra"  # đổi hãng thì về model mặc định của hãng
    bad = client.put("/api/chat/settings", json={"model": "claude-opus-5-6"})
    assert bad.json()["error"]["code"] == "unknown_model"


def test_delete_session(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, fake = llm
    fake.script = [{"text": "Chào."}]
    sid = ask(c, game_id)[-1]["session_id"]
    assert c.delete(f"/api/chat/sessions/{sid}").json() == {"deleted": True}
    assert c.get(f"/api/games/{game_id}/chat").json()["sessions"] == []


def test_session_note_records_chat_as_source(llm: tuple[TestClient, int, FakeLLM]) -> None:
    c, game_id, fake = llm
    note = {"game_id": game_id, "summary": "s", "lessons": ["l"], "review_plies": [], "asked_questions": []}
    fake.script = [{"calls": [("save_session_note", note)]}, {"text": "Đã lưu."}]
    ask(c, game_id)
    assert [n["source"] for n in c.get(f"/api/games/{game_id}/notes").json()] == ["chat"]


# --- validator, chi phí, quy tắc, gói mcpb -----------------------------------------------------------------


def evidence(*values: Any) -> Evidence:
    ev = Evidence()
    for v in values:
        ev.add(v)
    return ev


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Sau 3...Nf6 thì 4.Qxf7# hết cờ.", []),
        ("Ô e4 và d5 đều yếu.", []),  # ô cờ, không phải nước
        ("Đi 3...g6 thì giữ được.", []),
        ("Nên đi 3...Qe7!", ["Qe7"]),
        ("Từ 48% xuống 17%, mất 31%.", []),
        ("Đối thủ còn 83%.", []),
        ("Xác suất thắng 62%.", ["62%"]),
        ("Xác suất thắng 48.2%.", []),
        ("Xác suất thắng 48.9%.", ["48.9%"]),  # viết số lẻ thì số lẻ cũng phải khớp
        ("Xác suất thắng 39%.", ["39%"]),  # 39 là số nước
        ("Xác suất thắng 99.4%.", ["99.4%"]),  # mã ván 1 không phải tỷ lệ 100%
        ("Tỷ lệ blunder 12%.", []),
        ("Engine cho +1,35.", []),
        ("Engine cho -4.80.", ["-4.80"]),
        ("Có thể là no_blunder_check.", []),
        ("Có thể là time_panic.", ["time_panic"]),
    ],
)
def test_validator(answer: str, expected: list[str]) -> None:
    ev = evidence({"move": "3...Nf6", "best": ["g6", "Qf3"], "played": "Qxf7#",
                   "wp_before": 48.2, "wp_after": 17.0, "cp": 135, "label": "no_blunder_check", "ply": 39,
                   "game_id": 1, "blunder_rate": 0.12})  # fmt: skip
    assert [i.text for i in check_answer(answer, ev, _boards(SCHOLAR), CFG.chat)] == expected


def test_validator_rejects_unplayable_combination_of_known_moves() -> None:
    boards = _boards(SCHOLAR)
    ev = evidence({"line": "3...Nf6 4.Qxf7#", "other": ["Nc6", "Bc4"]})
    assert check_answer("3...Nf6 4.Qxf7#", ev, boards, CFG.chat) == []
    assert check_answer("3...Nf6 4.Bc4", ev, boards, CFG.chat) == [Issue("illegal_line", "Nf6 Bc4")]
    assert "Nf6 Bc4" in retry_prompt([Issue("illegal_line", "Nf6 Bc4")], "en")
    assert len(boards) == 8 and boards[-1].is_checkmate() and boards[0] == chess.Board()


def test_cost_uses_cache_and_long_context_prices() -> None:
    haiku = next(m for m in CFG.chat.models if m.id == "claude-haiku-5-5")
    assert cost_usd(haiku, Usage(1300, 1000, 200, 50)) == pytest.approx(
        (100 * 0.10 + 1000 * 0.01 + 200 * 0.125 + 50 * 0.50) / 1e6
    )
    assert cost_usd(haiku, Usage(200_000, 0, 0, 1000)) == pytest.approx((200_000 * 0.5 + 1000 * 2.5) / 1e6)


def test_rule_files_share_a_version_and_chat_prompt_is_stable() -> None:
    versions = {p.name: file_version(p.read_text(encoding="utf-8")) for p in RULES_DIR.glob("*.md")}
    assert len(set(versions.values())) == 1, versions
    assert "CHAT TRONG APP" in chat_system_prompt("vi") and "IN-APP CHAT" in chat_system_prompt("en")
    assert chat_system_prompt("en") == chat_system_prompt("en")


def test_logs_hide_llm_keys() -> None:
    assert KEY not in json.dumps(redact({"msg": f"Incorrect key {KEY} given"}))


def test_mcpb_bundle(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    opened: list[Path] = []
    monkeypatch.setattr(mcpb, "open_bundle", lambda p: opened.append(p) or True)
    body = client.post("/api/coach/claude-extension").json()
    assert body["opened"] and opened == [Path(body["path"])]
    with zipfile.ZipFile(body["path"]) as z:
        m = json.loads(z.read("manifest.json"))
        assert m["server"]["entry_point"] in z.namelist()
    assert Path(m["server"]["mcp_config"]["command"]).exists() and len(m["tools"]) == 17
    assert m["server"]["mcp_config"]["env"] == {"CHESSCOACH_DATA_DIR": str(tmp_path.resolve())}
