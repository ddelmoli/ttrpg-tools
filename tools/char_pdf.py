"""Fill the fillable Classic 1e PDF templates from a campaign character.

The character-sheet template's AcroForm field names are offset from their visible
labels (the box next to "CLASS" is named 'LEVEL', the box next to "RACE" is named
'CLASS', etc.), so the map below is positional — verified against a field-name
render of the template, NOT inferred from the names. Fields whose placement could
not be confirmed are left blank for hand-entry.
"""
from __future__ import annotations

import io
from pathlib import Path

import _campaign as _c
from tools import item_weights as _iw

BASE = Path(__file__).parent.parent
TEMPLATES = BASE / "global" / "sheet_templates"
CHAR_TEMPLATE = TEMPLATES / "character-fillable.pdf"
SPELLBOOK_TEMPLATE = TEMPLATES / "spellbook-fillable.pdf"
_1E_DB = BASE / "global" / "1e.db"

_ABIL = {"str": "STR", "int": "INT", "wis": "WIS", "dex": "DEX",
         "con": "CON", "cha": "CHA"}
# Thief/nature skill name (as stored) -> template field.
_SKILL_FIELDS = {
    "pick pockets": "pickpockets", "open locks": "openlocks",
    "find/remove traps": "traps", "move silently": "movesilently",
    "hide in shadows": "hide", "detect noise": "hearnoise",
    "hear noise": "hearnoise", "climb walls": "climbwalls",
    "read languages": "readlanguages",
}

# The "Item" column down the left side of page 2 (EQUIPMENT CARRIED), top to
# bottom. The template's field names for this column are NON-contiguous — it is
# NOT a clean ItemRow{i}_2 series — so they're listed explicitly, verified
# against a field-position dump of the template. (ItemRow1_2 is actually the
# first MAGIC ITEMS row, which is why inventory[0] used to land in that column.)
_EQUIP_ITEM_FIELDS = (
    ["ItemRow1"]
    + [f"ItemRow{i}_2" for i in range(2, 18)]   # ItemRow2_2 .. ItemRow17_2
    + [f"ItemRow{i}" for i in range(18, 25)]     # ItemRow18 .. ItemRow24
)
# The EQUIPMENT "Weight" column (x=226) is a clean WeightRow1..WeightRow24 series,
# each box sharing the row of the item field above (verified by y-alignment in a
# field-position dump). So inventory[i] -> WeightRow{i+1}.
_EQUIP_WEIGHT_FIELDS = [f"WeightRow{i}" for i in range(1, 25)]

# WEALTH "Carried" column, top to bottom (pp/gp/ep/sp/cp). The field names are
# the offset-gremlin pattern (the platinum box is 'Carried', the rest are
# 'undefined_*' / 'JEWELRY') — verified against a discovery render. The "Stored"
# column (fields literally named Platinum/Gold/Electrum/Silver/Copper) is left
# blank; the party tracks one shared purse, not a per-character stash.
_COIN_CARRIED_FIELDS = {
    "pp": "Carried", "gp": "undefined_17", "ep": "undefined_18",
    "sp": "undefined_19", "cp": "JEWELRY",
}
# Weight totals down the right of the equipment table, plus the wealth subtotal.
_F_TOTAL_EQUIP = "WeightTotal Equipment Weight"
_F_TOTAL_WEALTH = "WeightTotal Wealth Weight"
_F_TOTAL_ALL = "WeightTotal Weight"
_F_WEALTH_WEIGHT = "Total Wealth Weight"   # wealth-section subtotal box
# EXPERIENCE — primary class column ("Class:"/"Level:" header lines aren't
# fillable). 'Gained' = total XP earned, 'Level' = XP needed for the next level.
_F_XP_TOTAL = "Gained"
_F_XP_NEXT = "Level"
# PERSONAL INFORMATION — patron / church / holy symbol for priestly classes.
_F_PATRON = "PatronMatron"
_F_CHURCH = "ChurchGuildOrderSchool"
_F_HOLY_SYMBOL = "Holy Symbol"

