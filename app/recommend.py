"""
When IKB builds parlays and tells your phone.

Tonight's games are grouped by tip-off: a game joins the group of the first game tipping
within CLUSTER_MINUTES of it. About LEAD_MINUTES before a group's first tip (after the
injury reports are mostly in), IKB builds that group's parlays, one of each kind (NO, YES),
saves them, and sends a notification for each, stacked together on the lock screen. Each one
opens its own parlay.

Started by the server, like the recorder; `build_now` is the same thing on demand. Tip times come
from ESPN's schedule (cached, re-read every 30 minutes); Kalshi's board is fetched only when a
group is actually built.
"""

import threading
import time
from datetime import datetime

import ikb
import push
import snapshots
import store
from menus import games_payload

LEAD_MINUTES = 35
CLUSTER_MINUTES = 90
LOOP_SECONDS = 60
TRIES = 3          # a group whose build fails is retried the next minutes, at most this many times

_done = set()      # first game key of each group already recommended this run
_tries = {}        # first game key -> builds attempted


def clusters(games):
    """[[game, ...], ...] grouped by tip-off, earliest first. Each game: {"game": key, "start_ts": epoch}."""
    groups = []
    for g in sorted(games, key=lambda g: g["start_ts"]):
        if groups and (g["start_ts"] - groups[-1][0]["start_ts"]) / 60 <= CLUSTER_MINUTES:
            groups[-1].append(g)
        else:
            groups.append([g])
    return groups


def _ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def build_now(game_keys=None, notify=True, kinds=ikb.KINDS):
    """Build and save one parlay of each kind right now, and (optionally) notify for each."""
    games_payload(force=True)  # one fresh board for all the kinds (each build reads the cached copy)
    slips = [ikb.save(ikb.build(game_keys, kind)) for kind in kinds]
    if notify:
        thread = f"group-{slips[0]['first_tip']}"  # this group's notifications stack together
        for slip in slips:
            try:
                _notify(slip, thread)
            except Exception as e:  # the parlays are saved; a missed notification mustn't rebuild them
                print(f"IKB notification for {slip['id']} failed: {e}", flush=True)
    return {"slips": slips}


def _notify(slip, thread=None):
    """"Lock Unders · 4:00 PM games" / "1 in 65 · 57 legs ready, 20 to review" / the matchups."""
    when = f"{datetime.fromtimestamp(_ts(slip['first_tip'])):%-I:%M %p} games" if slip.get("first_tip") else "Tonight"
    matchups = " · ".join(f"{g['away']}–{g['home']}" for g in slip["games"][:4])
    more = f" +{len(slip['games']) - 4} more" if len(slip["games"]) > 4 else ""
    body = f"1 in {ikb.odds(slip):,} · {ikb.summary(slip)}\n{matchups}{more}"
    result = push.send(f"{ikb.THEMES[slip['kind']]['name']} · {when}", body, {"slip": slip["id"]}, thread)
    if "sent" in result.values():
        store.write("UPDATE recommendations SET pushed = 1 WHERE id = ?", [(slip["id"],)])
    return result


def tick(now=None):
    now = now or time.time()
    for group in clusters(snapshots.tip_times(now).values()):
        first = group[0]
        minutes_left = (first["start_ts"] - now) / 60
        if first["game"] in _done or _tries.get(first["game"], 0) >= TRIES or not 0 < minutes_left <= LEAD_MINUTES:
            continue
        _tries[first["game"]] = _tries.get(first["game"], 0) + 1
        keys = [g["game"] for g in group]
        built = build_now(keys)  # raises on a failed fetch: the loop logs it, and the next minute tries again
        _done.add(first["game"])
        for slip in built["slips"]:
            print(f"IKB {slip['kind']} parlay {slip['id']} for {keys}: {ikb.summary(slip)}", flush=True)


def start():
    def loop():
        while True:
            try:
                tick()
            except Exception as e:
                print(f"IKB loop failed (will retry): {e}", flush=True)
            time.sleep(LOOP_SECONDS)
    threading.Thread(target=loop, daemon=True).start()
