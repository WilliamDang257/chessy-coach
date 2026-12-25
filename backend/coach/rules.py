"""Bộ quy tắc AI coach có phiên bản (docs/coach-rules.md mục 12.1) và mẫu câu lệnh MCP.

Nguồn duy nhất: ``backend/coach/rules/*.md`` (mỗi file mở đầu bằng ``[rules_version: N]``) và
``backend/coach/prompts.{vi,en}.json``. Không chép quy tắc vào chỗ khác; sửa quy tắc = sửa file + tăng
rules_version + cập nhật docs/coach-rules.md trong cùng commit (test kiểm tra bản rút gọn khớp mục 11).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.coach.questions import Lang

COACH_DIR = Path(__file__).resolve().parent
RULES_DIR = COACH_DIR / "rules"
_VERSION = re.compile(r"^\[rules_version: (\d+)\]")


@lru_cache(maxsize=8)
def _read(name: str) -> str:
    return (RULES_DIR / name).read_text(encoding="utf-8")


def file_version(text: str) -> int:
    m = _VERSION.match(text)
    if m is None:
        raise ValueError("File quy tắc phải mở đầu bằng [rules_version: N]")
    return int(m.group(1))


def rules_version() -> int:
    return file_version(_read("project_instructions.vi.md"))


def project_instructions(lang: Lang) -> str:
    return _read(f"project_instructions.{lang}.md")


def chat_pack_instructions(lang: Lang) -> str:
    """Hướng dẫn đầu gói dữ liệu ván để dán vào chat AI bất kỳ (không MCP, không API); bỏ dòng phiên bản."""
    text = _read(f"chat_pack.{lang}.md")
    return text.split("\n", 1)[1].strip()


def coach_rules(lang: Lang) -> tuple[str, Lang]:
    """Bản đầy đủ (mục 1–10 của docs/coach-rules.md) và ngôn ngữ của nó."""
    return _read(f"coach_rules.{lang}.md"), lang


def chat_system_prompt(lang: Lang) -> str:
    """System prompt của chat trong app: bản đầy đủ + phần riêng của khung chat. Nội dung cố định theo ngôn
    ngữ để
    các hãng cache được; thông tin thay đổi (ván, nước đang xem) nằm trong câu hỏi."""
    in_app = _read(f"in_app_chat.{lang}.md").split("\n", 1)[1].strip()
    return f"{coach_rules(lang)[0].strip()}\n\n{in_app}"


@lru_cache(maxsize=2)
def prompts(lang: Lang) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((COACH_DIR / f"prompts.{lang}.json").read_text(encoding="utf-8"))
    return data


def prompt_list(lang: Lang) -> list[dict[str, Any]]:
    return [{"name": name, **p} for name, p in prompts(lang).items()]
