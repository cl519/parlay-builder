"""
Every player's box scores this season, into data.sqlite's player_games table: the outcomes the
models are scored against, and the history they learn from.

`python app/boxscores.py` refreshes all 30 rosters (about 500 ESPN requests, a few minutes).
Box scores can be corrected after a game, so rows are replaced, not appended.
"""

import sys
import time
from datetime import datetime

import player_log
import store
from live_stats import EASTERN, ESPN_TEAM

TEAMS = ("ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL "
         "PHI PHX POR SAC SAS TOR UTA WAS").split()
SEASON_START = "2026-10-01"
PAUSE = 0.15


def rows(current_team, athlete, name, log):
    """Parsed ESPN game log -> player_games rows (this season only), each labeled with the team
    he played for that night, so a traded player's old games stay with his old team."""
    out = []
    for g in log["games"]:
        when = datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(EASTERN)
        day = when.date().isoformat()
        if day < SEASON_START:
            continue
        espn = g.get("team") or current_team
        team = ESPN_TEAM.get(espn, espn)
        opp = ESPN_TEAM.get(g["opp"], g["opp"])
        away, home = (team, opp) if g["at"] else (opp, team)
        game = f"{when:%y%b%d}".upper() + away + home
        out.append((athlete, name, team, day, game, opp, 0 if g["at"] else 1, g["MIN"], g["PTS"], g["REB"],
                    g["AST"], g["3PM"], g["3PA"], g["FGA"], g["STL"], g["BLK"]))
    return out


def refresh_players():
    """Every roster's players and their positions (G, F or C) into the players table."""
    rows = []
    for team in TEAMS:
        for name, athlete in player_log._roster(team).items():
            rows.append((athlete, name, team, player_log._positions.get(athlete)))
    store.write("INSERT OR REPLACE INTO players VALUES (?, ?, ?, ?)", rows)
    return len(rows)


def refresh(log=print):
    log(f"{refresh_players()} players on today's rosters")
    total = 0
    for team in TEAMS:
        roster = player_log._roster(team)
        names = {v: k for k, v in roster.items()}
        for athlete, key in names.items():
            try:
                payload = player_log.parse_log(player_log.get_json(f"{player_log.ATHLETE_BASE}/{athlete}/gamelog"))
            except Exception as e:
                log(f"  {team} {key}: {e}")
                continue
            r = rows(team, athlete, key, payload)
            store.write("INSERT OR REPLACE INTO player_games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", r)
            total += len(r)
            time.sleep(PAUSE)
        log(f"{team}: {total} player-games so far")
    return total


if __name__ == "__main__":
    refresh(log=lambda s: print(s, flush=True))
    sys.exit(0)
