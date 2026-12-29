#!/usr/bin/env python3
"""Build global/1e.db — AD&D 1st Edition mechanical tables for 1e campaigns.

Sources:
  - Saving throws: 1e DMG matrix (p. 79). Paladins are fighters with their +2 on
    all saves (PHB p. 22) already taken off the number needed.
  - To-hit and turning undead: 1e DMG matrices (pp. 74-75).
  - XP, spell slots, thief skills and fighter-type attacks per round: checked
    against the 1e PHB class tables (pp. 20-30). OSRIC differs on many of these.
XP is stored as the round total (2000), where the PHB prints 2,001 as the first
point of the new level. These are game-mechanic tables (numbers), used by the
edition-aware tools when a campaign's ruleset is 1e.

Tables written:
  saves_1e(class_group, lvl_min, lvl_max, ppd, rsw, petr, breath, spell)
      column order matches _campaign.base_saves_for positional shape
      [Paralysis/Poison/Death, Rod/Staff/Wand, Petrification/Polymorph, Breath, Spell]
  attack_1e(class_group, lvl_min, lvl_max, thac0)   -- to-hit Armour Class 0
  thief_skills_1e(level, pick_pockets, open_locks, find_traps, move_silently,
      hide_shadows, hear_noise, climb_walls, read_languages)
  class_group_1e(class_name, save_group, attack_group)
  turning_1e(sort_order, undead_type, results, aliases)   -- see tools/turning.py

Monster numbers are NOT stored here. To-hit uses the DMG monster matrix (p. 75):
see _campaign.thac0_1e_monster. Saves use the fighter table by Hit Dice.
"""
import json
import sqlite3
from pathlib import Path

DB = Path(__file__).parent.parent / "global" / "1e.db"

# (lvl_min, lvl_max, ppd, rsw, petr, breath, spell)
SAVES = {
    "fighter": [
        (0, 0, 16, 18, 17, 20, 19),
        (1, 2, 14, 16, 15, 17, 17),
        (3, 4, 13, 15, 14, 16, 16),
        (5, 6, 11, 13, 12, 13, 14),
        (7, 8, 10, 12, 11, 12, 13),
        (9, 10, 8, 10, 9, 9, 11),
        (11, 12, 7, 9, 8, 8, 10),
        (13, 14, 5, 7, 6, 5, 8),
        (15, 16, 4, 6, 5, 4, 7),
        (17, 99, 3, 5, 4, 4, 6),
    ],
    "cleric": [
        (1, 3, 10, 14, 13, 16, 15),
        (4, 6, 9, 13, 12, 15, 14),
        (7, 9, 7, 11, 10, 13, 12),
        (10, 12, 6, 10, 9, 12, 11),
        (13, 15, 5, 9, 8, 11, 10),
        (16, 18, 4, 8, 7, 10, 9),
        (19, 99, 2, 6, 5, 8, 7),
    ],
    "magic-user": [
        (1, 5, 14, 11, 13, 15, 12),
        (6, 10, 13, 9, 11, 13, 10),
        (11, 15, 11, 7, 9, 11, 8),
        (16, 20, 10, 5, 7, 9, 6),
        (21, 99, 8, 3, 5, 7, 4),
    ],
    "thief": [
        (1, 4, 13, 14, 12, 16, 15),
        (5, 8, 12, 12, 11, 15, 13),
        (9, 12, 11, 10, 10, 14, 11),
        (13, 16, 10, 8, 9, 13, 9),
        (17, 20, 9, 6, 8, 12, 7),
        (21, 99, 8, 4, 7, 11, 5),
    ],
}

SAVES["paladin"] = [(lo, hi, *(n - 2 for n in needed))
                    for lo, hi, *needed in SAVES["fighter"] if lo > 0]

# To-hit Armour Class 0 (THAC0), DMG p. 74. The matrices print 20 for several
# ACs in a row, so magic-users and thieves show 20 at AC 0 but need 11 to hit
# AC 10. 21 is the value that gives the printed score for AC 10 to AC 1.
ATTACK = {
    # The DMG's optional per-level advance (it prints -2 every two levels),
    # stopping at the 17+ column.
    "fighter": [(lvl, lvl, 21 - lvl) for lvl in range(1, 17)] + [(17, 99, 4)],
    "cleric": [(1, 3, 20), (4, 6, 18), (7, 9, 16), (10, 12, 14),
               (13, 15, 12), (16, 18, 10), (19, 99, 9)],
    "magic-user": [(1, 5, 21), (6, 10, 19), (11, 15, 16), (16, 20, 13), (21, 99, 11)],
    "thief": [(1, 4, 21), (5, 8, 19), (9, 12, 16), (13, 16, 14),
              (17, 20, 12), (21, 99, 10)],
}

