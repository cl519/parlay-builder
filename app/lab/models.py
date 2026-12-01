"""
The model registry.

A model is called as `model(ctx, player, stat)` and returns how much of the stat it expects
from the player tonight; dist.p_at_least turns that into P(line+). Every model in MODELS runs
in every backtest, and the market is scored alongside them as the bar to beat.

Names are frozen once results are recorded: a changed model is a new version ("proj-v2"),
never an edit under an old name.
"""

from dataclasses import dataclass


def weighted_mean(values, half_life):
    """Exponentially weighted: a value `half_life` entries before the latest counts half as much."""
    newest = len(values) - 1
    weights = [0.5 ** ((newest - i) / half_life) for i in range(len(values))]
    return sum(w * v for w, v in zip(weights, values)) / sum(weights)


# ---------- Baselines: one stat's own past values, averaged ----------

def season_average(values):
    return sum(values) / len(values)


def last(n):
    def average(values):
        recent = values[-n:]
        return sum(recent) / len(recent)
    return average


def weighted(half_life):
    return lambda values: weighted_mean(values, half_life)


def baseline(average):
    return lambda ctx, player, stat: average(ctx.player(player).values[stat])


# ---------- proj: minutes x rate, adjusted for who's missing ----------

@dataclass(frozen=True)
class Proj:
    """
    expected stat = projected minutes x per-minute rate x usage boost

    minutes   his recent minutes (weighted), plus `minutes_share` of each missing regular's
              minutes when they play his position (G/F/C), split among the available players
              at that position by how much each normally plays; capped at `max_minutes`.
    rate      his recent per-minute production (weighted), blended toward his position's
              league rate as if the league were `prior_games` extra games of his.
    boost     1 + usage_boost x (share of the team's expected production of this stat that
              belongs to missing regulars): the shots and rebounds that are left over.
    """
    minutes_half_life: float = 8
    rate_half_life: float = 15
    prior_games: float = 10
    usage_boost: float = 0.5
    max_minutes: float = 42
    minutes_share: float = 1.0   # fraction of a missing regular's minutes handed to his position (0 = off)

    def __call__(self, ctx, player, stat):
        minutes = self.minutes(ctx, player)
        rate = self.rate(ctx, player, stat)
        return minutes * rate * (1 + self.usage_boost * self.missing_share(ctx, stat))

    def usual_minutes(self, ctx, player):
        played = ctx.player(player).minutes
        return weighted_mean(played, self.minutes_half_life) if played else 0.0

    def minutes(self, ctx, player):
        mine = self.usual_minutes(ctx, player)
        extra = 0.0
        for absent in ctx.missing if self.minutes_share else ():
            position = ctx.position(absent)
            heirs = [p for p in ctx.available if ctx.position(p) == position] or list(ctx.available)
            if player not in heirs:
                continue
            pool = sum(self.usual_minutes(ctx, p) for p in heirs)
            if pool > 0:
                extra += self.minutes_share * self.usual_minutes(ctx, absent) * mine / pool
        return min(mine + extra, self.max_minutes)

    def rate(self, ctx, player, stat):
        h = ctx.player(player)
        prior = ctx.league.rate(ctx.position(player), stat)
        games = [(m, v) for m, v in zip(h.minutes, h.values[stat]) if m > 0]
        if not games:
            return prior
        newest = len(games) - 1
        weights = [0.5 ** ((newest - i) / self.rate_half_life) for i in range(len(games))]
        own = sum(w * v for w, (_, v) in zip(weights, games)) / sum(w * m for w, (m, _) in zip(weights, games))
        n = len(games)
        return (n * own + self.prior_games * prior) / (n + self.prior_games)

    def missing_share(self, ctx, stat):
        """Of what the team's regulars would normally produce in this stat, the share that's out."""
        if not ctx.missing:
            return 0.0
        produce = lambda p: self.usual_minutes(ctx, p) * self.rate(ctx, p, stat)
        missing = sum(produce(p) for p in ctx.missing)
        total = missing + sum(produce(p) for p in ctx.available)
        return missing / total if total else 0.0


MODELS = {
    "base-season": baseline(season_average),
    "base-last5": baseline(last(5)),
    "base-last10": baseline(last(10)),
    "base-ewma": baseline(weighted(half_life=8)),
    # Fitted on the validation window by lab/tune.py (2026-11-29). Frozen: refits are new versions.
    "proj-v1": Proj(minutes_half_life=3, rate_half_life=50, prior_games=2, usage_boost=0.0, minutes_share=0.25),
}
