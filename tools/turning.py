"""Turning undead tables, by edition.

Shared by the turning_undead tool, the dashboard and the PDF sheets. 1e reads
turning_1e in global/1e.db (DMG p. 75); 2e reads turning_undead in global/2e.db
(DMG Table 47).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

_GLOBAL = Path(__file__).resolve().parent.parent / "global"
_1E_DB = _GLOBAL / "1e.db"
_2E_DB = _GLOBAL / "2e.db"

# (column label, highest level in the column)
_COLUMNS = {
    "1e": [(str(n), n) for n in range(1, 9)] + [("9-13", 13), ("14+", 999)],
    "2e": [(str(n), n) for n in range(1, 10)]
          + [("10-11", 11), ("12-13", 13), ("14+", 999)],
}


def column_labels(ruleset: str) -> list[str]:
    return [label for label, _ in _COLUMNS[ruleset]]


def column_index(level: int, ruleset: str) -> int | None:
    """Column for an effective cleric level, or None below 1st level."""
    if level < 1:
        return None
    return next(i for i, (_, top) in enumerate(_COLUMNS[ruleset]) if level <= top)


def load_rows(ruleset: str) -> list[dict]:
    """Rows in table order: undead_type, min_hd, max_hd, results, aliases.
    Empty when the database or table is missing. 1e has no HD buckets."""
    path, table, hd = ((_1E_DB, "turning_1e", "NULL AS min_hd, NULL AS max_hd")
                       if ruleset == "1e" else
                       (_2E_DB, "turning_undead", "min_hd, max_hd"))
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in conn.execute(
                f"SELECT undead_type, {hd}, results, aliases FROM {table} "
                "ORDER BY sort_order")]
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    for r in rows:
        r["results"], r["aliases"] = json.loads(r["results"]), json.loads(r["aliases"])
    return rows


def find_row(rows: list[dict], undead: str) -> dict | None:
    """Match an undead name: alias, then simple plural, then partial name."""
    needle = undead.strip().lower()
    for name in (needle, needle.removesuffix("s")):
        for r in rows:
            if name in r["aliases"]:
                return r
    return next((r for r in rows if needle in r["undead_type"].lower()), None)


def decode_1e(cell: str, special: bool = False) -> dict:
    """Meaning of a 1e matrix cell. `special` is the lower-planes row."""
    if cell == "\u2014":
        return {"needs_roll": False, "destroys": False, "number_affected": None,
                "meaning": "A cleric of this level cannot affect this type."}
    number = "1d2" if special else "1d6+6" if cell == "D*" else "1d12"
    if cell.startswith("D"):
        return {"needs_roll": False, "destroys": True, "number_affected": number,
                "meaning": f"Automatically destroyed or damned: {number} creatures. "
                           "An evil cleric makes them friendly instead."}
    result = {"needs_roll": cell != "T", "destroys": False, "number_affected": number}
    flee = (f"{number} creatures are turned and flee for 3-12 rounds. An evil "
            "cleric makes them neutral or friendly instead.")
    if cell == "T":
        result["meaning"] = "Automatically turned, no roll: " + flee
    else:
        result["target"] = int(cell)
        result["meaning"] = f"Roll 1d20; on {cell} or higher, " + flee
    return result
