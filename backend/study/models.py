"""Định dạng file bài học ``assets/study/<chủ đề>/*.json`` (soạn tay, kiểm bằng ``tools.study_builder``)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.endgame.tablebase import Result

Topic = Literal["openings", "middlegame", "pawn_endgame", "rook_endgame"]
TOPICS: tuple[Topic, ...] = ("openings", "middlegame", "pawn_endgame", "rook_endgame")
Color = Literal["white", "black"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Text(_Strict):
    vi: str = Field(min_length=1)
    en: str = Field(min_length=1)


class Fact(_Strict):
    """Khẳng định kiểm được bằng tablebase: kết quả cho bên phải đi."""

    fen: str
    result: Result


class FactsClaim(_Strict):
    kind: Literal["facts"]
    facts: list[Fact] = Field(min_length=1)


class BestMoveClaim(_Strict):
    """Chỉ phương án đúng (``move`` SAN tại ``fen`` của câu hỏi) giữ được kết quả hoặc không mất điểm."""

    kind: Literal["best_move"]


class OpeningNameClaim(_Strict):
    """Chuỗi nước ``moves`` có đúng tên ``name`` trong chess-openings."""

    kind: Literal["opening_name"]
    moves: str
    name: str


Claim = Annotated[FactsClaim | BestMoveClaim | OpeningNameClaim, Field(discriminator="kind")]


class Choice(_Strict):
    id: str
    text: Text
    move: str | None = None  # SAN, cho claim best_move


class _Exercise(_Strict):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    key: bool = False  # bài cốt lõi: luôn vào lịch ôn, cần đúng lại để "đã vững"
    prompt: Text
    explanation: Text
    hint: Text | None = None


class ChoiceExercise(_Exercise):
    type: Literal["choice"]
    fen: str | None = None
    choices: list[Choice] = Field(min_length=2, max_length=5)
    answer: str
    claim: Claim | None = None

    @model_validator(mode="after")
    def _answer_exists(self) -> ChoiceExercise:
        ids = [c.id for c in self.choices]
        if len(set(ids)) != len(ids) or self.answer not in ids:
            raise ValueError("choices trùng id hoặc thiếu answer")
        return self


class MoveExercise(_Exercise):
    type: Literal["move"]
    fen: str
    accept: list[str] = Field(min_length=1)  # SAN, mọi nước đúng


class WdlExercise(_Exercise):
    type: Literal["wdl"]
    fen: str
    result: Result  # cho bên phải đi


class PlayoutExercise(_Exercise):
    """Chơi tiếp với máy; người học là bên phải đi ở ``fen``."""

    type: Literal["playout"]
    fen: str
    goal: Literal["win", "draw"]
    finish: Literal["mate", "promotion", "hold"]
    max_moves: int = Field(gt=0, lt=50)  # số nước của người học
    plan: list[str] = Field(default_factory=list)  # UCI máy ưu tiên đi nếu vẫn giữ kết quả

    @model_validator(mode="after")
    def _finish_matches_goal(self) -> PlayoutExercise:
        if (self.goal == "draw") != (self.finish == "hold"):
            raise ValueError("goal draw đi với finish hold; goal win đi với mate hoặc promotion")
        return self


class LineExercise(_Exercise):
    type: Literal["line"]
    color: Color
    moves: str  # SAN cách nhau bởi dấu cách, từ thế ban đầu
    name: str  # tên trong chess-openings của thế cờ có tên sau cùng trên biến
    notes: dict[int, Text] = Field(default_factory=dict)  # ply (1 = nước đầu của Trắng) -> ghi chú
    allow_reason: str | None = None  # gambit: lý do cho phép nước vượt ngưỡng inaccuracy


Exercise = Annotated[
    ChoiceExercise | MoveExercise | WdlExercise | PlayoutExercise | LineExercise,
    Field(discriminator="type"),
]


class Source(_Strict):
    title: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://")
    quote: str | None = None  # đoạn làm căn cứ, chỉ hiện ở trang duyệt để người duyệt đối chiếu


class Aside(_Strict):
    """Phần phụ của bài giảng: chuyện bên lề hoặc mẹo. Luôn phải có nguồn."""

    kind: Literal["story", "tip"]
    title: Text
    body: Text
    sources: list[Source] = Field(min_length=1)


class Branch(_Strict):
    """Nhánh "nếu đi khác thì sao": một nước khác tại ``fen`` của phần, kèm cách ván cờ tiếp diễn."""

    moves: str = Field(min_length=1)  # SAN; nước đầu là nước đang xét
    also: list[str] = Field(default_factory=list)  # SAN các nước khác cùng kết quả, cùng lý do
    result: Result | None = None  # cho bên đi ở ``fen``, sau nước đầu; bắt buộc khi tablebase kiểm được
    body: Text


class Section(_Strict):
    """Một phần bài giảng: chữ, có thể kèm thế cờ, chuỗi nước xem từng bước, nhánh phụ và mục bên lề."""

    title: Text
    body: Text
    fen: str | None = None
    moves: str = ""  # SAN
    notes: dict[int, Text] = Field(default_factory=dict)  # thứ tự nước trong ``moves`` (từ 1) -> giải thích
    orientation: Color = "white"
    facts: list[Fact] = Field(default_factory=list)
    branches: list[Branch] = Field(default_factory=list)
    asides: list[Aside] = Field(default_factory=list)

    @model_validator(mode="after")
    def _notes_and_branches(self) -> Section:
        if any(not 1 <= n <= len(self.moves.split()) for n in self.notes):
            raise ValueError("notes trỏ tới nước không có trong moves")
        if self.branches and self.fen is None:
            raise ValueError("branches cần fen")
        return self


class Overview(_Strict):
    """Tổng quan đọc trước bài giảng: bức tranh chung, mục tiêu hai bên, điểm mạnh/yếu, nguyên tắc."""

    about: Text
    white: Text  # mục tiêu của Trắng
    black: Text  # mục tiêu của Đen
    strengths: list[Text] = Field(default_factory=list)  # của khai cuộc, nhìn từ bên người học
    weaknesses: list[Text] = Field(default_factory=list)
    principles: list[Text] = Field(min_length=2, max_length=4)
    moves: str = ""  # SAN từ thế ban đầu tới thế cờ minh họa; trống thì lấy thế cờ của phần giảng đầu tiên


class OpeningSignal(_Strict):
    families: list[str] = Field(min_length=1)  # họ khai cuộc theo chess-openings
    color: Color


class Signals(_Strict):
    """Khi nào bài được gợi ý từ dữ liệu ván (xem ``backend.study.signals``)."""

    openings: list[OpeningSignal] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)  # ví dụ "RP-R": quân mỗi bên, không tính vua


class Lesson(_Strict):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    topic: Topic
    order: int
    level: Literal[1, 2, 3]
    title: Text
    intro: Text
    overview: Overview
    requires: list[str] = Field(default_factory=list)
    signals: Signals = Field(default_factory=Signals)
    sources: list[str] = Field(min_length=1)
    sections: list[Section] = Field(min_length=1)
    exercises: list[Exercise] = Field(min_length=1)

    @model_validator(mode="after")
    def _exercises_ok(self) -> Lesson:
        ids = [e.id for e in self.exercises]
        if len(set(ids)) != len(ids):
            raise ValueError("bài tập trùng id")
        if not any(e.key for e in self.exercises):
            raise ValueError("cần ít nhất một bài tập cốt lõi (key)")
        o = self.overview
        if self.topic == "openings" and not (o.moves and o.strengths and o.weaknesses):
            raise ValueError("tổng quan khai cuộc cần moves, strengths và weaknesses")
        return self
