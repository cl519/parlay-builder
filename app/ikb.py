"""
IKB ("I know ball"): tonight's parlays, built the way Charles builds his. Three kinds:

    no     lock unders:  "AJ Dybantsa under 25 PTS"
    yes    lock overs:   "AJ Dybantsa 10+ PTS"
    tight  tight unders: "AJ Dybantsa under 25 PTS" at 1.4x-1.7x his average instead of ~2x: a
           bigger payout, taken only where his season says he stays under anyway

Every leg of that kind on the board is sorted into three tiers, from his own record and the
numbers he looks at:

    sure     legs he has bet before and keeps winning, or textbook versions of his usual bet,
             with nothing wrong tonight: they go straight onto the parlay
    review   in his style but uncertain: new to him, outside his usual range, or a warning:
             he keeps or drops these
    out      outside his style, or a hard warning: left off (he can add them back)

His style, measured from his settled legs through 2026-11-29:
    NO (512 legs)    line 1.7x-2.6x the player's average ("the cushion"), 85-97 cents, hit 93.6%
    YES (5,408 legs) line about 0.65x the player's average (middle half 0.52-0.80x), hit 77.5%

One line per player and stat: the one closest to his usual.
"""

import json
import math
import statistics
import time
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import NamedTuple

import absences
import frauds
import history
import live_stats
import store
from live_stats import normalize_name
from menus import games_payload

STATS = {"PTS": "pts", "REB": "reb", "AST": "ast", "3PT": "fg3m"}
CUSHION = (1.7, 3.5)          # line / his average for a "sure" under
TIGHTEST = 1.4                # below this the under is out: one good night beats it
PRICE = (85, 97)              # NO price in cents for a "sure" under
CHEAPEST = 80                 # below this the under isn't a lock at all
USUAL_CUSHION, USUAL_PRICE = 2.1, 92
TRUSTED_RECORD = (2, 0.8)     # bet at least twice, won at least 80%
TEXTBOOK = (2.0, 88)          # new to him, but this cushion and price with no warnings is his usual bet
MIN_GAMES, MIN_MINUTES = 5, 10
BENCH_MINUTES = 28            # under this, a same-position teammate's absence can hand him real minutes
# From his selection test (JOURNAL 2026-11-30): his unders beat the ones he skipped by ~6 pts on players averaging 20+ minutes
# at 1.7x-3.5x, but not on bench players under 20 minutes (+0.3) and not past 3.5x (-5.8)
BENCH_EDGE = 20               # minutes a game: below this, his unders carry no edge
LIFT_WARN = 0.10              # a teammate's absence lifting his average 10%+ makes an under a judgment call
FRESH_STREAK = 2              # an absence moves tiers only in its 1st or 2nd game; after that his
                              # recent games and the price already reflect it (it stays a note)
TARGET_LEGS = 60              # his NO parlays run about 60 legs
REVIEW_MAX = 20               # judgment calls shown either way (off until kept), the best-fitting first
DEFAULT_STAKE = 50.0

# YES: the line as a share of his average, and how often he's cleared it this season
YES_USUAL_SHARE, YES_USUAL_PRICE = 0.65, 85
YES_SHARE = (0.45, 0.80)      # his usual range of line / average
YES_TOO_CLOSE = 0.95          # a line this close to (or above) his average is a coin flip: out
YES_PRICE = (80, 96)          # YES price in cents for a "sure" over
YES_CHEAPEST, YES_PRICIEST = 70, 97   # under 70 isn't a lock; over 97 pays nothing but still can miss
YES_TEXTBOOK = (0.85, 8, 0.75)        # cleared it in 85%+ of 8+ games, at most 0.75x his average
YES_SHAKY = 0.75              # cleared it in fewer than 75% of his games: worth a look
YES_TARGET_LEGS = 25          # his YES lock parlays run about 25-30 legs