# Greyhawk deities a priest's background might name -> (church label, holy
# symbol). Matched case-insensitively on the key token in the background prose;
# first match wins. Used only for cleric/druid/priest/paladin characters with no
# structured deity field, so it degrades to blank when nothing matches. There is
# no local greyhawk.db to query, so these symbols are curated from canon.
_DEITY_MAP = {
    "cuthbert":    ("Church of St. Cuthbert", "Starburst (or cudgel)"),
    "pelor":       ("Church of Pelor", "Sun face"),
    "ehlonna":     ("Grove of Ehlonna", "Unicorn horn"),
    "heironeous":  ("Church of Heironeous", "Lightning bolt"),
    "trithereon":  ("Cult of Trithereon", "Rune of pursuit"),
    "pholtus":     ("Church of Pholtus", "Sun and crescent moon"),
    "rao":         ("Church of Rao", "White heart"),
    "obad-hai":    ("Circle of Obad-Hai", "Oak leaf and acorn"),
    "boccob":      ("Church of Boccob", "Eye within a pentagram"),
}
_PRIEST_PATRON_CLASSES = {"cleric", "druid", "priest", "paladin"}


def _deity_name(token: str) -> str:
    """Display name for a matched deity token. 'cuthbert' -> 'St. Cuthbert'."""
    pretty = {"cuthbert": "St. Cuthbert", "obad-hai": "Obad-Hai"}
    return pretty.get(token, token.title())


def _fmt_weight(lb: float) -> str:
    """Pounds for a sheet box: '' for <= 0, integer when whole, else one dp."""
    if not lb or lb <= 0:
        return ""
    return str(int(lb)) if float(lb).is_integer() else f"{lb:.1f}"


def _next_level_xp(cls: str, level) -> int | None:
    """XP required for (level + 1) in 1e.db's class_levels_1e, or None. The
    campaign is 1st Edition, so thresholds come from the 1e table, not 2e."""
    if not _1E_DB.exists() or not cls or not level:
        return None
    import sqlite3
    try:
        conn = sqlite3.connect(_1E_DB)
        row = conn.execute(
            "SELECT xp_required FROM class_levels_1e "
            "WHERE class_name = ? COLLATE NOCASE AND level = ?",
            (cls.strip(), int(level) + 1),
        ).fetchone()
        conn.close()
        return int(row[0]) if row else None
    except Exception:
        return None


def _char(cfg: dict, key: str) -> dict | None:
    return cfg.get("characters", {}).get(key) or cfg.get("npcs", {}).get(key)


_ASCII_MAP = {"’": "'", "‘": "'", "“": '"', "”": '"',
              "—": "-", "–": "-", "…": "...", " ": " "}


def _ascii_safe(s: str) -> str:
    """Normalise typographic punctuation to ASCII. The form fields render with
    Helvetica/standard encoding, which corrupts curly quotes, en/em dashes, and
    ellipses; map them to safe equivalents before filling."""
    for bad, good in _ASCII_MAP.items():
        s = s.replace(bad, good)
    return s


def _save_value(saves: list, save_type: str):
    for s in saves or []:
        if s.get("type") == save_type:
            return s.get("value")
    return None


# Page-1 derived ability attributes: (template field, ability_scores.data key)
# per ability. The field names are offset from the printed labels, so they were
# verified against a field-position dump of the template. Values come from
# 2e.db; the 1e and 2e ability tables are effectively identical for these
# derived attributes, so they're accurate for 1e campaigns too. Boxes with no
# 2e datum — the STR exceptional-% box, the INT minimum-spells column, and the
# 1e-only resurrection counts — are left blank.
_AB_FULL = {"str": "strength", "int": "intelligence", "wis": "wisdom",
            "dex": "dexterity", "con": "constitution", "cha": "charisma"}
_ABILITY_DERIVED = {
    "str": [("Adj", "hit_prob"), ("Damg", "dmg_adj"), ("Allowed", "weight_allow"),
            ("Doors", "open_doors"), ("Bend", "bend_bars")],
    "int": [("Languages", "languages"), ("Know Spell", "chance_learn"),
            ("SpellsLevel_2", "max_spells")],
    "wis": [("Mental Save", "magic_def_adj"), ("Spell Failure", "spell_fail")],
    "dex": [("Adjustment", "reaction_adj"), ("Adjustment_2", "missile_adj"),
            ("Adjustment_3", "defensive_adj")],
    "con": [("AdjLevel", "hp_adj"), ("System", "sys_shock"), ("Survival", "res_surv")],
    "cha": [("of Henchmen", "max_henchmen"), ("fill_145", "loyalty"),
            ("Adjustment_4", "reaction_adj")],
}

