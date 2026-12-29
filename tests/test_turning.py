"""Unit tests for turning undead in both editions.

Run: python3 -m unittest tests.test_turning
"""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import build_1e_db, build_phb_ref, char_pdf, lookup, turning


class TurningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_1e, db_2e = Path(tmp.name) / "1e.db", Path(tmp.name) / "2e.db"
        with mock.patch.object(build_1e_db, "DB", db_1e), \
                contextlib.redirect_stdout(io.StringIO()):
            build_1e_db.main()
        conn = sqlite3.connect(db_2e)
        conn.execute("CREATE TABLE turning_undead (sort_order, undead_type, min_hd, "
                     "max_hd, results, aliases)")
        for order, name, lo, hi, aliases, results in build_phb_ref.TURNING_TABLE:
            conn.execute("INSERT INTO turning_undead VALUES (?,?,?,?,?,?)",
                         (order, name, lo, hi, json.dumps(results), json.dumps(aliases)))
        conn.commit()
        conn.close()
        self.ruleset = "1e"
        for obj, name, value in ((turning, "_1E_DB", db_1e), (turning, "_2E_DB", db_2e),
                                 (lookup._c, "ruleset", lambda *a: self.ruleset)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        tools = {}
        fake = mock.Mock()
        fake.tool = lambda *a, **k: lambda fn: tools.setdefault(fn.__name__, fn)
        lookup.register(fake)
        self.turn = tools["turning_undead"]

    def cell(self, *args, **kwargs):
        return self.turn(*args, **kwargs)["result"]

    def test_1e_table_is_complete(self):
        rows = turning.load_rows("1e")
        self.assertEqual(len(rows), 13)
        for r in rows:
            self.assertEqual(len(r["results"]), 10, r["undead_type"])

    def test_editions_differ_at_4th_level(self):
        self.assertEqual(self.cell(4, "ghoul"), "4")
        self.ruleset = "2e"
        self.assertEqual(self.cell(4, "ghoul"), "7")

    def test_1e_level_columns(self):
        self.assertEqual([self.cell(n, "vampire") for n in (5, 6, 8, 9, 13, 14, 20)],
                         ["\u2014", "20", "13", "10", "10", "4", "4"])

    def test_1e_numbers_affected(self):
        number = lambda *a: self.turn(*a)["number_affected"]
        self.assertEqual(number(1, "skeleton"), "1d12")
        self.assertEqual(number(8, "skeleton"), "1d6+6")
        self.assertEqual(number(8, "special"), "1d2")
        self.assertIsNone(number(1, "lich"))

    def test_1e_cell_meanings(self):
        roll, auto, destroy = (self.turn(n, "skeleton") for n in (1, 4, 6))
        self.assertEqual((roll["needs_roll"], roll["target"]), (True, 10))
        self.assertEqual((auto["needs_roll"], auto["destroys"]), (False, False))
        self.assertTrue(destroy["destroys"])

    def test_paladin_turns_two_levels_lower(self):
        self.assertEqual(self.cell(3, "skeleton", role="paladin"), "10")
        self.assertIn("error", self.turn(2, "skeleton", role="paladin"))

    def test_names(self):
        for name, want in (("Skeletons", "Skeleton"), ("specter", "Spectre"),
                           ("mummies", "Mummy"), ("night hag", "Special")):
            self.assertEqual(self.turn(9, name)["undead"], want)

    def test_1e_has_no_hit_dice_lookup(self):
        self.assertIn("Ghoul", self.turn(3, hd=2)["available"])
        self.ruleset = "2e"
        self.assertEqual(self.cell(3, hd=2), "10")

    def test_missing_1e_table_is_an_error_not_2e(self):
        with mock.patch.object(turning, "_1E_DB", Path("/nonexistent")):
            self.assertIn("build_1e_db.py", self.turn(1, "ghoul")["error"])

    def test_pdf_sheet_uses_the_same_cells(self):
        for self.ruleset in ("1e", "2e"):
            for level in range(1, 16):
                for role in ("priest", "paladin"):
                    sheet = char_pdf._turning_results(level, role)
                    want = self.turn(level, "ghast", role=role).get("result")
                    self.assertEqual(sheet.get("ghast"), want, (level, role))


if __name__ == "__main__":
    unittest.main()
