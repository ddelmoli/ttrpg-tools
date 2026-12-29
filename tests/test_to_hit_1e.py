"""Unit tests for 1e to-hit against the DMG attack matrices (pp. 74-75).

Run: python3 -m unittest tests.test_to_hit_1e
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import _campaign
from tools import build_1e_db as b


class ClassToHitTests(unittest.TestCase):
    # group: {level: printed score to hit AC 10}. THAC0 = that score + 10.
    AC10 = {
        "cleric": {1: 10, 4: 8, 7: 6, 10: 4, 13: 2, 16: 0, 19: -1, 25: -1},
        "magic-user": {1: 11, 5: 11, 6: 9, 10: 9, 11: 6, 15: 6, 16: 3, 20: 3, 21: 1},
        "thief": {1: 11, 4: 11, 5: 9, 8: 9, 9: 6, 12: 6, 13: 4, 16: 4, 17: 2, 21: 0},
        # First level of each printed pair; the second is one better (optional rule).
        "fighter": {1: 10, 3: 8, 5: 6, 7: 4, 9: 2, 11: 0, 13: -2, 15: -4, 17: -6, 30: -6},
    }

    def test_matches_dmg(self):
        for group, scores in self.AC10.items():
            for level, score in scores.items():
                self.assertEqual(b._band(b.ATTACK, group, level)[2], score + 10,
                                 (group, level))

    def test_fighters_improve_every_level_to_17(self):
        got = [b._band(b.ATTACK, "fighter", n)[2] for n in range(1, 19)]
        self.assertEqual(got, list(range(20, 3, -1)) + [4])


class MonsterToHitTests(unittest.TestCase):
    def check(self, cases):
        for hd, want in cases.items():
            self.assertEqual(_campaign.thac0_1e_monster(hd), want, hd)

    def test_dmg_columns(self):
        self.check({"1-1": 20, "1": 19, "1+1": 18, "1+3": 18, "2": 16, "3+3": 16,
                    "4": 15, "5+2": 15, "6": 13, "7+3": 13, "8": 12, "9+1": 12,
                    "10": 10, "11": 10, "12": 9, "13": 9, "14": 8, "15+3": 8,
                    "16": 7, "40": 7, 0.5: 21, 1: 19, 4: 15})

    def test_plus_above_three_is_another_die(self):
        self.check({"3+4": 15, "5+5": 13, "6+6": 13, "7+7": 12, "1+4": 16})

    def test_less_than_one_die(self):
        self.check({"1-4 hp": 21, "(1-4 hit points)": 21, "1d4 hp": 21, "1 hp": 21,
                    "\u00bd": 21, "\u00bc (2 hit points)": 21, "1/2": 21, "1\u20442": 21})

    def test_messy_entries(self):
        self.check({"3 + 3": 16, "3-8": 16, "2 to 8": 16, "12 (60 hp)": 9, "8+": 12,
                    "14 (70&nbsp;hp)": 8, "16 + 2-7 hit points": 7, "160hp": 7,
                    "9 (base)": 12, "8/10": 12, "1-1 (1-2 hps)": 20})

    def test_unparseable(self):
        self.check({None: None, "Varies": None, "As in life": None, "": None})


if __name__ == "__main__":
    unittest.main()
