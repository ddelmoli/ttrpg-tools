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
PAGE4_BLANK = CLEAN_DIR / "personal-info-page4.pdf"
PAGE5_BLANK = CLEAN_DIR / "adventure-record-page5.pdf"

# Source scan page indices (0-based). Pages 4-5 are printed in blue/cyan and are
# recoloured to black (see _blue_to_black) before use. Page 5 is also stored
# portrait with /Rotate 90 and is rotated to landscape.
_SCAN_PAGE3 = 2
_SCAN_PAGE4 = 3
_SCAN_PAGE5 = 4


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
    ("hit_points",      (74, 217, 116, 228)),   # total, in the trapezoid box
    ("const_adj",       (128, 221, 178, 232)),  # CON hp adjustment
    ("hit_die",         (176, 221, 200, 232)),  # hit die type, between the "( )"
    ("hp_lvl1",         (284, 218, 301, 229)),  # HP gained at level 1
    # Movement
    ("move_normal",     (522, 570, 563, 581)),
    # Thieving skills — the bottom "THIEVING SKILLS ADJUSTMENTS" row. Each box
    # is [value][printed %]; the number goes just left of the %. Box borders
    # located by vertical-rule detection.
    ("skill_pick",   (101, 65, 116, 74)), ("skill_open",   (162, 65, 177, 74)),
    ("skill_traps",  (221, 65, 236, 74)), ("skill_silent", (281, 65, 296, 74)),
    ("skill_hide",   (342, 65, 357, 74)), ("skill_noise",  (402, 65, 417, 74)),
    ("skill_climb",  (462, 65, 478, 74)), ("skill_read",   (525, 65, 541, 74)),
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

# Weapons table (bottom of page) — 7 rows. Columns: WEAPONS / MAG.ADJ /
# SPACE-RANGES / SPEED / the 9-cell WEAPON-ADJUSTMENT-VS-ARMOR-CLASS matrix
# (AC 10..2) / DAMAGE S-M/L. Row centres and column x-ranges from grid/rule
# detection. Field names: w{row}_{col} (col = name/space/speed/damage/ac10..ac2).
_WEAP_ROW_Y = [(319, 327), (308, 316), (297, 305), (285, 293),
               (274, 282), (262, 270), (251, 259)]
_WEAP_TEXT_COLS = {"name": (72, 185), "space": (223, 287),
                   "speed": (291, 321), "damage": (456, 556)}
_WEAP_AC_CENTERS = {"ac10": 334, "ac9": 348, "ac8": 362, "ac7": 375, "ac6": 389,
                    "ac5": 402, "ac4": 416, "ac3": 429, "ac2": 443}
for _ri, (_y0, _y1) in enumerate(_WEAP_ROW_Y):
    for _col, (_x0, _x1) in _WEAP_TEXT_COLS.items():
        PAGE3_FIELDS.append((f"w{_ri}_{_col}", (_x0, _y0, _x1, _y1)))
    # AC-matrix cells hold 2-digit numbers in a ~13pt-wide cell; keep them short
    # (auto-font fits height) so the digits don't clip.
    _cy = (_y0 + _y1) / 2
    for _col, _cx in _WEAP_AC_CENTERS.items():
        PAGE3_FIELDS.append((f"w{_ri}_{_col}", (_cx - 6.5, _cy - 2.7, _cx + 6.5, _cy + 2.7)))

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

# --- Page-4 field spec (personal information) --------------------------------
# Data-driven: the Character Sketch box gets the ink portrait (stamped, see
# fill_page4) and PATRON is auto-filled for priests. Everything else is an
# empty (invisible-border) text field over a printed write-in line, for
# hand-entry. The Relations & Followers table is left for hand-entry.
# Line positions located by horizontal-rule detection on the black scan.
PAGE4_SKETCH_RECT = (229, 616, 372, 743)   # drawing area below the label
PAGE4_FIELDS: list[tuple[str, tuple[float, float, float, float]]] = [
    ("parentage",       (115, 595, 290, 606)),
    ("family",          (400, 595, 575, 606)),
    ("family_history1", (181, 580, 575, 591)),
    ("family_history2", (78, 566, 575, 577)),
    ("family_history3", (78, 553, 575, 564)),
    ("family_history4", (78, 538, 575, 549)),
    ("family_history5", (78, 525, 575, 536)),
    ("family_history6", (78, 511, 575, 522)),
    ("family_history7", (78, 497, 575, 508)),
    ("family_history8", (78, 483, 575, 494)),
    ("family_history9", (78, 468, 575, 479)),
    ("family_allies",   (133, 454, 360, 465)),
    ("family_land",     (520, 454, 575, 465)),
    ("family_foes",     (128, 427, 360, 438)),
    ("patron",          (85, 409, 200, 420)),    # auto-filled for priests
    ("conditions",      (208, 409, 305, 420)),
    ("weaknesses",      (138, 392, 360, 403)),
    ("desires",         (138, 376, 360, 387)),
    ("hatreds",         (133, 360, 360, 371)),
]