# TIGHT: unders between "one good night beats it" and his usual cushion. The cushion is thin, so
# the evidence has to come from the player's own season rather than from distance to the average.
TIGHT_CUSHION = (TIGHTEST, CUSHION[0])   # 1.4x-1.7x his average
TIGHT_USUAL_PRICE = 86
TIGHT_PRICE = (80, 92)        # cheaper than his usual unders: that's the payout he's after
TIGHT_CHEAPEST = 75
TIGHT_MIN_MINUTES = 24        # starters: a bench player's line is too close to one hot night
TIGHT_SURE = (0.90, 10, 9)    # stayed under in 90%+ of 10+ games this season, and 9 of his last 10
TIGHT_TARGET_LEGS = 10

# What his own behavior says, beyond his record
STOPPED = (4, 14, 5)          # bet it on 4+ nights, then not for 14+ days while he played 5+ games: lost trust
DROPPED_DAYS = 30             # a leg he dropped from a suggested parlay this recently comes back flagged
RECENT_GAMES = 8              # "6+ in 7 of his last 8", next to a Fraud Watch flag


class Pick(NamedTuple):
    ticker: str          # what to buy: "KXNBAPTS-26NOV30WASCHA-WASADYBANTSA4-25:no" (NO) or without ":no" (YES)
    label: str           # "AJ Dybantsa under 25 PTS" / "AJ Dybantsa 10+ PTS"
    game: str
    player: str
    team: str
    stat: str
    line: int
    price: int           # ask for that side, cents
    average: float       # his season average for the stat, plus what teammates out tonight add (absences.lifts)
    cushion: float       # line / average (NO: well above 1; YES: well below 1)
    record: tuple        # (nights he bet this player-stat on this side at this line or safer, nights it won)
    tier: str            # "sure" | "review" | "out"
    reasons: tuple       # short, readable: ("You're 4 for 4", "Tight: 1.5x his average")
    notes: tuple = ()    # who's out that touches him: ({"label": "Adams out", "detail": "..."},)
    side: str = "no"
    flags: tuple = ()    # red flags from his own list and betting: ("Fraud Watch · 6+ in 7 of his last 8",)

    def as_json(self):
        return {**self._asdict(), "record": list(self.record), "reasons": list(self.reasons),
                "notes": list(self.notes), "flags": list(self.flags)}


# ---------- The rules ----------

def classify(price, cushion, record, minutes, absent):
    """-> (tier, reasons). Pure: the whole of IKB's judgment is here. `absent` is the notes
    on him from absences.py, e.g. ["Adams out"]: recent absences at his position."""
    bets, wins = record
    reasons = []
    if cushion < TIGHTEST:
        return "out", (f"Too tight: {cushion:.2f}x his average",)
    if price < CHEAPEST:
        return "out", (f"Not a lock: {price}¢",)
    if absent and minutes < BENCH_MINUTES:
        return "out", (f"{', '.join(absent)}: his minutes could jump",)

    trusted = bets >= TRUSTED_RECORD[0] and wins / bets >= TRUSTED_RECORD[1]
    textbook = cushion >= TEXTBOOK[0] and price >= TEXTBOOK[1]
    reasons.append(f"You're {wins} for {bets}" if bets else "New to you")
    if cushion < CUSHION[0]:
        reasons.append(f"Tight: {cushion:.2f}x his average")
    if cushion > CUSHION[1]:
        reasons.append(f"Far out: {cushion:.1f}x his average, where your unders lose")
    if minutes < BENCH_EDGE:
        reasons.append(f"Bench ({minutes:.1f} min): no edge in your bench unders")
    if not PRICE[0] <= price <= PRICE[1]:
        reasons.append(f"{price}¢ is outside your usual {PRICE[0]}-{PRICE[1]}¢")
    if absent:
        reasons.append(f"{', '.join(absent)} tonight")
    if bets and wins < bets:
        reasons.append(f"Missed {bets - wins} of {bets} before")
    clean = len(reasons) == 1
    return ("sure" if clean and (trusted or textbook) else "review"), tuple(reasons)


def fit(price, cushion, record):
    """How much a NO looks like his: near his usual cushion and price, and familiar."""
    bets, wins = record
    return -abs(cushion - USUAL_CUSHION) / 2 - abs(price - USUAL_PRICE) / 10 + 0.1 * min(wins, 5)


