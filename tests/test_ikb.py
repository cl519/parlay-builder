import unittest
from datetime import date

import ikb
import recommend


class ClassifyTest(unittest.TestCase):
    def test_a_trusted_under_at_his_usual_cushion_is_sure(self):
        tier, reasons = ikb.classify(price=92, cushion=2.1, record=(4, 4), minutes=32, absent=[])
        self.assertEqual((tier, reasons), ("sure", ("You're 4 for 4",)))

    def test_a_new_under_is_sure_only_if_it_is_textbook(self):
        self.assertEqual(ikb.classify(92, 2.1, (0, 0), 32, []), ("sure", ("New to you",)))   # his usual bet
        self.assertEqual(ikb.classify(92, 1.8, (0, 0), 32, [])[0], "review")                 # thinner cushion
        self.assertEqual(ikb.classify(86, 2.4, (1, 1), 32, [])[0], "review")                 # cheaper than usual

    def test_a_past_miss_is_flagged(self):
        tier, reasons = ikb.classify(92, 2.3, (3, 2), 32, [])
        self.assertEqual(tier, "review")
        self.assertIn("Missed 1 of 3 before", reasons)

    def test_any_warning_sends_a_trusted_under_to_review(self):
        tier, reasons = ikb.classify(92, 1.55, (5, 5), 32, [])
        self.assertEqual(tier, "review")
        self.assertIn("Tight: 1.55x his average", reasons)
        tier, reasons = ikb.classify(92, 2.1, (5, 5), 34, ["Edey out"])
        self.assertEqual(tier, "review")
        self.assertIn("Edey out tonight", reasons)

    def test_hard_warnings_are_out(self):
        self.assertEqual(ikb.classify(92, 1.3, (5, 5), 32, [])[0], "out")    # one good night beats it
        self.assertIn("Far out: 3.8x his average, where your unders lose", ikb.classify(95, 3.8, (5, 5), 32, [])[1])
        self.assertEqual(ikb.classify(95, 3.8, (5, 5), 32, [])[0], "review")  # his unders past 3.5x lost
        self.assertEqual(ikb.classify(92, 2.1, (5, 5), 15, [])[0], "review")  # bench: no edge
        self.assertEqual(ikb.classify(75, 2.1, (5, 5), 32, [])[0], "out")    # not a lock
        tier, reasons = ikb.classify(92, 2.1, (5, 5), 15, ["Edey out"])     # bench, fresh hole
        self.assertEqual((tier, reasons), ("out", ("Edey out: his minutes could jump",)))

    def test_fit_prefers_his_usual_cushion_and_price(self):
        self.assertGreater(ikb.fit(92, 2.1, (0, 0)), ikb.fit(97, 3.4, (0, 0)))
        self.assertGreater(ikb.fit(92, 2.1, (3, 3)), ikb.fit(92, 2.1, (0, 0)))


class WhatHeToldUsTest(unittest.TestCase):
    """His Fraud Watch list, his record at this line, and what he stopped betting or dropped."""

    def test_the_record_counts_this_line_or_safer_once_a_night(self):
        trae = [("11-04", 6, True), ("11-04", 8, False), ("11-07", 4, False), ("11-07", 6, False),
                ("11-24", 6, True), ("10-24", 12, False), ("10-24", 6, True)]
        # 6+: Nov 4 hit, Nov 7 missed at 6 (closest), Nov 24 hit, Oct 24 hit; the 8+ and 12+ misses don't count
        self.assertEqual(ikb.record_at(trae, 6, "yes"), (4, 3))
        self.assertEqual(ikb.record_at(trae, 4, "yes"), (1, 0))
        # Unders: safer means a higher line
        self.assertEqual(ikb.record_at([("11-01", 20, True), ("11-02", 15, False)], 18, "no"), (1, 1))

    def test_stopped_betting_while_he_kept_playing(self):
        from datetime import date
        randle = [(d, 4, True) for d in ("2026-10-21", "2026-10-24", "2026-10-27", "2026-11-01")] + [("2026-11-04", 4, False)]
        played = ["2026-11-07", "2026-11-11", "2026-11-14", "2026-11-18", "2026-11-23", "2026-11-28"]
        self.assertEqual(ikb.stopped_after(randle, played, date(2026, 11, 30)), "Nov 4")
        self.assertIsNone(ikb.stopped_after(randle, played[:3], date(2026, 11, 30)))   # he was out, not distrusted
        self.assertIsNone(ikb.stopped_after(randle[:3], played, date(2026, 11, 30)))   # never a regular

    def test_red_flags_hold_a_leg_for_review(self):
        self.assertEqual(ikb.red_flags("yes", "Fraud Watch · 6+ in 7 of his last 8", None, None),
                         (("Fraud Watch · 6+ in 7 of his last 8",), True))
        self.assertEqual(ikb.red_flags("no", "Fraud Watch · under 25 in 6 of his last 8", None, None)[1], False)
        self.assertEqual(ikb.red_flags("no", None, "Nov 4", None), (("You stopped betting this after Nov 4",), True))
        self.assertEqual(ikb.red_flags("yes", None, None, "Nov 30"), (("You dropped this Nov 30",), True))
        self.assertEqual(ikb.red_flags("yes", None, None, None), ((), False))

    def test_a_bet_is_the_same_across_nights_and_lines(self):
        self.assertEqual(ikb._bet_key("KXNBAAST-26NOV30WASCHA-WASTYOUNG3-6"), ("KXNBAAST", "WASTYOUNG3", "yes"))
        self.assertEqual(ikb._bet_key("KXNBAAST-26DEC02WASNYK-WASTYOUNG3-8:no"), ("KXNBAAST", "WASTYOUNG3", "no"))


