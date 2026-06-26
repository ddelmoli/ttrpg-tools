"""Build a *clean* fillable AD&D 1e character form from the scanned
"Permanent Character Folder" (DriveThruRPG) and fill it from campaign data.

Why this exists: the legacy `character-fillable.pdf` was auto-generated over
this same scan by a third party, which produced offset field names, a hidden
duplicate-label OCG layer, and malformed parent/kid fields (see
`char_pdf.py` / memory `char-pdf-fill-system`). Here we instead place
*our own* correctly-named, correctly-positioned AcroForm text fields over the
scan, so none of those problems can occur.

This is a PARALLEL output — it does not touch the existing sheet pipeline.

Pipeline:
  build_blank(src_scan_pdf, out) -> writes a fillable blank (scan page as the
      background image + clean flat text-field widgets). Run once; the result is
      checked into global/sheet_templates/clean/ so the Downloads scan is not a
      runtime dependency.
  fill(cfg, key) -> bytes : maps character data onto the field names and fills
      the stored blank via char_pdf._fill (clone + bake /AP, both-renderer safe).

Field rects are in PDF points (origin bottom-left); they were located from a
PIL line/box detector over a 200dpi render of the scan and verified visually in
both poppler and macOS PDFKit. Coordinates: the scan page is US-Letter
(612x792pt); the source image is 1700x2200px (~2.778 px/pt).
"""
from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CLEAN_DIR = BASE / "global" / "sheet_templates" / "clean"
PAGE3_BLANK = CLEAN_DIR / "character-record-page3.pdf"

# Source scan page index for the front "Character Record" (0-based).
_SCAN_PAGE3 = 2


