"""
Your record on each player prop you've bet this season, for the "Hit rate" rows on Build.
Overs and unders (YES and NO legs) are kept apart: a NO leg is stored under "<ticker>:no".

Kept in ~/.parlay/history.json, outside the repo. A leg's result never changes, so each one is
looked up once and every sync after the first only reads what was bought since. Counted per
night, not per parlay: Podziemski 10+ PTS in 25 parlays on one night is one bet, hit or missed
once. Parlays come from your fills, so ones you cashed out count too.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone

import betting
import kalshi
from bets import describe_leg
from menus import PUBLIC_BASE, SERIES
from net import get_json
from nights import game_date

SEASON_START = "2026-10-01"  # legs from games before this (last season) aren't counted
SYNC_AT = (23, 0)            # local time: once the night's games have settled (a player plays once a day,
                             # so nothing that settles tonight matters before tomorrow's slips)
CHECK_SECONDS = 600          # how often the loop checks whether a sync is due
OVERLAP = 3600               # re-read the last hour of fills each sync, in case one arrived late
BATCH = 50
NOT_PROPS = {"ml", "spread", "total", "other"}
VERSION = 3                  # 2: NO legs in parlays tracked too. 3: NO singles too
NO_SINCE = "2026-11-23"      # the first NO prop legs: re-read fills from here once, on upgrading

_lock = threading.Lock()
_data = None  # what's in history.json, once loaded


def _path():
    return os.path.join(kalshi.HOME, "history.json")


def _empty():
    return {"version": VERSION, "since": None, "combos": [], "open": [], "legs": {}}


def _load():
    try:
        with open(_path()) as f:
            return {**_empty(), **json.load(f)}
    except (OSError, ValueError):  # first run, or a damaged file: it's rebuilt from Kalshi
        return _empty()


def _save(data):
    tmp = _path() + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:  # only you can read it
        json.dump(data, f)
    os.replace(tmp, _path())  # all or nothing: a crash mid-write never leaves half a file


def _fetch(path, tickers):
    """Markets by ticker, 50 a request, retrying Kalshi's rate limit. Missing ones are left out."""
    out = {}
    for i in range(0, len(tickers), BATCH):
        chunk = ",".join(tickers[i:i + BATCH])
        for attempt in range(4):
            try:
                out.update({m["ticker"]: m for m in get_json(f"{PUBLIC_BASE}{path}?limit={BATCH}&tickers={chunk}").get("markets", [])})
                break
            except Exception:
                time.sleep(2 * (attempt + 1))
    return out


def _markets(tickers):
    """Live markets first, then Kalshi's archive (markets settled before its cutoff move there)."""
    found = _fetch("/markets", tickers)
    missing = [t for t in tickers if t not in found]
    return {**found, **(_fetch("/historical/markets", missing) if missing else {})}


def _is_prop(ticker):
    return SERIES.get(ticker.split("-")[0], "other") not in NOT_PROPS and (game_date(ticker) or "") >= SEASON_START


def sync():
    """Read what you've bought since last time, then look up any legs not settled yet."""
    global _data
    data = _load() if _data is None else _data
    started = int(time.time())
    since = data["since"] or int(datetime.fromisoformat(SEASON_START).replace(tzinfo=timezone.utc).timestamp())
    bought = betting.bought_since(since - OVERLAP)

    done = set(data["combos"])
    version = data.get("version", 1)
    if version < 3:  # read before NO legs were tracked: read those fills again
        redo = int(datetime.fromisoformat(NO_SINCE).replace(tzinfo=timezone.utc).timestamp())
        again = betting.bought_since(redo)
        if version < 2:  # parlays too: their NO legs were skipped
            done -= {t for t in again if t.startswith("KXMVE")}
        bought |= again
    combos = sorted(t for t in bought if t.startswith("KXMVE") and not t.endswith(":no") and t not in done)
    legs = set(data["open"]) | {t for t in bought if _is_prop(t)}  # singles count as bets too
    for t, m in _markets(combos).items():
        selected = m.get("mve_selected_legs") or []
        if not selected:
            continue  # legs not listed yet: try again next sync
        legs |= {l["market_ticker"] + ("" if l.get("side") == "yes" else ":no") for l in selected if _is_prop(l["market_ticker"])}
        done.add(t)

    legs -= set(data["legs"])
    still_open = []
    found = _markets(sorted({t.split(":")[0] for t in legs}))
    for t in sorted(legs):
        ticker, side = t.split(":")[0], "no" if t.endswith(":no") else "yes"
        leg = describe_leg({"market_ticker": ticker, "side": side}, found.get(ticker, {}))
        if leg["kind"] in NOT_PROPS:
            continue
        if leg["result"] in ("yes", "no"):
            data["legs"][t] = [leg["player"], leg["stat"], leg["line"], game_date(ticker), leg["result"] == side, side]
        elif leg["result"] == "scalar":
            data["legs"][t] = None  # he didn't play: neither a hit nor a miss
        else:
            still_open.append(t)

    data.update(version=VERSION, since=started, combos=sorted(done), open=still_open)
    with _lock:
        _data = data
    _save(data)


def hit_rates():
    """{"Player|PTS|15": [hits, nights]} for every prop line you've bet that has settled; unders as "Player|PTS|15|no"."""
    with _lock:
        data = _data
    if data is None or not data.get("since"):  # the first sync hasn't finished yet
        return {"ready": False, "rates": {}}
    rates = {}
    for leg in data["legs"].values():
        if leg:
            player, stat, line, _, hit = leg[:5]
            side = leg[5] if len(leg) > 5 else "yes"
            r = rates.setdefault(f"{player}|{stat}|{line}" + ("|no" if side == "no" else ""), [0, 0])
            r[0] += hit
            r[1] += 1
    return {"ready": True, "rates": rates}


def due(now, last_sync):
    """Sync on start if today hasn't been synced yet, then once more after SYNC_AT.
    `now`: local datetime; `last_sync`: when the last one started (local datetime) or None."""
    if last_sync is None or last_sync.date() < now.date():
        return True
    at = now.replace(hour=SYNC_AT[0], minute=SYNC_AT[1], second=0, microsecond=0)
    return now >= at > last_sync


def _last_sync():
    """When the last sync started. Loads history.json on first use, so a restart that doesn't need
    a sync still serves the saved hit rates."""
    global _data
    with _lock:
        if _data is None:
            _data = _load()
        since = _data.get("since")
    return datetime.fromtimestamp(since) if since else None


def start():
    """Keep history.json current in the background: the first sync takes about a minute."""
    def loop():
        while True:
            try:
                if due(datetime.now(), _last_sync()):
                    sync()
            except Exception as e:
                print(f"History sync failed (will retry): {e}", flush=True)
            time.sleep(CHECK_SECONDS)
    threading.Thread(target=loop, daemon=True).start()
