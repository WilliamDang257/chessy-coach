"""Trắc nghiệm tổng hợp: câu hỏi sinh từ nội dung bài học đã kiểm, không soạn thêm và không dùng LLM.

Mỗi câu có id ``<dạng>~<bài>~<vị trí>~<seed>``. Dựng lại câu từ id cho đúng kết quả cũ, nên chấm bài không cần
lưu trạng thái và đáp án không gửi kèm câu hỏi. Các dạng:

- ``name``: tên khai cuộc/biến của thế cờ (theo chess-openings).
- ``next_move``: nước tiếp theo trong biến chính của bài.
- ``sequence``: chuỗi nước tiếp theo.
- ``why``: lời giải thích đúng của một nước.
- ``idea``: điều xảy ra sau một nước (các nhánh "nếu đi khác thì sao" của cùng thế cờ).
- ``result``: thắng/hòa/thua, từ kết quả đã kiểm bằng tablebase.
- ``lesson``: câu trắc nghiệm có sẵn trong bài.
- ``best_move``: tìm nước đúng; mọi nước khác đã được kiểm là kém hơn (bài tập ``move``).
- ``moves_of``: chuỗi nước nào dẫn tới khai cuộc/biến có tên cho trước.
- ``plan``: mục tiêu của một bên trong khai cuộc.
- ``character``: khai cuộc thuộc loại open, semi-open, closed hay semi-closed.
"""

from __future__ import annotations

import random
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, cast, get_args

import chess

from backend.core.errors import AppError
from backend.openings.book import OpeningBook, family_of
from backend.study.content import StudyLibrary
from backend.study.grading import san_line
from backend.study.models import (
    ChoiceExercise,
    Lesson,
    LineExercise,
    MoveExercise,
    Text,
    Topic,
    WdlExercise,
)
from backend.study.openings import CHARACTERS, character_of, group_of

Kind = Literal[
    "name", "next_move", "sequence", "why", "idea", "result", "lesson",
    "best_move", "moves_of", "plan", "character",
]  # fmt: skip
KINDS: tuple[Kind, ...] = get_args(Kind)
RESULTS = ("win", "draw", "loss")
CHOICES = 4
MIN_CHOICES = 3
SEQUENCE_PLIES = 3
MAX_NAMED_PLY = 14  # biến dài hơn thì bốn phương án khó đọc
MIN_PLY = 4  # trước đó chưa ra dáng khai cuộc nào
_SQUARE = re.compile(r"[a-h][1-8]")
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Spot:
    """Chỗ có thể đặt câu hỏi: ``where`` là vị trí trong bài, ví dụ ``s2.7`` (phần 2, nước 7)."""

    kind: Kind
    lesson: Lesson
    where: str


@dataclass
class Question:
    id: str
    kind: Kind
    lesson: Lesson
    fen: str | None
    side: str | None
    choices: list[dict[str, Any]]  # {"id", "text": {vi, en}}; id là số thứ tự sau khi trộn
    answer: str
    explanation: Text | None = None
    prompt: Text | None = None
    params: dict[str, Any] = field(default_factory=dict)
    last_move: str | None = None
    line: list[str] = field(default_factory=list)  # các nước đã đi, để hiện kèm

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "topic": self.lesson.topic,
            "lesson_id": self.lesson.id,
            "lesson_title": self.lesson.title.model_dump(),
            "fen": self.fen,
            "side": self.side,
            "last_move": self.last_move,
            "line": self.line,
            "prompt": self.prompt.model_dump() if self.prompt else None,
            "params": self.params,
            "choices": self.choices,
        }


def _same(text: str) -> dict[str, str]:
    return {"vi": text, "en": text}