# --- Page-3 field spec -------------------------------------------------------
# Each entry: (field_name, (x0, y0, x1, y1)). The rect's bottom edge sits on the
# form's printed write-in line; height ~13pt gives room for the text. Verified
# against the scan in poppler + PDFKit.
#
# COVERAGE: identity/header block + the "high-value" mechanical fields (ability
# scores, HP block, normal movement) — all verified in poppler + PDFKit. NOTE:
# this 1e form has NO dedicated Armour Class box and NO base saving-throw table
# (it is matrix-oriented: to-hit-vs-AC columns live in the weapons table), so
# "AC" and "saves" do not exist as fields here. Still unmapped (hand-entry for
# now): the derived-ability micro-grid, saving-throw *adjustments*, encumbered
# movement rates, vision/resistances/psionics, combat adjustments, weapons-of-
# proficiency lines, and the weapons table.
PAGE3_FIELDS: list[tuple[str, tuple[float, float, float, float]]] = [
    # Identity / header
    ("player_name",     (58, 718, 178, 731)),
    ("campaign",        (452, 717, 571, 730)),
    ("character_name",  (70, 667, 298, 683)),
    ("place_of_origin", (335, 659, 558, 672)),
    ("class",           (103, 637, 183, 650)),
    ("level",           (221, 637, 298, 650)),
    ("race",            (362, 637, 558, 650)),
    ("alignment",       (132, 624, 291, 637)),
    ("religion",        (368, 623, 558, 636)),
    ("patron_deity",    (138, 610, 298, 623)),
    # Ability scores — the square boxes left of the S/I/W/D/C/CH letters
    # (box column x 68.8-85.7, located by edge detection).
    ("str",             (69, 578, 86, 590)),
    ("int",             (69, 558, 86, 570)),
    ("wis",             (69, 537, 86, 549)),
    ("dex",             (69, 516, 86, 528)),
    ("con",             (69, 495, 86, 507)),
    ("cha",             (69, 475, 86, 487)),
    # Hit points block (bottom of page)
    ("hit_points",      (68, 217, 110, 228)),   # total, in the trapezoid box
    ("const_adj",       (128, 217, 178, 228)),  # CON hp adjustment
    ("hit_die",         (176, 217, 200, 228)),  # hit die type, between the "( )"
    ("hp_lvl1",         (284, 218, 301, 229)),  # HP gained at level 1
    # Movement
    ("move_normal",     (522, 570, 563, 581)),
    # Thieving skills — the bottom "THIEVING SKILLS ADJUSTMENTS" row. Each box
    # is [value][printed %]; the number goes just left of the %. Box borders
    # located by vertical-rule detection.
    ("skill_pick",   (101, 61, 116, 70)), ("skill_open",   (162, 61, 177, 70)),
    ("skill_traps",  (221, 61, 236, 70)), ("skill_silent", (281, 61, 296, 70)),
    ("skill_hide",   (342, 61, 357, 70)), ("skill_noise",  (402, 61, 417, 70)),
    ("skill_climb",  (462, 61, 478, 70)), ("skill_read",   (525, 61, 541, 70)),
    # Derived ability attributes — labels are printed LEFT, the value box sits
    # to the RIGHT of each label. STR has a leading "exceptional %" box (for
    # 18/xx strength) before its first label. Located from per-row high-zoom
    # reads and verified with markers.
    # Coordinates from empty-cell detection over the scan (column-darkness runs),
    # not estimates — each box centred on its detected value cell.
    ("str_exc",   (107, 582, 121, 591)),   # exceptional-strength percentile
    ("str_hit",   (140, 582, 154, 591)), ("str_dam",  (174, 582, 188, 591)),
    ("str_wt",    (215, 582, 229, 591)), ("str_door", (259, 582, 273, 591)),
    ("str_bend",  (294, 582, 308, 591)),
    ("int_lang",  (129, 560, 143, 569)), ("int_know", (173, 560, 187, 569)),
    ("int_min",   (232, 560, 246, 569)), ("int_max",  (293, 560, 307, 569)),
    ("wis_matk",  (136, 539, 150, 548)), ("wis_bonus",(181, 539, 195, 548)),
    ("wis_fail",  (287, 539, 301, 548)),
    ("dex_react", (153, 517, 167, 526)), ("dex_miss", (224, 517, 238, 526)),
    ("dex_def",   (281, 517, 295, 526)),
    ("con_hp",    (140, 496, 154, 505)), ("con_shock",(183, 496, 197, 505)),
    ("con_resurv",(235, 496, 249, 505)), ("con_restime",(294, 496, 308, 505)),
    ("cha_hench", (150, 474, 164, 483)), ("cha_loyal",(199, 474, 213, 483)),
    ("cha_react", (273, 474, 287, 483)),
]

# Derived-attribute field -> (ability_full, 2e.db data key). Maps each box in
# the ability micro-grid to char_pdf's derived-attribute lookup.
_DERIVED_FIELDS = {
    "str_hit": ("strength", "hit_prob"), "str_dam": ("strength", "dmg_adj"),
    "str_wt": ("strength", "weight_allow"), "str_door": ("strength", "open_doors"),
    "str_bend": ("strength", "bend_bars"),
    # int_* come from the 1e tables (see _int_1e_magic / _INT_1E_LANGUAGES).
    "wis_matk": ("wisdom", "magic_def_adj"), "wis_bonus": ("wisdom", "bonus_spells"),
    "wis_fail": ("wisdom", "spell_fail"),
    "dex_react": ("dexterity", "reaction_adj"), "dex_miss": ("dexterity", "missile_adj"),
    "dex_def": ("dexterity", "defensive_adj"),
    "con_hp": ("constitution", "hp_adj"), "con_shock": ("constitution", "sys_shock"),
    "con_resurv": ("constitution", "res_surv"),  # con_restime is 1e-only
    "cha_hench": ("charisma", "max_henchmen"), "cha_loyal": ("charisma", "loyalty"),
    "cha_react": ("charisma", "reaction_adj"),
    # NOTE: int_lang/int_know/int_max are filled from the 1e tables below, NOT
    # from here — 2e dropped the minimum-spells column and differs on chance-to-
    # know at high INT, so on a 1e form the 2e values would be wrong.
}

