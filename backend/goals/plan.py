"""M11 phần 2: trọng tâm tuần, curriculum (chỉ số + giai đoạn -> chủ đề puzzle), tiến độ.

- Bộ chọn theo quy tắc: lấy ``plan.focus_count`` điểm yếu ưu tiên từ gap analysis; chưa có bảng mức chuẩn
  hoặc chưa đủ ván thì dựa vào sai lầm thật trong cửa sổ ván (blunder, bỏ lỡ đòn theo giai đoạn).
- Quỹ tuần = ``minutes_per_week`` của mục tiêu trừ thời gian ôn thẻ trong tuần (thẻ mới tính theo hạn mức mỗi
  ngày), nhưng luôn chừa ``plan.min_puzzle_share`` cho puzzle; phần cho puzzle đổi thành số bài
  (``plan.minutes_per_puzzle``; phong cách "ít mà sâu" nhân ``plan.deep_factor``), chia theo độ ưu tiên.
- ``save_plan`` kiểm tra ràng buộc (số trọng tâm, mã chỉ số, chủ đề, quỹ thời gian) và trả lỗi Claude tự sửa
  được. Số bài đã làm tính từ lượt giải puzzle trong tuần có đủ chủ đề của trọng tâm.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow
from backend.goals.gap import top_motifs
from backend.goals.metrics import METRIC_DIR
from backend.goals.service import goal_gap, goal_row
from backend.goals.skills import window_game_ids
from backend.profile.cards import week_load
from backend.profile.prefs import coach_prefs
from backend.puzzles.store import current_rating
from backend.puzzles.themes import KNOWN_THEMES, OVERALL, PHASE_THEMES, THEME_GROUPS, groups_of

# Chỉ số -> chủ đề puzzle khi không có motif từ sai lầm thật. Chủ đề là giao (puzzle phải có đủ).
CURRICULUM: dict[str, tuple[str, ...]] = {
    "blunders_per_game": ("hangingPiece",),
    "missed_tactic_rate": (),
    "avg_wp_drop": (),
    "theory_depth": ("opening",),
    "wp_end_of_opening": ("opening",),
    "conversion_rate": ("advantage", "endgame"),
    "timeout_loss_rate": ("short",),
    "low_time_blunder_rate": ("short",),
    "repertoire_recall": ("opening",),
}
TACTICAL_METRICS = frozenset({"blunders_per_game", "missed_tactic_rate", "avg_wp_drop"})
# Loại sai lầm minh họa cho từng chỉ số (trang Cải thiện).
EXAMPLE_KINDS: dict[str, tuple[str, ...]] = {
    "blunders_per_game": ("blunder",),
    "missed_tactic_rate": ("missed_tactic",),
    "avg_wp_drop": ("mistake", "blunder"),
    "low_time_blunder_rate": ("blunder",),
}
EXTRA_METRICS = ("repertoire_recall",)


def valid_metric(metric: str) -> bool:
    if metric.startswith("puzzle_rating:"):
        return metric.split(":", 1)[1] in THEME_GROUPS
    return metric in METRIC_DIR or metric in EXTRA_METRICS


def allowed_metrics() -> list[str]:
    return [*METRIC_DIR, *EXTRA_METRICS, "puzzle_rating:<group>"]


def puzzle_themes(metric: str, phase: str | None, motifs: list[str]) -> list[str]:
    """Curriculum: chỉ số chiến thuật lấy motif hay sai nhất của người dùng, còn lại theo bảng; thêm nhãn
    giai đoạn (ví dụ blunder trung cuộc, motif fork -> ["fork", "middlegame"])."""
    if metric.startswith("puzzle_rating:"):
        group = THEME_GROUPS.get(metric.split(":", 1)[1])
        return [group[0]] if group else []
    themes = [motifs[0]] if metric in TACTICAL_METRICS and motifs else list(CURRICULUM.get(metric, ()))
    if phase in PHASE_THEMES and phase not in themes:
        themes.append(phase)
    return themes


# --- tuần, quỹ thời gian -------------------------------------------------------------------------------


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def this_week() -> date:
    return monday(datetime.now().astimezone().date())


def week_bounds(week_start: date) -> tuple[str, str]:
    """[thứ Hai 00:00, thứ Hai tuần sau) theo giờ máy, đổi sang UTC như các cột thời gian trong DB."""
    tz = datetime.now().astimezone().tzinfo
    start = datetime.combine(week_start, time(), tzinfo=tz).astimezone(UTC)
    end = start + timedelta(days=7)
    return _iso(start), _iso(end)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def budget(conn: sqlite3.Connection, cfg: AppConfig, goal: sqlite3.Row, week_start: date) -> dict[str, Any]:
    _, end = week_bounds(week_start)
    due = week_load(conn, cfg.review, end)
    total = int(goal["minutes_per_week"])
    # Thẻ ôn không được lấn hết quỹ: phần vượt để tuần sau.
    review_minutes = min(
        round(due * cfg.review.minutes_per_card), total - math.ceil(total * cfg.plan.min_puzzle_share)
    )
    available = total - review_minutes
    return {
        "minutes_per_week": goal["minutes_per_week"],
        "review_cards_due": due,
        "review_minutes": review_minutes,
        "puzzle_minutes": available,
        "minutes_per_puzzle": cfg.plan.minutes_per_puzzle,
        "max_puzzles": int(available // cfg.plan.minutes_per_puzzle),
    }


# --- điểm yếu --------------------------------------------------------------------------------------------


def mistake_weaknesses(
    conn: sqlite3.Connection, cfg: AppConfig, *, platform: str, time_class: str
) -> list[dict[str, Any]]:
    """Dự phòng khi chưa có bảng mức chuẩn: blunder và bỏ lỡ đòn theo giai đoạn, xếp theo số lần mỗi ván."""
    ids = window_game_ids(conn, platform=platform, time_class=time_class, size=cfg.metrics.window_games)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT kind, phase, COUNT(*) AS n FROM mistakes WHERE game_id IN ({marks})"
        " AND kind IN ('blunder', 'missed_tactic') GROUP BY kind, phase",
        ids,
    ).fetchall()
    metric_of = {"blunder": "blunders_per_game", "missed_tactic": "missed_tactic_rate"}
    out = [
        {
            "metric": metric_of[r["kind"]],
            "phase": r["phase"],
            "priority": round(r["n"] / len(ids), 3),
            "count": r["n"],
            "sample_games": len(ids),
            "focus_topics": top_motifs(conn, ids, r["phase"]),
        }
        for r in rows
    ]
    return sorted(out, key=lambda w: -w["priority"])


def examples(
    conn: sqlite3.Connection, ids: list[int], metric: str, phase: str, motifs: list[str], k: int
) -> list[dict[str, Any]]:
    """Ván minh họa: sai lầm nặng nhất đúng loại (ưu tiên đúng motif) trong cửa sổ ván."""
    kinds = EXAMPLE_KINDS.get(metric)
    if not kinds or not ids or k <= 0:
        return []
    sql = (
        "SELECT m.game_id, m.ply, m.kind, m.motif, m.phase, g.played_at, g.white_name, g.black_name, g.color"
        f" FROM mistakes m JOIN games g ON g.id = m.game_id"
        f" LEFT JOIN move_analysis a ON a.game_id = m.game_id AND a.ply = m.ply"
        f" WHERE m.game_id IN ({','.join('?' * len(ids))}) AND m.kind IN ({','.join('?' * len(kinds))})"
    )
    args: list[Any] = [*ids, *kinds]
    if phase != "all":
        sql += " AND m.phase = ?"
        args.append(phase)
    order = " ORDER BY (m.motif = ?) DESC, a.wp_drop DESC LIMIT ?"
    rows = conn.execute(sql + order, [*args, motifs[0] if motifs else "", k]).fetchall()
    return [
        {
            "game_id": r["game_id"],
            "ply": r["ply"],
            "kind": r["kind"],
            "motif": r["motif"],
            "phase": r["phase"],
            "played_at": r["played_at"],
            "opponent": r["black_name"] if r["color"] == "white" else r["white_name"],
        }
        for r in rows
    ]


def weaknesses(
    conn: sqlite3.Connection, cfg: AppConfig, goal_id: int, *, engine_version: str | None, limit: int
) -> dict[str, Any]:
    """Điểm yếu xếp hạng (gap analysis; dự phòng: sai lầm thật) kèm chủ đề puzzle và ván minh họa."""
    goal = goal_row(conn, goal_id)
    gap = goal_gap(conn, cfg, goal_id, engine_version=engine_version)
    ids = window_game_ids(
        conn, platform=goal["platform"], time_class=goal["time_class"], size=cfg.metrics.window_games
    )
    ranked = sorted((m for m in gap["metrics"] if m.get("priority")), key=lambda m: -m["priority"])
    source = "gap"
    items: list[dict[str, Any]] = []
    for m in ranked[:limit]:
        motifs = top_motifs(conn, ids, m["phase"]) if m["metric"] in TACTICAL_METRICS else []
        items.append({**m, "focus_topics": motifs})
    if not items:
        source = "mistakes"
        items = mistake_weaknesses(conn, cfg, platform=goal["platform"], time_class=goal["time_class"])[
            :limit
        ]
    for item in items:
        item["puzzle_themes"] = puzzle_themes(item["metric"], item["phase"], item["focus_topics"])
        item["examples"] = examples(
            conn, ids, item["metric"], item["phase"], item["focus_topics"], cfg.plan.examples_per_weakness
        )
    out: dict[str, Any] = {"source": source, "band": gap["band"], "items": items}
    if gap.get("insufficient_data"):
        out["insufficient_data"] = gap["insufficient_data"]
    return out


# --- kế hoạch ---------------------------------------------------------------------------------------------


def propose(
    conn: sqlite3.Connection, cfg: AppConfig, goal_id: int, *, engine_version: str | None, week_start: date
) -> dict[str, Any]:
    """Bộ chọn trọng tâm theo quy tắc (chế độ không dùng LLM; bản nháp cho Claude)."""
    goal = goal_row(conn, goal_id)
    found = weaknesses(conn, cfg, goal_id, engine_version=engine_version, limit=cfg.plan.focus_count)
    b = budget(conn, cfg, goal, week_start)
    style = coach_prefs(conn, cfg)["training_style"]
    total = int(b["max_puzzles"] * (cfg.plan.deep_factor if style == "deep" else 1.0))
    picks = found["items"]
    weights = [max(float(w["priority"] or 0), 0.01) for w in picks]
    focus = []
    for w, weight_ in zip(picks, weights, strict=True):
        focus.append(
            {
                "metric": w["metric"],
                "phase": w["phase"],
                "puzzle_themes": w["puzzle_themes"],
                "suggested_count": int(total * weight_ / sum(weights)),
                "priority": w["priority"],
            }
        )
    return {
        "goal_id": goal_id,
        "week_start": week_start.isoformat(),
        "author": "rules",
        "source": found["source"],
        "training_style": style,
        "budget": b,
        "focus": focus,
    }


def _validate(cfg: AppConfig, focus: list[dict[str, Any]]) -> None:
    if not focus:
        raise AppError("empty_plan", "Kế hoạch cần ít nhất một trọng tâm")
    if len(focus) > cfg.plan.max_focus:
        raise AppError(
            "too_many_focus",
            f"Tối đa {cfg.plan.max_focus} trọng tâm mỗi tuần (nhận {len(focus)})",
            details={"max": cfg.plan.max_focus, "got": len(focus)},
        )
    seen: set[tuple[str, str]] = set()
    for f in focus:
        if not valid_metric(f["metric"]):
            raise AppError(
                "invalid_metric",
                f"Mã chỉ số không hợp lệ: {f['metric']}",
                details={"metric": f["metric"], "allowed": allowed_metrics(), "groups": list(THEME_GROUPS)},
            )
        bad = [t for t in f["puzzle_themes"] if t not in KNOWN_THEMES]
        if bad:
            raise AppError(
                "unknown_theme",
                f"Chủ đề puzzle không có trong Lichess: {', '.join(bad)}",
                details={"themes": bad},
            )
        key = (f["metric"], f.get("phase") or "all")
        if key in seen:
            raise AppError("duplicate_focus", f"Trọng tâm trùng: {key[0]} ({key[1]})", details={"focus": key})
        seen.add(key)


def save_plan(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    goal_id: int,
    week_start: date,
    focus: list[dict[str, Any]],
    *,
    author: str,
    note: str | None = None,
    check_budget: bool = True,
) -> dict[str, Any]:
    goal = goal_row(conn, goal_id)
    week_start = monday(week_start)
    _validate(cfg, focus)
    b = budget(conn, cfg, goal, week_start)
    total = sum(int(f["suggested_count"]) for f in focus)
    minutes = round(total * cfg.plan.minutes_per_puzzle)
    if check_budget and minutes > b["puzzle_minutes"]:
        raise AppError(
            "plan_over_budget",
            f"{total} bài ≈ {minutes} phút, vượt quỹ {b['puzzle_minutes']} phút/tuần"
            f" (đã trừ {b['review_minutes']} phút ôn thẻ)",
            details={"total_puzzles": total, "total_minutes": minutes, **b},
        )
    now = utcnow()
    with conn:
        conn.execute(
            "INSERT INTO plans (goal_id, week_start, author, note, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(goal_id, week_start)"
            " DO UPDATE SET author = excluded.author, note = excluded.note, updated_at = excluded.updated_at",
            (goal_id, week_start.isoformat(), author, note, now, now),
        )
        plan_id = int(
            conn.execute(
                "SELECT id FROM plans WHERE goal_id = ? AND week_start = ?", (goal_id, week_start.isoformat())
            ).fetchone()[0]
        )
        conn.execute("DELETE FROM plan_focus WHERE plan_id = ?", (plan_id,))
        conn.executemany(
            "INSERT INTO plan_focus (plan_id, rank, metric, phase, puzzle_themes, suggested_count)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    plan_id,
                    rank,
                    f["metric"],
                    None if (f.get("phase") or "all") == "all" else f["phase"],
                    json.dumps(list(f["puzzle_themes"])),
                    int(f["suggested_count"]),
                )
                for rank, f in enumerate(focus, start=1)
            ],
        )
    return plan_view(conn, cfg, plan_id)


def _done_counts(conn: sqlite3.Connection, focus: list[sqlite3.Row], week_start: date) -> list[int]:
    """Lượt giải puzzle trong tuần (không tính lượt ôn thẻ) gán cho trọng tâm đầu tiên có chủ đề là tập con
    chủ đề của puzzle; trọng tâm ``repertoire_recall`` đếm lượt ôn thẻ khai cuộc."""
    start, end = week_bounds(week_start)
    done = [0] * len(focus)
    wanted = [set(json.loads(f["puzzle_themes"])) for f in focus]
    puzzle_slots = [i for i, f in enumerate(focus) if f["metric"] != "repertoire_recall"]
    rows = conn.execute(
        "SELECT p.themes FROM puzzle_attempts a JOIN puzzles p ON p.id = a.puzzle_id"
        " WHERE a.attempted_at >= ? AND a.attempted_at < ? AND a.source != 'review'",
        (start, end),
    ).fetchall()
    for r in rows:
        themes = set(r["themes"].split())
        slot = next((i for i in puzzle_slots if wanted[i] <= themes), None)
        if slot is not None:
            done[slot] += 1
    for i, f in enumerate(focus):
        if f["metric"] == "repertoire_recall":
            done[i] = int(
                conn.execute(
                    "SELECT COUNT(*) FROM card_reviews r JOIN review_cards c ON c.id = r.card_id"
                    " WHERE c.kind = 'opening' AND r.reviewed_at >= ? AND r.reviewed_at < ?",
                    (start, end),
                ).fetchone()[0]
            )
    return done


def plan_view(conn: sqlite3.Connection, cfg: AppConfig, plan_id: int) -> dict[str, Any]:
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    focus = conn.execute("SELECT * FROM plan_focus WHERE plan_id = ? ORDER BY rank", (plan_id,)).fetchall()
    week_start = date.fromisoformat(plan["week_start"])
    done = _done_counts(conn, focus, week_start)
    goal = goal_row(conn, plan["goal_id"])
    items = []
    for f, d in zip(focus, done, strict=True):
        themes = json.loads(f["puzzle_themes"])
        groups = groups_of(themes)
        group = groups[1] if len(groups) > 1 else OVERALL
        items.append(
            {
                "rank": f["rank"],
                "metric": f["metric"],
                "phase": f["phase"] or "all",
                "puzzle_themes": themes,
                "suggested_count": f["suggested_count"],
                "done_count": d,
                "rating_group": group,
                "puzzle_rating": round(current_rating(conn, cfg.puzzles, group).rating),
            }
        )
    return {
        "plan_id": plan["id"],
        "goal_id": plan["goal_id"],
        "week_start": plan["week_start"],
        "author": plan["author"],
        "note": plan["note"],
        "updated_at": plan["updated_at"],
        "budget": budget(conn, cfg, goal, week_start),
        "focus": items,
    }


def current_plan(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    goal_id: int,
    *,
    engine_version: str | None,
    week_start: date | None = None,
    create: bool = True,
) -> dict[str, Any] | None:
    """Kế hoạch của tuần; chưa có thì mang sang kế hoạch tuần trước nếu do Claude/người dùng lập, nếu không
    thì lưu đề xuất của bộ chọn quy tắc. Kế hoạch của bộ quy tắc mà không giao bài nào thì đề xuất lại.
    None nếu không có gì để đề xuất."""
    goal_row(conn, goal_id)
    ws = monday(week_start or this_week())
    row = conn.execute(
        "SELECT id, author, (SELECT COALESCE(SUM(suggested_count), 0) FROM plan_focus"
        " WHERE plan_id = plans.id) AS puzzles FROM plans WHERE goal_id = ? AND week_start = ?",
        (goal_id, ws.isoformat()),
    ).fetchone()
    if row is not None:
        if create and row["author"] == "rules" and row["puzzles"] == 0:
            again = propose(conn, cfg, goal_id, engine_version=engine_version, week_start=ws)
            if any(f["suggested_count"] for f in again["focus"]):
                return save_plan(conn, cfg, goal_id, ws, again["focus"], author="rules", check_budget=False)
        return plan_view(conn, cfg, int(row["id"]))
    if not create:
        return None
    prev = conn.execute(
        "SELECT * FROM plans WHERE goal_id = ? AND week_start < ? ORDER BY week_start DESC LIMIT 1",
        (goal_id, ws.isoformat()),
    ).fetchone()
    if prev is not None and prev["author"] != "rules":
        focus = [
            {
                "metric": f["metric"],
                "phase": f["phase"] or "all",
                "puzzle_themes": json.loads(f["puzzle_themes"]),
                "suggested_count": f["suggested_count"],
            }
            for f in conn.execute("SELECT * FROM plan_focus WHERE plan_id = ? ORDER BY rank", (prev["id"],))
        ]
        if focus:
            return save_plan(
                conn, cfg, goal_id, ws, focus, author=prev["author"], note=prev["note"], check_budget=False
            )
    proposal = propose(conn, cfg, goal_id, engine_version=engine_version, week_start=ws)
    if not proposal["focus"]:
        return None
    return save_plan(conn, cfg, goal_id, ws, proposal["focus"], author="rules", check_budget=False)


# --- tiến độ ----------------------------------------------------------------------------------------------


def _since(goal: sqlite3.Row, period: str) -> str:
    if period == "week":
        return week_bounds(this_week())[0]
    if period == "month":
        return _iso(datetime.now(UTC) - timedelta(days=30))
    return str(goal["created_at"])


def _snapshot_at(conn: sqlite3.Connection, goal: sqlite3.Row, at: str, *, before: bool) -> str | None:
    agg, op = ("MAX", "<=") if before else ("MIN", ">=")
    sql = f"SELECT {agg}(taken_at) FROM skill_snapshots WHERE platform = ? AND time_class = ?"
    sql += f" AND taken_at {op} ?"
    found = conn.execute(sql, (goal["platform"], goal["time_class"], at)).fetchone()[0]
    return str(found) if found else None


def _snapshot(conn: sqlite3.Connection, goal: sqlite3.Row, taken_at: str) -> dict[tuple[str, str], float]:
    rows = conn.execute(
        "SELECT metric, phase, value FROM skill_snapshots WHERE platform = ? AND time_class = ? AND"
        " taken_at = ?",
        (goal["platform"], goal["time_class"], taken_at),
    ).fetchall()
    return {(r["metric"], r["phase"]): float(r["value"]) for r in rows}


def _achieved(
    conn: sqlite3.Connection, cfg: AppConfig, goal: sqlite3.Row, metric: str, phase: str, median: float
) -> bool:
    """Tốt hơn (hoặc bằng) trung vị dải ở mọi ảnh chụp trong ``achieved_weeks`` tuần qua và ở ảnh chụp ngay
    trước khoảng đó (tức đã giữ đủ thời gian)."""
    start = _iso(datetime.now(UTC) - timedelta(weeks=cfg.plan.achieved_weeks))
    base = (
        "SELECT value FROM skill_snapshots WHERE platform = ? AND time_class = ? AND metric = ? AND phase = ?"
    )
    args = (goal["platform"], goal["time_class"], metric, phase)
    before = conn.execute(
        base + " AND taken_at < ? ORDER BY taken_at DESC LIMIT 1", (*args, start)
    ).fetchone()
    if before is None:
        return False
    values = [before[0]] + [r[0] for r in conn.execute(base + " AND taken_at >= ?", (*args, start))]
    sign = METRIC_DIR.get(metric, 1)
    return all(sign * (v - median) >= 0 for v in values)


def _ratings(conn: sqlite3.Connection, goal: sqlite3.Row, since: str) -> list[dict[str, Any]]:
    out = []
    day = since[:10]
    for platform in ("chesscom", "lichess"):
        args = (platform, goal["time_class"])
        now = conn.execute(
            "SELECT date, rating FROM rating_history WHERE platform = ? AND time_class = ? ORDER BY date"
            " DESC LIMIT 1",
            args,
        ).fetchone()
        if now is None:
            continue
        then = (
            conn.execute(
                "SELECT date, rating FROM rating_history WHERE platform = ? AND time_class = ? AND date <= ?"
                " ORDER BY date DESC LIMIT 1",
                (*args, day),
            ).fetchone()
            or conn.execute(
                "SELECT date, rating FROM rating_history WHERE platform = ? AND time_class = ? AND date >= ?"
                " ORDER BY date LIMIT 1",
                (*args, day),
            ).fetchone()
        )
        out.append(
            {
                "platform": platform,
                "time_class": goal["time_class"],
                "rating": now["rating"],
                "date": now["date"],
                "rating_then": then["rating"] if then else None,
                "date_then": then["date"] if then else None,
                "change": now["rating"] - then["rating"] if then else None,
            }
        )
    return out


def forecast(conn: sqlite3.Connection, cfg: AppConfig, goal: sqlite3.Row) -> dict[str, Any]:
    """Hồi quy tuyến tính Elo theo ngày (90 ngày gần nhất, nền tảng/thể thức của mục tiêu) tới thời hạn."""
    start = (datetime.now(UTC).date() - timedelta(days=90)).isoformat()
    rows = conn.execute(
        "SELECT date, rating FROM rating_history WHERE platform = ? AND time_class = ? AND date >= ? ORDER"
        " BY date",
        (goal["platform"], goal["time_class"], start),
    ).fetchall()
    xs = [date.fromisoformat(r["date"][:10]).toordinal() for r in rows]
    ys = [float(r["rating"]) for r in rows]
    if len(xs) < cfg.plan.forecast_min_points or (xs and xs[-1] - xs[0] < cfg.plan.forecast_min_days):
        return {
            "insufficient_data": {
                "reason": "few_rating_points",
                "have": len(xs),
                "need": cfg.plan.forecast_min_points,
                "min_days": cfg.plan.forecast_min_days,
            }
        }
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx if sxx else 0.0
    deadline = date.fromisoformat(goal["deadline"])
    projected = my + slope * (deadline.toordinal() - mx)
    today = datetime.now(UTC).date()
    weeks_left = max((deadline - today).days / 7, 0.0)
    current = ys[-1]
    needed = (goal["target_elo"] - current) / weeks_left if weeks_left > 0 else None
    return {
        "per_week": round(slope * 7, 1),
        "projected_at_deadline": round(projected),
        "target_elo": goal["target_elo"],
        "deadline": goal["deadline"],
        "weeks_left": round(weeks_left, 1),
        "needed_per_week": round(needed, 1) if needed is not None else None,
        "on_track": projected >= goal["target_elo"],
    }


def _training(conn: sqlite3.Connection, since: str) -> dict[str, Any]:
    puzzles = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(solved), 0) FROM puzzle_attempts WHERE attempted_at >= ?", (since,)
    ).fetchone()
    cards = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(correct), 0) FROM card_reviews WHERE reviewed_at >= ?", (since,)
    ).fetchone()
    return {
        "puzzles": {"attempted": puzzles[0], "solved": puzzles[1]},
        "cards": {"reviewed": cards[0], "correct": cards[1]},
    }


def repertoire_recall(conn: sqlite3.Connection, days: int = 30) -> dict[str, Any] | None:
    """% lượt ôn thẻ khai cuộc trả lời đúng trong ``days`` ngày (chỉ số curriculum, không có mức chuẩn)."""
    since = _iso(datetime.now(UTC) - timedelta(days=days))
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(r.correct), 0) FROM card_reviews r JOIN review_cards c ON c.id ="
        " r.card_id"
        " WHERE c.kind = 'opening' AND r.reviewed_at >= ?",
        (since,),
    ).fetchone()
    if not row[0]:
        return None
    return {"value": round(row[1] / row[0], 3), "reviews": row[0], "days": days}


def progress(
    conn: sqlite3.Connection, cfg: AppConfig, goal_id: int, *, period: str, engine_version: str | None
) -> dict[str, Any]:
    goal = goal_row(conn, goal_id)
    since = _since(goal, period)
    gap = goal_gap(conn, cfg, goal_id, engine_version=engine_version)
    medians = {(m["metric"], m["phase"]): m.get("band_median") for m in gap["metrics"]}
    latest = _snapshot_at(conn, goal, utcnow(), before=True)
    first = _snapshot_at(conn, goal, since, before=True) or _snapshot_at(conn, goal, since, before=False)
    metrics = []
    if latest:
        now_vals = _snapshot(conn, goal, latest)
        then_vals = _snapshot(conn, goal, first) if first else {}
        for (metric, phase), value in sorted(now_vals.items()):
            then = then_vals.get((metric, phase))
            sign = METRIC_DIR.get(metric, 1)
            median = medians.get((metric, phase))
            item: dict[str, Any] = {
                "metric": metric,
                "phase": phase,
                "value": round(value, 4),
                "then": round(then, 4) if then is not None else None,
                "change": round(value - then, 4) if then is not None else None,
                "trend": None
                if then is None or value == then
                else ("improved" if sign * (value - then) > 0 else "worse"),
                "band_median": median,
            }
            if median is not None:
                item["achieved"] = _achieved(conn, cfg, goal, metric, phase, float(median))
            metrics.append(item)
    games = conn.execute(
        "SELECT COUNT(*) FROM games WHERE analysis_status = 'done' AND counts_for_metrics = 1"
        " AND time_class = ? AND played_at >= ?",
        (goal["time_class"], since),
    ).fetchone()[0]
    plan = current_plan(conn, cfg, goal_id, engine_version=engine_version, create=False)
    out: dict[str, Any] = {
        "goal_id": goal_id,
        "period": period,
        "since": since,
        "snapshots": {"from": first, "to": latest},
        "games_analyzed": games,
        "metrics": metrics,
        "ratings": _ratings(conn, goal, since),
        "forecast": forecast(conn, cfg, goal),
        "training": _training(conn, since),
        "repertoire_recall": repertoire_recall(conn),
        "plan": None
        if plan is None
        else {
            "week_start": plan["week_start"],
            "author": plan["author"],
            "focus": [
                {k: f[k] for k in ("metric", "phase", "puzzle_themes", "suggested_count", "done_count")}
                for f in plan["focus"]
            ],
        },
    }
    if gap.get("insufficient_data"):
        out["insufficient_data"] = gap["insufficient_data"]
    return out
