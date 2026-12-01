"""
Recording what the market and the injury report said before each game, for the model.

Live: a background loop (started by the server) looks at tonight's schedule every minute and,
30 minutes before each tip (when the bots decide) and at tip-off, saves every Kalshi market for
that game (prices, and whether Kalshi paused it) plus ESPN's injury report. The tip-off copy
is the "closing price" a bet gets judged against.

Backfill: Kalshi keeps hourly and per-minute price history for the whole season, but caps how
much one request returns, so it's fetched one event at a time over a narrow window around tip:
hourly from two days before to a few hours after, per-minute for the last 90 minutes.
Run it with `python app/snapshots.py backfill`; it skips events it already has.

Everything goes in ~/.parlay/data.sqlite (see store.py), append-only.
"""

import sys
import threading
import time
import urllib.error
from datetime import datetime, timedelta, timezone

import store
from live_stats import EASTERN, ESPN_BASE, ESPN_TEAM
from menus import PUBLIC_BASE, SERIES, cents
from net import get_json

OFFSETS = (30, 0)  # minutes before tip-off: when the bots decide, and the closing price
LOOP_SECONDS = 60
SEASON_START = datetime(2026, 10, 1, tzinfo=EASTERN).date()
PAUSE = 0.15                       # between backfill requests, to stay well under Kalshi's limits


# ---------- Pure parsing (unit tested) ----------

def _ts(iso):
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


def _num(v):
    return float(v) if v not in (None, "") else None


def parse_schedule(scoreboard, day):
    """ESPN scoreboard for one Eastern date -> {Kalshi game key: game row}."""
    games = {}
    for ev in scoreboard.get("events", []):
        sides = {c["homeAway"]: c for c in ev["competitions"][0]["competitors"]}
        code = lambda s: ESPN_TEAM.get(sides[s]["team"]["abbreviation"], sides[s]["team"]["abbreviation"])
        key = f"{day:%y%b%d}".upper() + code("away") + code("home")
        games[key] = {"game": key, "start_ts": _ts(ev["date"]), "espn_id": ev["id"],
                      "away": code("away"), "home": code("home")}
    return games


def market_rows(markets, ts, game, series, mins_to_tip):
    return [(ts, game, m["ticker"], series, m.get("status"),
             cents(m.get("yes_bid_dollars")), cents(m.get("yes_ask_dollars")), cents(m.get("last_price_dollars")),
             _num(m.get("volume_fp")), _num(m.get("open_interest_fp")), mins_to_tip) for m in markets]


def injury_rows(summary, ts, game, mins_to_tip):
    rows = []
    for team in summary.get("injuries", []):
        abbr = (team.get("team") or {}).get("abbreviation")
        for i in team.get("injuries", []):
            name = (i.get("athlete") or {}).get("displayName")
            if not name:
                continue
            d = i.get("details") or {}
            rows.append((ts, game, ESPN_TEAM.get(abbr, abbr), name, i.get("status"),
                         (d.get("fantasyStatus") or {}).get("abbreviation"), d.get("type"), d.get("returnDate"),
                         mins_to_tip))
    return rows


def candle_rows(resp, game, series, period):
    rows = []
    for ticker, candles in zip(resp.get("market_tickers", []), resp.get("market_candlesticks", [])):
        for c in candles:
            rows.append((ticker, game, series, period, c["end_period_ts"],
                         cents((c.get("yes_bid") or {}).get("close_dollars")),
                         cents((c.get("yes_ask") or {}).get("close_dollars")),
                         cents((c.get("price") or {}).get("close_dollars")),
                         _num(c.get("volume_fp")), _num(c.get("open_interest_fp"))))
    return rows


def changes_only(rows):
    """Per-minute candles, keeping a row only when the quote or last price moved or something
    traded. Nothing is lost: an unchanged minute is the previous row carried forward."""
    kept, prev = [], {}
    for r in sorted(rows, key=lambda r: (r[0], r[4])):
        quote = r[5:8]
        if prev.get(r[0]) != quote or (r[8] or 0) > 0:
            kept.append(r)
        prev[r[0]] = quote
    return kept


def due(mins_to_tip, done):
    """Offsets this game has reached but not yet recorded. One snapshot covers all of them, so a
    server that starts 20 minutes before tip takes one copy, not three."""
    return [o for o in OFFSETS if mins_to_tip <= o and o not in done]


# ---------- Fetching ----------

def _get(url, tries=4):
    for attempt in range(tries):
        try:
            return get_json(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None  # no such event (e.g. no steals markets for this game)
            if (e.code != 429 and e.code < 500) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):  # network blip
            if attempt == tries - 1:
                raise
        time.sleep(2 * (attempt + 1))  # rate limited or a blip: back off and retry


