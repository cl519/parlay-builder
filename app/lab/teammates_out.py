"""
When teammates are out, how much more does a player produce? Fits absences.ABSORB.

Every team game with a regular out (12+ minutes a game, missed no more than 5 straight, and
back later or still recent: not a trade), and every teammate who played with 5+ earlier games
for that team. Two predictions of his night, each from games before it only:

    none    his average so far
    share   + ABSORB x (what the players out usually produce) x his share of what the
            players left usually produce: the missing production handed out by who produces

ABSORB (how much of the missing production teammates really pick up, per stat) is fitted by
least squares on the VALIDATION nights and scored on HOLDOUT. Bias is predicted minus actual:
positive means we expected too much.

2026-11-30, the alternative it replaced: giving every teammate a fixed bump per absence by the
two positions (a center out: forwards +0.7 REB), added up. It over-counted with 2+ out (REB
+0.93, PTS +3.6 bias, worse than no adjustment), because each teammate got a full bump from
every absence, handing out more than the players out ever produced.

Run from app/: python -m lab.teammates_out
"""

from collections import defaultdict

import store
from lab.data import HOLDOUT, VALIDATION

STATS = {"PTS": "pts", "REB": "reb", "AST": "ast", "3PT": "fg3m"}
REGULAR = 12      # minutes a game: matches absences.USUAL_MINUTES
STREAK = 5        # matches absences.NOTE_STREAK
MIN_PRIOR = 5     # matches absences.MIN_GAMES


def cases():
    """(date, players out, stat, actual, his average so far, raw share): one per teammate,
    stat and game. raw share = missing production x his share of what the players left produce."""
    cols = ["player", "game", "date", "home", "min", *STATS.values()]
    rows = [dict(zip(cols, r)) for r in store.query(
        f"SELECT {', '.join(cols)} FROM player_games WHERE game IS NOT NULL AND min > 0")]
    by_team, team_games = defaultdict(lambda: defaultdict(dict)), defaultdict(set)
    for r in rows:
        team = r["game"][-3:] if r["home"] else r["game"][-6:-3]
        by_team[team][r["player"]][r["game"]] = r
        team_games[team].add((r["date"], r["game"]))
    out = []
    for team, games in team_games.items():
        games, players = sorted(games), by_team[team]
        for i, (date, game) in enumerate(games):
            before = {g for _, g in games[:i]}
            history = {p: [r for g, r in his.items() if g in before] for p, his in players.items()}
            gone = [p for p, his in players.items() if game not in his and _absent(his, history[p], games, i)]
            if not gone:
                continue
            present = {p: history[p] for p, his in players.items() if game in his and len(history[p]) >= MIN_PRIOR}
            for stat, col in STATS.items():
                avg = lambda xs: sum(r[col] for r in xs) / len(xs)
                base = {p: avg(h) for p, h in present.items()}
                missing, total = sum(avg(history[p]) for p in gone), sum(base.values())
                for p in present:
                    share = missing * base[p] / total if total else 0.0
                    out.append((date, len(gone), stat, players[p][game][col], base[p], share))
    return out


def _absent(his, history, games, i):
    """A regular missing this game for a reason that ends: injury, rest, suspension."""
    if len(history) < 3 or sum(r["min"] for r in history) / len(history) < REGULAR:
        return False
    missed = 0
    for _, g in reversed(games[:i]):
        if g in his:
            break
        missed += 1
    back_later = any(g in his for _, g in games[i:])
    return missed + 1 <= STREAK and (back_later or len(games) - i <= STREAK)


def fit(sample):
    """{stat: ABSORB}: least squares of (actual - average) on raw share, through zero."""
    absorb = {}
    for stat in STATS:
        c = [x for x in sample if x[2] == stat]
        den = sum(x[5] ** 2 for x in c)
        absorb[stat] = sum((x[3] - x[4]) * x[5] for x in c) / den if den else 0.0
    return absorb


def report(sample, absorb, title):
    print(f"\n{title}\n  {'':4} {'out':>4} {'n':>6}   {'none':>14} {'share':>14}    bias / rmse")
    for stat in STATS:
        for label, sel in (("1", lambda n: n == 1), ("2+", lambda n: n >= 2)):
            c = [x for x in sample if x[2] == stat and sel(x[1])]
            if not c:
                continue
            cols = []
            for a in (0.0, absorb[stat]):
                err = [x[4] + a * x[5] - x[3] for x in c]
                cols.append(f"{sum(err) / len(err):+5.2f} / {(sum(e * e for e in err) / len(err)) ** .5:4.2f}")
            print(f"  {stat:4} {label:>4} {len(c):>6}   {cols[0]:>14} {cols[1]:>14}")


def main():
    every = cases()
    validation = [x for x in every if VALIDATION[0] <= x[0] <= VALIDATION[1]]
    holdout = [x for x in every if HOLDOUT[0] <= x[0] <= HOLDOUT[1]]
    absorb = fit(validation)
    print("ABSORB, fitted on validation:", {k: round(v, 2) for k, v in absorb.items()})
    report(validation, absorb, f"Validation {VALIDATION[0]} to {VALIDATION[1]} (fitted here)")
    report(holdout, absorb, f"Holdout {HOLDOUT[0]} to {HOLDOUT[1]} (not seen by the fit)")


if __name__ == "__main__":
    main()