# Spells Usable Per Day grid — primary caster row (row 1), one box per level.
_SPELL_SLOT_FIELDS = {
    1: "1stlevelspell1", 2: "2ndlevelspell1", 3: "3rdlevelspell1",
    4: "4thlevelspell1", 5: "5thlevelspell1", 6: "6thlevelspell1",
    7: "7thlevelspell1", 8: "8thlevelspell1", 9: "9thlevelspell1",
}
# Priest bonus spells (WIS) accumulate from score 13 upward; per-level boxes.
_PRIEST_CLASSES = {"cleric", "druid", "priest", "paladin"}
_BONUS_SPELL_FIELDS = {"1st": "Bonuses", "2nd": "2nd", "3rd": "3rd", "4th": "4th"}

# Turning undead — sheet box per undead type (druids cannot turn). The result
# goes on the fill line ABOVE each printed undead label, and the template's
# field names are offset by one row from the label they sit under, so the value
# field for each undead is the field named after the undead one row up (the two
# header fields cover the top row). Verified against a field-name discovery
# render.
_TURN_CLASSES = {"cleric", "priest", "paladin"}
_TURN_FIELDS = {
    "skeleton": "TURNING UNEAD", "zombie": "undefined_15", "ghoul": "undefined_16",
    "shadow": "Skeleton", "wight": "Zombie", "ghast": "Ghoul",
    "wraith": "Shadow", "mummy": "Wight", "spectre": "Ghast",
    "vampire": "Mummy", "ghost": "Spectre", "lich": "Vampire", "special": "Ghost",
}


def _turning_results(level: int, role: str = "priest") -> dict:
    """{undead alias: result string} for a turner of the given level, from
    2e.db's turning_undead table. Paladins turn as a priest of (level - 2) and
    cannot turn below their 3rd level. Returns {} when unavailable."""
    if not _2E_DB.exists() or not level:
        return {}
    col = int(level) - 2 if role == "paladin" else int(level)
    if col < 1:
        return {}
    import sqlite3, json
    out: dict[str, str] = {}
    try:
        conn = sqlite3.connect(_2E_DB)
        conn.row_factory = sqlite3.Row
        for r in conn.execute("SELECT aliases, results FROM turning_undead"):
            res = json.loads(r["results"])
            val = res[min(col - 1, len(res) - 1)]
            for al in json.loads(r["aliases"]):
                out[al] = val
        conn.close()
    except Exception:
        return {}
    return out


# Weapons of Proficiency list lines (left column top-to-bottom, then right) —
# verified against a marker render. The penalty box is 'undefined_7'; the first
# left line is oddly named 'NonProficiency Penalty'.
_PROF_LIST_FIELDS = ["NonProficiency Penalty", "1_3", "2_3", "3", "4",
                     "1_4", "2_4", "3_2", "4_2", "5"]
# Non-proficiency to-hit penalty by class group (2e/1e are the same here).
_NONPROF_PENALTY = {
    "fighter": "-2", "paladin": "-2", "ranger": "-2",
    "cleric": "-3", "druid": "-3", "priest": "-3",
    "thief": "-3", "rogue": "-3", "bard": "-3", "assassin": "-3",
    "magic-user": "-5", "mage": "-5", "wizard": "-5", "illusionist": "-5",
}
_ARMOR_WORDS = ("armor", "armour", "mail", "plate", "leather", "robe", "hide",
                "brigandine", "scale", "padded", "banded", "splint")


def _find_gear(inventory, kind: str):
    """First inventory item that looks like body armour ('armor') or a shield."""
    for it in inventory or []:
        low = it.lower()
        if kind == "shield" and "shield" in low:
            return it
        if kind == "armor" and "shield" not in low and any(w in low for w in _ARMOR_WORDS):
            return it
    return None


def _ability_derived(ability_full: str, score) -> dict:
    """Derived-attribute dict for an ability at a given score, from 2e.db's
    ability_scores table. Matches an exact score key first, then a range key
    like '4-5'. Returns {} when unavailable."""
    if not _2E_DB.exists() or score in (None, ""):
        return {}
    import sqlite3, json, re
    try:
        s = int(score)
    except (TypeError, ValueError):
        return {}
    try:
        conn = sqlite3.connect(_2E_DB)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT score, data FROM ability_scores WHERE ability = ?",
            (ability_full,)).fetchall()
        conn.close()
    except Exception:
        return {}
    ranged = None
    for r in rows:
        key = str(r["score"])
        if key == str(s):
            return json.loads(r["data"])
        m = re.match(r"^(\d+)-(\d+)$", key)
        if m and int(m.group(1)) <= s <= int(m.group(2)):
            ranged = r["data"]
    return json.loads(ranged) if ranged else {}


