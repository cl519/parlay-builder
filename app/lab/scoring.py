"""
Scoring predictions.

    log loss    average of -ln(probability given to what happened). Lower is better; 0.693
                is saying 50% on everything. It's a proper scoring rule: the best score comes
                from saying your honest probability.
    vs market   a model's log loss minus the market's on the same lines (negative = beat it),
                with a 95% interval from resampling whole nights: lines on the same night move
                together, so nights, not lines, are the independent units.
    brier       mean squared error of the probability.
    bets        simulated: one contract wherever the model's chance beats the price 30 minutes
                before tip by EDGE (YES at the ask, NO at 100 - bid), paying Kalshi's taker fee.
"""

import math
import random
from collections import defaultdict
from typing import NamedTuple

CLIP = 0.005      # probabilities are held inside [CLIP, 1 - CLIP]: one 100%-sure miss would be infinite
EDGE = 0.03
FEE_RATE = 0.07   # Kalshi taker fee per contract: 7% x price x (1 - price), before rounding to the cent
RESAMPLES = 1000


class Score(NamedTuple):
    lines: int
    log_loss: float
    brier: float
    vs_market: float
    interval: tuple   # 95% interval for vs_market
    bets: int
    cost: float       # dollars paid, fees included
    profit: float

    @property
    def roi(self):
        return self.profit / self.cost if self.cost else 0.0


class _Tally:
    """One model's totals for one night."""
    __slots__ = ("lines", "log_loss", "brier", "bets", "cost", "profit")

    def __init__(self):
        self.lines = self.bets = 0
        self.log_loss = self.brier = self.cost = self.profit = 0.0


def log_loss(p, hit):
    q = min(max(p, CLIP), 1 - CLIP)
    return -math.log(q if hit else 1 - q)


def fee(price):
    return FEE_RATE * price * (1 - price)


def simulated_bet(p, hit, quote):
    """(cost, profit) of the bet the model would make at this quote, or None."""
    if p - quote.yes_cost >= EDGE:
        price, won = quote.yes_cost, hit
    elif (1 - p) - quote.no_cost >= EDGE:
        price, won = quote.no_cost, 1 - hit
    else:
        return None
    paid = price + fee(price)
    return paid, won - paid


def score(predictions, seed=0):
    """{model: Score}. Every model predicts exactly the market's lines, so nights line up."""
    tallies = defaultdict(lambda: defaultdict(_Tally))  # model -> night -> _Tally
    for pred in predictions:
        t = tallies[pred.model][pred.night]
        t.lines += 1
        t.log_loss += log_loss(pred.p, pred.hit)
        t.brier += (pred.p - pred.hit) ** 2
        bet = None if pred.model == "market" else simulated_bet(pred.p, pred.hit, pred.quote)
        if bet:
            t.bets += 1
            t.cost += bet[0]
            t.profit += bet[1]

    market = tallies["market"]
    nights = sorted(market)
    resamples = _resample(nights, seed)
    return {model: _summarize(by_night, market, nights, resamples) for model, by_night in tallies.items()}


def _resample(nights, seed):
    rng = random.Random(seed)
    return [[rng.choice(nights) for _ in nights] for _ in range(RESAMPLES)]


def _summarize(by_night, market, nights, resamples):
    total = lambda field, tallies=by_night: sum(getattr(tallies[n], field) for n in nights)
    lines = total("lines")
    gap = lambda sample: (sum(by_night[n].log_loss - market[n].log_loss for n in sample)
                          / sum(by_night[n].lines for n in sample))
    gaps = sorted(gap(s) for s in resamples)
    return Score(
        lines=lines,
        log_loss=total("log_loss") / lines,
        brier=total("brier") / lines,
        vs_market=(total("log_loss") - total("log_loss", market)) / lines,
        interval=(gaps[int(0.025 * RESAMPLES)], gaps[int(0.975 * RESAMPLES) - 1]),
        bets=total("bets"),
        cost=total("cost"),
        profit=total("profit"),
    )


def calibration(predictions, model, buckets=10):
    """[(range, lines, average predicted, actual hit rate)]: do the 70% calls hit 70%?"""
    by_bucket = defaultdict(list)
    for pred in predictions:
        if pred.model == model:
            by_bucket[min(int(pred.p * buckets), buckets - 1)].append(pred)
    return [(f"{b / buckets:.0%}-{(b + 1) / buckets:.0%}", len(ps),
             sum(p.p for p in ps) / len(ps), sum(p.hit for p in ps) / len(ps))
            for b, ps in sorted(by_bucket.items())]


def table(scores):
    header = (f"{'model':12} {'lines':>7} {'log loss':>9} {'vs market [95% interval]':>30} "
              f"{'brier':>7} {'bets':>6} {'ROI':>7} {'profit':>9}")
    rows = [header]
    for model, s in sorted(scores.items(), key=lambda kv: kv[1].log_loss):
        is_market = model == "market"
        gap = "" if is_market else f"{s.vs_market:+.4f} [{s.interval[0]:+.4f}, {s.interval[1]:+.4f}]"
        bets = "-" if is_market else str(s.bets)
        rows.append(f"{model:12} {s.lines:7} {s.log_loss:9.4f} {gap:>30} {s.brier:7.4f} {bets:>6} "
                    f"{s.roi:+7.1%} {s.profit:+9.1f}")
    return "\n".join(rows)
