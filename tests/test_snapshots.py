import unittest
from datetime import date

import snapshots
import store


class ParseTest(unittest.TestCase):
    def test_schedule_uses_kalshi_game_keys(self):
        board = {"events": [{"id": "401", "date": "2026-11-29T23:00Z", "competitions": [{"competitors": [
            {"homeAway": "home", "team": {"abbreviation": "NY"}},
            {"homeAway": "away", "team": {"abbreviation": "ATL"}},
        ]}]}]}
        g = snapshots.parse_schedule(board, date(2026, 11, 29))["26NOV29ATLNYK"]
        self.assertEqual((g["espn_id"], g["away"], g["home"]), ("401", "ATL", "NYK"))
        self.assertEqual(g["start_ts"], 1795993200)

    def test_market_rows_keep_paused_status_and_cents(self):
        m = {"ticker": "KXNBAREB-26NOV29ATLNYK-NYKJHART3-4", "status": "inactive", "yes_bid_dollars": "0.9000",
             "yes_ask_dollars": "0.9400", "last_price_dollars": "", "volume_fp": "12.5", "open_interest_fp": None}
        row = snapshots.market_rows([m], 100, "26NOV29ATLNYK", "KXNBAREB", 30.0)[0]
        self.assertEqual(row, (100, "26NOV29ATLNYK", m["ticker"], "KXNBAREB", "inactive", 90, 94, None, 12.5, None, 30.0))

    def test_injury_rows_keep_every_status(self):
        summary = {"injuries": [{"team": {"abbreviation": "WSH"}, "injuries": [
            {"athlete": {"displayName": "Felix Okpara"}, "status": "Suspension",
             "details": {"fantasyStatus": {"abbreviation": "OUT"}, "type": "Suspension", "returnDate": "2026-12-15"}},
            {"athlete": {"displayName": "Alex Sarr"}, "status": "Day-To-Day", "details": {}},
            {"athlete": {}, "status": "Out"},  # nameless: skipped
        ]}]}
        rows = snapshots.injury_rows(summary, 100, "26NOV30WASCHA", 60.0)
        self.assertEqual(rows, [
            (100, "26NOV30WASCHA", "WAS", "Felix Okpara", "Suspension", "OUT", "Suspension", "2026-12-15", 60.0),
            (100, "26NOV30WASCHA", "WAS", "Alex Sarr", "Day-To-Day", None, None, None, 60.0),
        ])

    def test_candle_rows_pair_tickers_with_their_candles(self):
        resp = {"market_tickers": ["A", "B"], "market_candlesticks": [
            [{"end_period_ts": 10, "yes_bid": {"close_dollars": "0.74"}, "yes_ask": {"close_dollars": "0.84"},
              "price": {}, "volume_fp": "0.00", "open_interest_fp": "3.00"}],
            [],
        ]}
        self.assertEqual(snapshots.candle_rows(resp, "G", "KXNBAREB", 60),
                         [("A", "G", "KXNBAREB", 60, 10, 74, 84, None, 0.0, 3.0)])

    def test_minute_candles_keep_only_changes_and_trades(self):
        row = lambda ts, bid, vol=0.0: ("A", "G", "S", 1, ts, bid, 60, None, vol, 0.0)
        rows = [row(3, 55), row(1, 55), row(2, 55), row(4, 55, vol=2.0), row(5, 57)]
        self.assertEqual([r[4] for r in snapshots.changes_only(rows)], [1, 4, 5])

    def test_one_snapshot_covers_every_offset_already_passed(self):
        self.assertEqual(snapshots.due(45, set()), [])
        self.assertEqual(snapshots.due(20, set()), [30])
        self.assertEqual(snapshots.due(10, {30}), [])
        self.assertEqual(snapshots.due(-2, set()), [30, 0])  # server started after tip: one copy
        self.assertEqual(snapshots.due(-2, {30}), [0])


class StoreTest(unittest.TestCase):
    def test_a_new_database_is_at_the_latest_schema_version(self):
        conn = store.connect(":memory:")
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(store.MIGRATIONS))
        store._migrate(conn)  # running again is a no-op
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(store.MIGRATIONS))

    def test_snapshots_append_and_candles_dont_duplicate(self):
        conn = store.connect(":memory:")
        row = (1, "G", "T", "S", "active", 50, 52, None, 1.0, 1.0, 30.0)
        store.write("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)", [row, row], conn)
        self.assertEqual(store.query("SELECT COUNT(*) FROM snapshots", conn=conn)[0][0], 2)
        candle = ("T", "G", "S", 60, 10, 74, 84, None, 0.0, 3.0)
        store.write("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?)", [candle, candle], conn)
        self.assertEqual(store.query("SELECT COUNT(*) FROM candles", conn=conn)[0][0], 1)


if __name__ == "__main__":
    unittest.main()