def _character_field_values(cfg: dict, key: str) -> dict:
    ch = _char(cfg, key) or {}
    state = _c.load_state(cfg).get("characters", {}).get(key, {})
    ab = ch.get("ability_scores") or {}
    v: dict[str, str] = {}

    def put(field, value):
        if value not in (None, ""):
            v[field] = str(value)

    # Identity (positional names — see module docstring)
    put("Characters name", ch.get("label", key))
    put("LEVEL", ch.get("cls", ""))                 # box beside "CLASS"
    put("MAX LEVEL", ch.get("level", ""))           # box beside "LEVEL"
    put("CLASS", (ch.get("race", "") or "").title())  # box beside "RACE"
    put("undefined_2", ch.get("alignment", ""))     # box beside "ALIGNMENT"
    put("Sex", (ch.get("gender", "") or "").title())
    put("undefined_3", ch.get("movement", "12\""))  # box beside "MOVEMENT"

    # Abilities
    for k, field in _ABIL.items():
        put(field, ab.get(k))

    # Derived ability attributes from the rules tables (bend bars, open doors,
    # hit/damage adj, system shock, bonus spells/henchmen, etc.).
    for ab_short, fields in _ABILITY_DERIVED.items():
        data = _ability_derived(_AB_FULL[ab_short], ab.get(ab_short))
        for field, dkey in fields:
            val = data.get(dkey)
            # "—" / "Normal" both mean "no adjustment" — leave those boxes blank.
            if val not in (None, "", "—", "Normal"):
                put(field, val)

    import re

    # Spells Usable Per Day — primary caster row, from the slot table.
    slots = ch.get("spell_slots") or {}
    if slots:
        put("Spelltype1", ch.get("cls", ""))
        for lvl, field in _SPELL_SLOT_FIELDS.items():
            put(field, slots.get(str(lvl)))

    # Senses / Vision — infravision range pulled from natural abilities.
    for na in ch.get("natural_abilities") or []:
        m = re.search(r"[Ii]nfravision\s+(\d+)", na)
        if m:
            put("undefined_14", f"{m.group(1)} ft")
            break

    # Priest bonus spells (WIS) — cumulative from score 13 up, priests only.
    if (ch.get("cls", "") or "").strip().lower() in _PRIEST_CLASSES and ab.get("wis"):
        counts: dict[str, int] = {}
        for t in range(13, int(ab["wis"]) + 1):
            bs = _ability_derived("wisdom", t).get("bonus_spells", "")
            if bs and bs != "—":
                for tok in re.findall(r"\d(?:st|nd|rd|th)", bs):
                    counts[tok] = counts.get(tok, 0) + 1
        for lvl, field in _BONUS_SPELL_FIELDS.items():
            if counts.get(lvl):
                put(field, counts[lvl])

    # Turning undead — per-undead-type result boxes, priests/paladins only.
    cls_l = (ch.get("cls", "") or "").strip().lower()
    if cls_l in _TURN_CLASSES:
        role = "paladin" if cls_l == "paladin" else "priest"
        results = _turning_results(int(ch.get("level") or 1), role)
        for alias, field in _TURN_FIELDS.items():
            val = results.get(alias)
            if val and val != "—":
                put(field, val)

    # Combat
    put("THAC0", ch.get("thac0"))
    for f in ("AC_2", "ShieldlessAC", "MaximumAC", "ACbase"):
        put(f, ch.get("ac"))
    hp = state.get("hp", ch.get("hp_max"))
    put("WOUNDS", hp)

    # Armour Class — armour / shield / helmet type from carried gear.
    inv = ch.get("inventory") or []
    put("Armortype", _find_gear(inv, "armor"))
    put("Shield type", _find_gear(inv, "shield"))
    for it in inv:
        if "helm" in it.lower():
            put("Helmet Type", it)
            break

    # Weapons of proficiency — count, list (left column then right), and the
    # non-proficiency to-hit penalty by class.
    profs = ch.get("weapon_profs") or []
    if profs:
        put("Number", len(profs))
        for field, w in zip(_PROF_LIST_FIELDS, profs):
            put(field, w)
    put("undefined_7", _NONPROF_PENALTY.get((ch.get("cls", "") or "").strip().lower()))

    # Saving throws (sheet row order: PP&D, Pet/Poly, RSW, Breath, Spell)
    saves = ch.get("saves") or []
    order = ["paralysis_poison_death", "petrify_polymorph", "rod_staff_wand",
             "breath_weapon", "spell"]
    for i, st in enumerate(order, start=1):
        put(f"Save{i}" if i == 1 else f"save{i}", _save_value(saves, st))

    # Weapons — split into melee vs ranged by presence of a range string.
    attacks = ch.get("attacks") or []
    melee = [a for a in attacks if not a.get("range")]
    ranged = [a for a in attacks if a.get("range")]
    for i, a in enumerate(melee[:5], start=1):
        put(f"meleeweapon{i}", a.get("name"))
        put(f"meleedamage{i}", a.get("damage_sm"))
        put(f"meleespeed{i}", a.get("speed"))
        put(f"melleattacksperround{i}", a.get("attacks"))
    for i, a in enumerate(ranged[:5], start=1):
        put(f"rangeweapon{i}", a.get("name"))
        put(f"rof{i}", a.get("attacks"))

    # Thief / nature skills
    for sk_name, pct in (ch.get("skills") or {}).items():
        field = _SKILL_FIELDS.get(sk_name.strip().lower())
        if field:
            put(field, f"{pct}%")

    # Special abilities (numbered lines under "SPECIAL ABILITIES")
    # Left column top-to-bottom (the first line's field is oddly named
    # "SPECIAL ABILITIES"), then the right column.
    sa_fields = ["SPECIAL ABILITIES", "1_8", "2_8", "3_11", "4_4", "5_8",
                 "1_9", "2_9", "3_12", "4_5", "5_9", "6"]
    for field, line in zip(sa_fields, ch.get("natural_abilities") or []):
        put(field, line)

    # Equipment carried — fill the left-side Item column top to bottom.
    for field, item in zip(_EQUIP_ITEM_FIELDS, ch.get("inventory") or []):
        put(field, item)

    # ---- Page 2 ----------------------------------------------------------
    full_state = _c.load_state(cfg)

    # Equipment Weight column + Total Equipment Weight. Resolve each inventory
    # line through the shared item-weight system (so the sheet matches the
    # in-play encumbrance tool); the rows sum to the printed total.
    inventory = ch.get("inventory") or []
    equip_total = 0.0
    for field, raw in zip(_EQUIP_WEIGHT_FIELDS, inventory):
        base, qty = _iw.split_inventory_qty(str(raw))
        lb = _iw.resolve_weight(base)["lb"] * qty
        equip_total += lb
        put(field, _fmt_weight(lb))
    put(_F_TOTAL_EQUIP, _fmt_weight(equip_total))

    # Wealth — the party shares one coin pool (state['coin']); mirror it onto
    # the sheet's Carried column. Only positive denominations render, so zero
    # rows and any transient negative (debt) value stay blank.
    coin = full_state.get("coin") or {}
    coin_count = 0
    for denom, field in _COIN_CARRIED_FIELDS.items():
        n = coin.get(denom)
        if isinstance(n, (int, float)) and n > 0:
            put(field, int(n))
            coin_count += int(n)
    # Coins weigh 10 to the pound (1e and 2e alike).
    wealth_weight = coin_count / 10.0
    if coin_count:
        put(_F_WEALTH_WEIGHT, _fmt_weight(wealth_weight))
        put(_F_TOTAL_WEALTH, _fmt_weight(wealth_weight))
    put(_F_TOTAL_ALL, _fmt_weight(equip_total + wealth_weight))

    # Experience — total XP earned and the next-level threshold (1e table).
    xp = state.get("xp")
    if xp is not None:
        put(_F_XP_TOTAL, int(xp))
    nxt = _next_level_xp(ch.get("cls", ""), ch.get("level"))
    put(_F_XP_NEXT, nxt)

    # Personal information — patron / church / holy symbol for priestly classes,
    # derived from a deity named in the background (no structured deity field).
    if cls_l in _PRIEST_PATRON_CLASSES:
        bg = (ch.get("deity") or ch.get("background") or "").lower()
        for token, (church, symbol) in _DEITY_MAP.items():
            if token in bg:
                put(_F_PATRON, _deity_name(token))
                put(_F_CHURCH, church)
                put(_F_HOLY_SYMBOL, symbol)
                break

    return v