class OddsTest(unittest.TestCase):
    def test_multiplies_the_legs_that_start_on_the_parlay(self):
        legs = [{"tier": "sure", "price": 80}, {"tier": "sure", "price": 50}, {"tier": "review", "price": 10}]
        self.assertEqual(ikb.odds({"legs": legs}), 2.5)  # 0.8 x 0.5 = 0.4: 1 in 2.5
        self.assertEqual(ikb.odds({"legs": [{"tier": "sure", "price": 10}, {"tier": "sure", "price": 15}]}), 67)


class ClassifyYesTest(unittest.TestCase):
    def test_a_line_he_clears_almost_every_game_is_textbook(self):
        self.assertEqual(ikb.classify_yes(price=88, share=0.6, record=(0, 0), cleared=16, games=17),
                         ("sure", ("New to you",)))

    def test_trusted_overs_are_sure_and_past_misses_go_to_review(self):
        self.assertEqual(ikb.classify_yes(88, 0.65, (21, 21), 15, 18)[0], "sure")       # Sengun 6+ REB: 21 for 21
        tier, reasons = ikb.classify_yes(85, 0.6, (36, 23), 15, 18)                     # Cooper Flagg 15+
        self.assertEqual(tier, "review")
        self.assertIn("Missed 13 of 36 before", reasons)

    def test_warnings(self):
        self.assertIn("Close to his average: 0.85x", ikb.classify_yes(88, 0.85, (0, 0), 14, 17)[1])
        self.assertIn("Cleared it in only 9 of 17", ikb.classify_yes(88, 0.6, (0, 0), 9, 17)[1])

    def test_hard_limits_are_out(self):
        self.assertEqual(ikb.classify_yes(80, 1.0, (5, 5), 9, 17)[0], "out")   # at his average
        self.assertEqual(ikb.classify_yes(65, 0.6, (5, 5), 16, 17)[0], "out")  # not a lock
        self.assertEqual(ikb.classify_yes(98, 0.3, (5, 5), 17, 17)[0], "out")  # pays nothing


