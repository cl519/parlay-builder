import unittest

from absences import ABSORB, Absence, labels, lifts, notes, streak


def out(player, team="HOU", position="C", minutes=14.0, streak=2, injury="Knee", usual=None):
    return Absence(player, team, position, minutes, streak, injury, usual)


class StreakTest(unittest.TestCase):
    def test_counts_games_since_his_last_one_plus_tonight(self):
        games = ["g1", "g2", "g3", "g4", "g5"]
        self.assertEqual(streak(games, {"g1", "g2", "g3", "g4", "g5"}), 1)  # played last game: tonight is the 1st
        self.assertEqual(streak(games, {"g1", "g2", "g3", "g4"}), 2)        # Steven Adams tomorrow
        self.assertEqual(streak(games, set()), 6)                           # hasn't played all season


class AbsenceTest(unittest.TestCase):
    def test_detail_reads_like_a_sentence(self):
        self.assertEqual(out("Steven Adams", minutes=13.4).detail(), "Steven Adams (C, 13 min) · knee · 2nd straight game out")
        self.assertEqual(out("Ben Simmons", position="", minutes=0, streak=21).detail(), "Ben Simmons · knee · out all season")
        self.assertEqual(out("X Y", streak=11).detail().split(" · ")[-1], "11th straight game out")

    def test_only_recent_absences_of_rotation_players_matter(self):
        self.assertTrue(out("A", minutes=14, streak=2).matters)
        self.assertFalse(out("A", minutes=5, streak=2).matters)    # barely plays
        self.assertFalse(out("A", minutes=30, streak=12).matters)  # long gone: averages have caught up


class NotesTest(unittest.TestCase):
    TEAMMATES = {"HOU": ["Alperen Sengun", "Fred VanVleet", "Jabari Smith Jr."]}
    POSITIONS = {"Alperen Sengun": "C", "Fred VanVleet": "G", "Jabari Smith Jr.": "F"}

    def test_a_missing_center_touches_the_other_centers(self):
        touched = notes([out("Steven Adams")], self.TEAMMATES, self.POSITIONS)
        self.assertEqual(list(touched), ["Alperen Sengun"])

    def test_nobody_at_his_position_means_no_notes(self):
        self.assertEqual(notes([out("Somebody", position="F")], {"HOU": ["Fred VanVleet"]}, self.POSITIONS), {})

    def test_long_absences_leave_no_notes(self):
        self.assertEqual(notes([out("Steven Adams", streak=20)], self.TEAMMATES, self.POSITIONS), {})

    def test_labels_use_full_names_only_when_last_names_collide(self):
        absences = [out("Jaylin Williams", team="OKC"), out("Jalen Williams", team="OKC"), out("Aday Mara", team="OKC")]
        self.assertEqual(labels(absences), {"Jaylin Williams": "Jaylin Williams", "Jalen Williams": "Jalen Williams",
                                            "Aday Mara": "Mara"})

    def test_suffixes_stay_with_the_last_name(self):
        absences = [out("Jaime Jaquez Jr.", team="MIL"), out("Trey Murphy III", team="NOP"), out("Myles Turner", team="MIL")]
        self.assertEqual(labels(absences), {"Jaime Jaquez Jr.": "Jaquez Jr.", "Trey Murphy III": "Murphy III",
                                            "Myles Turner": "Turner"})


class LiftsTest(unittest.TestCase):
    # Bucks tonight: who's expected to play, with season averages
    PLAYERS = {"MIL": {"kyle kuzma": {"REB": 5.0, "PTS": 15.0}, "bobby portis": {"REB": 7.0, "PTS": 12.0},
                       "ryan rollins": {"REB": 3.0, "PTS": 13.0}}}

    def turner(self, **kw):
        return out("Myles Turner", team="MIL", minutes=28, usual={"REB": 6.0, "PTS": 14.0}, **kw)

    def test_his_production_goes_to_teammates_by_what_they_produce(self):
        lifted = lifts([self.turner()], self.PLAYERS)
        # 6 rebounds go missing; Kuzma grabs 5 of the 15 the others usually do
        self.assertAlmostEqual(lifted["kyle kuzma"]["REB"], ABSORB["REB"] * 6.0 * 5 / 15)
        self.assertAlmostEqual(lifted["bobby portis"]["REB"], ABSORB["REB"] * 6.0 * 7 / 15)

    def test_never_hands_out_more_than_the_absorbed_share_of_what_went_missing(self):
        jaquez = out("Jaime Jaquez Jr.", team="MIL", position="F", minutes=26, usual={"REB": 4.0, "PTS": 11.0})
        lifted = lifts([self.turner(), jaquez], self.PLAYERS)
        handed_out = sum(p["REB"] for p in lifted.values())
        self.assertAlmostEqual(handed_out, ABSORB["REB"] * (6.0 + 4.0))  # however their minutes overlap

    def test_long_or_small_absences_lift_nobody(self):
        self.assertEqual(lifts([self.turner(streak=20)], self.PLAYERS), {})
        self.assertEqual(lifts([out("Myles Turner", team="MIL", minutes=5, usual={"REB": 6.0})], self.PLAYERS), {})

    def test_only_his_own_team_moves(self):
        self.assertNotIn("victor wembanyama", lifts([self.turner()], {**self.PLAYERS, "SAS": {"victor wembanyama": {"REB": 11.0}}}))


if __name__ == "__main__":
    unittest.main()