def classify_yes(price, share, record, cleared, games):
    """-> (tier, reasons) for an over. `share` is line / his average; `cleared` how many of his
    `games` this season reached the line."""
    bets, wins = record
    if share >= YES_TOO_CLOSE:
        return "out", (f"At his average: {share:.2f}x",)
    if price < YES_CHEAPEST:
        return "out", (f"Not a lock: {price}¢",)
    if price > YES_PRICIEST:
        return "out", (f"{price}¢ pays almost nothing",)

    rate = cleared / games if games else 0.0
    trusted = bets >= TRUSTED_RECORD[0] and wins / bets >= TRUSTED_RECORD[1]
    min_rate, min_games, max_share = YES_TEXTBOOK
    textbook = rate >= min_rate and games >= min_games and share <= max_share and price >= YES_PRICE[0]
    reasons = [f"You're {wins} for {bets}" if bets else "New to you"]
    if share > YES_SHARE[1]:
        reasons.append(f"Close to his average: {share:.2f}x")
    if rate < YES_SHAKY:
        reasons.append(f"Cleared it in only {cleared} of {games}")
    if not YES_PRICE[0] <= price <= YES_PRICE[1]:
        reasons.append(f"{price}¢ is outside your usual {YES_PRICE[0]}-{YES_PRICE[1]}¢")
    if bets and wins < bets:
        reasons.append(f"Missed {bets - wins} of {bets} before")
    clean = len(reasons) == 1
    return ("sure" if clean and (trusted or textbook) else "review"), tuple(reasons)


def classify_tight(price, cushion, record, minutes, absent, season, recent):
    """-> (tier, reasons) for a tight under. `season` and `recent` are (games he stayed under the
    line, games) for this season and his last RECENT_TIGHT games; `cushion` is assumed to be in
    TIGHT_CUSHION (the caller only offers those lines)."""
    bets, wins = record
    if price < TIGHT_CHEAPEST:
        return "out", (f"Not a lock: {price}¢",)
    if minutes < TIGHT_MIN_MINUTES:
        return "out", (f"Bench ({minutes:.1f} min): too close to one hot night",)
    if absent and minutes < BENCH_MINUTES:
        return "out", (f"{', '.join(absent)}: his minutes could jump",)

    (under, games), (recent_under, recent_games) = season, recent
    min_rate, min_games, min_recent = TIGHT_SURE
    reasons = [f"Under in {under} of {games}" + (f" · you're {wins} for {bets}" if bets else "")]
    if games < min_games:
        reasons.append(f"Only {games} games this season")
    elif under / games < min_rate:
        reasons.append(f"Went over in {games - under} of {games}")
    if recent_games and recent_under < min(min_recent, recent_games):
        reasons.append(f"Under in only {recent_under} of his last {recent_games}")
    if not TIGHT_PRICE[0] <= price <= TIGHT_PRICE[1]:
        reasons.append(f"{price}¢ is outside {TIGHT_PRICE[0]}-{TIGHT_PRICE[1]}¢")
    if absent:
        reasons.append(f"{', '.join(absent)} tonight")
    if bets and wins < bets:
        reasons.append(f"Missed {bets - wins} of {bets} before")
    return ("sure" if len(reasons) == 1 else "review"), tuple(reasons)


def fit_tight(price, season, recent):
    """How safe a tight under looks: his season under-rate first, then recent form, then price."""
    (under, games), (recent_under, recent_games) = season, recent
    rate = under / games if games else 0.0
    recent_rate = recent_under / recent_games if recent_games else 0.0
    return rate + recent_rate / 2 - abs(price - TIGHT_USUAL_PRICE) / 100


def red_flags(kind, fraud, stopped, dropped):
    """-> (flags, hold): what Charles has said about this leg, through his Fraud Watch list and his own
    betting. A held leg never goes straight onto the parlay: it waits for him to keep it. Fraud Watch
    holds overs only, since a player who falls short is what an under wants; it's still flagged."""
    flags = tuple(f for f in (
        fraud,
        stopped and f"You stopped betting this after {stopped}",
        dropped and f"You dropped this {dropped}",
    ) if f)
    return flags, bool(stopped or dropped or (fraud and kind == "yes"))