class ClassifyTightTest(unittest.TestCase):
    STARTER, SEASON, RECENT = 34, (16, 16), (10, 10)

    def test_a_starter_who_always_stays_under_is_sure(self):
        tier, reasons = ikb.classify_tight(87, 1.66, (0, 0), self.STARTER, [], self.SEASON, self.RECENT)
        self.assertEqual((tier, reasons), ("sure", ("Under in 16 of 16",)))

    def test_his_record_rides_along_and_a_past_miss_sends_it_to_review(self):
        self.assertEqual(ikb.classify_tight(87, 1.6, (2, 2), 34, [], (18, 19), (10, 10)),
                         ("sure", ("Under in 18 of 19 · you're 2 for 2",)))
        tier, reasons = ikb.classify_tight(87, 1.6, (3, 2), 34, [], (18, 19), (10, 10))
        self.assertEqual(tier, "review")
        self.assertIn("Missed 1 of 3 before", reasons)

    def test_a_season_or_recent_form_that_goes_over_is_review(self):
        self.assertIn("Went over in 3 of 18", ikb.classify_tight(87, 1.6, (0, 0), 34, [], (15, 18), (10, 10))[1])
        self.assertIn("Under in only 8 of his last 10", ikb.classify_tight(87, 1.6, (0, 0), 34, [], (17, 18), (8, 10))[1])
        self.assertIn("Only 7 games this season", ikb.classify_tight(87, 1.6, (0, 0), 34, [], (7, 7), (7, 7))[1])
        self.assertEqual(ikb.classify_tight(87, 1.6, (0, 0), 34, [], (7, 7), (7, 7))[0], "review")

    def test_price_and_absences_are_warnings(self):
        self.assertEqual(ikb.classify_tight(78, 1.6, (0, 0), 34, [], self.SEASON, self.RECENT)[0], "review")
        tier, reasons = ikb.classify_tight(87, 1.6, (0, 0), 34, ["George out"], self.SEASON, self.RECENT)
        self.assertEqual(tier, "review")
        self.assertIn("George out tonight", reasons)

    def test_hard_limits_are_out(self):
        self.assertEqual(ikb.classify_tight(70, 1.6, (0, 0), 34, [], self.SEASON, self.RECENT)[0], "out")
        self.assertEqual(ikb.classify_tight(87, 1.6, (0, 0), 20, [], self.SEASON, self.RECENT)[0], "out")
        self.assertEqual(ikb.classify_tight(87, 1.6, (0, 0), 26, ["Edey out"], self.SEASON, self.RECENT)[0], "out")

    def test_fit_prefers_the_season_under_rate_then_recent_form(self):
        self.assertGreater(ikb.fit_tight(87, (16, 16), (10, 10)), ikb.fit_tight(87, (17, 19), (10, 10)))
        self.assertGreater(ikb.fit_tight(87, (17, 19), (10, 10)), ikb.fit_tight(87, (17, 19), (8, 10)))

    def test_tight_unders_buy_the_no_side(self):
        self.assertEqual(ikb.SIDE["tight"], "no")
        self.assertIn("tight", ikb.KINDS)
        self.assertEqual(ikb.THEMES["tight"]["name"], "Tight Unders")


class ClusterTest(unittest.TestCase):
    def test_games_group_by_tip_off(self):
        hour = 3600
        games = [{"game": k, "start_ts": t} for k, t in (
            ("E", 8 * hour), ("A", 0), ("B", hour), ("C", 5 * hour), ("D", 5.5 * hour))]
        self.assertEqual([[g["game"] for g in c] for c in recommend.clusters(games)], [["A", "B"], ["C", "D"], ["E"]])


class FinishedTest(unittest.TestCase):
    TODAY = date(2026, 11, 30)

    def card(self, *games):
        return {"games": [{"key": g} for g in games]}

    def test_gone_only_when_every_game_is_final(self):
        card = self.card("26NOV30SASMIL", "26NOV30BOSDAL")
        self.assertFalse(ikb.finished(card, {"26NOV30SASMIL": "post", "26NOV30BOSDAL": "in"}, self.TODAY))  # still bettable live
        self.assertTrue(ikb.finished(card, {"26NOV30SASMIL": "post", "26NOV30BOSDAL": "post"}, self.TODAY))

    def test_old_games_are_over_and_missing_recent_ones_are_not(self):
        self.assertTrue(ikb.finished(self.card("26NOV27ATLBOS"), {}, self.TODAY))   # before ESPN's window
        self.assertFalse(ikb.finished(self.card("26NOV30SASMIL"), {}, self.TODAY))  # ESPN didn't answer: keep it
        self.assertFalse(ikb.finished(self.card("26DEC01SASMIL"), {}, self.TODAY))  # tomorrow

if __name__ == "__main__":
    unittest.main()


