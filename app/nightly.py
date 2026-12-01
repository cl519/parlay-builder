"""
Once a night, while the server runs: refresh this season's box scores into data.sqlite, so the next
day's IKB averages, teammates-out lifts and the lab include tonight's games. Then, if it exists,
run your own script at ~/.parlay/nightly.sh (private: a review of your bets, a dashboard refresh).

It runs at RUN_AT local time, or as soon after as the server is up; once per day (the date it last
ran is kept in ~/.parlay/nightly.json, so a restart doesn't run it twice).
"""

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

import boxscores
from kalshi import HOME

RUN_AT = (22, 57)            # local time: after the last West Coast game ends
LOOP_SECONDS = 60
HOOK = os.path.join(HOME, "nightly.sh")
STATE = os.path.join(HOME, "nightly.json")


def due(now, last_run):
    """Past today's RUN_AT and not yet run today. `last_run`: "YYYY-MM-DD" or None."""
    return (now.hour, now.minute) >= RUN_AT and last_run != now.strftime("%Y-%m-%d")


def run():
    print("Nightly: refreshing box scores", flush=True)
    rows = boxscores.refresh(log=lambda s: None)
    print(f"Nightly: {rows} player-games stored", flush=True)
    if os.access(HOOK, os.X_OK):
        env = {**os.environ, "PYTHONPATH": os.path.dirname(os.path.abspath(__file__)), "PARLAY_PYTHON": sys.executable}
        done = subprocess.run([HOOK], env=env, capture_output=True, text=True, timeout=3600)
        print(f"Nightly: {HOOK} exited {done.returncode}", flush=True)


def _last_run():
    try:
        with open(STATE) as f:
            return json.load(f).get("last_run")
    except (OSError, ValueError):
        return None


def tick(now=None):
    now = now or datetime.now()
    if not due(now, _last_run()):
        return
    with open(STATE, "w") as f:  # mark first: a run that fails waits for tomorrow, not every minute
        json.dump({"last_run": now.strftime("%Y-%m-%d")}, f)
    run()


def start():
    def loop():
        while True:
            try:
                tick()
            except Exception as e:
                print(f"Nightly failed: {e}", flush=True)
            time.sleep(LOOP_SECONDS)
    threading.Thread(target=loop, daemon=True).start()