# --- Page-5 field spec (Adventure Record, landscape 792x612pt) ---------------
# A current-state snapshot. Filled in chunks (see _page5_values); positions from
# grid/rule detection on the rotated black scan. Coverage so far: identity +
# campaign. Player name / age / location have no campaign data -> hand-entry.
PAGE5_FIELDS: list[tuple[str, tuple[float, float, float, float]]] = [
    ("name",      (40, 530, 178, 549)),
    ("class",     (72, 509, 160, 519)),
    ("level",     (165, 509, 207, 519)),
    ("race",      (97, 495, 230, 505)),
    ("alignment", (137, 481, 265, 491)),
    ("campaign",  (492, 571, 705, 582)),
    # Combat core
    ("ac",         (40, 245, 60, 257)),    # in the AC shield
    ("hit_points", (38, 216, 62, 228)),    # in the HP trapezoid
    # Saving throws — values in the circles (top to bottom). Kept short so the
    # auto-font fits 2-digit numbers in the small circles.
    ("save_spell",   (381, 107, 397, 114)),
    ("save_breath",  (381, 119, 397, 126)),
    ("save_rod",     (381, 131, 397, 138)),
    ("save_petrify", (381, 143, 397, 150)),
    ("save_poison",  (381, 155, 397, 162)),
]


def _add_fields_and_write(writer, fields, out_path: Path) -> Path:
    """Attach flat AcroForm text-field widgets (from a (name, rect) list) to the
    writer's first page and write the result. Shared by the page builders."""
    from pypdf.generic import (DictionaryObject, NameObject, NumberObject,
        TextStringObject, ArrayObject, BooleanObject, FloatObject)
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