class ChoicesTest(unittest.TestCase):
    """Keep/drop decisions live on the server, so phone and laptop share them."""

    def setUp(self):
        import store
        self.store, self.saved = store, store._conn
        store._conn = store.connect(":memory:")
        ikb.save(self.slip("s1", "no", ["26NOV30WASCHA"], created=1))

    @staticmethod
    def slip(slip_id, kind, games, created, tickers=()):
        return {"id": slip_id, "kind": kind, "created": created, "first_tip": None, "stake": 50,
                "legs": [{"ticker": t} for t in tickers],
                "games": [{"key": g, "away": g[7:10], "home": g[10:], "start": None} for g in games]}

    def test_a_rebuild_keeps_his_decisions_and_stake(self):
        ikb.choose({"slip": "s1", "tickers": ["A:no", "B:no"], "keep": False})
        ikb.choose({"slip": "s1", "tickers": ["A:no"], "keep": True})
        ikb.set_stake({"slip": "s1", "stake": 80})
        ikb.save(self.slip("s2", "no", ["26NOV30WASCHA"], created=2, tickers=["A:no", "C:no"]))  # B no longer offered
        rebuilt = ikb.latest()["slips"][0]
        self.assertEqual((rebuilt["id"], rebuilt["choices"], rebuilt["stake"]), ("s2", {"A:no": True}, 80))

    def test_a_saved_slip_comes_back_the_way_readers_see_it(self):
        saved = ikb.save(self.slip("s2", "yes", ["26NOV30BOSDAL"], created=2))
        self.assertEqual((saved["pushed"], saved["choices"], saved["theme"]["name"]), (False, {}, "Lock Overs"))

    def test_a_removed_parlay_leaves_the_feed(self):
        ikb.save(self.slip("s2", "yes", ["26NOV30WASCHA"], created=2))
        ikb.remove({"slip": "s2"})
        self.assertEqual([s["id"] for s in ikb.latest()["slips"]], ["s1"])
        with self.assertRaises(ValueError):
            ikb.remove({"slip": "nope"})

    def test_clear_all_removes_what_the_screen_showed(self):
        ikb.save(self.slip("s2", "yes", ["26NOV30WASCHA"], created=2))
        ikb.remove({"slips": ["s1", "s2"]})
        self.assertEqual(ikb.latest()["slips"], [])
        with self.assertRaises(ValueError):
            ikb.remove({"slips": ["s1", "nope"]})  # all or nothing

    def test_a_slip_for_other_games_starts_fresh(self):
        ikb.choose({"slip": "s1", "tickers": ["A:no"], "keep": False})
        ikb.save(self.slip("s2", "no", ["26NOV30BOSDAL"], created=2, tickers=["A:no"]))
        self.assertEqual(ikb.latest()["slips"][0]["choices"], {})

    def tearDown(self):
        self.store._conn = self.saved

    def test_the_latest_decision_per_leg_wins_whichever_device_made_it(self):
        ikb.choose({"slip": "s1", "tickers": ["A:no", "B:no"], "keep": True})    # Keep all, on the phone
        ikb.choose({"slip": "s1", "tickers": ["B:no"], "keep": False})           # then Drop one, on the laptop
        slip = ikb.latest()["slips"][0]
        self.assertEqual(slip["choices"], {"A:no": True, "B:no": False})

    def test_a_saved_stake_replaces_the_default(self):
        ikb.set_stake({"slip": "s1", "stake": 75})
        self.assertEqual(ikb.latest()["slips"][0]["stake"], 75)

    def test_a_rebuild_replaces_the_same_kind_for_the_same_games(self):
        ikb.save(self.slip("s2", "no", ["26NOV30WASCHA"], created=2))                    # rebuilt: replaces s1
        ikb.save(self.slip("s3", "yes", ["26NOV30WASCHA"], created=3))                   # other kind: its own card
        ikb.save(self.slip("s4", "no", ["26NOV30WASCHA", "26NOV30BOSDAL"], created=4))   # other games: its own card
        self.assertEqual([s["id"] for s in ikb.latest()["slips"]], ["s4", "s3", "s2"])
        self.assertEqual(ikb.latest()["slips"][0]["theme"]["name"], "Lock Unders")

    def test_bad_requests_are_refused(self):
        with self.assertRaises(ValueError):
            ikb.choose({"slip": "nope", "tickers": ["A:no"], "keep": True})
        with self.assertRaises(ValueError):
            ikb.choose({"slip": "s1", "tickers": ["A:no"], "keep": "yes"})
        with self.assertRaises(ValueError):
            ikb.set_stake({"slip": "s1", "stake": 0})
        for stake in ("inf", "nan"):  # parse as floats, would break the phone's JSON decoding
            with self.assertRaises(ValueError):
                ikb.set_stake({"slip": "s1", "stake": stake})
        with self.assertRaises(ValueError):
            ikb.set_stake({"slip": "nope", "stake": 20})