# Turning undead: (type, results by level 1-8, 9-13, 14+, extra aliases).
TURNING = [
    ("Skeleton", "10 7 4 T T D D D* D* D*", []),
    ("Zombie", "13 10 7 T T D D D D* D*", []),
    ("Ghoul", "16 13 10 4 T T D D D D*", []),
    ("Shadow", "19 16 13 7 4 T T D D D*", []),
    ("Wight", "20 19 16 10 7 4 T T D D", []),
    ("Ghast", "- 20 19 13 10 7 4 T T D", []),
    ("Wraith", "- - 20 16 13 10 7 4 T D", []),
    ("Mummy", "- - - 20 16 13 10 7 4 T", ["mummies"]),
    ("Spectre", "- - - - 20 16 13 10 7 T", ["specter"]),
    ("Vampire", "- - - - - 20 16 13 10 4", []),
    ("Ghost", "- - - - - - 20 16 13 7", []),
    ("Lich", "- - - - - - - 19 16 10", ["liches"]),
    # Evil creatures from the lower planes, 1-2 affected.
    ("Special", "- - - - - - - 20 19 13",
     ["minor demon", "lesser devil", "mezzodaemon", "night hag"]),
]

# class -> (save_group, attack_group)
CLASS_GROUPS = {
    "fighter": ("fighter", "fighter"),
    "paladin": ("paladin", "fighter"),
    "ranger": ("fighter", "fighter"),
    "cleric": ("cleric", "cleric"),
    "druid": ("cleric", "cleric"),
    "magic-user": ("magic-user", "magic-user"),
    "mage": ("magic-user", "magic-user"),
    "illusionist": ("magic-user", "magic-user"),
    "thief": ("thief", "thief"),
    "assassin": ("thief", "thief"),
    "monk": ("thief", "thief"),  # 1e monk not in OSRIC; approximated to thief
}

# thief skill base percentages by level (level, pp, ol, ft, ms, hs, hn, cw, rl)
# Before racial and Dexterity adjustments; read languages starts at 4th level.
THIEF_SKILLS = [
    (1, 30, 25, 20, 15, 10, 10, 85, 0),
    (2, 35, 29, 25, 21, 15, 10, 86, 0),
    (3, 40, 33, 30, 27, 20, 15, 87, 0),
    (4, 45, 37, 35, 33, 25, 15, 88, 20),
    (5, 50, 42, 40, 40, 31, 20, 90, 25),
    (6, 55, 47, 45, 47, 37, 20, 92, 30),
    (7, 60, 52, 50, 55, 43, 25, 94, 35),
    (8, 65, 57, 55, 62, 49, 25, 96, 40),
    (9, 70, 62, 60, 70, 56, 30, 98, 45),
    (10, 80, 67, 65, 78, 63, 30, 99, 50),
    (11, 90, 72, 70, 86, 70, 35, 99.1, 55),
    (12, 100, 77, 75, 94, 77, 35, 99.2, 60),
    (13, 105, 82, 80, 99, 85, 40, 99.3, 65),
    (14, 110, 87, 85, 99, 93, 40, 99.4, 70),
    (15, 115, 92, 90, 99, 99, 50, 99.5, 75),
    (16, 125, 97, 95, 99, 99, 50, 99.6, 80),
    (17, 125, 99, 99, 99, 99, 55, 99.7, 80),
]


