"""
When a regular sits, who inherits his minutes? Tests rules for spotting the backup.

Every absence (as in teammates_out.py) and every bench teammate (under 28 minutes a game) who
played, with 5+ earlier games: did he gain 5+ minutes over his average so far? Each rule flags
some teammates as the backup; a good rule flags few and catches most of the gainers.

    position   same ESPN position (G/F/C)
    neighbor   same or next position (G~F, F~C)
    style      the 2 teammates whose box scores look most like his, per 36 minutes:
               rebounds, assists, 3-point attempts, blocks (z-scored league-wide)
    last time  whoever gained 5+ minutes the last time this same player sat (repeat absences only)
    everyone   every bench teammate, the floor

Also the base rate: how often a bench player gains 5+ minutes on a night nobody's out.

Run from app/: python -m lab.backups
"""

import math
from collections import defaultdict

import store
from lab.teammates_out import MIN_PRIOR, _absent

BENCH = 28          # minutes a game: the players whose minutes can jump (ikb.BENCH_MINUTES)
GAIN = 5            # minutes over his average counts as inheriting
STYLE = ("reb", "ast", "fg3a", "blk")
NEAREST = 2
ORDER = {"G": 0, "F": 1, "C": 2}


def profile(games):
    minutes = sum(r["min"] for r in games)
    return [36 * sum(r[k] for r in games) / minutes for k in STYLE]


def main():
    cols = ["player", "game", "date", "home", "min", *STYLE]
    rows = [dict(zip(cols, r)) for r in store.query(
        f"SELECT {', '.join(cols)} FROM player_games WHERE game IS NOT NULL AND min > 0")]
    pos = dict(store.query("SELECT player, position FROM players"))
    by_team, team_games, everyone = defaultdict(lambda: defaultdict(dict)), defaultdict(set), defaultdict(list)
    for r in rows:
        team = r["game"][-3:] if r["home"] else r["game"][-6:-3]
        by_team[team][r["player"]][r["game"]] = r
        team_games[team].add((r["date"], r["game"]))
        everyone[r["player"]].append(r)
    # League-wide spread of each style number, to put them on one scale
    profiles = [profile(g) for g in everyone.values() if sum(r["min"] for r in g) >= 200]
    mean = [sum(p[i] for p in profiles) / len(profiles) for i in range(len(STYLE))]
    sd = [math.sqrt(sum((p[i] - mean[i]) ** 2 for p in profiles) / len(profiles)) for i in range(len(STYLE))]
    z = lambda games: [(x - m) / s for x, m, s in zip(profile(games), mean, sd)]

    results = defaultdict(lambda: [0, 0])  # rule -> [flagged, flagged and gained]
    gainers, normal = 0, [0, 0]  # normal: [bench player-nights with nobody out, of those gained]
    last = {}  # (team, player out) -> who gained the last time he sat
    repeat = [0, 0, 0]  # repeat absences: [gainers, flagged by last time, flagged and gained]
    for team, games in team_games.items():
        games, players = sorted(games), by_team[team]
        for i, (date, game) in enumerate(games):
            before = {g for _, g in games[:i]}
            history = {p: [r for g, r in his.items() if g in before] for p, his in players.items()}
            out = [p for p, his in players.items() if game not in his and _absent(his, history[p], games, i)]
            if not out and i >= MIN_PRIOR:
                for p, h in history.items():
                    if game in players[p] and len(h) >= MIN_PRIOR and sum(r["min"] for r in h) / len(h) < BENCH:
                        normal[0] += 1
                        normal[1] += players[p][game]["min"] - sum(r["min"] for r in h) / len(h) >= GAIN
            for gone in out:
                bench = {p: h for p, h in history.items()
                         if game in players[p] and len(h) >= MIN_PRIOR and sum(r["min"] for r in h) / len(h) < BENCH}
                if not bench or not pos.get(gone):
                    continue
                gained = {p for p, h in bench.items() if players[p][game]["min"] - sum(r["min"] for r in h) / len(h) >= GAIN}
                him = z(history[gone])
                near = sorted(bench, key=lambda p: math.dist(him, z(bench[p])))[:NEAREST]
                rules = {
                    "position": {p for p in bench if pos.get(p) == pos[gone]},
                    "neighbor": {p for p in bench if pos.get(p) and abs(ORDER[pos[p]] - ORDER[pos[gone]]) <= 1},
                    "style": set(near),
                    "everyone": set(bench),
                }
                gainers += len(gained)
                if (team, gone) in last:
                    prev = last[(team, gone)] & set(bench)
                    repeat[0] += len(gained)
                    repeat[1] += len(prev)
                    repeat[2] += len(prev & gained)
                last[(team, gone)] = gained
                for rule, flagged in rules.items():
                    results[rule][0] += len(flagged)
                    results[rule][1] += len(flagged & gained)
    print(f"Bench teammates who gained {GAIN}+ minutes when a regular sat: {gainers}\n")
    print(f"  {'rule':10} {'flagged':>8} {'right':>7} {'caught':>8}")
    for rule, (flagged, hit) in results.items():
        print(f"  {rule:10} {flagged:8} {hit / flagged:7.0%} {hit / gainers:8.0%}")
    print(f"  {'last time':10} {repeat[1]:8} {repeat[2] / max(1, repeat[1]):7.0%} {repeat[2] / max(1, repeat[0]):8.0%}"
          f"   (repeat absences only: {repeat[0]} gainers)")
    print("\n  right: of the flagged, share who gained. caught: of all who gained, share flagged.")
    print(f"  Nights nobody's out: {normal[1] / normal[0]:.0%} of {normal[0]} bench player-nights gained {GAIN}+ minutes anyway.")


if __name__ == "__main__":
    main()
