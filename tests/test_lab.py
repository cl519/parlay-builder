import math
import unittest

from lab import dist, scoring
from lab.backtest import Prediction
from lab.context import Context, History, League
from lab.data import Box, Quote, code_keys, match, parse_ticker
from lab.models import MODELS, Proj, last, season_average, weighted


class DistributionTest(unittest.TestCase):
    def test_poisson_matches_the_textbook(self):
        self.assertAlmostEqual(dist.p_at_least(12, 9.4, 0.0), 0.2374, places=4)
        self.assertEqual(dist.p_at_least(0, 3.0, 0.1), 1.0)
        self.assertEqual(dist.p_at_least(3, 0.0, 0.1), 0.0)

    def test_lumpier_counts_have_fatter_tails(self):
        self.assertGreater(dist.p_at_least(20, 10, 0.2), dist.p_at_least(20, 10, 0.0))

    def test_lumpiness_is_zero_for_steady_players_and_positive_for_streaky_ones(self):
        steady, streaky = dist.Lumpiness(), dist.Lumpiness()
        for v in [5] * 10:
            steady.add("p", "reb", v)
        for v in [0, 10] * 5:
            streaky.add("p", "reb", v)
        self.assertEqual(steady.alpha("reb"), 0.0)
        self.assertGreater(streaky.alpha("reb"), 0.0)
        self.assertEqual(streaky.alpha("ast"), 0.0)  # no data for that stat


class TickerTest(unittest.TestCase):
    def test_ticker_parts(self):
        self.assertEqual(parse_ticker("KXNBAREB-26NOV29LALMEM-MEMCCOWARD23-12"),
                         ("KXNBAREB", "26NOV29LALMEM", "MEM", "CCOWARD", 12))

    def test_name_codes_handle_suffixes_and_accents(self):
        self.assertIn("CCOWARD", code_keys("cedric coward"))
        self.assertIn("MPORTER", code_keys("Michael Porter Jr."))
        self.assertIn("MPORTERJR", code_keys("Michael Porter Jr."))
        self.assertIn("NJOKIC", code_keys("Nikola Jokić"))
        self.assertEqual(code_keys("Nene"), set())

    def test_codes_match_by_team_then_anywhere_then_without_a_position(self):
        codes = {"OKC": {"KWILLIAMS": "a1"}, "*": {"KWILLIAMS": "a1", "JSMITH": "b2"}}
        self.assertEqual(match(codes, "OKC", "KWILLIAMSSF"), "a1")
        self.assertEqual(match(codes, "LAL", "JSMITH"), "b2")  # traded since
        self.assertIsNone(match(codes, "OKC", "NOBODY"))


class ModelsTest(unittest.TestCase):
    def test_averages(self):
        self.assertEqual(season_average([2, 4]), 3)
        self.assertEqual(last(2)([1, 2, 3]), 2.5)
        h = [0] * 10 + [10] * 5
        self.assertGreater(weighted(8)(h), season_average(h))
        self.assertAlmostEqual(weighted(1)([0, 10]), 10 * 1 / 1.5)  # the older game counts half

    def test_history_feeds_every_baseline(self):
        ctx = self.memphis(rebounds=(4, 6, 8, 10, 12))
        self.assertEqual(ctx.player("coward").games, 5)
        self.assertEqual(MODELS["base-season"](ctx, "coward", "reb"), 8)
        self.assertEqual(MODELS["base-last5"](ctx, "coward", "reb"), 8)

    def test_proj_is_minutes_times_rate_and_inherits_a_missing_big_mans_minutes(self):
        plain = Proj(minutes_half_life=1e9, rate_half_life=1e9, prior_games=0, usage_boost=0, minutes_share=0)
        ctx = self.memphis(rebounds=(8, 8, 8, 8, 8))
        self.assertAlmostEqual(plain(ctx, "coward", "reb"), 30 * (8 / 30))
        # Edey (C, 20 min) sits tonight; Coward (F) and Stewart (C) are available: with
        # position-only sharing, Stewart (the only other C) gets Edey's minutes, Coward none
        sharing = Proj(minutes_half_life=1e9, rate_half_life=1e9, prior_games=0, usage_boost=0, minutes_share=1.0)
        tonight = ctx._replace(missing=("edey",), available=("coward", "stewart"))
        self.assertAlmostEqual(sharing.minutes(tonight, "stewart"), 18 + 20)
        self.assertAlmostEqual(sharing.minutes(tonight, "coward"), 30)

    @staticmethod
    def memphis(rebounds):
        history, league = History(), League()
        positions = {"coward": "F", "edey": "C", "stewart": "C"}
        for i, reb in enumerate(rebounds):
            game = f"26NOV0{i + 1}LALMEM"
            boxes = {"coward": Box("2026-11-01", "MEM", 30, 10, reb, 2, 1),
                     "edey": Box("2026-11-01", "MEM", 20, 12, 9, 1, 0),
                     "stewart": Box("2026-11-01", "MEM", 18, 8, 5, 1, 1)}
            history.add(game, boxes)
            for player, box in boxes.items():
                league.add(positions[player], box)
        return Context(history, league, positions, missing=(), available=("coward", "edey", "stewart"))


class ScoringTest(unittest.TestCase):
    QUOTE = Quote(50, 52)

    def predictions(self, model_p):
        out = []
        for night in ("26NOV01", "26NOV02"):
            out += [Prediction(night, "market", 0.5, 1, self.QUOTE), Prediction(night, "m", model_p, 1, self.QUOTE)]
        return out

    def test_log_loss_and_the_market_comparison(self):
        s = scoring.score(self.predictions(0.9))
        self.assertAlmostEqual(s["market"].log_loss, math.log(2))
        self.assertAlmostEqual(s["m"].log_loss, -math.log(0.9))
        self.assertAlmostEqual(s["m"].vs_market, -math.log(0.9) - math.log(2))
        low, high = s["m"].interval
        self.assertLessEqual(low, s["m"].vs_market + 1e-12)
        self.assertGreaterEqual(high, s["m"].vs_market - 1e-12)

    def test_simulated_bets_pay_the_fee(self):
        s = scoring.score(self.predictions(0.9))["m"]
        fee = 0.07 * 0.52 * 0.48
        self.assertEqual(s.bets, 2)
        self.assertAlmostEqual(s.profit, 2 * (1 - 0.52 - fee))
        self.assertAlmostEqual(s.roi, s.profit / (2 * (0.52 + fee)))

    def test_no_bet_without_enough_edge(self):
        self.assertIsNone(scoring.simulated_bet(0.54, 1, self.QUOTE))
        self.assertIsNotNone(scoring.simulated_bet(0.40, 0, self.QUOTE))  # NO at 50 cents looks cheap

    def test_a_sure_thing_miss_costs_a_lot_but_not_infinity(self):
        self.assertAlmostEqual(scoring.log_loss(1.0, 0), -math.log(scoring.CLIP))


if __name__ == "__main__":
    unittest.main()
