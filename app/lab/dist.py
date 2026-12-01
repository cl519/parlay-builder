"""
From an expected value to a probability.

Player stats are counts (0, 1, 2, ... rebounds), and lumpier than a Poisson: a 6-rebound
player has more 1s and 12s than a Poisson with mean 6 would. The negative binomial adds one
number for that, alpha:

    variance = mean + alpha * mean^2        (alpha = 0 is exactly a Poisson)

alpha is estimated from the league, per stat, using only games already played.
"""

import math
from collections import defaultdict

MIN_GAMES_FOR_ALPHA = 8   # players with fewer games are too noisy to measure lumpiness
MIN_MEAN_FOR_ALPHA = 0.5  # near-zero averages make (variance - mean) / mean^2 explode


def p_at_least(k, mean, alpha):
    """P(X >= k) for a negative binomial with this mean and overdispersion."""
    if k <= 0:
        return 1.0
    if mean <= 0:
        return 0.0
    log_pmf = _poisson_log_pmf(mean) if alpha < 1e-6 else _negbin_log_pmf(mean, alpha)
    below = sum(math.exp(log_pmf(x)) for x in range(k))
    return min(max(1.0 - below, 0.0), 1.0)


def _poisson_log_pmf(mean):
    return lambda x: -mean + x * math.log(mean) - math.lgamma(x + 1)


def _negbin_log_pmf(mean, alpha):
    r = 1 / alpha
    log_p = math.log(r / (r + mean))
    log_q = math.log(mean / (r + mean))
    return lambda x: math.lgamma(x + r) - math.lgamma(r) - math.lgamma(x + 1) + r * log_p + x * log_q


class Lumpiness:
    """
    The league's alpha for each stat, kept current as games are added.

    Each player's running count, sum and sum of squares give his mean and variance at any
    point; alpha is the average of (variance - mean) / mean^2 over players with enough games,
    floored at 0.
    """

    def __init__(self):
        self._sums = defaultdict(lambda: [0, 0.0, 0.0])  # (player, stat) -> [n, sum, sum of squares]

    def add(self, player, stat, value):
        s = self._sums[(player, stat)]
        s[0] += 1
        s[1] += value
        s[2] += value * value

    def alpha(self, stat):
        ratios = []
        for (_, s), (n, total, squares) in self._sums.items():
            if s != stat or n < MIN_GAMES_FOR_ALPHA:
                continue
            mean = total / n
            if mean <= MIN_MEAN_FOR_ALPHA:
                continue
            variance = (squares - n * mean * mean) / (n - 1)
            ratios.append((variance - mean) / (mean * mean))
        return max(sum(ratios) / len(ratios), 0.0) if ratios else 0.0
