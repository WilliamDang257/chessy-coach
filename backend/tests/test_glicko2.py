"""Glicko-2: ví dụ trong bài của Glickman (2012)."""

import pytest

from backend.puzzles.glicko2 import Rating, update


def test_glickman_example() -> None:
    player = Rating(1500, 200, 0.06)
    games = [(1400, 30, 1.0), (1550, 100, 0.0), (1700, 300, 0.0)]
    got = update(player, games, tau=0.5)
    assert got.rating == pytest.approx(1464.06, abs=0.01)
    assert got.rd == pytest.approx(151.52, abs=0.01)
    assert got.volatility == pytest.approx(0.05999, abs=1e-5)


def test_win_raises_loss_lowers_and_rd_shrinks() -> None:
    start = Rating(1500, 350, 0.06)
    win = update(start, [(1500, 80, 1.0)], tau=0.5)
    loss = update(start, [(1500, 80, 0.0)], tau=0.5)
    assert win.rating > 1500 > loss.rating
    assert win.rd < 350 and loss.rd < 350
    assert update(start, [], tau=0.5).rd == 350
