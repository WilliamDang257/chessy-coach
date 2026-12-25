"""Log JSON mỗi dòng, có lọc bí mật.

Quy tắc: không bao giờ ghi API key, token, nội dung sách vào log (CLAUDE.md). Bộ lọc thay
giá trị của các khóa nhạy cảm bằng ``***`` và che chuỗi dạng ``Bearer ...``.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SENSITIVE_KEY = re.compile(r"(token|api[_-]?key|authorization|secret|password|book_text)", re.IGNORECASE)
BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
QUERY_SECRET = re.compile(r"((?:token|api_key|key)=)[^&\s\"']+", re.IGNORECASE)  # ví dụ /auth?token=...
LLM_KEY = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{6,}|AIza[A-Za-z0-9_-]{10,})")  # API key của các hãng AI
_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}
REDACTED = "***"


def redact(value: Any) -> Any:
    """Che bí mật trong dict/list/chuỗi, đệ quy."""
    if isinstance(value, dict):
        return {k: (REDACTED if SENSITIVE_KEY.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = BEARER.sub(r"\1" + REDACTED, LLM_KEY.sub(REDACTED, value))
        return QUERY_SECRET.sub(r"\1" + REDACTED, value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "module": record.name,
            "event": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(redact(payload), ensure_ascii=False, default=str)


def setup_logging(log_dir: Path | None, level: int = logging.INFO) -> None:
    """Ghi ra stderr và (nếu có ``log_dir``) file ``app.log`` xoay vòng 5 x 5 MB."""
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    formatter = JsonFormatter()
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(stream)
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / "app.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
