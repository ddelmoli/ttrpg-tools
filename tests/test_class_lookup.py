"""Unit tests for edition handling in class_lookup and the dashboard XP table.

Run: python3 -m unittest tests.test_class_lookup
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
from tools import build_1e_db, lookup


class _FakeMCP:
    """Collects the functions register() decorates with @mcp.tool()."""

    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn
        return deco


def _build_2e(path: Path):
    """A tiny 2e.db whose numbers cannot be mistaken for 1e ones."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE classes (id INTEGER PRIMARY KEY, name TEXT, description TEXT,
            hit_die TEXT, prime_requisite TEXT, special_abilities TEXT);
        CREATE TABLE class_levels (id INTEGER PRIMARY KEY, class_id INT, level INT,
            xp_required INT, hit_dice TEXT, attacks TEXT, thac0 INT,
            save_paralysis INT, save_rsw INT, save_petrify INT, save_breath INT,
            save_spell INT, spell_slots TEXT, turn_undead TEXT);
        INSERT INTO classes VALUES (1, 'Bard', '', 'd6', '[]', '[]');
        INSERT INTO classes VALUES (2, 'Fighter', '', 'd10', '[]', '[]');
        INSERT INTO class_levels VALUES
            (1, 2, 1, 0, '1', '1', 99, 99, 99, 99, 99, 99, NULL, NULL);
        INSERT INTO class_levels VALUES
            (2, 1, 1, 0, '1', '1', 99, 99, 99, 99, 99, 99, NULL, NULL);
    """)
    conn.commit()
    conn.close()


class ClassLookupEditionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_1e = Path(tmp.name) / "1e.db"
        self.db_2e = Path(tmp.name) / "2e.db"
        with mock.patch.object(build_1e_db, "DB", self.db_1e), \
                contextlib.redirect_stdout(io.StringIO()):
            build_1e_db.main()
        _build_2e(self.db_2e)

        self.ruleset = "1e"
        for p in (
            mock.patch.object(lookup, "_1E_DB_CANDIDATES", [self.db_1e]),
            mock.patch.object(lookup, "_2E_DB_CANDIDATES", [self.db_2e]),
            mock.patch.object(lookup._c, "ruleset", lambda *a: self.ruleset),
            mock.patch.object(lookup._hb, "get_homebrew", lambda name: None),
        ):
            p.start()
            self.addCleanup(p.stop)

        mcp = _FakeMCP()
        lookup.register(mcp)
        self.lookup = mcp.tools["class_lookup"]

    def test_1e_campaign_reads_1e_tables(self):
        r = self.lookup("Fighter", 1)
        self.assertEqual((r["ruleset"], r["source"]), ("1e", "1e"))
        self.assertEqual(r["thac0"], 20)
        self.assertEqual(r["saving_throws"]["paralysis_poison_death"], 14)

    def test_2e_campaign_still_reads_2e_tables(self):
        self.ruleset = "2e"
        r = self.lookup("Fighter", 1)
        self.assertEqual((r["ruleset"], r["source"], r["thac0"]), ("2e", "phb", 99))

    def test_1e_only_class_found(self):
        self.assertEqual(self.lookup("assassin", 1)["class"], "Assassin")

    def test_magic_user_names(self):
        for name in ("Magic-User", "magic user", "Mage", "wizard"):
            self.assertEqual(self.lookup(name, 1)["class"], "Magic-User", name)

    def test_class_missing_from_1e_does_not_return_2e(self):
        r = self.lookup("Bard", 1)
        self.assertIn("error", r)
        self.assertIn("Fighter", r["available"])

    def test_missing_1e_db_warns(self):
        with mock.patch.object(lookup, "_1E_DB_CANDIDATES", []):
            for level in (0, 1):
                r = self.lookup("Fighter", level)
                self.assertEqual(r["ruleset"], "2e")
                self.assertIn("1e.db is missing", r["warning"])

    def test_end_of_1e_table_is_not_called_max_level(self):
        self.assertIn("ends at level 12", self.lookup("Fighter", 12)["xp_next_level"])
        self.assertIn("ends at level 12", self.lookup("Fighter", 13)["error"])

    def test_1e_cleric_omits_turning_rather_than_null(self):
        self.assertNotIn("turn_undead", self.lookup("Cleric", 1))

    def test_1e_overview(self):
        r = self.lookup("Ranger")
        self.assertEqual((r["ruleset"], r["hit_die"]), ("1e", "d8"))
        self.assertEqual(r["xp_table"][0]["hd"], "2")

    def test_1e_progression_follows_the_phb(self):
        slots = lambda c, l: list(self.lookup(c, l)["spell_slots"].values())
        self.assertEqual(slots("Druid", 3), [3, 2, 1])
        self.assertEqual(slots("Ranger", 10), [2])
        self.assertEqual(slots("Paladin", 13), [2, 2, 1])
        self.assertEqual(slots("Magic-User", 6), [4, 2, 2])
        self.assertEqual(slots("Illusionist", 5), [4, 2, 1])
        self.assertEqual(self.lookup("Fighter", 2)["xp_required"], 2000)

    def test_1e_attacks_per_round(self):
        for cls, level, want in (
            ("Fighter", 6, "1/1"), ("Fighter", 7, "3/2"), ("Paladin", 13, "2/1"),
            ("Ranger", 7, "1/1"), ("Ranger", 8, "3/2"), ("Ranger", 14, "3/2"),
            ("Ranger", 15, "2/1"),
        ):
            self.assertEqual(self.lookup(cls, level)["attacks"], want, (cls, level))

    def test_dashboard_xp_table_follows_the_edition(self):
        with mock.patch.object(dashboard, "_1E_DB", self.db_1e), \
                mock.patch.object(dashboard, "_2E_DB", self.db_2e), \
                mock.patch.object(dashboard, "_class_xp_cache", {}), \
                mock.patch.object(dashboard._hb, "homebrew_xp_table", lambda n: []):
            xp = dashboard._class_xp_table
            self.assertEqual(xp("Assassin")[:3], [0, 1500, 3000])
            self.assertEqual(xp("Mage"), xp("Magic-User"))
            self.assertEqual(xp("Bard"), [])  # not a 1e table class: no 2e totals
            self.assertEqual(xp("Fighter")[4], 18000)
            # Same process, now a 2e campaign: the cache must not leak 1e totals.
            self.ruleset = "2e"
            self.assertEqual(xp("Fighter"), [0])


if __name__ == "__main__":
    unittest.main()