# --- Class progression (1e PHB values) ------------------------------------
# Spell-slots-per-day by class level -> {spell_level: count}.
CLERIC_SPELLS = {
    1: {1: 1}, 2: {1: 2}, 3: {1: 2, 2: 1}, 4: {1: 3, 2: 2}, 5: {1: 3, 2: 3, 3: 1},
    6: {1: 3, 2: 3, 3: 2}, 7: {1: 3, 2: 3, 3: 2, 4: 1}, 8: {1: 3, 2: 3, 3: 3, 4: 2},
    9: {1: 4, 2: 4, 3: 3, 4: 2, 5: 1}, 10: {1: 4, 2: 4, 3: 3, 4: 3, 5: 2},
    11: {1: 5, 2: 4, 3: 4, 4: 3, 5: 2, 6: 1}, 12: {1: 6, 2: 5, 3: 5, 4: 3, 5: 2, 6: 2},
    13: {1: 6, 2: 6, 3: 6, 4: 4, 5: 2, 6: 2}, 14: {1: 6, 2: 6, 3: 6, 4: 5, 5: 3, 6: 2},
}
DRUID_SPELLS = {
    1: {1: 2}, 2: {1: 2, 2: 1}, 3: {1: 3, 2: 2, 3: 1}, 4: {1: 4, 2: 2, 3: 2},
    5: {1: 4, 2: 3, 3: 2}, 6: {1: 4, 2: 3, 3: 2, 4: 1}, 7: {1: 4, 2: 4, 3: 3, 4: 1},
    8: {1: 4, 2: 4, 3: 3, 4: 2}, 9: {1: 5, 2: 4, 3: 3, 4: 2, 5: 1},
    10: {1: 5, 2: 4, 3: 3, 4: 3, 5: 2}, 11: {1: 5, 2: 5, 3: 3, 4: 3, 5: 2, 6: 1},
    12: {1: 5, 2: 5, 3: 4, 4: 4, 5: 3, 6: 2, 7: 1},
    13: {1: 6, 2: 5, 3: 5, 4: 5, 5: 4, 6: 3, 7: 2},
    14: {1: 6, 2: 6, 3: 6, 4: 6, 5: 5, 6: 4, 7: 3},
}
MU_SPELLS = {
    1: {1: 1}, 2: {1: 2}, 3: {1: 2, 2: 1}, 4: {1: 3, 2: 2}, 5: {1: 4, 2: 2, 3: 1},
    6: {1: 4, 2: 2, 3: 2}, 7: {1: 4, 2: 3, 3: 2, 4: 1}, 8: {1: 4, 2: 3, 3: 3, 4: 2},
    9: {1: 4, 2: 3, 3: 3, 4: 2, 5: 1}, 10: {1: 4, 2: 4, 3: 3, 4: 2, 5: 2},
    11: {1: 4, 2: 4, 3: 4, 4: 3, 5: 3}, 12: {1: 4, 2: 4, 3: 4, 4: 4, 5: 4, 6: 1},
    13: {1: 5, 2: 5, 3: 5, 4: 4, 5: 4, 6: 2},
    14: {1: 5, 2: 5, 3: 5, 4: 4, 5: 4, 6: 2, 7: 1},
}
ILLUSIONIST_SPELLS = {
    1: {1: 1}, 2: {1: 2}, 3: {1: 2, 2: 1}, 4: {1: 3, 2: 2}, 5: {1: 4, 2: 2, 3: 1},
    6: {1: 4, 2: 3, 3: 1}, 7: {1: 4, 2: 3, 3: 2}, 8: {1: 4, 2: 3, 3: 2, 4: 1},
    9: {1: 5, 2: 3, 3: 3, 4: 2}, 10: {1: 5, 2: 4, 3: 3, 4: 2, 5: 1},
    11: {1: 5, 2: 4, 3: 3, 4: 3, 5: 2}, 12: {1: 5, 2: 5, 3: 4, 4: 3, 5: 2, 6: 1},
    13: {1: 5, 2: 5, 3: 4, 4: 3, 5: 2, 6: 2},
    14: {1: 5, 2: 5, 3: 4, 4: 3, 5: 2, 6: 2, 7: 1},
}
# Rangers cast a few DRUID spells (8th+) and MAGIC-USER spells (9th+). The single
# spell-slot column shows the druidic list; magic-user slots are noted in abilities.
RANGER_SPELLS = {
    8: {1: 1}, 9: {1: 1}, 10: {1: 2}, 11: {1: 2}, 12: {1: 2, 2: 1}, 13: {1: 2, 2: 1},
    14: {1: 2, 2: 2}, 15: {1: 2, 2: 2}, 16: {1: 2, 2: 2, 3: 1},
}
# Paladins have their own clerical spell table from 9th level.
PALADIN_SPELLS = {
    9: {1: 1}, 10: {1: 2}, 11: {1: 2, 2: 1}, 12: {1: 2, 2: 2}, 13: {1: 2, 2: 2, 3: 1},
    14: {1: 3, 2: 2, 3: 1}, 15: {1: 3, 2: 2, 3: 1, 4: 1}, 16: {1: 3, 2: 3, 3: 1, 4: 1},
}

