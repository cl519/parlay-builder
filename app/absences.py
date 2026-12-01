"""
Who's out tonight, and whose numbers that touches.

For each game on the board: the players ESPN lists as out, each with how much he usually
plays and how many games in a row he's now missed ("2nd straight game"), and, for the
absences that still matter:
- notes: the teammates at his position (G/F/C), whose minutes it frees up. They get a quiet
  note ("Adams out") wherever their lines show.
- lifts: what every teammate should add to his averages tonight. What the players out usually
  produce gets handed to the ones left, each in proportion to what he usually produces (a big
  rebounder picks up more of the missing rebounds), and only the share teammates really absorb
  (ABSORB): the team also just scores and rebounds less. Two players out is more to hand out
  but never more than they produce, however their minutes overlap.

A long absence is already in everyone's averages, so notes only go up for players who
usually play (USUAL_MINUTES) and haven't been gone long (NOTE_STREAK).
"""

import threading
import time
from collections import defaultdict
from typing import NamedTuple, Optional

import store
from live_stats import ESPN_BASE, ESPN_TEAM, normalize_name
from menus import games_payload
from net import get_json

USUAL_MINUTES = 12   # he's in the rotation when he plays
NOTE_STREAK = 5      # out more games than this and the averages have caught up
RECENT_GAMES = 10    # "usual minutes" = his average over his last this-many games
CACHE_SECONDS = 300
# How much of the players out's usual production their teammates absorb, per stat. Fitted on
# the lab's validation nights by lab/teammates_out.py (2026-11-30), which also shows the holdout:
# with 2+ out, it cuts the miss from -1.19 to -0.29 PTS and -0.33 to -0.13 REB per player.
ABSORB = {"PTS": 0.33, "REB": 0.19, "AST": 0.37, "3PT": 0.25}
STAT_COLUMNS = {"PTS": "pts", "REB": "reb", "AST": "ast", "3PT": "fg3m"}
MIN_GAMES = 5          # with the team, to be handed a share
SUFFIXES = {"Jr.", "Jr", "Sr.", "Sr", "II", "III", "IV", "V"}

_lock = threading.Lock()
_cache = {}  # game -> (fetched at, payload)


class Absence(NamedTuple):
    player: str          # "Steven Adams"
    team: str
    position: str        # "G", "F", "C" or "" if unknown
    minutes: float       # his usual minutes, 0 if he hasn't played this season
    streak: int          # games in a row he'll have missed, tonight included
    injury: str          # "Knee", "Suspension", ...
    usual: Optional[dict] = None  # his season averages per stat ("REB": 9.1): what goes missing

    @property
    def last_name(self):
        """"Adams", and "Jaquez Jr." rather than "Jr."."""
        parts = self.player.split()
        return " ".join(parts[-2:]) if len(parts) > 2 and parts[-1] in SUFFIXES else parts[-1]

    @property
    def matters(self):
        return self.minutes >= USUAL_MINUTES and self.streak <= NOTE_STREAK

    def detail(self):
        """"Steven Adams (C, 14 min) · knee · 2nd straight game out"."""
        role = ", ".join(x for x in (self.position, f"{self.minutes:.0f} min" if self.minutes else "") if x)
        when = "out all season" if not self.minutes else f"{_ordinal(self.streak)} straight game out"
        return " · ".join(x for x in (f"{self.player} ({role})" if role else self.player,
                                      self.injury.lower() if self.injury else "", when) if x)

    def as_json(self):
        return {**self._asdict(), "matters": self.matters, "detail": self.detail()}


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# ---------- Pure pieces (unit tested) ----------

def streak(team_games, played):
    """Games in a row he'll have missed tonight: the team's games since his last one, plus
    tonight. `team_games` oldest first; `played` the set of those he played in."""
    missed = 0
    for game in reversed(team_games):
        if game in played:
            break
        missed += 1
    return missed + 1


def notes(absences, teammates, positions):
    """{teammate: [absence, ...]}: who each recent, meaningful absence touches, which is the
    teammates at his position (G/F/C). With nobody there, no one gets a note: spreading it
    across the whole team would be noise; the absence still shows in the game's list."""
    out = defaultdict(list)
    for a in absences:
        if not a.matters or not a.position:
            continue
        for p in teammates.get(a.team, []):
            if positions.get(p) == a.position:
                out[p].append(a)
    return dict(out)


def lifts(absences, players):
    """{teammate: {stat: what he adds tonight}}, for the recent, meaningful absences. `players`:
    {team: {player: {stat: season average}}} for everyone expected to play (nobody out).

    Each team's missing production (the sum of its absences' `usual`) is handed out in
    proportion to what each player left usually produces, ABSORB of it in all."""
    missing = defaultdict(lambda: defaultdict(float))
    for a in absences:
        if a.matters and a.usual:
            for stat, value in a.usual.items():
                missing[a.team][stat] += value
    out = {}
    for team, gone in missing.items():
        roster = players.get(team, {})
        for stat, value in gone.items():
            total = sum(p.get(stat, 0.0) for p in roster.values())
            if total <= 0:
                continue
            for name, averages in roster.items():
                out.setdefault(name, {})[stat] = ABSORB[stat] * value * averages.get(stat, 0.0) / total
    return out


def labels(absences):
    """Short names for notes: the last name ("Adams"), or the full name when two players out
    on the same team share it ("Jaylin Williams", "Jalen Williams")."""
    seen = defaultdict(int)
    for a in absences:
        seen[(a.team, a.last_name)] += 1
    return {a.player: a.player if seen[(a.team, a.last_name)] > 1 else a.last_name for a in absences}


