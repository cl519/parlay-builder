"""
Fitting a model's knobs on the validation window, never the holdout.

Coordinate descent: for one knob at a time, every candidate value runs as its own model in a
single backtest (the others held at their current best), and the value with the lowest log
loss wins. Two passes over the knobs, because the best value of one can move with another.

`python -m lab.tune` from app/ prints each step and the fitted settings.
"""

from dataclasses import replace

from lab import backtest, data, scoring
from lab.data import VALIDATION
from lab.models import Proj

GRID = {
    "usage_boost": [0.0, 0.5, 1.0, 1.5, 2.0, 3.0],
    "minutes_share": [0.0, 0.25, 0.5, 0.75, 1.0],
    "prior_games": [0, 1, 2, 4],
    "minutes_half_life": [3, 5, 8, 12, 20],
    "rate_half_life": [5, 8, 15, 25, 50],
}
PASSES = 2


def fit(start, season, log=print):
    best = start
    for n in range(PASSES):
        for knob, values in GRID.items():
            variants = {f"{knob}={v}": replace(best, **{knob: v}) for v in values}
            scores = _validation_scores(season, variants)
            scores.pop("market")  # scored alongside as the bar, but it isn't a setting to pick
            winner = min(scores, key=lambda name: scores[name].log_loss)
            best = variants[winner]
            log(f"pass {n + 1}, {knob}: "
                + "  ".join(f"{name.split('=')[1]}→{s.log_loss:.4f}" for name, s in scores.items())
                + f"   best {getattr(best, knob)}")
    return best


def _validation_scores(season, variants):
    start, end = VALIDATION
    predictions = backtest.run(season, variants, until=end, log=lambda _: None)
    in_window = [p for p in predictions if p.night >= start]
    return scoring.score(in_window)


if __name__ == "__main__":
    fitted = fit(Proj(), data.load(), log=lambda s: print(s, flush=True))
    print(f"\nfitted: {fitted}")
