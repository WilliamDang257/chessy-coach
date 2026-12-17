"""Nhãn tư duy (mindset): bước nào trong quy trình suy nghĩ có thể đã bị bỏ qua ở một nước sai.

Nhãn là giả thuyết suy ra từ dữ liệu engine, không phải khẳng định (docs/Chess_coach_app_description.md,
mục "Chẩn đoán tư duy"). Mỗi quy tắc trả về mức ``high`` (điều kiện rõ) hoặc ``medium`` (điều kiện chỉ
vừa đạt). Nhãn chính là quy tắc khớp đứng đầu ``mindset.priority``; độ tin cậy hạ xuống ``medium`` khi
có nhiều nhãn cùng khớp hoặc quy tắc nằm trong ``mindset.medium_only``. Mọi ngưỡng đọc từ config.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import chess

from backend.core.config import MindsetConfig
from backend.tactics.features import direct_facts

Confidence = Literal["high", "medium"]
LABELS: tuple[str, ...] = (
    "no_threat_check",
    "no_blunder_check",
    "no_cct",
    "rushed",
    "greedy",
    "no_plan",
    "let_go",
    "time_panic",
    "miscalculation",
)
ERROR_CLASSES = frozenset({"inaccuracy", "mistake", "blunder"})


@dataclass(frozen=True)
class Threat:
    """Đe dọa của đối thủ: nếu người dùng bỏ lượt thì mất ``wp_loss`` điểm %, đối thủ đi ``move``."""

    wp_loss: float
    move: chess.Move


@dataclass(frozen=True)
class MindsetInput:
    board: chess.Board  # thế cờ trước nước sai, người dùng đi
    move: chess.Move
    best: chess.Move
    kind: str  # inaccuracy / mistake / blunder / missed_tactic
    move_class: str
    phase: str
    missed_tactic: bool
    wp_best: float
    wp_second: float | None
    refutation_first: chess.Move | None  # nước đầu biến phạt của đối thủ sau nước đã đi
    refutation_motifs: tuple[str, ...]
    threat: Threat | None
    think_ms: int | None
    avg_think_ms: float | None
    clock_ms: int | None
    low_time_ms: float | None  # ngưỡng "thiếu giờ" (metrics.low_time_fraction * thời gian ban đầu)
    inaccuracy_streak: int  # số inaccuracy liên tiếp ở trung cuộc của người dùng, tính cả nước này


@dataclass(frozen=True)
class MindsetResult:
    label: str
    confidence: Confidence
    matched: dict[str, Confidence]  # mọi quy tắc khớp, theo thứ tự ưu tiên

    def to_json(self) -> dict[str, Any]:
        return {"label": self.label, "confidence": self.confidence, "matched": self.matched}


def _at_least(value: float, threshold: float, margin: float) -> Confidence:
    """Giá trị đã >= ngưỡng: ``high`` nếu vượt rõ (>= ngưỡng * (1 + margin))."""
    return "high" if value >= threshold * (1 + margin) else "medium"


def _at_most(value: float, threshold: float, margin: float) -> Confidence:
    """Giá trị đã <= ngưỡng: ``high`` nếu dưới rõ (<= ngưỡng * (1 - margin))."""
    return "high" if value <= threshold * (1 - margin) else "medium"


def _is_error(i: MindsetInput) -> bool:
    return i.move_class in ERROR_CLASSES


def _serious(i: MindsetInput) -> bool:
    return i.move_class in {"mistake", "blunder"}


def _rule_no_threat_check(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    t = i.threat
    if t is None or not _is_error(i) or t.wp_loss < c.threat_wp or i.refutation_first is None:
        return None
    if i.refutation_first == t.move:  # đối thủ thực hiện đúng đe dọa đã có
        return _at_least(t.wp_loss, c.threat_wp, c.marginal)
    if i.refutation_first.to_square == t.move.to_square:  # cùng đích, cách khác
        return "medium"
    return None


def _rule_miscalculation(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    # Đã có đe dọa, nước đi khiến đối thủ không còn thực hiện đúng đe dọa đó, nhưng vẫn là nước sai nặng:
    # có thể người dùng đã thấy đe dọa nhưng chống sai cách. Luôn chỉ ở mức medium.
    t = i.threat
    if t is None or not _serious(i) or t.wp_loss < c.threat_wp or i.refutation_first is None:
        return None
    if i.refutation_first == t.move or i.refutation_first.to_square == t.move.to_square:
        return None
    return "medium"


def _rule_no_blunder_check(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if not _serious(i):
        return None
    if i.refutation_motifs:
        return "high"
    if any(f["type"] == "leaves_hanging" for f in direct_facts(i.board, i.move)):
        return "high"
    return None


def _rule_no_cct(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if not i.missed_tactic:
        return None
    if i.board.gives_check(i.best) or i.board.is_capture(i.best):
        return "high"
    return None


def _rule_rushed(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if not _is_error(i) or i.wp_second is None or i.think_ms is None or not i.avg_think_ms:
        return None
    if i.wp_best - i.wp_second < c.only_move_gap:
        return None
    limit = c.rushed_ratio * i.avg_think_ms
    if i.think_ms > limit:
        return None
    return _at_most(i.think_ms, limit, c.marginal)


def _rule_greedy(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if i.move_class == "blunder" and i.board.is_capture(i.move):
        return "high"
    return None


def _rule_no_plan(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if i.move_class != "inaccuracy" or i.phase != "middlegame" or i.missed_tactic:
        return None
    if i.refutation_motifs or i.inaccuracy_streak < c.no_plan_streak:
        return None
    return "high"


def _rule_let_go(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if not _serious(i) or i.wp_best < c.let_go_wp:
        return None
    return _at_least(i.wp_best, c.let_go_wp, c.marginal / 10)  # wp tối đa 100: dùng biên hẹp hơn


def _rule_time_panic(i: MindsetInput, c: MindsetConfig) -> Confidence | None:
    if i.move_class != "blunder" or i.clock_ms is None or not i.low_time_ms:
        return None
    limit = i.low_time_ms
    if i.clock_ms >= limit:
        return None
    return _at_most(i.clock_ms, limit, c.marginal)


RULES: dict[str, Callable[[MindsetInput, MindsetConfig], Confidence | None]] = {
    "no_threat_check": _rule_no_threat_check,
    "no_blunder_check": _rule_no_blunder_check,
    "no_cct": _rule_no_cct,
    "rushed": _rule_rushed,
    "greedy": _rule_greedy,
    "no_plan": _rule_no_plan,
    "let_go": _rule_let_go,
    "time_panic": _rule_time_panic,
    "miscalculation": _rule_miscalculation,
}
assert set(RULES) == set(LABELS)


def label_mistake(i: MindsetInput, cfg: MindsetConfig) -> MindsetResult | None:
    """Gắn nhãn tư duy cho một nước sai; None nếu không quy tắc nào khớp."""
    matched: dict[str, Confidence] = {}
    for name in cfg.priority:
        if name in cfg.disabled:
            continue
        strength = RULES[name](i, cfg)
        if strength is None:
            continue
        matched[name] = "medium" if name in cfg.medium_only else strength
    if not matched:
        return None
    label, strength = next(iter(matched.items()))
    confidence: Confidence = "high" if strength == "high" and len(matched) == 1 else "medium"
    return MindsetResult(label=label, confidence=confidence, matched=matched)


def think_times(
    clocks_ms: list[int | None], *, initial_ms: int | None, increment_ms: int
) -> list[int | None]:
    """Thời gian nghĩ của từng nước (ms) từ đồng hồ sau nước (``%clk``).

    ``think = đồng hồ sau nước trước của cùng bên - đồng hồ sau nước này + increment``. Nước đầu của mỗi
    bên so với thời gian ban đầu.
    """
    out: list[int | None] = []
    for k, clk in enumerate(clocks_ms):
        prev = clocks_ms[k - 2] if k >= 2 else initial_ms
        if clk is None or prev is None:
            out.append(None)
        else:
            out.append(max(0, prev - clk + increment_ms))
    return out