def _side(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


class QuizBuilder:
    def __init__(self, library: StudyLibrary, book: OpeningBook) -> None:
        self.library, self.book = library, book
        self._names = self._all_names()
        self._epds = self._lesson_epds()
        self._notes = list(self._all_notes())
        self._named_lines = self._all_named_lines()

    # --- liệt kê chỗ hỏi được ---

    def spots(self, topics: set[Topic]) -> list[Spot]:
        out: list[Spot] = []
        for x in self.library.lessons.values():
            if x.lesson.topic in topics:
                out += [Spot(k, x.lesson, w) for k, w in self._lesson_spots(x.lesson)]
        return out

    def _lesson_spots(self, les: Lesson) -> Iterator[tuple[Kind, str]]:
        for i, s in enumerate(les.sections):
            plies = len(s.moves.split())
            if s.fen is None and plies and les.topic == "openings":
                yield from self._line_spots(f"s{i}", plies)
            for n in s.notes:
                yield "why", f"s{i}.{n}"
            if len(s.branches) >= MIN_CHOICES:
                for b in range(len(s.branches)):
                    yield "idea", f"s{i}.{b}"
            for f in range(len(s.facts)):
                yield "result", f"s{i}.{f}"
        for i, e in enumerate(les.exercises):
            if isinstance(e, LineExercise):
                yield from self._line_spots(f"e{i}", len(e.moves.split()))
                yield "name", f"e{i}"
                yield "moves_of", f"e{i}"
            elif isinstance(e, WdlExercise):
                yield "result", f"e{i}"
            elif isinstance(e, ChoiceExercise):
                yield "lesson", f"e{i}"
            elif isinstance(e, MoveExercise):
                yield "best_move", f"e{i}"
        if les.topic == "openings":
            yield "plan", "white"
            yield "plan", "black"
            if character_of(les):
                yield "character", "o"

    @staticmethod
    def _line_spots(where: str, plies: int) -> Iterator[tuple[Kind, str]]:
        for ply in range(MIN_PLY, plies):
            yield "next_move", f"{where}.{ply}"
        for ply in range(MIN_PLY, plies - SEQUENCE_PLIES + 1):
            yield "sequence", f"{where}.{ply}"

    # --- chọn câu ---

    def pick(self, count: int, topics: set[Topic], rng: random.Random) -> list[Question]:
        """Trộn đều các chủ đề và các dạng; mỗi thế cờ chỉ hỏi một lần."""
        pools: dict[tuple[Topic, Kind], list[Spot]] = {}
        for spot in self.spots(topics):
            pools.setdefault((spot.lesson.topic, spot.kind), []).append(spot)
        out: list[Question] = []
        seen: set[str] = set()
        asked: dict[Topic, int] = {}
        used: dict[Kind, int] = {}
        while pools and len(out) < count:
            topic, kind = min(pools, key=lambda k: (asked.get(k[0], 0), used.get(k[1], 0), rng.random()))
            pool = pools[topic, kind]
            spot = pool.pop(rng.randrange(len(pool)))
            if not pool:
                del pools[topic, kind]
            q = self._try(spot, rng.randrange(10**6))
            if q is None or (q.fen or q.id) in seen:
                continue
            seen.add(q.fen or q.id)
            asked[topic] = asked.get(topic, 0) + 1
            used[kind] = used.get(kind, 0) + 1
            out.append(q)
        rng.shuffle(out)
        return out

    def rebuild(self, question_id: str) -> Question:
        kind, _, rest = question_id.partition("~")
        lesson_id, _, rest = rest.partition("~")
        where, _, seed = rest.partition("~")
        loaded = self.library.lessons.get(lesson_id)
        q = None
        if loaded and seed.isdigit() and (kind, where) in set(self._lesson_spots(loaded.lesson)):
            q = self._try(Spot(cast(Kind, kind), loaded.lesson, where), int(seed))
        if q is None:
            raise AppError("question_not_found", f"Không có câu hỏi {question_id}", status=404)
        return q

    def _try(self, spot: Spot, seed: int) -> Question | None:
        """Dựng câu hỏi; ``None`` khi không đủ phương án sai cho ra câu hỏi tử tế."""
        rng = random.Random(f"{spot.kind}~{spot.lesson.id}~{spot.where}~{seed}")
        q: Question | None = getattr(self, f"_q_{spot.kind}")(spot, rng)
        if q is not None:
            q.id = f"{spot.kind}~{spot.lesson.id}~{spot.where}~{seed}"
        return q

    # --- từng dạng câu hỏi ---

    def _line(self, spot: Spot) -> tuple[list[str], int]:
        head, _, ply = spot.where.partition(".")
        i = int(head[1:])
        if head[0] == "s":
            return spot.lesson.sections[i].moves.split(), int(ply)
        return cast(LineExercise, spot.lesson.exercises[i]).moves.split(), int(ply or 0)

    @staticmethod
    def _ask(
        spot: Spot,
        rng: random.Random,
        right: dict[str, str],
        wrong: list[dict[str, str]],
        *,
        board: chess.Board | None,
        shuffle: bool = True,
        **extra: Any,
    ) -> Question:
        texts = [right, *wrong]
        if shuffle:
            rng.shuffle(texts)
        return Question(
            id="",
            kind=spot.kind,
            lesson=spot.lesson,
            fen=board.fen() if board else None,
            side=_side(board) if board else None,
            choices=[{"id": str(i), "text": t} for i, t in enumerate(texts)],
            answer=str(texts.index(right)),
            last_move=board.peek().uci() if board and board.move_stack else None,
            **extra,
        )

    def _all_names(self) -> list[tuple[str, str]]:
        """(họ, tên) của mọi biến trong các bài khai cuộc, làm phương án sai."""
        exercises = [e for x in self.library.lessons.values() for e in x.lesson.exercises]
        names = {e.name for e in exercises if isinstance(e, LineExercise)}
        return sorted((family_of(n), n) for n in names)

    def _q_name(self, spot: Spot, rng: random.Random) -> Question | None:
        sans, _ = self._line(spot)
        tag = self.book.tag(san_line(" ".join(sans)))
        if tag.name is None or tag.named_ply is None:
            return None
        board = chess.Board()
        for san in sans[: tag.named_ply]:
            board.push_san(san)
        family = family_of(tag.name)
        # Hai biến cùng họ (khó hơn) rồi tới họ khác; bỏ tên bao trùm hoặc nằm trong tên đúng.
        others = [n for n in self._names if n[1] not in tag.name and tag.name not in n[1]]
        rng.shuffle(others)
        near = [n for f, n in others if f == family][: CHOICES // 2]
        far = [n for f, n in others if f != family][: CHOICES - 1 - len(near)]
        if len(near) + len(far) < MIN_CHOICES - 1:
            return None
        return self._ask(
            spot, rng, _same(tag.name), [_same(n) for n in near + far], board=board,
            explanation=spot.lesson.intro, line=sans[: tag.named_ply],
        )  # fmt: skip

    def _wrong_moves(self, board: chess.Board, right: str, rng: random.Random) -> list[str]:
        """Nước hợp lệ nhưng ngoài lý thuyết: không dẫn tới thế nào trong cây khai cuộc hay trong các bài."""
        plausible: list[str] = []
        rest: list[str] = []
        for move in board.legal_moves:
            san = board.san(move)
            after = board.copy(stack=False)
            after.push(move)
            if san == right or self.book.lookup(after) or after.epd() in self._epds:
                continue
            # Ưu tiên nước trông tự nhiên: ăn quân, chiếu, ra quân, đi tốt trung tâm.
            piece = board.piece_type_at(move.from_square)
            natural = (
                board.is_capture(move)
                or board.gives_check(move)
                or (
                    piece in (chess.KNIGHT, chess.BISHOP) and chess.square_file(move.to_square) in range(1, 7)
                )
                or (piece == chess.PAWN and chess.square_file(move.to_square) in range(2, 6))
            )
            (plausible if natural else rest).append(san)
        rng.shuffle(plausible)
        rng.shuffle(rest)
        return plausible + rest

    def _lesson_epds(self) -> frozenset[str]:
        """Mọi thế cờ trên các biến của bài khai cuộc: nước dẫn tới đó không được làm phương án sai."""
        out = set()
        for x in self.library.lessons.values():
            if x.lesson.topic != "openings":
                continue
            lines = [e.moves for e in x.lesson.exercises if isinstance(e, LineExercise)]
            lines += [s.moves for s in x.lesson.sections if s.moves and s.fen is None]
            for moves in lines:
                board = chess.Board()
                for san in moves.split():
                    board.push_san(san)
                    out.add(board.epd())
        return frozenset(out)

    def _at(self, spot: Spot) -> tuple[chess.Board, list[str], int]:
        sans, ply = self._line(spot)
        board = chess.Board()
        for san in sans[:ply]:
            board.push_san(san)
        return board, sans, ply

    def _note(self, spot: Spot, ply: int) -> Text | None:
        head = spot.where.partition(".")[0]
        i = int(head[1:])
        owner = spot.lesson.sections[i] if head[0] == "s" else spot.lesson.exercises[i]
        return cast(dict[int, Text], getattr(owner, "notes", {})).get(ply)

    def _q_next_move(self, spot: Spot, rng: random.Random) -> Question | None:
        board, sans, ply = self._at(spot)
        wrong = self._wrong_moves(board, sans[ply], rng)[: CHOICES - 1]
        if len(wrong) < MIN_CHOICES - 1:
            return None
        return self._ask(
            spot, rng, _same(sans[ply]), [_same(w) for w in wrong], board=board,
            explanation=self._note(spot, ply + 1), line=sans[:ply],
            params={"name": self.book.tag(san_line(" ".join(sans[: ply + 1]))).name},
        )  # fmt: skip

    def _q_sequence(self, spot: Spot, rng: random.Random) -> Question | None:
        """Phương án sai: thay một nước trong chuỗi đúng bằng nước ngoài lý thuyết, phần còn lại hợp lệ."""
        board, sans, ply = self._at(spot)
        right = sans[ply : ply + SEQUENCE_PLIES]
        wrong: list[list[str]] = []
        for at in rng.sample(range(SEQUENCE_PLIES), SEQUENCE_PLIES) * 2:
            b = board.copy(stack=False)
            for san in right[:at]:
                b.push_san(san)
            for alt in self._wrong_moves(b, right[at], rng)[:6]:
                line = [*right[:at], alt, *right[at + 1 :]]
                if line not in wrong and self._legal(board, line):
                    wrong.append(line)
                    break
        if len(wrong) < MIN_CHOICES - 1:
            return None
        others = [_same(_numbered(board, w)) for w in wrong[: CHOICES - 1]]
        return self._ask(
            spot, rng, _same(_numbered(board, right)), others,
            board=board, line=sans[:ply],
            params={"name": self.book.tag(san_line(" ".join(sans))).name},
        )  # fmt: skip

    @staticmethod
    def _legal(board: chess.Board, line: list[str]) -> bool:
        b = board.copy(stack=False)
        try:
            for san in line:
                b.push_san(san)
        except ValueError:
            return False
        return True

    def _q_why(self, spot: Spot, rng: random.Random) -> Question | None:
        head, _, n = spot.where.partition(".")
        s = spot.lesson.sections[int(head[1:])]
        ply = int(n)
        right = s.notes[ply]
        board = chess.Board(s.fen) if s.fen else chess.Board()
        sans = s.moves.split()
        for san in sans[: ply - 1]:
            board.push_san(san)
        move = board.parse_san(sans[ply - 1])
        color, piece = board.turn, board.piece_type_at(move.from_square)
        board.push(move)
        if not _specific(right):
            return None
        wrong: list[Text] = []
        for note in self._other_notes(spot.lesson.topic, color, cast(int, piece), rng):
            if all(_distinct(note, t) for t in [right, *wrong]):
                wrong.append(note)
            if len(wrong) == CHOICES - 1:
                break
        if len(wrong) < MIN_CHOICES - 1:
            return None
        return self._ask(
            spot, rng, right.model_dump(), [t.model_dump() for t in wrong], board=board,
            params={"move": sans[ply - 1]}, line=sans[:ply] if s.fen is None else [],
            explanation=s.body,
        )  # fmt: skip

    def _all_notes(self) -> Iterator[tuple[Topic, chess.Color, int, Text]]:
        for x in self.library.lessons.values():
            for s in x.lesson.sections:
                board = chess.Board(s.fen) if s.fen else chess.Board()
                for i, san in enumerate(s.moves.split(), start=1):
                    move = board.parse_san(san)
                    color, piece = board.turn, cast(int, board.piece_type_at(move.from_square))
                    board.push(move)
                    if i in s.notes and _specific(s.notes[i]):
                        yield x.lesson.topic, color, piece, s.notes[i]

    def _other_notes(self, topic: Topic, color: chess.Color, piece: int, rng: random.Random) -> list[Text]:
        """Lời giải thích của nước do loại quân khác đi, cùng màu và cùng chủ đề: đọc hợp lý nhưng sai."""
        out = [n for t, c, p, n in self._notes if t == topic and c == color and p != piece]
        rng.shuffle(out)
        return out

    def _q_idea(self, spot: Spot, rng: random.Random) -> Question | None:
        head, _, n = spot.where.partition(".")
        s = spot.lesson.sections[int(head[1:])]
        branch = s.branches[int(n)]
        wrong = [b.body for i, b in enumerate(s.branches) if i != int(n) and b.body != branch.body]
        rng.shuffle(wrong)
        if len(wrong) < MIN_CHOICES - 1:
            return None
        board = chess.Board(s.fen) if s.fen else chess.Board()
        san = branch.moves.split()[0]
        board.push_san(san)
        return self._ask(
            spot, rng, branch.body.model_dump(), [t.model_dump() for t in wrong[: CHOICES - 1]],
            board=board, params={"move": san}, explanation=s.body,
        )  # fmt: skip

    def _q_result(self, spot: Spot, rng: random.Random) -> Question | None:
        head, _, n = spot.where.partition(".")
        explanation: Text
        if head[0] == "s":
            s = spot.lesson.sections[int(head[1:])]
            fact = s.facts[int(n)]
            fen, result, explanation = fact.fen, fact.result, s.body
        else:
            e = cast(WdlExercise, spot.lesson.exercises[int(head[1:])])
            fen, result, explanation = e.fen, e.result, e.explanation
        q = self._ask(
            spot, rng, _same(result), [_same(r) for r in RESULTS if r != result],
            board=chess.Board(fen), shuffle=False, explanation=explanation,
        )  # fmt: skip
        # Luôn theo thứ tự thắng/hòa/thua; nhãn do giao diện dịch.
        q.choices = [{"id": r, "text": _same(r)} for r in RESULTS]
        q.answer = result
        return q

    def _q_lesson(self, spot: Spot, rng: random.Random) -> Question | None:
        e = cast(ChoiceExercise, spot.lesson.exercises[int(spot.where[1:])])
        right = next(c.text for c in e.choices if c.id == e.answer)
        wrong = [c.text.model_dump() for c in e.choices if c.id != e.answer]
        return self._ask(
            spot, rng, right.model_dump(), wrong, board=chess.Board(e.fen) if e.fen else None,
            prompt=e.prompt, explanation=e.explanation,
        )  # fmt: skip

    def _q_best_move(self, spot: Spot, rng: random.Random) -> Question | None:
        """``verify`` đã kiểm: nước ngoài ``accept`` làm mất kết quả hoặc mất điểm rõ rệt."""
        e = cast(MoveExercise, spot.lesson.exercises[int(spot.where[1:])])
        board = chess.Board(e.fen)
        accept = {board.parse_san(s) for s in e.accept}
        # Cùng loại quân với nước đúng trước, để phương án sai không lộ.
        pieces = {board.piece_type_at(m.from_square) for m in accept}
        others = [m for m in board.legal_moves if m not in accept]
        rng.shuffle(others)
        others.sort(key=lambda m: board.piece_type_at(m.from_square) not in pieces)
        near, far = others[: CHOICES // 2], others[CHOICES // 2 :]
        rng.shuffle(far)
        wrong = [*near, *far][: CHOICES - 1]
        if len(wrong) < MIN_CHOICES - 1:
            return None
        return self._ask(
            spot, rng, _same(rng.choice(e.accept)), [_same(board.san(m)) for m in wrong], board=board,
            prompt=e.prompt, explanation=e.explanation,
        )  # fmt: skip

    def _named_line(self, sans: list[str]) -> tuple[str, list[str], str] | None:
        """(tên, các nước tới thế cờ mang tên đó, EPD)."""
        tag = self.book.tag(san_line(" ".join(sans)))
        if tag.name is None or tag.named_ply is None or not MIN_PLY - 1 <= tag.named_ply <= MAX_NAMED_PLY:
            return None
        board = chess.Board()
        for san in sans[: tag.named_ply]:
            board.push_san(san)
        return tag.name, sans[: tag.named_ply], board.epd()

    def _all_named_lines(self) -> list[tuple[str, list[str], str]]:
        exercises = [e for x in self.library.lessons.values() for e in x.lesson.exercises]
        found = {
            n[2]: n
            for e in exercises
            if isinstance(e, LineExercise) and (n := self._named_line(e.moves.split())) is not None
        }
        return sorted(found.values())

    def _q_moves_of(self, spot: Spot, rng: random.Random) -> Question | None:
        right = self._named_line(self._line(spot)[0])
        if right is None:
            return None
        name, sans, epd = right
        # Cùng thế cờ (chuyển biến) hoặc tên bao trùm nhau thì không được làm phương án sai.
        others = [n for n in self._named_lines if n[2] != epd and n[0] not in name and name not in n[0]]
        rng.shuffle(others)
        family = family_of(name)
        others.sort(key=lambda n: family_of(n[0]) != family)
        near = others[: CHOICES // 2]
        wrong = [*near, *rng.sample(others[len(near) :], min(1, len(others) - len(near)))]
        if len(wrong) < MIN_CHOICES - 1:
            return None
        start = chess.Board()
        return self._ask(
            spot, rng, _same(_numbered(start, sans)), [_same(_numbered(start, n[1])) for n in wrong],
            board=None, params={"name": name}, explanation=spot.lesson.intro,
        )  # fmt: skip

    def _overview_board(self, lesson: Lesson) -> tuple[chess.Board, list[str]]:
        board, sans = chess.Board(), lesson.overview.moves.split()
        for san in sans:
            board.push_san(san)
        return board, sans

    def _q_plan(self, spot: Spot, rng: random.Random) -> Question | None:
        side = spot.where
        right = cast(Text, getattr(spot.lesson.overview, side))
        group = group_of(spot.lesson)
        pool = [
            cast(Text, getattr(x.lesson.overview, side))
            for x in self.library.lessons.values()
            if x.lesson.topic == "openings" and group_of(x.lesson) != group
        ]
        rng.shuffle(pool)
        wrong: list[Text] = []
        for text in pool:
            fresh = _specific(text) and all(_distinct(text, t) for t in [right, *wrong])
            if len(wrong) < CHOICES - 1 and fresh:
                wrong.append(text)
        if len(wrong) < MIN_CHOICES - 1:
            return None
        board, sans = self._overview_board(spot.lesson)
        q = self._ask(
            spot, rng, right.model_dump(), [t.model_dump() for t in wrong], board=board, line=sans,
            params={"name": group}, explanation=spot.lesson.overview.about,
        )  # fmt: skip
        q.side = side  # hỏi về kế hoạch của bên này, không phải bên đang tới lượt
        return q

    def _q_character(self, spot: Spot, rng: random.Random) -> Question | None:
        board, sans = self._overview_board(spot.lesson)
        q = self._ask(
            spot, rng, _same("x"), [], board=board, line=sans, params={"name": group_of(spot.lesson)}
        )
        # Luôn cùng thứ tự; nhãn do giao diện dịch.
        q.choices = [{"id": c, "text": _same(c)} for c in CHARACTERS]
        q.answer = cast(str, character_of(spot.lesson))
        return q


def _numbered(board: chess.Board, sans: list[str]) -> str:
    """``8.Bb3 d6 9.c3`` hoặc ``8...d6 9.c3``."""
    out, white, number = [], board.turn == chess.WHITE, board.fullmove_number
    for i, san in enumerate(sans):
        out.append(f"{number}.{san}" if white else f"{number}...{san}" if i == 0 else san)
        number += not white
        white = not white
    return " ".join(out)


def _specific(note: Text) -> bool:
    """Bỏ lời quá chung ("Ra quân.") vì đúng với nhiều nước."""
    return len(note.vi) >= 20 and _SQUARE.search(note.vi) is not None


def _distinct(a: Text, b: Text) -> bool:
    """Hai lời giải thích không nói cùng ô và không trùng phần lớn từ."""
    if set(_SQUARE.findall(a.vi)) & set(_SQUARE.findall(b.vi)):
        return False
    x, y = ({w.lower() for w in _WORD.findall(t.vi)} for t in (a, b))
    return len(x & y) / min(len(x), len(y)) < 0.5