def record_at(bets, line, kind):
    """(nights, wins) at this line or safer, once per night: on a night he bet several lines, the
    one closest to tonight's. A 12+ assists miss says nothing about 6+; a 4+ miss says plenty."""
    safer = (lambda l: l <= line) if kind == "yes" else (lambda l: l >= line)
    closest = {}
    for day, bet_line, hit in bets:
        if safer(bet_line) and (day not in closest or abs(bet_line - line) < abs(closest[day][0] - line)):
            closest[day] = (bet_line, hit)
    return len(closest), sum(hit for _, hit in closest.values())


def stopped_after(bets, played, today):
    """"Nov 4" if he bet this regularly and then stopped while the player kept playing, else None.
    `bets` are (day, line, hit); `played` the player's game days (ISO)."""
    nights, min_gap, min_games = STOPPED
    days = sorted({day for day, _, _ in bets})
    if len(days) < nights or (today - date.fromisoformat(days[-1])).days < min_gap:
        return None
    if sum(d > days[-1] for d in played) < min_games:
        return None  # he was hurt or out, not distrusted
    return _short(days[-1])


def _short(day):
    """"2026-11-04" -> "Nov 4"."""
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def fit_yes(price, share, record):
    """How much an over looks like his: near his usual share of the average and price, and familiar."""
    bets, wins = record
    return -abs(share - YES_USUAL_SHARE) * 2 - abs(price - YES_USUAL_PRICE) / 10 + 0.1 * min(wins, 5)


# ---------- Building the slip ----------

KINDS = ("no", "yes", "tight")
SIDE = {"no": "no", "yes": "yes", "tight": "no"}   # which side of the market each kind buys
TARGETS = {"no": TARGET_LEGS, "yes": YES_TARGET_LEGS, "tight": TIGHT_TARGET_LEGS}
RECENT_TIGHT = 10             # "his last 10" for a tight under
# What each kind is called on its card and notification, and its rule in a line
THEMES = {
    "no": {"name": "Lock Unders", "rule": f"Unders about {USUAL_CUSHION:g}× his average"},
    "yes": {"name": "Lock Overs", "rule": f"Overs about {YES_USUAL_SHARE:g}× his average"},
    "tight": {"name": "Tight Unders",
              "rule": f"Unders {TIGHT_CUSHION[0]:g}-{TIGHT_CUSHION[1]:g}× his average, where he stays under"},
}


