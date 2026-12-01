import unittest

import boxscores


def game(date, opp, at, team=None):
    return {"date": date, "team": team, "opp": opp, "at": at, "result": "W", "MIN": 30, "PTS": 20, "REB": 5,
            "AST": 3, "3PM": 2, "3PA": 5, "FGA": 15, "STL": 1, "BLK": 0}


class RowsTest(unittest.TestCase):
    def test_game_key_and_date_are_eastern(self):
        # 00:30 UTC on Nov 30 is 7:30 PM Eastern on Nov 29
        r = boxscores.rows("MEM", "1", "cedric coward", {"games": [game("2026-11-30T00:30Z", "LAL", False)]})[0]
        self.assertEqual((r[2], r[3], r[4], r[6]), ("MEM", "2026-11-29", "26NOV29LALMEM", 1))

    def test_a_traded_players_old_games_keep_his_old_team(self):
        r = boxscores.rows("MIL", "2", "kyle kuzma", {"games": [game("2026-10-28T23:00Z", "NY", True, team="WSH")]})[0]
        self.assertEqual((r[2], r[4], r[5]), ("WAS", "26OCT28WASNYK", "NYK"))

    def test_skips_last_season(self):
        self.assertEqual(boxscores.rows("MEM", "1", "x", {"games": [game("2026-04-10T23:00Z", "LAL", False)]}), [])


if __name__ == "__main__":
    unittest.main()
