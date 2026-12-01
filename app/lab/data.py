"""
The season as the lab sees it, read from data.sqlite.

Box scores come from boxscores.py; tip-offs and Kalshi price history from snapshots.py's
backfill. A prop line is one Kalshi market ("Cedric Coward: 12+ rebounds" on Nov 29) with
the player it's about and its prices 30 minutes before tip (when a bot would bet) and at tip.
"""

import time
import unicodedata
from collections import defaultdict
from typing import NamedTuple

import store

SERIES_STAT = {"KXNBAPTS": "pts", "KXNBAREB": "reb", "KXNBAAST": "ast", "KXNBA3PT": "fg3m"}
STATS = tuple(SERIES_STAT.values())
DECIDE_SECONDS = 30 * 60  # the bots decide 30 minutes before tip

# Knobs are fitted on VALIDATION only. HOLDOUT is scored once per set of frozen models; after
# that it's spent, and the next test is nights that haven't happened yet (docs/LAB.md).
VALIDATION = ("2026-10-28", "2026-11-15")
HOLDOUT = ("2026-11-16", "2026-11-28")


class Box(NamedTuple):
    """One player's line in one game."""
    date: str
    team: str        # the team he played for that night
    min: int
    pts: int
    reb: int
    ast: int
    fg3m: int


class Quote(NamedTuple):
    """Kalshi's YES bid and ask, in cents."""
    bid: int
    ask: int

    @property
    def mid(self):
        return (self.bid + self.ask) / 200

    @property
    def yes_cost(self):
        return self.ask / 100

    @property
    def no_cost(self):
        return (100 - self.bid) / 100


class PropLine(NamedTuple):
    ticker: str
    game: str
    player: str      # ESPN athlete id
    stat: str
    line: int        # the market is "line or more"
    decide: Quote    # 30 minutes before tip
    close: Quote     # at tip


class Season(NamedTuple):
    boxes: dict      # game -> {player: Box}
    tips: dict       # game -> tip-off, unix seconds
    codes: dict      # team -> {ticker player code: player}; "*" holds every team
    positions: dict  # player -> "G", "F" or "C"
    unmatched: list  # tickers whose player code matched nobody (reported, never silently lost)

    def nights(self):
        """Game keys grouped by night ("26NOV29"), in date order."""
        by_night = defaultdict(list)
        for game in self.boxes:
            by_night[game[:7]].append(game)
        return [(night, sorted(by_night[night])) for night in sorted(by_night, key=_night_order)]

    def lines(self, game):
        """Every prop line Kalshi listed for this game, matched to its player."""
        tip = self.tips.get(game)
        if tip is None:
            return
        decide, close = _quotes(game, tip)
        for ticker, quote in decide.items():
            series, _, team, code, line = parse_ticker(ticker)
            player = match(self.codes, team, code)
            if player is None:
                self.unmatched.append(ticker)
                continue
            yield PropLine(ticker, game, player, SERIES_STAT[series], line, quote, close.get(ticker, quote))


def load():
    boxes, codes = defaultdict(dict), defaultdict(dict)
    rows = store.query("SELECT athlete, player, team, date, game, min, pts, reb, ast, fg3m FROM player_games")
    for player, name, team, date, game, *stats in rows:
        boxes[game][player] = Box(date, team, *stats)
        for code in code_keys(name):
            codes[team][code] = player
            codes["*"].setdefault(code, player)
    tips = dict(store.query("SELECT game, start_ts FROM games"))
    positions = dict(store.query("SELECT athlete, position FROM players"))
    return Season(dict(boxes), tips, dict(codes), positions, [])


def night_date(night):
    """"26NOV29" -> "2026-11-29"."""
    return time.strftime("%Y-%m-%d", _night_order(night))


def _night_order(night):
    return time.strptime(night, "%y%b%d")


def _quotes(game, tip):
    """{ticker: Quote} at decision time (the last hourly candle closing 30+ minutes before tip)
    and at tip (the last candle of any size closing at or before tip)."""
    decide, close = {}, {}
    rows = store.query("SELECT ticker, period, end_ts, yes_bid, yes_ask FROM candles "
                       "WHERE game = ? ORDER BY end_ts, period DESC", (game,))
    for ticker, period, end_ts, bid, ask in rows:
        if ticker.split("-")[0] not in SERIES_STAT or bid is None or ask is None or ask <= bid:
            continue
        if period == 60 and end_ts <= tip - DECIDE_SECONDS:
            decide[ticker] = Quote(bid, ask)
        if end_ts <= tip:
            close[ticker] = Quote(bid, ask)
    return decide, close


# ---------- Kalshi tickers -> players ----------
# A ticker names a player by team + a code: KXNBAREB-26NOV29LALMEM-MEMCCOWARD23-12 is MEM,
# "CCOWARD" (first initial + last name) and a jersey number, or sometimes a position instead
# of the number (KWILLIAMSSF).

NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
POSITIONS = ("PG", "SG", "SF", "PF", "C", "G", "F")


def parse_ticker(ticker):
    """-> (series, game, team, player code, line)."""
    series, game, who, line = ticker.split("-")
    return series, game, who[:3], who[3:].rstrip("0123456789"), int(line)


def code_keys(name):
    """Codes Kalshi might use for a name: "Michael Porter Jr." -> MPORTER, MPORTERJR."""
    parts = _letters(name)
    if len(parts) < 2:
        return set()
    first, rest = parts[0], parts[1:]
    no_suffix = [p for p in rest if p not in NAME_SUFFIXES] or rest
    return {(first[0] + p).upper() for p in (no_suffix[-1], "".join(rest), "".join(no_suffix))}


def match(codes, team, code):
    """The player behind a code: on that team first, then anywhere (trades); then the same
    without a trailing position."""
    candidates = [code] + [code[:-len(p)] for p in POSITIONS if code.endswith(p) and len(code) > len(p) + 2]
    for c in candidates:
        player = codes.get(team, {}).get(c) or codes["*"].get(c)
        if player:
            return player
    return None


def _letters(name):
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    return "".join(c for c in plain.lower() if c.isalpha() or c == " ").split()