def build(game_keys=None, kind="no", stake=DEFAULT_STAKE):
    """A `kind` parlay for these games (default: every game on the board with player props)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    games = [g for g in games_payload()["games"] if g["players"] and (not game_keys or g["key"] in game_keys)]
    averages, logs = _season()
    mind = {"bets": _bets(SIDE[kind]), "frauds": _frauds(), "dropped": _dropped(), "today": date.today()}
    picks, outs = [], {}
    for g in games:
        tonight = absences.for_game(g["key"])
        outs[g["key"]] = tonight["teams"]
        for p in g["players"]:
            notes = tonight["notes"].get(p["name"], [])
            lifts = tonight.get("lifts", {}).get(p["name"], {})
            picks += _player_picks(kind, g, p, averages, logs, mind, notes, lifts)
    return _slip(kind, games, picks, stake, outs)


def _player_picks(kind, game, player, averages, logs, mind, notes, lifts=None):
    """His best leg per stat. `lifts` (absences.py): which teammates are out tonight and what
    that adds to his numbers; his average plus that is what every line is measured against."""
    key = normalize_name(player["name"])
    numbers = averages.get(key)
    if not numbers or numbers["games"] < MIN_GAMES or numbers["min"] < MIN_MINUTES:
        return []
    note_json = tuple({"label": n["label"], "detail": n["detail"]} for n in notes)
    games = logs.get(key, [])  # newest first
    players, teams = mind["frauds"]
    on_watch = "Fraud Watch" if key in players else f"{player['team']} on Fraud Watch" if player["team"] in teams else None
    side_of = SIDE[kind]
    fresh = [n["label"] for n in notes if n["streak"] <= FRESH_STREAK]
    best = []
    for stat, column in STATS.items():
        lift = (lifts or {}).get("change", {}).get(stat, 0.0)
        expected = numbers[column] + lift
        bets = mind["bets"].get((key, stat), [])
        stopped = stopped_after(bets, [g["date"] for g in games], mind["today"])
        options = []
        for leg in player.get(stat, []):
            side = leg.get("no") if side_of == "no" else leg
            if not side or not side.get("ask") or numbers[column] <= 0 or expected <= 0:
                continue
            ratio = leg["line"] / expected
            if kind == "tight" and not TIGHT_CUSHION[0] <= ratio < TIGHT_CUSHION[1]:
                continue  # looser lines are Lock Unders' job; tighter ones lose to one good night
            record = record_at(bets, leg["line"], side_of)
            if kind == "tight":
                values = [g[column] for g in games]
                season = (sum(v < leg["line"] for v in values), len(values))
                recent = (sum(v < leg["line"] for v in values[:RECENT_TIGHT]), min(len(values), RECENT_TIGHT))
                tier, reasons = classify_tight(side["ask"], ratio, record, numbers["min"], fresh, season, recent)
                score = fit_tight(side["ask"], season, recent)
            elif kind == "no":
                tier, reasons = classify(side["ask"], ratio, record, numbers["min"], fresh)
                score = fit(side["ask"], ratio, record)
            else:
                values = [g[column] for g in games]
                cleared = sum(v >= leg["line"] for v in values)
                tier, reasons = classify_yes(side["ask"], ratio, record, cleared, len(values))
                score = fit_yes(side["ask"], ratio, record)
            if side_of == "no" and lift >= LIFT_WARN * numbers[column] and not fresh:
                # Not his position, so not in `fresh`, but his numbers still go up: say by how much
                reasons = (*reasons, f"{', '.join(lifts['from'])}: expect {expected:.1f}, not {numbers[column]:.1f}")
                tier = "review" if tier == "sure" else tier
            fraud = on_watch and f"{on_watch} · {_recent_form(games, column, leg['line'], side_of)}"
            flags, hold = red_flags(side_of, fraud, stopped, mind["dropped"].get(_bet_key(side["ticker"])))
            if hold and tier == "sure":
                tier = "review"
            options.append((score, Pick(
                side["ticker"], side["label"], game["key"], player["name"], player["team"], stat, leg["line"],
                side["ask"], round(expected, 1), round(ratio, 2), record, tier, reasons, note_json, side_of,
                flags)))
        if options:
            best.append(max(options, key=lambda o: (o[1].tier != "out", o[0])))
    return best


def _recent_form(games, column, line, kind):
    """"6+ in 7 of his last 8" (YES) or "under 25 in 7 of his last 8" (NO)."""
    recent = games[:RECENT_GAMES]
    if kind == "yes":
        return f"{line}+ in {sum(g[column] >= line for g in recent)} of his last {len(recent)}"
    return f"under {line} in {sum(g[column] < line for g in recent)} of his last {len(recent)}"


def _bet_key(ticker):
    """The player, stat and side a ticker bets, across nights and lines:
    "KXNBAAST-26NOV30WASCHA-WASTYOUNG3-6:no" -> ("KXNBAAST", "WASTYOUNG3", "no")."""
    market, _, side = ticker.partition(":")
    series, _, player_line = market.split("-", 2)
    return series, player_line.rsplit("-", 1)[0], side or "yes"


def _slip(kind, games, picks, stake, outs):
    ranked = [p for _, p in sorted(picks, key=lambda sp: -sp[0])]
    target = TARGETS[kind]
    sure = [p for p in ranked if p.tier == "sure"][:target]
    review = [p for p in ranked if p.tier == "review"][:REVIEW_MAX]  # a full parlay still shows its judgment calls
    out = [p for p in ranked if p.tier == "out"]
    tips = [g.get("start") for g in games if g.get("start")]
    return {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "theme": THEMES[kind],
        "created": int(time.time()),
        "games": [{"key": g["key"], "away": g["away"], "home": g["home"], "start": g.get("start")} for g in games],
        "first_tip": min(tips) if tips else None,
        "stake": stake,
        "absences": outs,   # game -> team -> who's out (absences.py)
        "legs": [p.as_json() for p in sure + review + out],
    }


# ---------- What it reads ----------

def _season():
    """(averages, logs): normalized name -> {"games", "min", "pts", "reb", "ast", "fg3m"} averaged
    over this season so far, and normalized name -> every game's stats, newest first."""
    logs = defaultdict(list)
    for player, day, mins, pts, reb, ast, fg3m in store.query(
            "SELECT player, date, min, pts, reb, ast, fg3m FROM player_games ORDER BY date DESC"):
        logs[player].append({"date": day, "min": mins, "pts": pts, "reb": reb, "ast": ast, "fg3m": fg3m})
    averages = {p: {"games": len(g), **{k: sum(x[k] for x in g) / len(g) for k in ("min", "pts", "reb", "ast", "fg3m")}}
                for p, g in logs.items()}
    return averages, dict(logs)