def schedule(day):
    games = parse_schedule(_get(f"{ESPN_BASE}/scoreboard?dates={day:%Y%m%d}") or {}, day)
    store.write("INSERT OR REPLACE INTO games VALUES (?, ?, ?, ?, ?)",
                [(g["game"], g["start_ts"], g["espn_id"], g["away"], g["home"]) for g in games.values()])
    return games


def snapshot(g, now=None):
    """Every market in the game right now, plus the injury report."""
    now = int(now or time.time())
    mins = round((g["start_ts"] - now) / 60, 1)
    rows = []
    for series in SERIES:
        data = _get(f"{PUBLIC_BASE}/markets?event_ticker={series}-{g['game']}&limit=1000")
        rows += market_rows((data or {}).get("markets", []), now, g["game"], series, mins)
    store.write("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    summary = _get(f"{ESPN_BASE}/summary?event={g['espn_id']}") or {}
    store.write("INSERT INTO injuries VALUES (?,?,?,?,?,?,?,?,?)", injury_rows(summary, now, g["game"], mins))
    return len(rows)


# ---------- The live loop ----------

SCHEDULE_SECONDS = 1800  # tip times rarely move; re-read ESPN's schedule every 30 minutes
_done = {}      # game -> offsets already recorded this run
_schedule = {}  # Eastern date -> (fetched at, games)


def _cached_schedule(day, now):
    hit = _schedule.get(day)
    if not hit or now - hit[0] > SCHEDULE_SECONDS:
        _schedule[day] = (now, schedule(day))
    return _schedule[day][1]


def tip_times(now=None):
    """{Kalshi game key: game row with start_ts} for today and tomorrow (Eastern), from ESPN's
    schedule, re-read at most every SCHEDULE_SECONDS. Also what Suggested times its builds by."""
    now = now or time.time()
    today = datetime.fromtimestamp(now, EASTERN).date()
    games = {}
    for day in (today, today + timedelta(days=1)):  # late tips can fall on the next UTC/Eastern day
        games.update(_cached_schedule(day, now))
    return games


def tick(now=None):
    now = now or time.time()
    games = tip_times(now)
    for g in games.values():
        mins = (g["start_ts"] - now) / 60
        if mins > max(OFFSETS) or mins < -10:
            continue
        todo = due(mins, _done.setdefault(g["game"], set()))
        if todo:
            n = snapshot(g, now)
            _done[g["game"]].update(todo)
            print(f"Snapshot {g['game']} at T-{mins:.0f}m: {n} markets", flush=True)


def start():
    def loop():
        while True:
            try:
                tick()
            except Exception as e:
                print(f"Snapshot loop failed (will retry): {e}", flush=True)
            time.sleep(LOOP_SECONDS)
    threading.Thread(target=loop, daemon=True).start()


# ---------- Backfill ----------

def _candles(series, event, game, start, end, period):
    """All candles in [start, end], paging when Kalshi caps a response."""
    rows = []
    while start < end:
        resp = _get(f"{PUBLIC_BASE}/series/{series}/events/{event}/candlesticks"
                    f"?start_ts={start}&end_ts={end}&period_interval={period}")
        time.sleep(PAUSE)
        if resp is None:
            return None
        rows += candle_rows(resp, game, series, period)
        adjusted = resp.get("adjusted_end_ts")
        if not adjusted or adjusted >= end or adjusted <= start:
            break
        start = adjusted
    return rows


def backfill(until=None, log=print):
    """Every finished game since the season started, one event at a time; resumable."""
    day, until = SEASON_START, until or datetime.now(EASTERN).date()
    done = {r[0] for r in store.query("SELECT event FROM backfilled")}
    total = 0
    while day < until:
        games = schedule(day)
        time.sleep(PAUSE)
        for g in games.values():
            tip = g["start_ts"]
            for series in SERIES:
                event = f"{series}-{g['game']}"
                if event in done:
                    continue
                hourly = _candles(series, event, g["game"], tip - 2 * 86400, tip + 4 * 3600, 60)
                minute = _candles(series, event, g["game"], tip - 90 * 60, tip + 5 * 60, 1) if hourly else []
                rows = (hourly or []) + changes_only(minute or [])
                store.write("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
                store.write("INSERT OR REPLACE INTO backfilled VALUES (?, ?)", [(event, int(time.time()))])
                total += len(rows)
        log(f"{day}: {len(games)} games, {total} candles so far")
        day += timedelta(days=1)
    return total


if __name__ == "__main__" and sys.argv[1:] == ["backfill"]:
    backfill(log=lambda s: print(s, flush=True))
