"""
The model lab: probability models for NBA player props, tested night by night against what
happened and against Kalshi's prices. How it works, and the rules it follows: docs/LAB.md.

    data.py       the season from data.sqlite: box scores, tip-offs, and each prop line's prices
    dist.py       turning an expected value into P(line+): the negative binomial
    models.py     the registry: every model that predicts, and the history they read
    backtest.py   the walk-forward run: predict a night, then learn from it, then the next
    scoring.py    log loss, the market comparison with its confidence interval, simulated bets

Run it with `./parlay lab`.
"""
