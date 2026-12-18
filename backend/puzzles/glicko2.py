"""Glicko-2 (Glickman, "Example of the Glicko-2 system", 2012): mỗi lượt giải là một kỳ xếp hạng một ván.

Puzzle là "đối thủ" có rating và RD của chính nó; giải đúng = thắng, sai hoặc xem đáp án = thua.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

SCALE = 173.7178
EPSILON = 1e-6


@dataclass(frozen=True)
class Rating:
    rating: float
    rd: float
    volatility: float


def _g(phi: float) -> float:
    return 1 / math.sqrt(1 + 3 * phi * phi / (math.pi * math.pi))


def _e(mu: float, mu_j: float, phi_j: float) -> float:
    return 1 / (1 + math.exp(-_g(phi_j) * (mu - mu_j)))


def update(player: Rating, games: Sequence[tuple[float, float, float]], tau: float) -> Rating:
    """Cập nhật sau một kỳ. ``games``: (rating đối thủ, RD đối thủ, điểm 0/0.5/1).

    Không có ván trong kỳ: chỉ tăng RD."""
    mu = (player.rating - 1500) / SCALE
    phi = player.rd / SCALE
    sigma = player.volatility
    if not games:
        return Rating(player.rating, min(math.sqrt(phi * phi + sigma * sigma) * SCALE, 350.0), sigma)

    opp = [((r - 1500) / SCALE, rd / SCALE, s) for r, rd, s in games]
    v_inv = sum(_g(pj) ** 2 * _e(mu, mj, pj) * (1 - _e(mu, mj, pj)) for mj, pj, _ in opp)
    v = 1 / v_inv
    delta = v * sum(_g(pj) * (s - _e(mu, mj, pj)) for mj, pj, s in opp)

    # Bước 5: tìm volatility mới bằng phương pháp Illinois.
    a = math.log(sigma * sigma)

    def f(x: float) -> float:
        ex = math.exp(x)
        return ex * (delta * delta - phi * phi - v - ex) / (2 * (phi * phi + v + ex) ** 2) - (x - a) / (
            tau * tau
        )

    big_a = a
    if delta * delta > phi * phi + v:
        big_b = math.log(delta * delta - phi * phi - v)
    else:
        k = 1
        while f(a - k * tau) < 0:
            k += 1
        big_b = a - k * tau
    f_a, f_b = f(big_a), f(big_b)
    while abs(big_b - big_a) > EPSILON:
        big_c = big_a + (big_a - big_b) * f_a / (f_b - f_a)
        f_c = f(big_c)
        if f_c * f_b <= 0:
            big_a, f_a = big_b, f_b
        else:
            f_a /= 2
        big_b, f_b = big_c, f_c
    new_sigma = math.exp(big_a / 2)

    phi_star = math.sqrt(phi * phi + new_sigma * new_sigma)
    new_phi = 1 / math.sqrt(1 / (phi_star * phi_star) + 1 / v)
    new_mu = mu + new_phi * new_phi * sum(_g(pj) * (s - _e(mu, mj, pj)) for mj, pj, s in opp)
    return Rating(new_mu * SCALE + 1500, new_phi * SCALE, new_sigma)
