import json
import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.core.config import load_config
from backend.core.logs import JsonFormatter, redact


def test_default_config_loads() -> None:
    cfg = load_config()
    assert cfg.engine.metric_depth > 0
    assert cfg.classification.inaccuracy < cfg.classification.mistake < cfg.classification.blunder


def test_override_merges_deeply(tmp_path: Path) -> None:
    override = tmp_path / "config.toml"
    override.write_text("[classification]\nblunder = 25.0\n", encoding="utf-8")
    cfg = load_config(override)
    assert cfg.classification.blunder == 25.0
    # các khóa khác trong cùng bảng vẫn giữ giá trị mặc định
    assert cfg.classification.mistake == load_config().classification.mistake


def test_missing_override_file_is_ignored(tmp_path: Path) -> None:
    assert load_config(tmp_path / "khong-co.toml") == load_config()


def test_unknown_key_rejected(tmp_path: Path) -> None:
    override = tmp_path / "config.toml"
    override.write_text("[engine]\nmetric_dept = 18\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(override)


def test_redact_nested_secrets() -> None:
    data = {
        "lichess_token": "lip_abc",
        "nested": {"api_key": "sk-1", "username": "willy"},
        "headers": ["Authorization: Bearer abc.def"],
    }
    out = redact(data)
    assert out["lichess_token"] == "***"
    assert out["nested"] == {"api_key": "***", "username": "willy"}
    assert out["headers"] == ["Authorization: Bearer ***"]


def test_json_formatter_redacts_extra_fields() -> None:
    record = logging.makeLogRecord(
        {"name": "sync", "levelno": logging.INFO, "levelname": "INFO", "msg": "gọi API", "token": "secret"}
    )
    line = json.loads(JsonFormatter().format(record))
    assert line["event"] == "gọi API"
    assert line["module"] == "sync"
    assert line["token"] == "***"


def test_redact_query_string_tokens() -> None:
    line = '127.0.0.1:5 - "GET /auth?token=abc123&x=1 HTTP/1.1" 303'
    assert redact(line) == '127.0.0.1:5 - "GET /auth?token=***&x=1 HTTP/1.1" 303'
    assert redact("/api/analysis/stream?token=zzz") == "/api/analysis/stream?token=***"