def _bets(kind):
    """(normalized name, stat) -> [(day, line, hit), ...]: his settled legs on that side."""
    data = history._data or history._load()
    bets = defaultdict(list)
    for name, stat, line, day, hit, *side in filter(None, data["legs"].values()):
        if (side[0] if side else "yes") == kind:
            bets[(normalize_name(name), stat)].append((day, line, bool(hit)))
    return dict(bets)


def _frauds():
    """({normalized player names}, {team codes}) on his Fraud Watch list."""
    entries = frauds.load()["entries"]
    return ({normalize_name(e["name"]) for e in entries if e["kind"] == "player"},
            {e["team"] for e in entries if e["kind"] == "team"})


def _dropped():
    """_bet_key -> "Nov 30": legs he dropped from a suggested parlay lately (his latest call on each)."""
    since = time.time() - DROPPED_DAYS * 86400
    latest = {}
    for slip, ticker, keep, ts in store.query(
            "SELECT slip, ticker, keep, ts FROM ikb_choices WHERE ts >= ? ORDER BY ts, rowid", (since,)):
        latest[(slip, ticker)] = (keep, ts)
    dropped = {}
    for (_, ticker), (keep, ts) in latest.items():
        if not keep:
            dropped[_bet_key(ticker)] = _short(time.strftime("%Y-%m-%d", time.localtime(ts)))
    return dropped


# ---------- Saved recommendations ----------

def save(slip):
    """Saves a new slip. If it replaces one (same kind, same games: a rebuild), what he decided on
    that one comes along: the stake, and keep or drop on every leg that's still on the new slip."""
    replaced = _replaced_by(slip)
    store.write("INSERT INTO recommendations VALUES (?, ?, ?, ?, 0)",
                [(slip["id"], slip["created"], slip["first_tip"], json.dumps(slip))])
    if replaced:
        now = int(time.time())
        tickers = {leg["ticker"] for leg in slip["legs"]}
        store.write("INSERT INTO ikb_choices VALUES (?, ?, ?, ?)",
                    [(slip["id"], t, int(keep), now) for t, keep in _choices(replaced).items() if t in tickers])
        stake = store.query("SELECT stake FROM ikb_stakes WHERE slip = ?", (replaced,))
        if stake:
            store.write("INSERT OR REPLACE INTO ikb_stakes VALUES (?, ?, ?)", [(slip["id"], stake[0][0], now)])
    return next(s for s in latest()["slips"] if s["id"] == slip["id"])  # the same shape every reader gets


def _replaced_by(slip):
    """The id of the slip this one replaces in the feed, if any."""
    same = (slip.get("kind", "no"), frozenset(g["key"] for g in slip["games"]))
    for old in latest()["slips"]:
        if (old["kind"], frozenset(g["key"] for g in old["games"])) == same:
            return old["id"]
    return None


def feed():
    """What the Suggested tab shows: the newest slips whose games aren't all over yet."""
    games = live_stats.live_payload().get("games", {})
    return latest(states={key: g.get("state") for key, g in games.items()})


def finished(slip, states, today):
    """Every game on the card is final, so nothing on it can be bet. `states`: game -> ESPN's
    pre/in/post for yesterday and today (Eastern, live_stats); a game older than that is long over,
    and one in that window ESPN didn't send counts as not over (the card stays, not vanishes)."""
    def over(key):
        if key in states:
            return states[key] == "post"
        return datetime.strptime(key[:7], "%y%b%d").date() < today - timedelta(days=1)
    return all(over(g["key"]) for g in slip["games"])


