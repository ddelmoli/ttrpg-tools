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

BASE = Path(__file__).parent.parent
TEMPLATES = BASE / "global" / "sheet_templates"
CHAR_TEMPLATE = TEMPLATES / "character-fillable.pdf"
SPELLBOOK_TEMPLATE = TEMPLATES / "spellbook-fillable.pdf"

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


def _char(cfg: dict, key: str) -> dict | None:
    return cfg.get("characters", {}).get(key) or cfg.get("npcs", {}).get(key)


def _save_value(saves: list, save_type: str):
    for s in saves or []:
        if s.get("type") == save_type:
            return s.get("value")
    return None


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

    # Combat
    put("THAC0", ch.get("thac0"))
    for f in ("AC_2", "ShieldlessAC", "MaximumAC", "ACbase"):
        put(f, ch.get("ac"))
    hp = state.get("hp", ch.get("hp_max"))
    put("WOUNDS", hp)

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
    sa_fields = ["1_8", "2_8", "3_11", "4_4", "5_8",
                 "1_9", "2_9", "3_12", "4_5", "5_9", "6"]
    for field, line in zip(sa_fields, ch.get("natural_abilities") or []):
        put(field, line)

    # Equipment carried (Item / Weight rows)
    for i, item in enumerate((ch.get("inventory") or [])[:24], start=1):
        put(f"ItemRow{i}_2", item)

    return v


def _fill(template: Path, values: dict) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, BooleanObject, TextStringObject
    reader = PdfReader(str(template))
    writer = PdfWriter()
    writer.append(reader)
    # The templates ship with example data in many fields — clear every text
    # field first, then write only our values, so nothing stray remains.
    all_fields = reader.get_fields() or {}
    merged = {n: "" for n, f in all_fields.items() if f.get("/FT") == "/Tx"}
    merged.update(values)

    acro = writer._root_object["/AcroForm"]
    acro[NameObject("/NeedAppearances")] = BooleanObject(True)

    # Set each field's value directly and drop its stale appearance stream so
    # viewers regenerate it (NeedAppearances). pypdf's high-level updater chokes
    # on these particular templates, so we walk the field tree ourselves.
    def _apply(field_ref):
        fld = field_ref.get_object()
        name = fld.get("/T")
        if name is not None and str(name) in merged:
            fld[NameObject("/V")] = TextStringObject(str(merged[str(name)]))
            if "/AP" in fld:
                del fld[NameObject("/AP")]
        for kid in fld.get("/Kids", []):
            _apply(kid)

    for f in acro.get("/Fields", []):
        _apply(f)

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
