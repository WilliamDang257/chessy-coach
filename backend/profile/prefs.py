"""coach_prefs: mặc định ``[coach]`` trong config, ghi đè bằng ``settings.coach_prefs``; thêm ngôn ngữ."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from backend.core.config import AppConfig


def coach_prefs(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, Any]:
    c = cfg.coach
    prefs: dict[str, Any] = {
        "explain_depth": c.explain_depth,
        "show_mindset": c.show_mindset,
        "training_style": c.training_style,
        "tone": c.tone,
    }
    row = conn.execute("SELECT value FROM settings WHERE key = 'coach_prefs'").fetchone()
    if row:
        prefs.update({k: v for k, v in json.loads(row["value"]).items() if k in prefs})
    lang = conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
    prefs["language"] = json.loads(lang["value"]) if lang else "vi"
    return prefs