def latest(limit=8, states=None):
    """The newest slips, each with what you've done to it so far (from any device). A rebuild of
    the same kind for the same games replaces the older one (which stays in the database). With
    `states` (see finished), cards whose games are all over are left out; they stay in the database."""
    today = datetime.now(live_stats.EASTERN).date()
    rows = store.query("SELECT id, payload, pushed FROM recommendations WHERE id NOT IN (SELECT slip FROM ikb_removed) "
                       "ORDER BY created DESC LIMIT ?", (limit * 5,))
    slips, seen = [], set()
    for slip_id, payload, pushed in rows:
        slip = json.loads(payload)
        kind = slip.get("kind", "no")
        same = (kind, frozenset(g["key"] for g in slip["games"]))
        if same in seen:
            continue
        seen.add(same)
        if states is not None and finished(slip, states, today):
            continue
        slip.update(kind=kind, theme=THEMES[kind], pushed=bool(pushed), choices=_choices(slip_id))
        stake = store.query("SELECT stake FROM ikb_stakes WHERE slip = ?", (slip_id,))
        if stake:
            slip["stake"] = stake[0][0]
        slips.append(slip)
        if len(slips) == limit:
            break
    return {"slips": slips}


def odds(slip):
    """How many to one against, from the prices of the legs that start on it: 65 for "1 in 65",
    1.3 for a short parlay's "1 in 1.3"."""
    chance = 1.0
    for leg in slip["legs"]:
        if leg["tier"] == "sure":
            chance *= leg["price"] / 100
    against = 1 / chance
    return round(against, 1) if against < 10 else round(against)


def _choices(slip_id):
    """{ticker: true/false}: the latest decision on each leg you've touched."""
    choices = {}
    for ticker, keep in store.query("SELECT ticker, keep FROM ikb_choices WHERE slip = ? ORDER BY ts, rowid", (slip_id,)):
        choices[ticker] = bool(keep)
    return choices


def choose(body):
    """Keep or drop legs: {"slip": id, "tickers": [...], "keep": true}. Keep all / Drop all send many."""
    slip_id, tickers, keep = body.get("slip"), body.get("tickers") or [], body.get("keep")
    if not slip_id or not isinstance(keep, bool) or not all(isinstance(t, str) for t in tickers):
        raise ValueError("need slip, tickers and keep")
    if not store.query("SELECT 1 FROM recommendations WHERE id = ?", (slip_id,)):
        raise ValueError("no such slip")
    now = int(time.time())
    store.write("INSERT INTO ikb_choices VALUES (?, ?, ?, ?)", [(slip_id, t, int(keep), now) for t in tickers])
    return {"choices": _choices(slip_id)}


def remove(body):
    """Takes parlays out of the feed: {"slip": id}, or {"slips": [id, ...]} for Clear all (the ones
    that screen showed, so a card that arrived since stays). They stay saved, just hidden."""
    ids = body.get("slips") or ([body["slip"]] if body.get("slip") else [])
    if not ids or not all(isinstance(i, str) and store.query("SELECT 1 FROM recommendations WHERE id = ?", (i,)) for i in ids):
        raise ValueError("no such slip")
    now = int(time.time())
    store.write("INSERT OR REPLACE INTO ikb_removed VALUES (?, ?)", [(i, now) for i in ids])
    return {"ok": True}


def set_stake(body):
    slip_id, stake = body.get("slip"), float(body.get("stake", 0))
    if not slip_id or not math.isfinite(stake) or stake < 1:  # "nan" and "inf" parse as floats
        raise ValueError("need slip and a stake of at least $1")
    if not store.query("SELECT 1 FROM recommendations WHERE id = ?", (slip_id,)):
        raise ValueError("no such slip")
    store.write("INSERT OR REPLACE INTO ikb_stakes VALUES (?, ?, ?)", [(slip_id, stake, int(time.time()))])
    return {"stake": stake}


def summary(slip):
    """"27 legs ready, 31 to review"."""
    tiers = [l["tier"] for l in slip["legs"]]
    return f"{tiers.count('sure')} legs ready, {tiers.count('review')} to review"


def median_price(slip):
    prices = [l["price"] for l in slip["legs"] if l["tier"] != "out"]
    return statistics.median(prices) if prices else None
