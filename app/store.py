"""
The modeling database: ~/.parlay/data.sqlite, outside the repo like the rest of your betting data.

Point-in-time and append-only: a snapshot row says what the price (or injury report) was at
`ts`, and is never updated afterwards. Backtests can then ask "what did we know 30 minutes
before tip?" without the final answer leaking in.

    games       one row per game: tip-off time and ESPN id
    candles     Kalshi price history (hourly or per-minute), backfilled from candlesticks
    snapshots   Kalshi prices we saw ourselves, at set times before each tip
    injuries    ESPN's injury report as it stood at each snapshot
    backfilled  events whose candles are already stored (so a re-run skips them)
"""

import os
import sqlite3
import threading

import kalshi

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    game TEXT PRIMARY KEY,          -- Kalshi game key, e.g. 26NOV28BKNCHA
    start_ts INTEGER,               -- scheduled tip-off, unix seconds
    espn_id TEXT,
    away TEXT, home TEXT
);
CREATE TABLE IF NOT EXISTS candles (
    ticker TEXT NOT NULL, game TEXT, series TEXT,
    period INTEGER NOT NULL,        -- candle length in minutes (60 or 1)
    end_ts INTEGER NOT NULL,        -- the candle covers the period ending here
    yes_bid INTEGER, yes_ask INTEGER, last INTEGER,   -- cents, at the candle's close
    volume REAL, open_interest REAL,
    PRIMARY KEY (ticker, period, end_ts)
);
CREATE TABLE IF NOT EXISTS snapshots (
    ts INTEGER NOT NULL, game TEXT NOT NULL, ticker TEXT NOT NULL, series TEXT,
    status TEXT,                    -- Kalshi market status: active, or paused ("inactive")
    yes_bid INTEGER, yes_ask INTEGER, last INTEGER,   -- cents
    volume REAL, open_interest REAL,
    mins_to_tip REAL                -- how long before tip-off this was taken
);
CREATE INDEX IF NOT EXISTS snapshots_game ON snapshots (game, ts);
CREATE TABLE IF NOT EXISTS injuries (
    ts INTEGER NOT NULL, game TEXT NOT NULL, team TEXT, player TEXT NOT NULL,
    status TEXT,                    -- ESPN's word: Out, Questionable, Day-To-Day, Suspension...
    fantasy TEXT,                   -- ESPN's short code: OUT, GTD...
    injury TEXT, return_date TEXT,
    mins_to_tip REAL
);
CREATE INDEX IF NOT EXISTS injuries_game ON injuries (game, ts);
CREATE TABLE IF NOT EXISTS backfilled (event TEXT PRIMARY KEY, ts INTEGER);
CREATE TABLE IF NOT EXISTS player_games (     -- box scores: what actually happened (outcomes)
    athlete TEXT NOT NULL, player TEXT, team TEXT,   -- team = his team when fetched (trades aside)
    date TEXT NOT NULL,             -- Eastern date of the game
    game TEXT,                      -- Kalshi game key
    opp TEXT, home INTEGER,
    min INTEGER, pts INTEGER, reb INTEGER, ast INTEGER, fg3m INTEGER, fg3a INTEGER, fga INTEGER,
    stl INTEGER, blk INTEGER,
    PRIMARY KEY (athlete, date)
);
CREATE INDEX IF NOT EXISTS player_games_game ON player_games (game);
"""

# Each entry takes the database from version i to i + 1 (SQLite keeps the number in
# PRAGMA user_version). Add a migration to change the schema; never edit one that has shipped.
MIGRATIONS = [
    SCHEMA,
    # 2: who each player is (position drives how minutes are shared when a teammate sits)
    """
    CREATE TABLE IF NOT EXISTS players (
        athlete TEXT PRIMARY KEY, player TEXT, team TEXT,
        position TEXT                   -- ESPN's G, F or C
    );
    """,
    # 3: IKB slips, as recommended (what was placed is in Kalshi's own records)
    """
    CREATE TABLE IF NOT EXISTS recommendations (
        id TEXT PRIMARY KEY, created INTEGER, first_tip TEXT,
        payload TEXT,                   -- the slip as JSON (ikb.build)
        pushed INTEGER                  -- 1 once a notification went out for it
    );
    """,
    # 4: what you did with each IKB leg and stake, from any device. Every change is a new row:
    # the latest per leg is the current state, and the history is what IKB learns from.
    """
    CREATE TABLE IF NOT EXISTS ikb_choices (
        slip TEXT NOT NULL, ticker TEXT NOT NULL,
        keep INTEGER NOT NULL,          -- 1 on the parlay, 0 left off
        ts INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ikb_choices_slip ON ikb_choices (slip, ts);
    CREATE TABLE IF NOT EXISTS ikb_stakes (slip TEXT PRIMARY KEY, stake REAL NOT NULL, ts INTEGER NOT NULL);
    """,
    # 5: suggested parlays he removed from the feed (hidden, not deleted: the parlay stays saved)
    """
    CREATE TABLE IF NOT EXISTS ikb_removed (slip TEXT PRIMARY KEY, ts INTEGER NOT NULL);
    """,
]

_lock = threading.Lock()
_conn = None


def _migrate(conn):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for i in range(version, len(MIGRATIONS)):
        with conn:
            conn.executescript(MIGRATIONS[i])
            conn.execute(f"PRAGMA user_version = {i + 1}")


def path():
    return os.path.join(kalshi.HOME, "data.sqlite")


def connect(db_path=None):
    """One shared connection (SQLite serializes writes anyway); `db_path` is for tests."""
    global _conn
    with _lock:
        if _conn is None or db_path:
            p = db_path or path()
            if p != ":memory:" and not os.path.exists(p):
                os.close(os.open(p, os.O_WRONLY | os.O_CREAT, 0o600))  # only you can read it
            conn = sqlite3.connect(p, check_same_thread=False, timeout=30)  # waits out another process's write
            _migrate(conn)
            if db_path:
                return conn
            _conn = conn
        return _conn


def write(sql, rows, conn=None):
    """Insert many rows in one transaction."""
    conn = conn or connect()
    with _lock, conn:
        conn.executemany(sql, rows)


def query(sql, args=(), conn=None):
    conn = conn or connect()
    with _lock:
        return conn.execute(sql, args).fetchall()
