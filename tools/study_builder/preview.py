"""Trang HTML để người duyệt đọc bài: bàn cờ, lời giảng, đáp án, lời giải và kết quả kiểm."""

from __future__ import annotations

import html

import chess
import chess.svg

from backend.study.grading import san_line, solution
from backend.study.models import (
    ChoiceExercise,
    Exercise,
    Lesson,
    LineExercise,
    Overview,
    PlayoutExercise,
    Section,
    Text,
)
from tools.study_builder.verify import Report

STYLE = """
body{font:15px/1.55 system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1b2126}
h1{margin-top:48px;border-top:2px solid #ccc;padding-top:24px} h3{margin:28px 0 6px}
.row{display:flex;gap:20px;align-items:flex-start;flex-wrap:wrap} .row>div{flex:1;min-width:320px}
.en{color:#5b6670} .ans{background:#e8f5ee;padding:8px 12px;border-radius:6px} .err{color:#b00020}
.warn{color:#8a5a00} code{background:#f0f2f4;padding:1px 5px;border-radius:4px}
.aside{background:#fbf5e6;padding:8px 12px;border-radius:6px;margin:10px 0} q{color:#5b6670;font-size:13px}
"""


def _text(t: Text) -> str:
    return f"<p>{html.escape(t.vi)}</p><p class='en'>{html.escape(t.en)}</p>"


def _overview(o: Overview) -> str:
    out = _text(o.about)
    groups = [("Mục tiêu của Trắng", [o.white]), ("Mục tiêu của Đen", [o.black])]
    groups += [("Điểm mạnh", o.strengths), ("Điểm yếu", o.weaknesses), ("Nguyên tắc cần nhớ", o.principles)]
    for title, items in groups:
        if items:
            out += f"<h4>{title}</h4><ul>{''.join(f'<li>{_text(t)}</li>' for t in items)}</ul>"
    return out


def _svg(fen: str | None, moves: str, orientation: str) -> str:
    board = chess.Board(fen) if fen else chess.Board()
    last = None
    for last in san_line(moves, board):
        board.push(last)
    side = chess.WHITE if orientation == "white" else chess.BLACK
    return chess.svg.board(board, size=300, orientation=side, lastmove=last)


def _section_extra(s: Section) -> str:
    out = "".join(f"<li>nước {n}: {_text(t)}</li>" for n, t in sorted(s.notes.items()))
    out = f"<ul>{out}</ul>" if out else ""
    if s.branches:
        rows = "".join(
            f"<li><b>{html.escape(', '.join([b.moves.split()[0], *b.also]))}: {b.result}</b> "
            f"<code>{html.escape(b.moves)}</code>{_text(b.body)}</li>"
            for b in s.branches
        )
        out += f"<h4>Nếu đi khác (kết quả cho bên đi)</h4><ul>{rows}</ul>"
    for a in s.asides:
        links = "".join(
            f"<li><a href='{html.escape(x.url, quote=True)}'>{html.escape(x.title)}</a>"
            + (f"<br><q>{html.escape(x.quote)}</q>" if x.quote else "")
            + "</li>"
            for x in a.sources
        )
        label = "Chuyện bên lề" if a.kind == "story" else "Mẹo"
        out += (
            f"<div class='aside'><b>{label}: {html.escape(a.title.vi)}</b> / {html.escape(a.title.en)}"
            f"{_text(a.body)}<ul>{links}</ul></div>"
        )
    return out


def _exercise(e: Exercise, checked: str | None) -> str:
    extra = ""
    if isinstance(e, LineExercise):
        svg = _svg(None, e.moves, e.color)
        notes = "".join(f"<li>ply {p}: {_text(t)}</li>" for p, t in sorted(e.notes.items()))
        extra = f"<p><b>{html.escape(e.name)}</b></p><ul>{notes}</ul>"
    else:
        turn = "white" if e.fen is None or chess.Board(e.fen).turn == chess.WHITE else "black"
        svg = _svg(e.fen, "", turn) if e.fen else ""
    if isinstance(e, ChoiceExercise):
        items = "".join(f"<li>{'✔ ' if c.id == e.answer else ''}{_text(c.text)}</li>" for c in e.choices)
        extra = f"<ul>{items}</ul>"
    answer = solution(e)
    if isinstance(answer, list):
        answer = ", ".join(m["san"] for m in answer)
    if isinstance(e, PlayoutExercise):
        answer = f"{e.goal} / {e.finish}, tối đa {e.max_moves} nước"
    hint = f"<p>Gợi ý:</p>{_text(e.hint)}" if e.hint else ""
    return (
        f"<h3>{e.id} <code>{e.type}</code>{' ★' if e.key else ''} <code>{checked or 'chưa kiểm'}</code></h3>"
        f"<div class='row'>{svg}<div>{_text(e.prompt)}{extra}{hint}"
        f"<div class='ans'><b>{html.escape(str(answer))}</b>{_text(e.explanation)}</div></div></div>"
    )


def render(items: list[tuple[Lesson, Report, str]]) -> str:
    body = []
    for lesson, report, status in items:
        body.append(f"<h1>{html.escape(lesson.title.vi)} <small>({lesson.id}, {status})</small></h1>")
        body += [f"<p class='err'>LỖI {html.escape(x)}</p>" for x in report.errors]
        body += [f"<p class='warn'>Chú ý: {html.escape(x)}</p>" for x in report.warnings]
        body.append(_text(lesson.intro))
        body.append(f"<h2>Tổng quan</h2>{_overview(lesson.overview)}")
        for s in lesson.sections:
            has_board = s.fen or s.moves
            svg = _svg(s.fen, "" if s.fen else s.moves, s.orientation) if has_board else ""
            line = f"<p><code>{html.escape(s.moves)}</code></p>" if s.moves else ""
            block = f"<div class='row'>{svg}<div>{_text(s.body)}{line}</div></div>"
            body.append(f"<h3>{html.escape(s.title.vi)}</h3>{block}{_section_extra(s)}")
        body.append("<h2>Bài tập</h2>")
        body += [_exercise(e, report.checks.get(e.id)) for e in lesson.exercises]
        body.append("<p>Nguồn: " + "; ".join(map(html.escape, lesson.sources)) + "</p>")
    return (
        "<!DOCTYPE html><html lang='vi'><meta charset='utf-8'><title>Duyệt bài Study</title>"
        f"<style>{STYLE}</style><body>{''.join(body)}</body></html>"
    )
