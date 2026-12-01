"""
Do bench unders lose more when a regular on their team sits?

Bench players (under 28 minutes a game, 5+ earlier games). For each night and stat, imaginary
under lines at a few multiples of his average so far; how often he stayed under, on nights
nobody on his team was out vs nights a regular was (teammates_out._absent), and on those
nights for the bench player who'd gained 5+ minutes the last time that same regular sat.

Run from app/: python -m lab.bench_unders
"""

from collections import defaultdict

import store
from lab.teammates_out import MIN_PRIOR, _absent

BENCH = 28
STATS = ("pts", "reb", "ast", "fg3m")
CUSHIONS = (1.7, 2.0, 2.5)


def main():
    cols = ["player", "game", "date", "home", "min", *STATS]
    rows = [dict(zip(cols, r)) for r in store.query(
        f"SELECT {', '.join(cols)} FROM player_games WHERE game IS NOT NULL AND min > 0")]
    by_team, team_games = defaultdict(lambda: defaultdict(dict)), defaultdict(set)
    for r in rows:
        team = r["game"][-3:] if r["home"] else r["game"][-6:-3]
        by_team[team][r["player"]][r["game"]] = r
        team_games[team].add((r["date"], r["game"]))
    tally = defaultdict(lambda: [0, 0])  # (group, stat, cushion) -> [nights, under]
    last = {}
    for team, games in team_games.items():
        games, players = sorted(games), by_team[team]
        for i, (date, game) in enumerate(games):
            before = {g for _, g in games[:i]}
            history = {p: [r for g, r in his.items() if g in before] for p, his in players.items()}
            out = [p for p, his in players.items() if game not in his and _absent(his, history[p], games, i)]
            inherited = set().union(*(last.get((team, p), set()) for p in out)) if out else set()
            for p, h in history.items():
                if game not in players[p] or len(h) < MIN_PRIOR:
                    continue
                avg_min = sum(r["min"] for r in h) / len(h)
                if avg_min >= BENCH:
                    continue
                group = "nobody out" if not out else ("regular out, he inherited last time" if p in inherited else "regular out")
                for stat in STATS:
                    avg = sum(r[stat] for r in h) / len(h)
                    if avg < 0.5:
                        continue
                    for c in CUSHIONS:
                        t = tally[(group, stat, c)]
                        t[0] += 1
                        t[1] += players[p][game][stat] < c * avg
            for p in out:
                last[(team, p)] = {q for q, h in history.items() if game in players[q] and len(h) >= MIN_PRIOR
                                   and players[q][game]["min"] - sum(r["min"] for r in h) / len(h) >= 5}
    groups = ("nobody out", "regular out", "regular out, he inherited last time")
    for c in CUSHIONS:
        print(f"\nUnder {c}x his average: how often he stayed under")
        print(f"  {'stat':5}" + "".join(f"{g:>38}" for g in groups))
        for stat in STATS:
            cells = []
            for g in groups:
                n, u = tally[(g, stat, c)]
                cells.append(f"{u / n:6.1%} (n={n:5})" if n else "")
            print(f"  {stat:5}" + "".join(f"{x:>38}" for x in cells))


if __name__ == "__main__":
    main()
