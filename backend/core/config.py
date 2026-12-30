"""Nạp cấu hình kỹ thuật từ TOML.

Thứ tự: ``default_config.toml`` (đóng gói cùng mã) rồi ghi đè bằng ``config.toml`` cạnh file chạy
và ``config.local.toml`` (khi phát triển). Các model không có giá trị mặc định: mọi con số
phải đến từ file cấu hình, để ngưỡng và độ sâu không bị hard-code trong mã.
"""

from __future__ import annotations

import os
import sys
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_CONFIG_PATH = Path(__file__).with_name("default_config.toml")
APP_ROOT = Path(__file__).resolve().parents[2]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EngineConfig(_Strict):
    path: str
    threads_live: int
    threads_background: int
    hash_mb: int
    metric_depth: int
    metric_multipv: int
    display_depth: int
    display_multipv: int
    live_multipv: int
    live_max_updates_per_sec: int
    request_timeout_s: float
    max_time_per_position_s: float
    display_time_per_position_s: float

    @model_validator(mode="after")
    def _time_cap_below_watchdog(self) -> EngineConfig:
        if not 0 < self.max_time_per_position_s < self.request_timeout_s:
            raise ValueError("engine.max_time_per_position_s phải > 0 và < engine.request_timeout_s")
        if not 0 < self.display_time_per_position_s < self.request_timeout_s:
            raise ValueError("engine.display_time_per_position_s phải > 0 và < engine.request_timeout_s")
        return self

    def resolved_path(self) -> Path:
        """Đường dẫn không có đuôi thì trên Windows thêm ``.exe`` (cùng một cấu hình cho Windows và macOS)."""
        p = Path(self.path)
        if sys.platform == "win32" and not p.suffix:
            p = p.with_suffix(".exe")
        return p if p.is_absolute() else APP_ROOT / p

    def background_threads(self) -> int:
        if self.threads_background > 0:
            return self.threads_background
        return max(1, (os.cpu_count() or 2) - 2)


class AnalysisConfig(_Strict):
    auto_recent_games: int
    auto_min_base_s: int
    auto_max_age_days: int


class ExplainConfig(_Strict):
    mobility_delta: int
    line_plies: int


class CoachConfig(_Strict):
    explain_depth: Literal["short", "medium", "deep"]
    show_mindset: bool
    training_style: Literal["deep", "fast"]
    tone: Literal["direct", "encouraging"]


class ExplorerConfig(_Strict):
    url: str
    speeds: list[str]
    cache_days: int
    top_moves: int
    timeout_s: float


class DigestConfig(_Strict):
    curve_step_plies: int
    curve_cap_cp: int
    turning_points: int
    opening_question_ply: int
    questions_max: int
    chat_pack_moves: int


class ToolsConfig(_Strict):
    chars_per_token: int
    default_budget: int
    line_max_plies: int
    engine_time_s: float
    verify_time_s: float = Field(gt=0)
    verify_popularity_plies: int = Field(ge=0)
    mistakes_default: int
    budgets: dict[str, int]

    def budget(self, tool: str) -> int:
        return self.budgets.get(tool, self.default_budget)


class MindsetConfig(_Strict):
    priority: list[str]
    disabled: list[str]
    medium_only: list[str]
    marginal: float
    threat_wp: float
    only_move_gap: float
    rushed_ratio: float
    min_think_samples: int
    let_go_wp: float
    no_plan_streak: int
    profile_games: int = Field(ge=1)
    profile_min_count: int = Field(ge=1)
    drill_weight: float = Field(ge=0)

    @model_validator(mode="after")
    def _known_labels(self) -> MindsetConfig:
        from backend.tactics.mindset import LABELS

        names = [*self.priority, *self.disabled, *self.medium_only]
        unknown = sorted(set(names) - set(LABELS))
        if unknown:
            raise ValueError(f"mindset: nhãn không hợp lệ {unknown}")
        if sorted(self.priority) != sorted(LABELS):
            raise ValueError("mindset.priority phải liệt kê đủ mỗi nhãn đúng một lần")
        return self


class BenchmarkConfig(_Strict):
    band_min: int
    band_max: int
    band_width: int
    games_per_band: int
    time_class_band_min: dict[str, int] = {}
    profile_games_per_family_band: int
    profile_max_elo_diff: int
    profile_families: int
    profile_min_games: int
    profile_structure_ply: int
    profile_break_plies: int
    profile_top_breaks: int
    profile_theory_plies: int
    profile_branch_share: float
    profile_early_finish_move: int
    profile_eval_depth: int
    publish_every: int
    progress_stale_min: int


