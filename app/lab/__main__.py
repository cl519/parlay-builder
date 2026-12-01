"""`./parlay lab` (or `python -m lab` from app/): every model over the season, scored on the
validation window (where knobs are fitted) and the holdout (scored, never fitted on)."""

import store
from lab import backtest, data, scoring
from lab.data import HOLDOUT, VALIDATION
from lab.models import MODELS

MISSING = """The lab has no season data yet. From the repo folder, run once:

  .venv/bin/python app/boxscores.py            # every player's box scores (a few minutes)
  .venv/bin/python app/snapshots.py backfill   # Kalshi's price history (slow, safe to stop and resume)

With lab mode on, the server keeps both current after that."""


def window(predictions, bounds):
    start, end = bounds
    return [p for p in predictions if start <= p.night <= end]


def main():
    count = lambda table: store.query(f"SELECT COUNT(*) FROM {table}")[0][0]
    if not count("player_games") or not count("candles"):
        raise SystemExit(MISSING)
    predictions = backtest.run(data.load(), MODELS, log=lambda s: print(s, flush=True))
    for title, bounds in (("Validation", VALIDATION), ("Holdout", HOLDOUT)):
        print(f"\n{title}: {bounds[0]} to {bounds[1]}")
        scored = window(predictions, bounds)
        print(scoring.table(scoring.score(scored)) if scored else "  No games with prices in this window yet.")


if __name__ == "__main__":
    main()
