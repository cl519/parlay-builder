"""
What a model may know about a night before it tips off.

    History     every player's games so far (box scores of earlier nights only)
    League      per-position averages, the priors a thin sample is blended toward
    Context     one player's night: the histories, the league, and his team's situation:
                which regulars are missing and who is available

"Who is missing" comes from the box score in backtests (a regular with no line that night)
and from the injury report 30 minutes before tip in live use. The box score knows a little
more (late scratches), so backtests flatter this slightly; docs/LAB.md says so too.
"""

from collections import defaultdict
from typing import NamedTuple

from lab.data import STATS

REGULAR_MINUTES = 10   # averaging fewer minutes than this, a player's absence doesn't matter
REGULAR_RECENCY = 3    # ...and he must have played in 2 of his team's last 3 games
DEFAULT_POSITION = "F"


class PlayerHistory:
    """One player's games so far, oldest first."""

    def __init__(self):
        self.games = 0
        self.team = None          # the team of his latest game
        self.played = []          # game keys
        self.minutes = []
        self.values = {stat: [] for stat in STATS}

    def add(self, game, box):
        self.games += 1
        self.team = box.team
        self.played.append(game)
        self.minutes.append(box.min)
        for stat in STATS:
            self.values[stat].append(getattr(box, stat))


class History:
    def __init__(self):
        self.players = defaultdict(PlayerHistory)
        self.team_games = defaultdict(list)   # team -> its game keys, oldest first

    def add(self, game, boxes):
        for team in {box.team for box in boxes.values()}:
            self.team_games[team].append(game)
        for player, box in boxes.items():
            self.players[player].add(game, box)

    def regulars(self, team):
        """Players who've been in this team's rotation lately."""
        recent = set(self.team_games[team][-REGULAR_RECENCY:])
        out = []
        for player, h in self.players.items():
            if h.team != team or h.games == 0:
                continue
            if len(recent.intersection(h.played[-REGULAR_RECENCY:])) < 2:
                continue
            if sum(h.minutes[-5:]) / len(h.minutes[-5:]) >= REGULAR_MINUTES:
                out.append(player)
        return out


class League:
    """Running per-position totals of each stat and of minutes: rate priors per minute."""

    def __init__(self):
        self._stat = defaultdict(float)     # (position, stat) -> total
        self._minutes = defaultdict(float)  # position -> total minutes

    def add(self, position, box):
        self._minutes[position] += box.min
        for stat in STATS:
            self._stat[(position, stat)] += getattr(box, stat)

    def rate(self, position, stat):
        minutes = self._minutes[position]
        return self._stat[(position, stat)] / minutes if minutes else 0.0


class Context(NamedTuple):
    history: History
    league: League
    positions: dict
    missing: tuple      # his team's regulars who aren't playing tonight
    available: tuple    # his teammates who are (him included)

    def player(self, player):
        return self.history.players[player]

    def position(self, player):
        return self.positions.get(player) or DEFAULT_POSITION
