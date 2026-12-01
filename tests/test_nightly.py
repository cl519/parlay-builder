import unittest
from datetime import datetime

from nightly import due


class DueTest(unittest.TestCase):
    def test_runs_once_after_its_time(self):
        self.assertFalse(due(datetime(2026, 11, 30, 22, 56), None))         # not yet
        self.assertTrue(due(datetime(2026, 11, 30, 22, 57), None))          # on time
        self.assertTrue(due(datetime(2026, 11, 30, 23, 40), "2026-11-29"))  # server was down at 10:57: catch up
        self.assertFalse(due(datetime(2026, 11, 30, 23, 40), "2026-11-30")) # already ran tonight
        self.assertFalse(due(datetime(2026, 12, 1, 9, 0), "2026-11-30"))    # next morning: wait for tonight


if __name__ == "__main__":
    unittest.main()