def _fill(template: Path, values: dict) -> bytes:
    """Fill an AcroForm template and bake appearance streams into the result.

    The templates ship with example data, so we first clear every text field
    (-> "") then overlay our values, and let pypdf regenerate each field's
    appearance stream (``auto_regenerate=False`` — it bakes ``/AP`` without
    setting ``/NeedAppearances``).

    Two non-obvious things this has to get right:

    1. **Preserve /OCProperties** by cloning the whole document
       (``clone_document_from_reader``) rather than ``append()``. These
       templates hide an offset duplicate-label layer behind an optional-content
       group that is OFF by default; ``append()`` drops ``/OCProperties``, so
       viewers that render unknown OCGs (Preview/PDFKit) show that hidden layer
       as a ghosted double-image. Cloning keeps the layer's OFF state intact.
    2. **Strip stale /AP and normalise /DA before regenerating.** Some widgets
       carry a malformed existing appearance (an ``/AP /N`` that resolves to a
       null object) that crashes pypdf's appearance generator — deleting every
       widget's ``/AP`` first forces a clean regeneration. Many fields also ship
       a broken default appearance, ``//Helvetica 12 Tf`` (double-slash font
       name + a fixed 12pt size), which renders oversized in the short boxes and
       triggers font-fallback warnings; resetting every explicit ``/DA`` to the
       standard ``/Helv 0 Tf`` (auto-fit) makes the text size consistent.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, TextStringObject
    reader = PdfReader(str(template))
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)

    all_fields = reader.get_fields() or {}
    merged = {n: "" for n, f in all_fields.items() if f.get("/FT") == "/Tx"}
    merged.update(values)
    merged = {k: _ascii_safe(str(v)) for k, v in merged.items()}

    # Drop stale appearance streams and repair broken default appearances on
    # every field/widget, so the regenerator starts clean and sizes uniformly.
    def _sanitize(ref):
        obj = ref.get_object()
        if "/AP" in obj:
            del obj[NameObject("/AP")]
        if "/DA" in obj:
            obj[NameObject("/DA")] = TextStringObject("/Helv 0 Tf 0 g")
        for kid in obj.get("/Kids", []):
            _sanitize(kid)

    acro = writer._root_object.get("/AcroForm")
    for f in (acro.get("/Fields", []) if acro else []):
        _sanitize(f)
    for page in writer.pages:
        for a in (page.get("/Annots") or []):
            _sanitize(a)
        # non-text fields and names absent from a page are ignored.
        writer.update_page_form_field_values(page, merged, auto_regenerate=False)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def fill_character_sheet(cfg: dict, key: str) -> bytes:
    return _fill(CHAR_TEMPLATE, _character_field_values(cfg, key))


def is_caster(cfg: dict, key: str) -> bool:
    ch = _char(cfg, key) or {}
    return bool(ch.get("spell_slots") or ch.get("memorized_spells"))


_2E_DB = BASE / "global" / "2e.db"


def _spell_details(name: str) -> dict:
    """Best-effort spell stats from 2e.db (edition-neutral enough for the book)."""
    if not _2E_DB.exists():
        return {}
    import sqlite3
    try:
        conn = sqlite3.connect(_2E_DB)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM spells WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)
        ).fetchone()
        conn.close()
        return dict(row) if row else {}
    except Exception:
        return {}


def _spellbook_field_values(cfg: dict, key: str) -> dict:
    """Fill the 8-slot spellbook page from the character's memorized spells,
    pulling per-spell stats from the spell DB where available."""
    ch = _char(cfg, key) or {}
    spells = ch.get("memorized_spells") or []
    v: dict[str, str] = {}
    # The no-suffix 'Spell Name' field is the top "Character:" header (book owner).
    # The eight spell entries are slots 2..8 (suffix _2.._8) plus a no-suffix
    # detail row whose name/level boxes don't render — so spells go in slots 2-8.
    v["Spell Name"] = ch.get("label", key)
    for i, spell in enumerate(spells[:7]):
        slot = i + 2
        sfx = f"_{slot}"
        v[f"Spell Name{slot}"] = spell
        d = _spell_details(spell)
        if not d:
            continue
        comps = "".join(c for c, on in
                        (("V", d.get("verbal")), ("S", d.get("somatic")),
                         ("M", d.get("material"))) if on)
        for col, field in (("level", "Level"), ("range", "Range"),
                           ("duration", "Duration"), ("casting_time", "Casting Time"),
                           ("aoe", "Area of Effect"), ("save", "Saving Throw"),
                           ("description", "Description")):
            val = d.get(col)
            if val not in (None, ""):
                v[f"{field}{sfx}"] = str(val)[:600]
        if comps:
            v[f"Components{sfx}"] = comps
    return v


def fill_spellbook(cfg: dict, key: str) -> bytes:
    return _fill(SPELLBOOK_TEMPLATE, _spellbook_field_values(cfg, key))
