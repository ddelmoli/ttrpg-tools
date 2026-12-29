"""Unit tests for 1e level changes made through set_pc_stats.

Run: python3 -m unittest tests.test_level_change
"""

from __future__ import annotations

import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import _campaign
from tools import build_1e_db, world


def _saves(*values):
    return _campaign.normalize_saves(list(values))


# A halfling thief whose rod/staff/wand and spell saves include a +4 bonus.
THIEF = {
    "label": "Tess", "cls": "Thief", "race": "halfling", "level": 1,
    "hp_max": 6, "thac0": 21, "saves": _saves(13, 10, 12, 16, 11),
    "skills": {"Pick Pockets": 45, "Open Locks": 45, "Find/Remove Traps": 30,
               "Move Silently": 35, "Hide in Shadows": 35, "Detect Noise": 15,
               "Climb Walls": 70, "Read Languages": 0},
    "attacks": [{"name": "Sling", "thac0": 19}, {"name": "Dagger", "thac0": 21}],
}


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn
        return deco


class LevelChangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "1e.db"
        with mock.patch.object(build_1e_db, "DB", db), \
                contextlib.redirect_stdout(io.StringIO()):
            build_1e_db.main()
        self.cfg = {"ruleset": "1e", "characters": {}}
        for name, value in (
            ("_1E_DB", db),
            ("load_campaign", lambda *a: self.cfg),
            ("save_campaign", lambda cfg: None),
            ("write_character_sheet", lambda *a: None),
        ):
            p = mock.patch.object(_campaign, name, value)
            p.start()
            self.addCleanup(p.stop)
        mcp = _FakeMCP()
        world.register(mcp)
        self.set_pc_stats = mcp.tools["set_pc_stats"]

    def add(self, **overrides):
        self.cfg["characters"]["pc"] = char = {**copy.deepcopy(THIEF), **overrides}
        return char

    def reminders(self, result):
        return " | ".join(result["level_change"]["reminders"])

    def test_thief_skills_rise_by_the_table_difference(self):
        char = self.add()
        self.set_pc_stats("pc", level=2)
        self.assertEqual(char["skills"], {
            "Pick Pockets": 50, "Open Locks": 49, "Find/Remove Traps": 35,
            "Move Silently": 41, "Hide in Shadows": 40, "Detect Noise": 15,
            "Climb Walls": 71, "Read Languages": 0})

    def test_racial_save_bonus_and_weapon_bonus_survive(self):
        char = self.add()
        self.set_pc_stats("pc", level=5)
        # Table thief 5-8 is 12/12/11/15/13; RSW and spell keep their +4.
        self.assertEqual([s["value"] for s in char["saves"]], [12, 8, 11, 15, 9])
        self.assertEqual(char["thac0"], 19)
        self.assertEqual([a["thac0"] for a in char["attacks"]], [17, 19])

    def test_read_languages_starts_at_4th_with_racial_penalty(self):
        char = self.add()
        self.set_pc_stats("pc", level=4)
        self.assertEqual(char["skills"]["Read Languages"], 15)

    def test_level_by_level_matches_one_jump_and_drain_reverses_it(self):
        start = copy.deepcopy(self.add())
        for level in range(2, 13):
            self.set_pc_stats("pc", level=level)
        stepped = self.cfg["characters"]["pc"]
        jumped = self.add()
        self.set_pc_stats("pc", level=12)
        self.assertEqual(stepped, jumped)
        self.set_pc_stats("pc", level=1)
        self.assertEqual(jumped, start)

    def test_explicit_values_win(self):
        char = self.add()
        self.set_pc_stats("pc", level=5, thac0=15, skills={"Climb Walls": 1},
                          saves=[1, 1, 1, 1, 1])
        self.assertEqual((char["thac0"], char["skills"]), (15, {"Climb Walls": 1}))
        self.assertEqual({s["value"] for s in char["saves"]}, {1})

    def test_same_level_again_changes_nothing(self):
        char = self.add()
        self.set_pc_stats("pc", level=2)
        before = copy.deepcopy(char)
        self.assertNotIn("level_change", self.set_pc_stats("pc", level=2))
        self.assertEqual(char, before)

    def test_2e_campaign_is_untouched(self):
        self.cfg["ruleset"] = "2e"
        char = self.add()
        self.assertNotIn("level_change", self.set_pc_stats("pc", level=5))
        self.assertEqual(char, {**THIEF, "level": 5})

    def test_assassin_uses_thief_skills_two_levels_lower(self):
        char = self.add(cls="Assassin", level=3, race="human")
        self.set_pc_stats("pc", level=4)
        self.assertEqual(char["skills"]["Pick Pockets"], 50)  # thief 1 -> 2

    def test_unknown_skill_is_reported_not_changed(self):
        char = self.add(skills={"Juggling": 40})
        r = self.set_pc_stats("pc", level=2)
        self.assertEqual(char["skills"], {"Juggling": 40})
        self.assertIn("Juggling", self.reminders(r))

    def test_reminders_for_what_stays_manual(self):
        char = self.add(cls="Cleric", skills={}, level=2, spell_slots={"1": 4})
        text = self.reminders(self.set_pc_stats("pc", level=3))
        self.assertIn("Hit points", text)
        self.assertIn("Spell slots", text)
        self.assertIn("Wisdom", text)
        self.assertEqual(char["spell_slots"], {"1": 4})
        self.add(cls="Fighter", skills={}, level=6)
        self.assertIn("1/1 -> 3/2", self.reminders(self.set_pc_stats("pc", level=7)))

    def test_unsupported_class_is_reported(self):
        char = self.add(cls="Fighter/Thief")
        text = self.reminders(self.set_pc_stats("pc", level=2))
        for word in ("THAC0", "Saves", "Skills"):
            self.assertIn(word + " not updated", text)
        self.assertEqual(char["skills"], THIEF["skills"])

    def test_class_change_is_left_to_the_dm(self):
        char = self.add()
        r = self.set_pc_stats("pc", cls="Fighter", level=2)
        self.assertEqual(r["level_change"]["changed"], {})
        self.assertEqual(char["thac0"], 21)

    def test_plain_list_saves_are_accepted(self):
        char = self.add(saves=[13, 14, 12, 16, 15])
        self.set_pc_stats("pc", level=5)
        self.assertEqual([s["value"] for s in char["saves"]], [12, 12, 11, 15, 13])


if __name__ == "__main__":
    unittest.main()