class GoalsConfig(_Strict):
    min_sample_games: int
    max_gap: float
    top_weaknesses: int
    weights: dict[str, tuple[float, float]]
    min_samples: dict[str, int]

    @model_validator(mode="after")
    def _known_metrics(self) -> GoalsConfig:
        from backend.goals.metrics import METRIC_DIR

        unknown = sorted(set(self.weights) - set(METRIC_DIR))
        if unknown:
            raise ValueError(f"goals.weights: chỉ số không hợp lệ {unknown}")
        if set(self.min_samples) != set(METRIC_DIR):
            raise ValueError("goals.min_samples phải có đủ và đúng các chỉ số trong danh mục")
        return self


class PuzzlesConfig(_Strict):
    url: str
    batch_size: int = Field(gt=0)
    merge_chunk: int = Field(default=200_000, gt=0)
    rating_window: int = Field(gt=0)
    min_popularity: int
    min_plays: int = Field(ge=0)
    hide_solved_days: int = Field(ge=0)
    default_count: int = Field(gt=0)
    candidate_factor: int = Field(gt=0)
    initial_rating: float
    initial_rd: float = Field(gt=0)
    initial_volatility: float = Field(gt=0)
    tau: float = Field(gt=0)


class ReviewConfig(_Strict):
    mistake_kinds: list[Literal["inaccuracy", "mistake", "blunder", "missed_tactic"]]
    desired_retention: float = Field(gt=0, lt=1)
    enable_fuzzing: bool
    due_limit: int = Field(gt=0)
    new_per_day: int = Field(ge=0)
    minutes_per_card: float = Field(gt=0)


class TablebaseConfig(_Strict):
    url: str
    timeout_s: float = Field(gt=0)
    max_pieces: int = Field(ge=3, le=7)
    backoff_s: float = Field(ge=0)


class StudyWeights(_Strict):
    choice: float = Field(gt=0)
    move: float = Field(gt=0)
    wdl: float = Field(gt=0)
    line: float = Field(gt=0)
    playout: float = Field(gt=0)


class StudyConfig(_Strict):
    weights: StudyWeights
    mastery_score: float = Field(gt=0, le=100)
    mastery_days: float = Field(ge=0)
    due_limit: int = Field(gt=0)
    dismiss_days: int = Field(gt=0)
    engine_depth: int = Field(gt=0)
    engine_time_s: float = Field(gt=0)
    engine_win_wp: float = Field(gt=50, lt=100)
    verify_depth: int = Field(gt=0)
    recommend_count: int = Field(gt=0)
    recommend_per_topic: int = Field(gt=0)
    min_need: float = Field(ge=0, le=1)
    opening_min_games: int = Field(gt=0)
    opening_bad_margin: float = Field(gt=0)
    endgame_min_moves: int = Field(gt=0)
    puzzle_min_attempts: int = Field(gt=0)
    puzzle_bad_margin: float = Field(gt=0)
    confidence_games: float = Field(gt=0)
    confidence_moves: float = Field(gt=0)
    general_weight: float = Field(ge=0, le=1)
    level_misfit: float = Field(ge=0, le=1)
    levels: list[tuple[int, int]] = Field(min_length=3, max_length=3)
    impact_min_games: int = Field(gt=0)
    quiz_count: int = Field(gt=0, le=50)
    coords_seconds: list[int] = Field(min_length=1)


class RepertoireConfig(_Strict):
    max_plies: int = Field(gt=0)
    min_times: int = Field(ge=1)
    min_share: float = Field(gt=0, le=1)


class PlanConfig(_Strict):
    focus_count: int = Field(ge=1)
    max_focus: int = Field(ge=1)
    min_puzzle_share: float = Field(ge=0, le=1)
    minutes_per_puzzle: float = Field(gt=0)
    deep_factor: float = Field(gt=0, le=1)
    improve_weaknesses: int = Field(ge=1)
    examples_per_weakness: int = Field(ge=0)
    forecast_min_points: int = Field(ge=2)
    forecast_min_days: int = Field(ge=1)
    achieved_weeks: int = Field(ge=1)


class RatingMapConfig(_Strict):
    chesscom_rapid: list[tuple[int, int]]
    chesscom_classical: list[tuple[int, int]]
    chesscom_blitz: list[tuple[int, int]]


