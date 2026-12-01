"""
The walk-forward run.

For each night in order: every model predicts every prop line from what was known before
tip (earlier box scores, who's missing tonight); only after that are the night's box scores
added to the histories. No prediction ever sees its own night's results (docs/LAB.md).
"""

from typing import NamedTuple

from lab import dist
from lab.context import Context, History, League
from lab.data import STATS, Quote, night_date

MIN_GAMES = 5  # a player needs this many earlier games before any model predicts him


class Prediction(NamedTuple):
    night: str       # "2026-11-29"
    model: str
    p: float         # the model's P(line+)
    hit: int         # 1 if the line hit, else 0
    quote: Quote     # the price 30 minutes before tip, for simulated bets
    ticker: str = ""


def run(season, models, until=None, log=print):
    """Predictions for every night (through `until`, "YYYY-MM-DD", if given)."""
    history, league, lumpiness = History(), League(), dist.Lumpiness()
    predictions = []
    for night, games in season.nights():
        date = night_date(night)
        if until and date > until:
            break
        alpha = {stat: lumpiness.alpha(stat) for stat in STATS}
        for game in games:
            predictions += _predict_game(season, game, date, models, history, league, alpha)
        for game in games:
            _learn(season, game, history, league, lumpiness)
        log(f"{date}: {len(predictions)} predictions so far")
    if season.unmatched:
        log(f"{len(season.unmatched)} tickers matched no player, e.g. {season.unmatched[:3]}")
    return predictions


def _contexts(season, game, history, league):
    """One Context per team in the game: who's available tonight and which regulars aren't."""
    boxes = season.boxes[game]
    contexts = {}
    for team in {box.team for box in boxes.values()}:
        available = tuple(p for p, box in boxes.items() if box.team == team)
        missing = tuple(p for p in history.regulars(team) if p not in boxes)
        contexts[team] = Context(history, league, season.positions, missing, available)
    return contexts


def _predict_game(season, game, date, models, history, league, alpha):
    contexts = _contexts(season, game, history, league)
    out = []
    for line in season.lines(game):
        box = season.boxes[game].get(line.player)
        if box is None or history.players[line.player].games < MIN_GAMES:
            continue  # he didn't play (the market settles at a fair price), or he's too new
        ctx = contexts[box.team]
        hit = int(getattr(box, line.stat) >= line.line)
        out.append(Prediction(date, "market", line.close.mid, hit, line.decide, line.ticker))
        for name, model in models.items():
            p = dist.p_at_least(line.line, model(ctx, line.player, line.stat), alpha[line.stat])
            out.append(Prediction(date, name, p, hit, line.decide, line.ticker))
    return out


def _learn(season, game, history, league, lumpiness):
    """The game is over: its box scores join the histories and the league totals."""
    boxes = season.boxes[game]
    history.add(game, boxes)
    for player, box in boxes.items():
        league.add(season.positions.get(player) or "F", box)
        for stat in STATS:
            lumpiness.add(player, stat, getattr(box, stat))