_XP = {
    "Fighter": {1: 0, 2: 2000, 3: 4000, 4: 8000, 5: 18000, 6: 35000, 7: 70000, 8: 125000, 9: 250000, 10: 500000, 11: 750000, 12: 1000000},
    "Paladin": {1: 0, 2: 2750, 3: 5500, 4: 12000, 5: 24000, 6: 45000, 7: 95000, 8: 175000, 9: 350000, 10: 700000, 11: 1050000, 12: 1400000, 13: 1750000, 14: 2100000, 15: 2450000, 16: 2800000},
    "Ranger": {1: 0, 2: 2250, 3: 4500, 4: 10000, 5: 20000, 6: 40000, 7: 90000, 8: 150000, 9: 225000, 10: 325000, 11: 650000, 12: 975000, 13: 1300000, 14: 1625000, 15: 1950000, 16: 2275000},
    "Cleric": {1: 0, 2: 1500, 3: 3000, 4: 6000, 5: 13000, 6: 27500, 7: 55000, 8: 110000, 9: 225000, 10: 450000, 11: 675000, 12: 900000, 13: 1125000, 14: 1350000},
    "Druid": {1: 0, 2: 2000, 3: 4000, 4: 7500, 5: 12500, 6: 20000, 7: 35000, 8: 60000, 9: 90000, 10: 125000, 11: 200000, 12: 300000, 13: 750000, 14: 1500000},
    "Magic-User": {1: 0, 2: 2500, 3: 5000, 4: 10000, 5: 22500, 6: 40000, 7: 60000, 8: 90000, 9: 135000, 10: 250000, 11: 375000, 12: 750000, 13: 1125000, 14: 1500000},
    "Illusionist": {1: 0, 2: 2250, 3: 4500, 4: 9000, 5: 18000, 6: 35000, 7: 60000, 8: 95000, 9: 145000, 10: 220000, 11: 440000, 12: 660000, 13: 880000, 14: 1100000},
    "Thief": {1: 0, 2: 1250, 3: 2500, 4: 5000, 5: 10000, 6: 20000, 7: 42500, 8: 70000, 9: 110000, 10: 160000, 11: 220000, 12: 440000},
    "Assassin": {1: 0, 2: 1500, 3: 3000, 4: 6000, 5: 12000, 6: 25000, 7: 50000, 8: 100000, 9: 200000, 10: 300000, 11: 425000, 12: 575000, 13: 750000, 14: 1000000, 15: 1500000},
}
# name -> (hit_die, [prime requisites], save_group, attack_group,
#          hd_rule=(die, cap_level, post_hp_per_level, dice_at_L1), spells, abilities)
CLASSES_1E = {
    "Fighter":     ("d10", ["Strength"], "fighter", "fighter", (10, 9, 3, 1), None,
                    ["Multiple melee attacks at higher level", "Any weapon/armour"]),
    "Paladin":     ("d10", ["Strength", "Charisma"], "paladin", "fighter", (10, 9, 3, 1), PALADIN_SPELLS,
                    ["Detect evil", "+2 on all saving throws (already included in the save numbers)", "Lay on hands", "Turn undead (from 3rd)", "Casts clerical spells (from 9th)", "Warhorse"]),
    "Ranger":      ("d8", ["Strength", "Intelligence", "Wisdom"], "fighter", "fighter", (8, 10, 2, 2), RANGER_SPELLS,
                    ["Tracking", "Bonus damage vs giant-class foes", "Spell column shows druid spells (8th+); also gains a few magic-user spells (9th+)"]),
    "Cleric":      ("d8", ["Wisdom"], "cleric", "cleric", (8, 9, 2, 1), CLERIC_SPELLS,
                    ["Turn undead", "Bonus spells for high Wisdom"]),
    "Druid":       ("d8", ["Wisdom", "Charisma"], "cleric", "cleric", (8, 14, 0, 1), DRUID_SPELLS,
                    ["Identify plants/animals/pure water", "Pass without trace", "Shapechange (7th)"]),
    "Magic-User":  ("d4", ["Intelligence"], "magic-user", "magic-user", (4, 11, 1, 1), MU_SPELLS,
                    ["Arcane spellcasting", "Spell book"]),
    "Illusionist": ("d4", ["Intelligence", "Dexterity"], "magic-user", "magic-user", (4, 10, 1, 1), ILLUSIONIST_SPELLS,
                    ["Illusion/phantasm spellcasting"]),
    "Thief":       ("d6", ["Dexterity"], "thief", "thief", (6, 10, 2, 1), None,
                    ["Thief skills", "Backstab", "Read scrolls (10th)"]),
    "Assassin":    ("d6", ["Strength", "Dexterity", "Intelligence"], "thief", "thief", (6, 15, 0, 1), None,
                    ["Assassination", "Disguise", "Thief skills", "Poison use"]),
}


def _band(table, grp, level):
    for row in table.get(grp, []):
        if row[0] <= level <= row[1]:
            return row
    return None