class ClassificationConfig(_Strict):
    inaccuracy: float
    mistake: float
    blunder: float
    missed_tactic: float
    decided_win_best: float
    decided_win_played: float
    decided_loss_best: float


class WinProbConfig(_Strict):
    k: float


class PhaseConfig(_Strict):
    opening_last_move: int
    endgame_material: int
    piece_values: dict[str, int]


class MetricsConfig(_Strict):
    min_moves_for_metrics: int
    excluded_time_classes: list[str]
    window_games: int
    low_time_fraction: float
    conversion_wp: float
    bootstrap_draws: int


class TimeClassConfig(_Strict):
    estimated_moves: int
    ultrabullet_max: int
    bullet_max: int
    blitz_max: int
    rapid_max: int


class SyncConfig(_Strict):
    interval_hours: float
    user_agent: str
    retry_delays_s: list[float]


class ServerConfig(_Strict):
    dev_port: int


class UpdatesConfig(_Strict):
    enabled: bool
    repo: str
    api_url: str
    asset_prefix: str
    macos_asset_prefix: str
    timeout_s: float = Field(gt=0)
    notes_max_chars: int = Field(gt=0)


class NotesConfig(_Strict):
    max_text_chars: int = Field(default=1000, gt=0)
    min_notes: int = Field(default=5, gt=0)
    risky_error_rate: float = Field(default=0.25, gt=0, le=1)
    overconfident_rate: float = Field(default=0.2, gt=0, le=1)
    underconfident_good_rate: float = Field(default=0.8, gt=0, le=1)
    style_share: float = Field(default=0.4, gt=0, le=1)


class ProfileConfig(_Strict):
    default_games: int = Field(default=100, gt=0)
    opening_min_games: int = Field(default=3, gt=0)
    elo_history_days: int = Field(default=180, gt=0)
    trend_days: int = Field(default=90, gt=0)


class ChatModel(_Strict):
    """Model chat trong app và giá USD cho 1 triệu token."""

    provider: Literal["anthropic", "openai", "gemini"]
    id: str
    label: str
    input: float = Field(ge=0)
    cached: float = Field(ge=0)
    cache_write: float = Field(ge=0)
    output: float = Field(ge=0)
    long_over: int | None = Field(default=None, gt=0)
    long_input_factor: float = Field(default=1.0, ge=1)
    long_output_factor: float = Field(default=1.0, ge=1)


class ChatConfig(_Strict):
    max_tool_calls: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1024)
    max_question_chars: int = Field(ge=1)
    history_messages: int = Field(ge=0)
    request_timeout_s: float = Field(gt=0)
    monthly_limit_usd: float = Field(ge=0)
    effort: Literal["low", "medium", "high", "xhigh", "max"]
    percent_tolerance: float = Field(ge=0)
    eval_tolerance: float = Field(ge=0)
    models: list[ChatModel] = Field(min_length=1)


class AppConfig(_Strict):
    engine: EngineConfig
    analysis: AnalysisConfig
    explain: ExplainConfig
    tools: ToolsConfig
    digest: DigestConfig
    coach: CoachConfig
    explorer: ExplorerConfig
    mindset: MindsetConfig
    profile: ProfileConfig = Field(default_factory=ProfileConfig)
    notes: NotesConfig = Field(default_factory=NotesConfig)
    benchmark: BenchmarkConfig
    goals: GoalsConfig
    puzzles: PuzzlesConfig
    review: ReviewConfig
    repertoire: RepertoireConfig
    tablebase: TablebaseConfig
    study: StudyConfig
    plan: PlanConfig
    rating_map: RatingMapConfig
    classification: ClassificationConfig
    winprob: WinProbConfig
    phases: PhaseConfig
    metrics: MetricsConfig
    time_class: TimeClassConfig
    sync: SyncConfig
    server: ServerConfig
    updates: UpdatesConfig
    chat: ChatConfig


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(*overrides: Path) -> AppConfig:
    """Đọc cấu hình mặc định rồi ghi đè lần lượt bằng các file tồn tại trong ``overrides``."""
    data = tomllib.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    for path in overrides:
        if path.is_file():
            data = _deep_merge(data, tomllib.loads(path.read_text(encoding="utf-8")))
    return AppConfig.model_validate(data)


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return load_config(APP_ROOT / "config.toml", APP_ROOT / "config.local.toml")
