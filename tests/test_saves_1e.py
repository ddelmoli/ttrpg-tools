"""Unit tests for 1e saving throws against the DMG matrix (p. 79).

Run: python3 -m unittest tests.test_saves_1e
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import build_1e_db as b
from tools import dice

# DMG column order: paralysis/poison/death, petrify/polymorph, rod/staff/wand,
# breath, spell. One row per printed level band.
DMG = {
    "cleric": {1: "10 13 14 16 15", 4: "9 12 13 15 14", 7: "7 10 11 13 12",
               10: "6 9 10 12 11", 13: "5 8 9 11 10", 16: "4 7 8 10 9",
               19: "2 5 6 8 7"},
    "fighter": {0: "16 17 18 20 19", 1: "14 15 16 17 17", 3: "13 14 15 16 16",
                5: "11 12 13 13 14", 7: "10 11 12 12 13", 9: "8 9 10 9 11",
                11: "7 8 9 8 10", 13: "5 6 7 5 8", 15: "4 5 6 4 7",
                17: "3 4 5 4 6"},
    "magic-user": {1: "14 13 11 15 12", 6: "13 11 9 13 10", 11: "11 9 7 11 8",
                   16: "10 7 5 9 6", 21: "8 5 3 7 4"},
    "thief": {1: "13 12 14 16 15", 5: "12 11 12 15 13", 9: "11 10 10 14 11",
              13: "10 9 8 13 9", 17: "9 8 6 12 7", 21: "8 7 4 11 5"},
}


def _needed(group, level):
    ppd, rsw, petr, breath, spell = b._band(b.SAVES, group, level)[2:]
    return [ppd, petr, rsw, breath, spell]


class SaveTableTests(unittest.TestCase):
    def test_every_level_matches_the_dmg(self):
        for group, bands in DMG.items():
            for level in range(min(bands), 31):
                band = max(start for start in bands if start <= level)
                self.assertEqual(_needed(group, level),
                                 [int(n) for n in bands[band].split()], (group, level))

    def test_paladins_need_two_less_than_fighters(self):
        self.assertEqual(b.CLASS_GROUPS["paladin"], ("paladin", "fighter"))
        for level in range(1, 31):
            self.assertEqual(_needed("paladin", level),
                             [n - 2 for n in _needed("fighter", level)], level)

    def test_rangers_get_no_paladin_bonus(self):
        self.assertEqual(b.CLASS_GROUPS["ranger"], ("fighter", "fighter"))


class NaturalOneTests(unittest.TestCase):
    def save(self, ruleset, roll):
        tools = {}
        fake = mock.Mock()
        fake.tool = lambda *a, **k: lambda fn: tools.setdefault(fn.__name__, fn)
        dice.register(fake)
        char = {"label": "Tess", "saves": [1, 1, 1, 1, 1]}
        with mock.patch.multiple(
            dice._c, load_campaign=lambda: {"ruleset": ruleset},
            char_key_for=lambda cfg, name: ("tess", char),
        ), mock.patch.object(dice.random, "randint", lambda a, z: roll):
            return tools["saving_throw"]("tess", "poison")["success"]

    def test_one_always_fails_in_1e(self):
        self.assertFalse(self.save("1e", 1))
        self.assertTrue(self.save("1e", 2))

    def test_2e_is_unchanged(self):
        self.assertTrue(self.save("2e", 1))


if __name__ == "__main__":
    unittest.main()
