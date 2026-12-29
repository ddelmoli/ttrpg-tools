"""Unit tests for XP tables and level-up prompts.

Run: python3 -m unittest tests.test_xp
"""

from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dashboard
from tools import build_1e_db, party, xp


class XpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_1e, db_2e = Path(tmp.name) / "1e.db", Path(tmp.name) / "2e.db"
        with mock.patch.object(build_1e_db, "DB", db_1e), \
                contextlib.redirect_stdout(io.StringIO()):
            build_1e_db.main()
        conn = sqlite3.connect(db_2e)
        conn.executescript("""
            CREATE TABLE classes (id INTEGER, name TEXT);
            CREATE TABLE class_levels (class_id INT, level INT, xp_required INT);
            INSERT INTO classes VALUES (1, 'Fighter'), (2, 'Druid'), (3, 'Thief');
            INSERT INTO class_levels VALUES (1, 1, 0), (1, 2, 7), (1, 3, 70),
                (2, 1, 0), (2, 2, 10), (2, 3, 0), (3, 1, 0), (3, 2, 9);
        """)
        conn.commit()
        conn.close()
        self.ruleset = "1e"
        for obj, name, value in (
            (xp, "_1E_DB", db_1e), (xp, "_2E_DB", db_2e), (xp, "_class_xp_cache", {}),
            (xp._c, "ruleset", lambda *a: self.ruleset),
            (xp._hb, "homebrew_xp_table", lambda name: []),
        ):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def hint(self, cls, level, total):
        return xp.level_up_hint({"label": "Tess", "cls": cls, "level": level}, total)

    def test_table_follows_the_edition(self):
        table = xp.class_xp_table
        self.assertEqual(table("Assassin")[:3], [0, 1500, 3000])
        self.assertEqual(table("Mage"), table("Magic-User"))
        self.assertEqual(table("Bard"), [])  # not a 1e table class: no 2e totals
        self.assertEqual(table("Fighter")[4], 18000)
        # Same process, now a 2e campaign: the cache must not leak 1e totals.
        self.ruleset = "2e"
        self.assertEqual(table("Fighter"), [0, 7, 70])
        self.assertEqual(table("Assassin"), [0, 9])  # 2e kit uses its base class

    def test_dashboard_uses_the_same_table(self):
        self.assertIs(dashboard._class_xp_table, xp.class_xp_table)

    def test_every_1e_level_is_announced(self):
        for cls in build_1e_db._XP:
            table = xp.class_xp_table(cls)
            for level in range(1, len(table)):
                need = table[level]
                self.assertEqual(self.hint(cls, level, need - 1), "", (cls, level))
                self.assertIn(f"level {level + 1} ", self.hint(cls, level, need))

    def test_repeats_until_recorded_then_stops(self):
        self.assertTrue(self.hint("Thief", 1, 1300))
        self.assertTrue(self.hint("Thief", 1, 1400))
        self.assertEqual(self.hint("Thief", 2, 1400), "")

    def test_several_levels_at_once(self):
        text = self.hint("Thief", 1, 5000)
        self.assertIn("level 2 ", text)
        self.assertIn("also covers level 4", text)

    def test_level_above_xp_is_not_prompted(self):
        self.assertEqual(self.hint("Cleric", 6, 100), "")

    def test_top_of_table_and_unknown_class(self):
        self.assertEqual(self.hint("Druid", 14, 9_999_999), "")
        self.assertEqual(self.hint("Bard", 1, 9_999_999), "")

    def test_zero_padding_in_2e_is_ignored(self):
        self.ruleset = "2e"
        self.assertEqual(self.hint("Druid", 2, 500), "")

    def test_multiclass_splits_xp(self):
        self.assertEqual(self.hint("Fighter/Thief", 1, 2499), "")
        text = self.hint("Fighter/Thief", 1, 2500)
        self.assertIn("Thief", text)
        self.assertNotIn("Fighter", text)

    def test_award_xp_reports_high_levels(self):
        tools = {}
        fake = mock.Mock()
        fake.tool = lambda *a, **k: lambda fn: tools.setdefault(fn.__name__, fn)
        party.register(fake)
        char = {"label": "Tess", "cls": "Fighter", "level": 6}
        state = {"characters": {"tess": {"xp": 69_000}}}
        with mock.patch.multiple(
            party._c, load_campaign=lambda: {"characters": {"tess": char}},
            load_state=lambda cfg: state, save_state=lambda cfg, s: None,
            char_key_for=lambda cfg, name: ("tess", char),
        ):
            result = tools["award_xp"]("tess", 1000)
        self.assertEqual(result["xp_total"], 70_000)
        self.assertIn("level 7", result["level_up_hint"])


if __name__ == "__main__":
    unittest.main()