# Thieving skill (stored name, lowercased) -> clean-form field. The % is
# pre-printed on the form, so only the number is filled.
_THIEF_SKILL_FIELDS = {
    "pick pockets": "skill_pick", "open locks": "skill_open",
    "find/remove traps": "skill_traps", "remove traps": "skill_traps",
    "move silently": "skill_silent", "hide in shadows": "skill_hide",
    "hear noise": "skill_noise", "detect noise": "skill_noise",
    "climb walls": "skill_climb", "read languages": "skill_read",
}


# AD&D 1e PHB Intelligence Table I — additional languages by exact score.
_INT_1E_LANGUAGES = {3: 0, 4: 0, 5: 0, 6: 0, 7: 0, 8: 1, 9: 1, 10: 2, 11: 2,
                     12: 3, 13: 3, 14: 4, 15: 4, 16: 5, 17: 6, 18: 7}


def _int_1e_magic(score) -> tuple | None:
    """AD&D 1e PHB Intelligence Table II (magic-user ability) -> (chance to
    know, min spells/level, max spells/level), or None for INT < 9 (below the
    magic-user minimum). Keyed by the table's score ranges."""
    try:
        s = int(score)
    except (TypeError, ValueError):
        return None
    if s <= 8:
        return None
    if s == 9:
        return ("35%", "4", "6")
    if s <= 12:
        return ("45%", "5", "7")
    if s <= 14:
        return ("55%", "6", "9")
    if s <= 16:
        return ("65%", "7", "11")
    if s == 17:
        return ("75%", "8", "14")
    if s == 18:
        return ("85%", "9", "18")
    return ("95%", "10", "All")    # 19 or more

# 1e hit die by class (the die type printed in the HIT DIE TYPE box).
_HIT_DICE = {
    "fighter": "d10", "paladin": "d10", "ranger": "d8",
    "cleric": "d8", "druid": "d8", "priest": "d8",
    "magic-user": "d4", "mage": "d4", "wizard": "d4", "illusionist": "d4",
    "thief": "d6", "rogue": "d6", "assassin": "d6", "bard": "d6",
}


