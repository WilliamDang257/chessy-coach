"""Kiểm tra tự động câu trả lời của chat trong app trước khi hiển thị (docs/coach-rules.md mục 10 và 12.4).

- Nước SAN: phải có trong kết quả công cụ, trong ván, trong ngữ cảnh app đưa vào hoặc trong câu hỏi của người
  dùng; chuỗi nước tự ghép từ một thế cờ của ván thì phải đi được trên bàn cờ.
- Phần trăm và điểm engine: phải khớp một con số công cụ trả về (cho phép làm tròn, phần bù 100 và hiệu hai
  số).
- Nhãn tư duy: chỉ nhãn công cụ đã trả.

Tốt đơn lẻ không có số nước ("ô e4") không tính là nước đi. Đây là kiểm tra căn cứ, không
phải chấm chất lượng lời giảng.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import chess

from backend.core.config import ChatConfig

_SAN = (
    r"(?:O-O-O|O-O|0-0-0|0-0|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]"
    r"|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?)"
)
_TOKEN = re.compile(
    rf"(?<![A-Za-z0-9])(?:(\d{{1,3}})\s?(\.{{3}}|…|\.)\s?)?({_SAN})(?![A-Za-z0-9])([+#])?[!?]*"
)
_BARE_PAWN = re.compile(r"[a-h][1-8]")
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_EVAL = re.compile(r"(?<![\w.,])([+\-−]\d{1,2}[.,]\d{1,2})(?![\d%]|\s*%)")
_DECIMAL = re.compile(r"\d+[.,]\d+")
# Số nguyên trong kết quả công cụ phần lớn là số nước, mã ván, độ sâu: chỉ coi là tỷ lệ khi tên trường nói
# vậy.
_RATE_KEY = re.compile(r"wp|pct|percent|rate|share|accuracy|^(win|draw|loss|white|black)$")
_EVAL_KEY = re.compile(r"cp|eval")
_LABELS = (
    "no_threat_check", "no_blunder_check", "no_cct", "rushed", "greedy", "no_plan", "let_go", "time_panic",
    "miscalculation",
)  # fmt: skip


@dataclass(frozen=True)
class Issue:
    kind: str  # move / illegal_line / number / label
    text: str


@dataclass
class Evidence:
    """Những gì câu trả lời được phép nêu."""

    moves: set[str] = field(default_factory=set)
    lines: list[str] = field(default_factory=list)  # chuỗi nước liền nhau của từng nguồn, dạng " a b c "
    percents: set[float] = field(default_factory=set)
    evals: set[float] = field(default_factory=set)  # đơn vị quân tốt, bỏ dấu
    labels: set[str] = field(default_factory=set)

    def add(self, value: Any) -> None:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        found = [canonical(m.group(3)) for m in _TOKEN.finditer(text)]
        self.moves.update(found)
        self.lines.append(f" {' '.join(found)} ")
        self._add_numbers(value, "")
        self.labels.update(label for label in _LABELS if label in text)

    def _add_numbers(self, node: Any, key: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                self._add_numbers(v, str(k))
        elif isinstance(node, list | tuple):
            for v in node:
                self._add_numbers(v, key)
        elif isinstance(node, str):
            self.percents.update(_to_float(p) for p in _PERCENT.findall(node))
            self.evals.update(_to_float(e) for e in _DECIMAL.findall(node))
        elif isinstance(node, int | float) and not isinstance(node, bool):
            value = abs(float(node))
            if _EVAL_KEY.search(key):
                self.evals.add(value / 100)
                if isinstance(node, float):
                    self.evals.add(value)
            elif isinstance(node, float) or _RATE_KEY.search(key):
                self.percents.add(value)
                if value <= 1 and "wp" not in key and "pct" not in key:
                    self.percents.add(value * 100)


def canonical(san: str) -> str:
    """Bỏ dấu ăn quân và phần phân biệt quân: ``Nbxd7`` và ``Nd7`` coi là cùng một nước."""
    san = san.replace("0", "O").replace("x", "") if san[0] in "0O" else san
    if san[0] in "KQRBN":
        return san[0] + san.replace("x", "")[-2:]
    return san


def _to_float(text: str) -> float:
    return float(text.replace(",", ".").replace("−", "-"))


@dataclass
class _Line:
    start_ply: int | None  # số nửa nước đã đi trước nước đầu của chuỗi
    sans: list[str]


def _lines(answer: str) -> list[_Line]:
    """Các chuỗi nước trong câu trả lời; nước cách nhau chỉ bằng khoảng trắng thuộc cùng chuỗi."""
    out: list[_Line] = []
    end = -1
    for m in _TOKEN.finditer(answer):
        number, dots, san = m.group(1), m.group(2), m.group(3)
        joined = bool(out) and end >= 0 and answer[end : m.start()].strip() == ""
        if _BARE_PAWN.fullmatch(san) and number is None and not joined:
            end = -1
            continue
        if joined:
            out[-1].sans.append(san)
        else:
            ply = None if number is None else 2 * (int(number) - 1) + (0 if dots == "." else 1)
            out.append(_Line(ply, [san]))
        end = m.end()
    return out


def _illegal_from(line: _Line, boards: list[chess.Board]) -> str | None:
    """Nước đầu tiên không đi được, khi chuỗi bắt đầu từ một thế cờ của ván; không rõ điểm bắt đầu thì bỏ
    qua."""
    if line.start_ply is None or line.start_ply >= len(boards) or len(line.sans) < 2:
        return None
    board = boards[line.start_ply].copy()
    for i, san in enumerate(line.sans):
        try:
            board.push_san(san.replace("0", "O") if san[0] == "0" else san)
        except ValueError:
            return None if i == 0 else san  # nước đầu không hợp lệ: chuỗi thuộc một nhánh khác
    return None


def _near(value: float, pool: Iterable[float], tolerance: float) -> bool:
    return any(abs(value - n) <= tolerance for n in pool)


def check_answer(answer: str, ev: Evidence, boards: list[chess.Board], cfg: ChatConfig) -> list[Issue]:
    issues: list[Issue] = []
    for line in _lines(answer):
        canon = [canonical(s) for s in line.sans]
        missing = [s for s, c in zip(line.sans, canon, strict=True) if c not in ev.moves]
        issues += [Issue("move", s) for s in missing]
        if not missing and not any(f" {' '.join(canon)} " in known for known in ev.lines):
            bad = _illegal_from(line, boards)
            if bad is not None:
                issues.append(Issue("illegal_line", " ".join(line.sans)))

    base = ev.percents | {100 - n for n in ev.percents if n <= 100} | {0.0, 100.0}
    quoted = [
        # "48%" là số đã làm tròn; viết "48.2%" thì phần thập phân cũng phải khớp.
        (_to_float(p), cfg.percent_tolerance if p.isdigit() else min(0.11, cfg.percent_tolerance))
        for p in _PERCENT.findall(answer)
    ]
    known = {p for p, tol in quoted if _near(p, base, tol)}
    diffs = {abs(a - b) for a in known for b in known if a != b}
    issues += [
        Issue("number", f"{p:g}%")
        for p, _ in quoted
        if p not in known and not _near(p, diffs, cfg.percent_tolerance)
    ]
    issues += [
        Issue("number", e)
        for e in _EVAL.findall(answer)
        if not _near(abs(_to_float(e)), ev.evals, cfg.eval_tolerance)
    ]
    issues += [
        Issue("label", label)
        for label in _LABELS
        if "_" in label and label in answer and label not in ev.labels
    ]
    return list(dict.fromkeys(issues))


_RETRY = {
    "vi": (
        "Kiểm tra tự động của app: câu trả lời vừa rồi có chi tiết không có trong kết quả công cụ.\n{items}\n"
        "Viết lại toàn bộ câu trả lời: bỏ hoặc sửa các chi tiết này, hoặc gọi công cụ để lấy căn cứ. "
        "Không nhắc tới lần kiểm tra này.",
        {
            "move": "- Nước {t}: không có trong kết quả công cụ",
            "illegal_line": "- Chuỗi {t}: không đi được trên bàn cờ",
            "number": "- Con số {t}: không khớp số liệu công cụ",
            "label": "- Nhãn tư duy {t}: công cụ không trả về",
        },
    ),
    "en": (
        "Automatic check by the app: your last answer contains details that are not in the tool "
        "results.\n{items}\n"
        "Rewrite the whole answer: remove or correct these details, or call a tool to back them up. "
        "Do not mention this check.",
        {
            "move": "- Move {t}: not in any tool result",
            "illegal_line": "- Line {t}: cannot be played on the board",
            "number": "- Number {t}: does not match the tool data",
            "label": "- Mindset label {t}: not returned by any tool",
        },
    ),
}


def retry_prompt(issues: list[Issue], lang: str) -> str:
    template, kinds = _RETRY[lang]
    return template.format(items="\n".join(kinds[i.kind].format(t=i.text) for i in issues))
