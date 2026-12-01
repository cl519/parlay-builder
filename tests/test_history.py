import unittest
from datetime import datetime

import history


class HitRatesTest(unittest.TestCase):
    def tearDown(self):
        history._data = None

    def test_not_ready_before_the_first_sync(self):
        history._data = None
        self.assertEqual(history.hit_rates(), {"ready": False, "rates": {}})

    def test_not_ready_while_the_first_sync_runs(self):
        history._data = history._empty()  # loaded from a fresh install: nothing synced yet
        self.assertEqual(history.hit_rates(), {"ready": False, "rates": {}})

    def test_counts_nights_and_skips_games_he_missed(self):
        history._data = {**history._empty(), "since": 1_764_000_000, "legs": {
            "KXNBAPTS-26OCT28GSWMEM-GSWBPODZIEMSKI2-10": ["Brandin Podziemski", "PTS", 10, "2026-10-28", False],
            "KXNBAPTS-26OCT26GSWLAL-GSWBPODZIEMSKI2-10": ["Brandin Podziemski", "PTS", 10, "2026-10-26", True],
            "KXNBAPTS-26OCT24GSWPHX-GSWBPODZIEMSKI2-10": ["Brandin Podziemski", "PTS", 10, "2026-10-24", True],
            "KXNBAPTS-26OCT22GSWDEN-GSWBPODZIEMSKI2-10": None,  # didn't play
        }}
        self.assertEqual(history.hit_rates()["rates"], {"Brandin Podziemski|PTS|10": [2, 3]})

    def test_only_this_seasons_player_props(self):
        self.assertTrue(history._is_prop("KXNBAPTS-26OCT28GSWMEM-GSWBPODZIEMSKI2-10"))
        self.assertFalse(history._is_prop("KXNBAGAME-26OCT28GSWMEM-GSW"))        # moneyline
        self.assertFalse(history._is_prop("KXNBASPREAD-26OCT28GSWMEM-GSW5"))     # spread
        self.assertFalse(history._is_prop("KXNBAPTS-26APR20GSWMEM-GSWSCURRY30-25"))  # last season



class DueTest(unittest.TestCase):
    def test_on_start_then_once_after_the_nights_games(self):
        at = lambda h, m=0, day=30: datetime(2026, 11, day, h, m)
        self.assertTrue(history.due(at(9), None))                 # never synced: right away
        self.assertTrue(history.due(at(9), at(23, 5, day=29)))    # yesterday's: once today on start
        self.assertFalse(history.due(at(15), at(9)))              # synced this morning: wait for tonight
        self.assertTrue(history.due(at(23, 10), at(9)))           # tonight's games have settled
        self.assertFalse(history.due(at(23, 30), at(23, 10)))     # already done tonight


if __name__ == "__main__":
    unittest.main()
