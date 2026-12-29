"""XP requirements per class and level-up detection.

Shared by award_xp and the dashboard so both use the same totals.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import _campaign as _c
from tools import homebrew_classes as _hb
from tools.lookup import _load_class_1e

_GLOBAL = Path(__file__).resolve().parent.parent / "global"
_1E_DB = _GLOBAL / "1e.db"
_2E_DB = _GLOBAL / "2e.db"

_class_xp_cache: dict[tuple[str, str], list[int]] = {}  # (ruleset, class)

# 2e kits and common synonyms map onto their PHB base class for XP-table
# lookup. The kits use the base class's progression in the published rules.
_CLASS_ALIASES: dict[str, str] = {
    "barbarian":   "Fighter",   # Complete Barbarian's Handbook (Fighter kit)
    "berserker":   "Fighter",
    "cavalier":    "Fighter",
    "gladiator":   "Fighter",
    "samurai":     "Fighter",
    "wizard":      "Mage",
    "necromancer": "Specialist Mage",
    "abjurer":     "Specialist Mage",
    "conjurer":    "Specialist Mage",
    "diviner":     "Specialist Mage",
    "enchanter":   "Specialist Mage",
    "illusionist": "Specialist Mage",
    "invoker":     "Specialist Mage",
    "transmuter":  "Specialist Mage",
    "monk":        "Cleric",    # Scarlet Brotherhood / OA-style monk uses Priest table
    "assassin":    "Thief",     # 2e: Assassin kit of Thief
    "swashbuckler":"Thief",
}


def class_xp_table(cls: str) -> list[int]:
    """Return [xp_required at level 1, level 2, ...] for a class.

    1e campaigns use global/1e.db, then homebrew. A class in neither gets an
    empty list (no XP bar) rather than 2e totals.

    2e campaigns (or a missing 1e.db) resolve in this order:
      1. Homebrew classes (global/homebrew/classes/*.json) — preferred so
         home-brewed entries win over aliases.
      2. PHB classes (global/2e.db).
      3. Kit→base alias fallback (legacy; will be empty for classes whose
         homebrew JSON has been authored).
    Empty list if nothing matches. Process-cached."""
    key = (cls or "").strip().lower()
    if not key:
        return []
    use_1e = _c.ruleset() == "1e" and _1E_DB.exists()
    cache_key = ("1e" if use_1e else "2e", key)
    if cache_key in _class_xp_cache:
        return _class_xp_cache[cache_key]

    table: list[int] = []
    if use_1e:
        try:
            _, level_rows, _ = _load_class_1e(_1E_DB, key)
            table = [int(r["xp_required"]) for r in level_rows]
        except sqlite3.Error:
            table = []
    if not table:
        table = _hb.homebrew_xp_table(key)
    if not table and not use_1e:
        candidates = [key]
        if key in _CLASS_ALIASES:
            candidates.append(_CLASS_ALIASES[key].lower())
        try:
            conn = sqlite3.connect(_2E_DB)
            conn.row_factory = sqlite3.Row
            for candidate in candidates:
                row = conn.execute(
                    "SELECT id FROM classes WHERE lower(name) = ? LIMIT 1", (candidate,),
                ).fetchone()
                if row is None:
                    row = conn.execute(
                        "SELECT id FROM classes WHERE lower(name) LIKE ? LIMIT 1",
                        (candidate + "%",),
                    ).fetchone()
                if row is not None:
                    for r in conn.execute(
                        "SELECT xp_required FROM class_levels WHERE class_id=? ORDER BY level",
                        (row["id"],),
                    ).fetchall():
                        table.append(int(r["xp_required"]))
                    break
            conn.close()
        except sqlite3.Error:
            table = []

    _class_xp_cache[cache_key] = table
    return table


def level_for_xp(table: list[int], xp: int) -> int:
    """Highest level whose requirement `xp` meets. Stops where the totals stop
    rising: 2e.db pads levels a class cannot reach with zeros."""
    level = 1
    for i in range(1, len(table)):
        if table[i] <= table[i - 1] or xp < table[i]:
            break
        level = i + 1
    return level


def level_up_hint(char: dict, xp: int) -> str:
    """Prompt text when `xp` earns a level above the one on the sheet, else "".

    Compares with the recorded level, so it repeats on each award until the new
    level is recorded. Multi-class XP is split evenly between the classes."""
    current = int(char.get("level") or 1)
    classes = [c.strip() for c in (char.get("cls") or "").split("/") if c.strip()]
    hints = []
    for cls in classes:
        table = class_xp_table(cls)
        share = xp // len(classes)
        earned = level_for_xp(table, share)
        if earned <= current:
            continue
        text = f"level {current + 1} ({cls}, needs {table[current]:,} XP)"
        if earned > current + 1:
            text += f"; the total also covers level {earned}"
        hints.append(text)
    if not hints:
        return ""
    return (f"Level up! {char.get('label', '?')} has {xp:,} XP — eligible for "
            + " and ".join(hints) + ".")