def _class_level_rows(name, meta):
    hit_die, prime, sg, ag, (die, capL, post, start), spells, abil = meta
    maxdice = capL + (start - 1)
    out = []
    for L in sorted(_XP[name]):
        hd = str(L + (start - 1)) if L <= capL else f"{maxdice}+{(L - capL) * post}"
        ab = _band(ATTACK, ag, L)
        sv = _band(SAVES, sg, L)
        # Rangers gain extra attacks later than fighters and paladins.
        two, three = (7, 14) if name == "Ranger" else (6, 12)
        atk = ("1/1" if L <= two else "3/2" if L <= three else "2/1") if ag == "fighter" else "1"
        sp = spells.get(L) if spells else None
        slots = json.dumps({str(k): v for k, v in sp.items()}) if sp else None
        out.append((
            name, L, _XP[name][L], hd, (ab[2] if ab else None), atk,
            sv[2] if sv else None, sv[3] if sv else None, sv[4] if sv else None,
            sv[5] if sv else None, sv[6] if sv else None, slots,
        ))
    return out


def main():
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    conn.executescript("""
        CREATE TABLE saves_1e (class_group TEXT, lvl_min INT, lvl_max INT,
            ppd INT, rsw INT, petr INT, breath INT, spell INT);
        CREATE TABLE attack_1e (class_group TEXT, lvl_min INT, lvl_max INT, thac0 INT);
        CREATE TABLE thief_skills_1e (level INT, pick_pockets INT, open_locks INT,
            find_traps INT, move_silently INT, hide_shadows INT, hear_noise INT,
            climb_walls REAL, read_languages INT);
        CREATE TABLE class_group_1e (class_name TEXT, save_group TEXT, attack_group TEXT);
        CREATE TABLE turning_1e (sort_order INT, undead_type TEXT, results TEXT,
            aliases TEXT);
        CREATE TABLE classes_1e (name TEXT, slug TEXT, hit_die TEXT,
            prime_requisite TEXT, save_group TEXT, attack_group TEXT, special_abilities TEXT);
        CREATE TABLE class_levels_1e (class_name TEXT, level INT, xp_required INT,
            hit_dice TEXT, thac0 INT, attacks TEXT, save_paralysis INT, save_rsw INT,
            save_petrify INT, save_breath INT, save_spell INT, spell_slots TEXT);
    """)
    for grp, rows in SAVES.items():
        for r in rows:
            conn.execute("INSERT INTO saves_1e VALUES (?,?,?,?,?,?,?,?)", (grp, *r))
    for grp, rows in ATTACK.items():
        for r in rows:
            conn.execute("INSERT INTO attack_1e VALUES (?,?,?,?)", (grp, *r))
    for r in THIEF_SKILLS:
        conn.execute("INSERT INTO thief_skills_1e VALUES (?,?,?,?,?,?,?,?,?)", r)
    for cls, (sg, ag) in CLASS_GROUPS.items():
        conn.execute("INSERT INTO class_group_1e VALUES (?,?,?)", (cls, sg, ag))
    for i, (undead, cells, aliases) in enumerate(TURNING, 1):
        results = [c.replace("-", "\u2014") for c in cells.split()]
        conn.execute("INSERT INTO turning_1e VALUES (?,?,?,?)",
                     (i, undead, json.dumps(results),
                      json.dumps([undead.lower(), *aliases])))
    level_count = 0
    for name, meta in CLASSES_1E.items():
        hit_die, prime, sg, ag, _hd, _sp, abil = meta
        slug = name.lower().replace(" ", "-")
        conn.execute(
            "INSERT INTO classes_1e VALUES (?,?,?,?,?,?,?)",
            (name, slug, hit_die, json.dumps(prime), sg, ag, json.dumps(abil)))
        for row in _class_level_rows(name, meta):
            conn.execute(
                "INSERT INTO class_levels_1e (class_name, level, xp_required, hit_dice, "
                "thac0, attacks, save_paralysis, save_rsw, save_petrify, save_breath, "
                "save_spell, spell_slots) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
            level_count += 1
    conn.commit()
    n = (len(SAVES), sum(len(v) for v in ATTACK.values()), len(THIEF_SKILLS), len(CLASS_GROUPS))
    conn.close()
    print(f"Wrote {DB}: save-groups={n[0]} attack-rows={n[1]} "
          f"thief-skill-levels={n[2]} class-mappings={n[3]} "
          f"classes={len(CLASSES_1E)} class-level-rows={level_count}")


if __name__ == "__main__":
    main()