def build_blank(src_scan_pdf: str | Path, out_path: Path = PAGE3_BLANK,
                fields=PAGE3_FIELDS, page_index: int = _SCAN_PAGE3) -> Path:
    """Create a clean fillable blank: the scanned form page as the background
    plus our own flat AcroForm text fields. Returns the written path."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(src_scan_pdf))
    writer = PdfWriter()
    writer.add_page(reader.pages[page_index])
    return _add_fields_and_write(writer, fields, out_path)


def _blue_to_black(cmyk_image, black=90, white=215):
    """Recolour a blue/cyan-ink scan to black on white. The folder's blue pages
    are stored as (Adobe-inverted) CMYK JPEGs. De-invert, take the red channel
    (cyan/blue ink absorbs red, so it reads dark while paper reads light), and
    apply a levels curve [black, white] -> [0, 255] to snap the ink to black.
    Page 4 has a white paper background (black=90, white=215); page 5 has a cyan
    *background* that needs a lower white point (~110, 175) to wash to white.
    Returns an 'L' (greyscale) PIL image at the source resolution."""
    from PIL import ImageChops
    red = ImageChops.invert(cmyk_image).convert("RGB").split()[0]
    span = max(1, white - black)
    return red.point(lambda v: 0 if v <= black else
                     (255 if v >= white else int((v - black) * 255 / span)))


def _extract_scan_image(src_pdf: str | Path, page_index: int):
    """Return the first /Image XObject on a source page as a PIL image."""
    from pypdf import PdfReader
    from PIL import Image
    import io as _io
    page = PdfReader(str(src_pdf)).pages[page_index]
    xobj = page["/Resources"]["/XObject"].get_object()
    for obj in xobj.values():
        o = obj.get_object()
        if o.get("/Subtype") == "/Image":
            return Image.open(_io.BytesIO(o.get_data()))
    raise ValueError(f"no image on page {page_index}")


def build_page4_blank(src_scan_pdf: str | Path, out_path: Path = PAGE4_BLANK,
                      fields=PAGE4_FIELDS) -> Path:
    """Build the page-4 (personal info) fillable blank: recolour the blue scan to
    black, embed it as a letter-sized page background, then add the fields. The
    1700x2200 image embeds at 200dpi -> exactly 612x792pt (US Letter)."""
    import io as _io
    from pypdf import PdfReader, PdfWriter
    black = _blue_to_black(_extract_scan_image(src_scan_pdf, _SCAN_PAGE4))
    buf = _io.BytesIO()
    black.convert("RGB").save(buf, format="PDF", resolution=200.0)
    buf.seek(0)
    writer = PdfWriter()
    writer.add_page(PdfReader(buf).pages[0])
    return _add_fields_and_write(writer, fields, out_path)


def build_page5_blank(src_scan_pdf: str | Path, out_path: Path = PAGE5_BLANK,
                      fields=PAGE5_FIELDS) -> Path:
    """Build the page-5 (Adventure Record) fillable blank. Page 5 is a cyan sheet
    stored portrait with /Rotate 90, so: recolour cyan->black, rotate clockwise
    to its readable landscape orientation, embed at 200dpi (2200x1700 ->
    792x612pt, landscape Letter), then add the fields."""
    import io as _io
    from pypdf import PdfReader, PdfWriter
    from PIL import Image
    black = _blue_to_black(_extract_scan_image(src_scan_pdf, _SCAN_PAGE5),
                           black=110, white=175)
    black = black.transpose(Image.ROTATE_270)   # clockwise 90, matches /Rotate 90
    buf = _io.BytesIO()
    black.convert("RGB").save(buf, format="PDF", resolution=200.0)
    buf.seek(0)
    writer = PdfWriter()
    writer.add_page(PdfReader(buf).pages[0])
    return _add_fields_and_write(writer, fields, out_path)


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

    # Weapons table — name / speed / range / damage (S-M / L), plus the
    # WEAPON-ADJUSTMENT-VS-ARMOR-CLASS matrix (the roll to hit each AC =
    # THAC0 - AC). MAG.ADJ is left for hand-entry.
    for ri, atk in enumerate((ch.get("attacks") or [])[:7]):
        put(f"w{ri}_name", atk.get("name"))
        put(f"w{ri}_speed", atk.get("speed"))
        if atk.get("range"):
            put(f"w{ri}_space", atk.get("range"))
        dsm, dl = atk.get("damage_sm"), atk.get("damage_l")
        if dsm:
            put(f"w{ri}_damage", f"{dsm} / {dl}" if dl and dl != dsm else dsm)
        thac0 = atk.get("thac0")
        if thac0 not in (None, ""):
            for ac in range(2, 11):
                put(f"w{ri}_ac{ac}", int(thac0) - ac)
    return v


def fill(cfg: dict, key: str) -> bytes:
    """Fill the stored clean page-3 blank from character data. Reuses
    char_pdf._fill (clone + bake appearances, poppler/PDFKit safe)."""
    from tools import char_pdf as _cp
    return _cp._fill(PAGE3_BLANK, _field_values(cfg, key))


def _deity_name_for(cfg: dict, key: str) -> str | None:
    """Deity name for a priestly character, derived from a god named in the
    background (reuses char_pdf's curated Greyhawk scan). None otherwise."""
    from tools import char_pdf as _cp
    ch = _cp._char(cfg, key) or {}
    if (ch.get("cls", "") or "").strip().lower() not in _cp._PRIEST_PATRON_CLASSES:
        return None
    bg = (ch.get("deity") or ch.get("background") or "").lower()
    for token in _cp._DEITY_MAP:
        if token in bg:
            return _cp._deity_name(token)
    return None


def fill_page4(cfg: dict, key: str) -> bytes:
    """Fill the page-4 (personal info) blank: stamp the OSR ink portrait into
    the Character Sketch box and auto-fill PATRON for priests. All other fields
    are left empty for hand-entry."""
    from tools import char_pdf as _cp
    values = {}
    deity = _deity_name_for(cfg, key)
    if deity:
        values["patron"] = deity
    stamps = []
    portrait = _cp._portrait_path(cfg, key)
    if portrait:
        sketch = _cp._pen_and_ink(portrait, box=PAGE4_SKETCH_RECT, cover=True,
                                  crop_anchor=0.25)   # keep faces, trim bottom
        if sketch is not None:
            stamps.append((0, sketch, PAGE4_SKETCH_RECT))  # single page
    return _cp._fill(PAGE4_BLANK, values, stamps=stamps)


def _page5_values(cfg: dict, key: str) -> dict:
    """Map character data onto the page-5 (Adventure Record) field names."""
    import _campaign as _c
    from tools import char_pdf as _cp
    ch = _cp._char(cfg, key) or {}
    state = _c.load_state(cfg).get("characters", {}).get(key, {})
    v: dict[str, str] = {}

    def put(field, value):
        if value not in (None, ""):
            v[field] = str(value)

    put("name", ch.get("label", key))
    put("class", ch.get("cls"))
    put("level", ch.get("level"))
    put("race", (ch.get("race", "") or "").title())
    put("alignment", ch.get("alignment"))
    put("campaign", cfg.get("name") or cfg.get("_name"))
    # Combat core
    put("ac", ch.get("ac"))
    put("hit_points", state.get("hp", ch.get("hp_max")))
    saves = ch.get("saves") or []
    put("save_poison", _cp._save_value(saves, "paralysis_poison_death"))
    put("save_petrify", _cp._save_value(saves, "petrify_polymorph"))
    put("save_rod", _cp._save_value(saves, "rod_staff_wand"))
    put("save_breath", _cp._save_value(saves, "breath_weapon"))
    put("save_spell", _cp._save_value(saves, "spell"))
    return v


def fill_page5(cfg: dict, key: str) -> bytes:
    """Fill the page-5 (Adventure Record) blank — a current-state snapshot. The
    loose SPELLS-MEMORIZED section is left blank: spells are carried by the
    separate structured spellbook (char_pdf.fill_spellbook), appended when the
    record is assembled."""
    from tools import char_pdf as _cp
    return _cp._fill(PAGE5_BLANK, _page5_values(cfg, key))