def build_blank(src_scan_pdf: str | Path, out_path: Path = PAGE3_BLANK,
                fields=PAGE3_FIELDS, page_index: int = _SCAN_PAGE3) -> Path:
    """Create a clean fillable blank: the scanned form page as the background
    plus our own flat AcroForm text fields. Returns the written path."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (DictionaryObject, NameObject, NumberObject,
        TextStringObject, ArrayObject, BooleanObject, FloatObject)

    reader = PdfReader(str(src_scan_pdf))
    writer = PdfWriter()
    writer.add_page(reader.pages[page_index])
    page = writer.pages[0]
    page_ref = page.indirect_reference

    helv = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    helv_ref = writer._add_object(helv)
    dr = DictionaryObject({NameObject("/Font"):
                           DictionaryObject({NameObject("/Helv"): helv_ref})})

    field_refs = ArrayObject()
    annots = ArrayObject()
    for name, (x0, y0, x1, y1) in fields:
        widget = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject(name),
            NameObject("/Ff"): NumberObject(0),
            NameObject("/Rect"): ArrayObject(
                [FloatObject(x0), FloatObject(y0), FloatObject(x1), FloatObject(y1)]),
            NameObject("/F"): NumberObject(4),          # Print
            NameObject("/P"): page_ref,
            NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),  # auto-size
            NameObject("/Q"): NumberObject(0),          # left-aligned
            NameObject("/BS"): DictionaryObject(
                {NameObject("/W"): NumberObject(0), NameObject("/S"): NameObject("/S")}),
        })
        ref = writer._add_object(widget)
        field_refs.append(ref)
        annots.append(ref)
    page[NameObject("/Annots")] = annots

    acro = DictionaryObject({
        NameObject("/Fields"): field_refs,
        NameObject("/DR"): dr,
        NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),
        NameObject("/NeedAppearances"): BooleanObject(False),
    })
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(acro)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        writer.write(fh)
    return out_path


def _field_values(cfg: dict, key: str) -> dict:
    """Map campaign character data onto the clean page-3 field names."""
    import _campaign as _c
    from tools import char_pdf as _cp
    ch = _cp._char(cfg, key) or {}
    state = _c.load_state(cfg).get("characters", {}).get(key, {})
    ab = ch.get("ability_scores") or {}
    v: dict[str, str] = {}

    def put(field, value):
        if value not in (None, ""):
            v[field] = str(value)

    put("character_name", ch.get("label", key))
    put("class", ch.get("cls"))
    put("level", ch.get("level"))
    put("race", (ch.get("race", "") or "").title())
    put("alignment", ch.get("alignment"))
    put("campaign", cfg.get("name") or cfg.get("_name"))

    cls_l = (ch.get("cls", "") or "").strip().lower()

    # Religion / patron deity for priestly classes (reuse char_pdf's deity scan).
    if cls_l in _cp._PRIEST_PATRON_CLASSES:
        bg = (ch.get("deity") or ch.get("background") or "").lower()
        for token, (church, _sym) in _cp._DEITY_MAP.items():
            if token in bg:
                put("religion", _cp._deity_name(token))
                put("patron_deity", _cp._deity_name(token))
                break

    # Ability scores
    for k in ("str", "int", "wis", "dex", "con", "cha"):
        put(k, ab.get(k))

    # Hit points
    hp = state.get("hp", ch.get("hp_max"))
    put("hit_points", hp)
    level = ch.get("level")
    if level == 1:                       # at level 1, total HP == HP gained that level
        put("hp_lvl1", hp)
    con_data = _cp._ability_derived("constitution", ab.get("con"))
    hp_adj = con_data.get("hp_adj")
    if hp_adj not in (None, "", "—", "Normal", "0", 0):
        put("const_adj", hp_adj)
    put("hit_die", _HIT_DICE.get(cls_l))

    # Movement (base / normal)
    put("move_normal", ch.get("movement", "12\""))

    # Thieving skills (the form prints the "%", so fill just the number).
    for skill_name, pct in (ch.get("skills") or {}).items():
        field = _THIEF_SKILL_FIELDS.get(skill_name.strip().lower())
        if field is not None:
            put(field, pct)

    # Derived ability attributes (hit/dam adj, open doors, bonus spells, etc.)
    for field, (ability_full, dkey) in _DERIVED_FIELDS.items():
        ab_short = {"strength": "str", "intelligence": "int", "wisdom": "wis",
                    "dexterity": "dex", "constitution": "con", "charisma": "cha"}[ability_full]
        data = _cp._ability_derived(ability_full, ab.get(ab_short))
        val = data.get(dkey)
        if val not in (None, "", "—", "Normal"):
            put(field, val)

    # Intelligence — sourced from the 1e PHB tables (this is a 1e form). Table I
    # gives additional languages; Table II gives chance-to-know / min / max
    # spells per level (min is 1e-only; 2e dropped it).
    int_score = ab.get("int")
    if int_score not in (None, ""):
        try:
            lang = _INT_1E_LANGUAGES.get(int(int_score))
            if lang is not None:
                put("int_lang", lang)
        except (TypeError, ValueError):
            pass
        magic = _int_1e_magic(int_score)
        if magic:
            put("int_know", magic[0])
            put("int_min", magic[1])
            put("int_max", magic[2])
    return v


def fill(cfg: dict, key: str) -> bytes:
    """Fill the stored clean page-3 blank from character data. Reuses
    char_pdf._fill (clone + bake appearances, poppler/PDFKit safe)."""
    from tools import char_pdf as _cp
    return _cp._fill(PAGE3_BLANK, _field_values(cfg, key))