# ---------- Reading the world ----------

def for_game(game):
    """{"teams": {team: [absence]}, "notes": {player name: [absence]}} for one game, cached."""
    with _lock:
        hit = _cache.get(game)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    payload = _build(game)
    with _lock:
        _cache[game] = (time.time(), payload)
    return payload


def board():
    """Every game on the board with player props: {game: for_game(game)}."""
    return {"games": {g["key"]: for_game(g["key"]) for g in games_payload()["games"] if g["players"]}}


def _build(game):
    absences = [_absence(name, team, injury) for name, team, injury in _injury_report(game)]
    teams = defaultdict(list)
    for a in absences:
        teams[a.team].append(a)
    teammates, positions = _rosters(game)
    touched = notes(absences, teammates, positions)
    lifted = lifts(absences, _expected(absences, game))
    short = labels(absences)
    lifters = defaultdict(list)  # team -> labels of the absences that lift it
    for a in absences:
        if a.matters and a.usual:
            lifters[a.team].append(f"{short[a.player]} out")
    as_json = lambda a: {**a.as_json(), "label": f"{short[a.player]} out"}
    return {
        "teams": {t: [as_json(a) for a in sorted(v, key=lambda a: -a.minutes)] for t, v in teams.items()},
        "notes": {name: [as_json(a) for a in v] for name, v in touched.items()},
        # By tonight's names on the board: {"Kyle Kuzma": {"from": ["Turner out", ...], "change": {"REB": 0.9}}}
        "lifts": {name: {"from": lifters[team], "change": {s: round(x, 2) for s, x in lifted[normalize_name(name)].items()}}
                  for team, names in teammates.items() for name in names if normalize_name(name) in lifted},
    }


def _expected(absences, game):
    """{team: {player: {stat: season average}}}: who should play tonight for both teams, meaning
    everyone who's played in the team's last RECENT_GAMES games, minus those out, with MIN_GAMES
    games there (as in the fit: a call-up's few games say little)."""
    gone = {normalize_name(a.player) for a in absences}
    cols = ", ".join(f"AVG({c})" for c in STAT_COLUMNS.values())
    out = {}
    for team in (game[-6:-3], game[-3:]):
        recent = [r[0] for r in store.query(
            "SELECT DISTINCT game FROM player_games WHERE team = ? ORDER BY date DESC LIMIT ?", (team, RECENT_GAMES))]
        if not recent:
            continue
        marks = ",".join("?" * len(recent))
        rows = store.query(
            f"SELECT player, {cols} FROM player_games WHERE team = ? AND min > 0 AND player IN "
            f"(SELECT player FROM player_games WHERE game IN ({marks}) AND team = ? AND min > 0) "
            f"GROUP BY player HAVING COUNT(*) >= {MIN_GAMES}",
            (team, *recent, team))
        out[team] = {r[0]: dict(zip(STAT_COLUMNS, r[1:])) for r in rows if r[0] not in gone}
    return out


def _injury_report(game):
    row = store.query("SELECT espn_id FROM games WHERE game = ?", (game,))
    if not row:
        return []
    try:
        summary = get_json(f"{ESPN_BASE}/summary?event={row[0][0]}")
    except Exception:
        return []
    out = []
    for team in summary.get("injuries", []):
        abbr = (team.get("team") or {}).get("abbreviation")
        for i in team.get("injuries", []):
            name = (i.get("athlete") or {}).get("displayName")
            details = i.get("details") or {}
            if name and _is_out(i.get("status"), (details.get("fantasyStatus") or {}).get("abbreviation")):
                out.append((name, ESPN_TEAM.get(abbr, abbr), details.get("type") or ""))
    return out


def _is_out(status, fantasy):
    """Definitely not playing: Out, suspended, or out for the season. Questionable and
    day-to-day players might play, so they don't count."""
    return status in ("Out", "Suspension") or fantasy in ("OUT", "OFS")


def _absence(name, team, injury):
    key = normalize_name(name)
    team_games = [r[0] for r in store.query(
        "SELECT DISTINCT game FROM player_games WHERE team = ? ORDER BY date", (team,))]
    cols = ", ".join(STAT_COLUMNS.values())
    mine = store.query(f"SELECT game, min, {cols} FROM player_games WHERE player = ? AND team = ? AND min > 0 ORDER BY date",
                       (key, team))
    recent = [r[1] for r in mine[-RECENT_GAMES:]]
    usual = {stat: sum(r[2 + i] for r in mine) / len(mine) for i, stat in enumerate(STAT_COLUMNS)} if mine else None
    position = (store.query("SELECT position FROM players WHERE player = ?", (key,)) or [("",)])[0][0] or ""
    return Absence(name, team, position, sum(recent) / len(recent) if recent else 0.0,
                   streak(team_games, {g for g, *_ in mine}), injury, usual)


def _rosters(game):
    """Tonight's players with props, by team, and everyone's position, from the board."""
    teammates, positions = defaultdict(list), {}
    for g in games_payload()["games"]:
        if g["key"] != game:
            continue
        for p in g["players"]:
            teammates[p["team"]].append(p["name"])
    names = [n for v in teammates.values() for n in v]
    for name in names:
        row = store.query("SELECT position FROM players WHERE player = ?", (normalize_name(name),))
        positions[name] = row[0][0] if row else ""
    return dict(teammates), positions
