"""Campaign state management — imported by all tool modules."""
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

BASE_DIR      = Path(__file__).parent
CAMPAIGNS_DIR = BASE_DIR / "campaigns"
ACTIVE_FILE   = BASE_DIR / ".active"
_2E_DB        = BASE_DIR / "global" / "2e.db"
_1E_DB        = BASE_DIR / "global" / "1e.db"

# Canonical AD&D 2e saving-throw order. The sheet renderer (dashboard._saves_grid)
# keys panel boxes off these identifiers — keep them in sync.
SAVE_TYPES = (
    "paralysis_poison_death",
    "rod_staff_wand",
    "petrify_polymorph",
    "breath_weapon",
    "spell",
)


def normalize_saves(saves) -> list[dict]:
    """Coerce a saves value into the canonical [{type, value}, ...] shape.
    Accepts None, a positional list of 5 ints, a list of {type, value} dicts,
    or a mix. Unrecognised entries are dropped; the result preserves SAVE_TYPES
    order."""
    if not saves:
        return []
    if all(isinstance(s, (int, float)) for s in saves):
        return [{"type": t, "value": int(v)} for t, v in zip(SAVE_TYPES, saves)]
    by_type: dict[str, int] = {}
    for s in saves:
        if isinstance(s, dict) and s.get("type") in SAVE_TYPES and s.get("value") is not None:
            by_type[s["type"]] = int(s["value"])
    return [{"type": t, "value": by_type[t]} for t in SAVE_TYPES if t in by_type]


def base_saves_for(cls: str, level: int, ruleset_: str | None = None) -> list[dict]:
    """Class+level base saves in canonical shape. Edition-aware: 1e campaigns
    read global/1e.db (OSRIC tables), 2e campaigns read global/2e.db. ``ruleset_``
    overrides detection (else inferred from the active campaign). Returns []
    when the class is unknown or the db is missing — caller picks the fallback."""
    rs = (ruleset_ or ruleset()).lower()
    if rs == "1e":
        return _base_saves_1e(cls, level)
    if not _2E_DB.exists() or not cls or not level:
        return []
    import sqlite3
    try:
        conn = sqlite3.connect(_2E_DB)
        row = conn.execute(
            "SELECT save_paralysis, save_rsw, save_petrify, save_breath, save_spell "
            "FROM class_levels cl JOIN classes c ON c.id = cl.class_id "
            "WHERE lower(c.name) = lower(?) AND cl.level = ?",
            (cls, int(level)),
        ).fetchone()
        conn.close()
    except Exception:
        return []
    if not row:
        return []
    return normalize_saves(list(row))


def _class_group_1e(cls: str, kind: str = "save") -> str | None:
    """Map a class name to its 1e save_group / attack_group, or None."""
    if not _1E_DB.exists() or not cls:
        return None
    import sqlite3
    col = "save_group" if kind == "save" else "attack_group"
    try:
        conn = sqlite3.connect(_1E_DB)
        row = conn.execute(
            f"SELECT {col} FROM class_group_1e WHERE lower(class_name)=lower(?)",
            (cls.strip(),)).fetchone()
        conn.close()
    except Exception:
        return None
    return row[0] if row else None


def _base_saves_1e(cls: str, level: int) -> list[dict]:
    """1e base saves for a class+level (positional ppd/rsw/petr/breath/spell)."""
    grp = _class_group_1e(cls, "save")
    if not grp or not level:
        return []
    import sqlite3
    try:
        conn = sqlite3.connect(_1E_DB)
        row = conn.execute(
            "SELECT ppd, rsw, petr, breath, spell FROM saves_1e "
            "WHERE class_group=? AND lvl_min<=? AND lvl_max>=? LIMIT 1",
            (grp, int(level), int(level))).fetchone()
        conn.close()
    except Exception:
        return []
    return normalize_saves(list(row)) if row else []


def thac0_1e(cls: str, level: int) -> int | None:
    """1e to-hit Armour Class 0 for a class+level, or None if unknown."""
    grp = _class_group_1e(cls, "attack")
    if not grp or not level:
        return None
    import sqlite3
    try:
        conn = sqlite3.connect(_1E_DB)
        row = conn.execute(
            "SELECT thac0 FROM attack_1e "
            "WHERE class_group=? AND lvl_min<=? AND lvl_max>=? LIMIT 1",
            (grp, int(level), int(level))).fetchone()
        conn.close()
    except Exception:
        return None
    return int(row[0]) if row else None



# Sheet skill name (lowercased) -> thief_skills_1e column.
_THIEF_SKILL_COLUMNS = {
    "pick pockets": "pick_pockets", "open locks": "open_locks",
    "find/remove traps": "find_traps", "find traps": "find_traps",
    "move silently": "move_silently", "hide in shadows": "hide_shadows",
    "hear noise": "hear_noise", "detect noise": "hear_noise",
    "climb walls": "climb_walls", "read languages": "read_languages",
}
# Levels subtracted to get the effective thief level (PHB pp. 29-30).
_THIEF_LEVEL_OFFSET_1E = {"thief": 0, "monk": 0, "assassin": 2}
# Read languages has no base chance before 4th level, so its racial penalty
# (PHB p. 28) first applies when the skill is gained.
_READ_LANGUAGES_RACE_1E = {"dwarf": -5, "halfling": -5, "half-orc": -10}


def _row_1e(sql: str, args: tuple) -> dict | None:
    """First row of a 1e.db query as a dict, or None if missing/unreadable."""
    if not _1E_DB.exists():
        return None
    import sqlite3
    try:
        conn = sqlite3.connect(_1E_DB)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(sql, args).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return dict(row) if row else None


def _thief_base_1e(cls: str, level: int, race: str) -> dict | None:
    """Base thief percentages for a class+level, or None if not a thief type."""
    offset = _THIEF_LEVEL_OFFSET_1E.get(cls.strip().lower())
    if offset is None:
        return None
    row = _row_1e("SELECT * FROM thief_skills_1e WHERE level <= ? "
                  "ORDER BY level DESC LIMIT 1", (max(1, level - offset),))
    if row and row["read_languages"]:
        row["read_languages"] += _READ_LANGUAGES_RACE_1E.get(race.strip().lower(), 0)
    return row


def apply_level_change_1e(char: dict, old: int, new: int,
                          explicit: set[str] = frozenset()) -> dict:
    """Move a 1e character's THAC0, saves and thief skills from level old to new.

    Adds the difference between the two table rows to the stored numbers rather
    than overwriting them, so racial, magic and house-rule bonuses survive. Works
    in both directions (level drain). Fields named in `explicit` are left alone.

    Mutates char. Returns {"changed": {field: "old -> new"}, "reminders": [...]}.
    """
    cls, race = char.get("cls") or "", char.get("race") or ""
    changed: dict[str, str] = {}
    reminders: list[str] = []

    def note(label, before, after):
        if before != after:
            changed[label] = f"{before} -> {after}"

    if "thac0" not in explicit:
        a, b = thac0_1e(cls, old), thac0_1e(cls, new)
        if a is None or b is None or char.get("thac0") is None:
            reminders.append(f"THAC0 not updated: no 1e attack table for '{cls}'.")
        else:
            before = char["thac0"]
            char["thac0"] = before + b - a
            note("THAC0", before, char["thac0"])
            if "attacks" not in explicit:  # per-weapon THAC0 shown on the sheet
                for atk in char.get("attacks") or []:
                    if isinstance(atk, dict) and isinstance(atk.get("thac0"), int):
                        atk["thac0"] += b - a

    if "saves" not in explicit:
        a = {s["type"]: s["value"] for s in _base_saves_1e(cls, old)}
        b = {s["type"]: s["value"] for s in _base_saves_1e(cls, new)}
        if not a or not b or not char.get("saves"):
            reminders.append(f"Saves not updated: no 1e save table for '{cls}'.")
        else:
            char["saves"] = normalize_saves(char["saves"])
            for s in char["saves"]:
                if s["type"] in a and s["type"] in b:
                    before = s["value"]
                    s["value"] = before + b[s["type"]] - a[s["type"]]
                    note(f"save: {s['type']}", before, s["value"])

    if "skills" not in explicit and char.get("skills"):
        a, b = _thief_base_1e(cls, old, race), _thief_base_1e(cls, new, race)
        if a and b:
            for name, before in char["skills"].items():
                col = _THIEF_SKILL_COLUMNS.get(name.strip().lower())
                if col is None:
                    reminders.append(f"Skill '{name}' is not a 1e thief skill; not updated.")
                    continue
                after = max(0, round(before + b[col] - a[col], 1))
                after = int(after) if after == int(after) else after
                char["skills"][name] = after
                note(name, before, after)
        else:
            reminders.append(f"Skills not updated: no 1e thief table for '{cls}'.")

    q = ("SELECT hit_dice, attacks, spell_slots FROM class_levels_1e "
         "WHERE lower(class_name) = lower(?) AND level = ?")
    a, b = _row_1e(q, (cls, old)), _row_1e(q, (cls, new))
    if "hp" not in explicit:
        dice = f" ({a['hit_dice']} -> {b['hit_dice']} hit dice)" if a and b else ""
        reminders.append(f"Hit points: roll and pass hp{dice}.")
    if a is None or b is None:
        reminders.append(f"No 1e class row for '{cls}' at level {old} or {new}: "
                         "check spell slots and attacks per round by hand.")
    else:
        if "spell_slots" not in explicit and a["spell_slots"] != b["spell_slots"]:
            text = f"Spell slots: base table is now {b['spell_slots'] or 'none'}"
            if cls.strip().lower() in ("cleric", "druid"):
                text += ", plus any bonus spells for high Wisdom"
            reminders.append(text + ". Pass spell_slots.")
        if a["attacks"] != b["attacks"]:
            reminders.append(f"Attacks per round: {a['attacks']} -> {b['attacks']}. "
                             "Update the attacks list.")
        if cls.strip().lower() == "ranger" and max(old, new) >= 9:
            reminders.append("Ranger magic-user spells (9th+) are not in the table: "
                             "see PHB p. 25.")
    return {"changed": changed, "reminders": reminders}


# DMG p. 75, Attack Matrix II: (highest whole Hit Dice in the column, THAC0).
_MONSTER_THAC0_1E = [(3, 16), (5, 15), (7, 13), (9, 12), (11, 10), (13, 9), (15, 8)]


def _parse_hit_dice(text: str) -> tuple[float, int] | None:
    """Parse a stat-block Hit Dice entry to (dice, plus-or-minus), else None.
    '4+1' -> (4, 1); '1-1' -> (1, -1); a range like '3-8' uses its low end;
    '1-4 hp' becomes a fraction of a die at 4.5 hit points each."""
    import re
    s = text.replace("&nbsp;", " ").replace("\u2044", "/").strip().lower().lstrip("(")
    m = re.match(r"(\d+)(?:\s*-\s*(\d+)|d(\d+))?\s*(?:hp|hit points?)", s)
    if m:
        low, high, die = (int(g) if g else None for g in m.groups())
        average = low * (die + 1) / 2 if die else (low + (high or low)) / 2
        return average / 4.5, 0
    if re.match(r"[\u00bc\u00bd\u00be]|1\s*/\s*\d|0?\.\d", s):
        return 0.5, 0
    m = re.match(r"(\d+)(?:\s*([+-])\s*(\d+))?", s)
    if not m:
        return None
    dice, sign, mod = int(m.group(1)), m.group(2), int(m.group(3) or 0)
    if sign == "-":
        return dice, (-mod if mod <= dice else 0)
    return dice, mod


def thac0_1e_monster(hd) -> int | None:
    """1e monster to-hit AC0 by Hit Dice, from the DMG's own monster matrix (not
    the fighter table). Accepts a number or a stat-block string such as '4+1'
    or '1-4 hit points'. Returns None if the Hit Dice can't be parsed.

    Under one die gives 21: the matrix prints 20 against AC 0 because 20 repeats,
    but it needs 11 to hit AC 10."""
    if hd is None:
        return None
    parsed = _parse_hit_dice(hd) if isinstance(hd, str) else (float(hd), 0)
    if parsed is None:
        return None
    dice, mod = parsed
    if dice < 1:
        return 21
    dice = int(dice)
    if mod > 3:  # "Any plus above +3 equals another hit die"
        dice, mod = dice + 1, 0
    if dice == 1:
        return 20 if mod < 0 else 18 if mod > 0 else 19
    return next((t for cap, t in _MONSTER_THAC0_1E if dice <= cap), 7)


_cache: dict | None = None
_cache_mtime: float = 0.0
_state_cache: dict[str, tuple[float, dict]] = {}  # name -> (mtime, state)


def _invalidate():
    global _cache, _cache_mtime
    _cache = None
    _cache_mtime = 0.0
    _state_cache.clear()


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write text to path via tmp+rename so a crash mid-write can't truncate.

    Why: state.json / events.json / campaign.json must never be partially
    written — a Ctrl-C in the wrong second would corrupt the campaign.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def get_active_name() -> str:
    if ACTIVE_FILE.exists():
        name = ACTIVE_FILE.read_text().strip()
        if name:
            return name
    dirs = sorted([
        d for d in CAMPAIGNS_DIR.iterdir()
        if d.is_dir() and (d / "campaign.json").exists()
    ])
    if dirs:
        return dirs[0].name
    raise RuntimeError("No active campaign. Use create_campaign first.")


def set_active(name: str):
    _invalidate()
    ACTIVE_FILE.write_text(name)


def campaign_dir(name: str | None = None) -> Path:
    return CAMPAIGNS_DIR / (name or get_active_name())


def load_campaign(name: str | None = None) -> dict:
    """Load campaign.json. mtime-gated: re-reads only if file changed since
    last load. Pass `name` to force a fresh read (skips cache)."""
    global _cache, _cache_mtime
    n = name or get_active_name()
    p = campaign_dir(n) / "campaign.json"
    if not p.exists():
        raise FileNotFoundError(f"Campaign '{n}' not found.")
    m = _mtime(p)
    if not name and _cache and _cache.get("_name") == n and m == _cache_mtime:
        return _cache
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["_name"] = n
    cfg["_dir"]  = campaign_dir(n)
    cfg["_data_dir"] = (campaign_dir(n) / cfg.get("data_dir", ".")).resolve()
    if not name:
        _cache = cfg
        _cache_mtime = m
    return cfg


def ruleset(cfg: dict | None = None) -> str:
    """Return the campaign's rules edition: '1e' or '2e' (default '2e').

    Honors an explicit cfg['ruleset'] if present; otherwise infers from the
    free-text cfg['system'] string ('AD&D 1st Edition', '1e', 'OSRIC', ... -> 1e).
    """
    if cfg is None:
        try:
            cfg = load_campaign()
        except Exception:
            return "2e"
    rs = str(cfg.get("ruleset") or "").strip().lower()
    if rs in ("1e", "2e"):
        return rs
    sys = str(cfg.get("system") or "").lower()
    if "1st" in sys or "1e" in sys or "osric" in sys or "first edition" in sys:
        return "1e"
    return "2e"


def save_campaign(cfg: dict):
    """Write campaign.json, stripping private _ keys."""
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    atomic_write_text(cfg["_dir"] / "campaign.json", json.dumps(clean, indent=2))


def load_state(cfg: dict) -> dict:
    """Load state.json with mtime-gated cache. Returns the cached dict directly
    (callers mutate it in place; save_state writes back and updates the cache).

    Defense in depth: if the file is mid-write or hand-edited, JSONDecodeError
    short-circuits to the last cached state rather than crashing the dashboard."""
    name = cfg.get("_name", "")
    f = cfg["_dir"] / "state.json"
    if not f.exists():
        return _seed_state(cfg)
    m = _mtime(f)
    cached = _state_cache.get(name)
    if cached and cached[0] == m:
        return cached[1]
    try:
        state = json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        if cached:
            return cached[1]
        raise
    _state_cache[name] = (m, state)
    return state


def save_state(cfg: dict, state: dict):
    path = cfg["_dir"] / "state.json"
    atomic_write_text(path, json.dumps(state, indent=2))
    _state_cache[cfg.get("_name", "")] = (_mtime(path), state)


def _seed_state(cfg: dict) -> dict:
    state: dict = {
        "current_day":     1,
        "current_hour":    6,    # dawn
        "current_minute":  0,
        "current_session": 1,
        "coin": dict(cfg.get("initial_coin", {"gp": 0, "ep": 0, "sp": 0, "cp": 0})),
        "characters": {},
        "combat": None,
    }
    for key, char in cfg.get("characters", {}).items():
        raw_slots = char.get("spell_slots") or {}
        state["characters"][key] = {
            "hp":               char["hp_max"],
            "xp":               0,
            "conditions":       [],
            "spell_slots":      dict(raw_slots) if isinstance(raw_slots, dict) else {},
            "memorized_spells": list(char.get("memorized_spells", [])),
        }
    save_state(cfg, state)
    return state


# Disposition bands: map a stored disposition (-100..+100) to a human label
# and a display colour. Shared by the dashboard and the MCP tools so the raw
# number always carries a readable, consistent meaning. Thresholds are the
# floor of each band, checked high-to-low.
_DISPOSITION_BANDS = [
    (61,   "Devoted ally", "#5fb86d"),
    (21,   "Friendly",     "#8fc97a"),
    (6,    "Cordial",      "#c8b86e"),
    (-5,   "Neutral",      "#9a9488"),
    (-20,  "Wary",         "#d2a05a"),
    (-60,  "Hostile",      "#d2784a"),
    (-100, "Sworn enemy",  "#cc5a4a"),
]


def disposition_band_order() -> list[str]:
    """Band labels from most positive (Devoted ally) to most negative
    (Sworn enemy) — for ordering disposition selectors on the dashboard."""
    return [label for _t, label, _c in _DISPOSITION_BANDS]


def disposition_band(value) -> dict:
    """Return {"value", "label", "color"} for a disposition score. Clamps to
    -100..+100 and never raises (non-numeric input falls back to neutral)."""
    try:
        v = max(-100, min(100, int(value)))
    except (TypeError, ValueError):
        v = 0
    for threshold, label, color in _DISPOSITION_BANDS:
        if v >= threshold:
            return {"value": v, "label": label, "color": color}
    return {"value": v, "label": "Sworn enemy", "color": "#cc5a4a"}


def character_meta_path(cfg: dict) -> Path:
    return cfg["_dir"] / "_character_meta.json"


def load_character_meta(cfg: dict) -> dict:
    """Per-campaign sidecar mapping character slug -> {location, chapter}.

    Drives the /characters filter facets. Kept separate from campaign.json
    so it also covers introduce_npc'd NPCs (which are .md-only, never in the
    characters/npcs records) and never pollutes the canonical sheets."""
    p = character_meta_path(cfg)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def set_character_meta(cfg: dict, slug: str,
                       location: str | None = None,
                       chapter: str | None = None) -> dict:
    """Update a character's location/chapter tags. Only the fields passed
    (non-None) are written; pass an empty string to clear a field. Returns
    the merged entry for the slug."""
    meta = load_character_meta(cfg)
    entry = dict(meta.get(slug, {}))
    if location is not None:
        entry["location"] = str(location).strip()
    if chapter is not None:
        entry["chapter"] = str(chapter).strip()
    entry = {k: v for k, v in entry.items() if v}
    if entry:
        meta[slug] = entry
    else:
        meta.pop(slug, None)
    atomic_write_text(character_meta_path(cfg), json.dumps(meta, indent=2))
    return entry


def load_events(cfg: dict) -> list:
    """Read all events. Prefers events.jsonl (append-only) but falls back to
    legacy events.json (single JSON array) for older campaigns. If both exist,
    legacy entries are returned first, then JSONL appends."""
    out: list = []
    legacy = cfg["_dir"] / "events.json"
    if legacy.exists():
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
            if isinstance(data, list):
                out.extend(data)
        except json.JSONDecodeError:
            pass
    jsonl = cfg["_dir"] / "events.jsonl"
    if jsonl.exists():
        with jsonl.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out


def append_event(cfg: dict, event: dict):
    """Append one event as a single JSONL line — O(1) per append, no rewrite."""
    state = load_state(cfg)
    event.setdefault("day",       state.get("current_day", 1))
    event.setdefault("session",   state.get("current_session", 1))
    event.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
    jsonl = cfg["_dir"] / "events.jsonl"
    jsonl.parent.mkdir(parents=True, exist_ok=True)
    with jsonl.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def char_key_for(cfg: dict, label: str) -> tuple[str | None, dict | None]:
    """Return (key, char_dict) by key or label, case-insensitive prefix match."""
    low   = label.lower()
    chars = cfg.get("characters", {})
    for k, c in chars.items():
        if k.lower() == low or c["label"].lower() == low:
            return k, c
    for k, c in chars.items():
        if k.lower().startswith(low) or c["label"].lower().startswith(low):
            return k, c
    return None, None


def default_char_key(cfg: dict) -> str:
    return cfg.get("default_character") or next(iter(cfg.get("characters", {})), "")


# ---------------------------------------------------------------------------
# Character sheet writer — shared by campaign_mgmt and world tools
# ---------------------------------------------------------------------------

def write_character_sheet(cfg: dict, key: str, char: dict):
    """Write campaigns/<slug>/characters/<key>.md from a char dict.

    Renders all populated sections: background, ability scores, combat, attacks,
    saving throws, proficiencies, natural abilities, thief skills, spells, inventory.
    Sections with no data are silently omitted.
    """
    chars_dir = cfg["_data_dir"] / "characters"
    chars_dir.mkdir(exist_ok=True)

    label  = char.get("label", key)
    cls    = char.get("cls", "")
    race   = char.get("race", "human").title()
    gender = char.get("gender", "").title()
    level  = char.get("level", 0)
    hp_max = char.get("hp_max", 0)
    ac     = char.get("ac", 0)

    L: list[str] = []

    # ── Header ───────────────────────────────────────────────────────────────
    L += [f"# {label}", ""]
    parts = [p for p in [cls, race, gender, f"Level {level}" if level else ""] if p]
    L += ["  ".join(f"**{p}**" if i == 0 else p for i, p in enumerate(parts)), ""]

    # ── Alignment ────────────────────────────────────────────────────────────
    alignment = (char.get("alignment") or "").strip()
    if alignment:
        L += [f"**Alignment:** {alignment}", ""]

    # ── Background ───────────────────────────────────────────────────────────
    bg = char.get("background", "").strip()
    if bg:
        L += ["## Background", "", bg, ""]

    # ── Ability Scores ───────────────────────────────────────────────────────
    ab = char.get("ability_scores")
    if ab:
        keys  = ["str", "dex", "con", "int", "wis", "cha"]
        names = ["STR", "DEX", "CON", "INT", "WIS", "CHA"]
        vals  = [str(ab.get(k, "—")) for k in keys]
        L += [
            "## Ability Scores", "",
            "| " + " | ".join(names) + " |",
            "| " + " | ".join("---" for _ in names) + " |",
            "| " + " | ".join(vals) + " |",
            "",
        ]

    # ── Combat ───────────────────────────────────────────────────────────────
    combat_parts = []
    if hp_max:
        combat_parts.append(f"**HP:** {hp_max}")
    if ac:
        combat_parts.append(f"**AC:** {ac}")
    if combat_parts:
        L += ["## Combat", "", "  ".join(combat_parts), ""]

    attacks = char.get("attacks")
    if attacks:
        L += [
            "| Weapon | Speed | Attacks | THAC0 | Dmg (S/M) | Dmg (L) | Range |",
            "|--------|-------|---------|-------|-----------|---------|-------|",
        ]
        for atk in attacks:
            name    = atk.get("name", "—")
            speed   = atk.get("speed", "—")
            num_atk = atk.get("attacks", "1")
            t0      = atk.get("thac0", char.get("thac0", "—"))
            dsm     = atk.get("damage_sm", atk.get("damage", "—"))
            dl      = atk.get("damage_l", "—")
            rng     = atk.get("range", "—")
            L.append(f"| {name} | {speed} | {num_atk} | {t0} | {dsm} | {dl} | {rng} |")
        L.append("")
    elif char.get("thac0") or char.get("weapon"):
        bhit   = char.get("bonus_hit", 0)
        bdmg   = char.get("bonus_dmg", 0)
        weapon = char.get("weapon", "—")
        wspeed = char.get("weapon_speed", "—")
        thac0  = char.get("thac0", "—")
        hit_s  = f"+{bhit}" if isinstance(bhit, int) and bhit >= 0 else str(bhit)
        dmg_s  = f"+{bdmg}" if isinstance(bdmg, int) and bdmg >= 0 else str(bdmg)
        L += [
            "| Weapon | Speed | Attacks | THAC0 | Damage |",
            "|--------|-------|---------|-------|--------|",
            f"| {weapon} | {wspeed} | 1 | {thac0} | {weapon} ({hit_s}/{dmg_s}) |",
            "",
        ]

    # ── Saving Throws ────────────────────────────────────────────────────────
    saves_norm = normalize_saves(char.get("saves"))
    if saves_norm:
        type_to_name = dict(zip(SAVE_TYPES, [
            "Paralysis/Poison", "RSW", "Petrify/Poly", "Breath", "Spell",
        ]))
        head = " | ".join(type_to_name[s["type"]] for s in saves_norm)
        sep  = " | ".join("---" for _ in saves_norm)
        vals = " | ".join(str(s["value"]) for s in saves_norm)
        L += [
            "## Saving Throws", "",
            f"| {head} |",
            f"| {sep} |",
            f"| {vals} |",
            "",
        ]

    # ── Proficiencies ────────────────────────────────────────────────────────
    wp   = char.get("weapon_profs", [])
    nwps = char.get("nwps", [])
    if wp or nwps:
        L += ["## Proficiencies", ""]
        if wp:
            L += [f"**Weapon:** {', '.join(wp)}", ""]
        if nwps:
            def _nwp_str(n):
                if isinstance(n, dict):
                    ab_part = f" ({n['ability']})" if n.get("ability") else ""
                    slots   = f" ×{n['slots']}" if n.get("slots", 1) > 1 else ""
                    return n.get("name", "?") + ab_part + slots
                return str(n)
            L += [f"**Non-weapon:** {', '.join(_nwp_str(n) for n in nwps)}", ""]

    # ── Natural Abilities ────────────────────────────────────────────────────
    nat = char.get("natural_abilities", [])
    if nat:
        L += ["## Natural Abilities", ""]
        for ability in nat:
            L.append(f"- {ability}")
        L.append("")

    # ── Thief / Bard Skills ──────────────────────────────────────────────────
    skills = char.get("skills", {})
    if skills:
        L += ["## Thief Skills", "", "| Skill | % |", "|-------|---|"]
        for skill_name, pct in skills.items():
            L.append(f"| {skill_name.replace('_', ' ').title()} | {pct}% |")
        L.append("")

    # ── Spells ───────────────────────────────────────────────────────────────
    spell_slots = char.get("spell_slots")
    if spell_slots:
        memorized = char.get("memorized_spells", [])
        slot_str  = "  ".join(f"L{lvl}: {cnt}" for lvl, cnt in spell_slots.items())
        mem_str   = ", ".join(memorized) if memorized else "—"
        L += [
            "## Spells", "",
            f"**Slots:** {slot_str}", "",
            f"**Memorized:** {mem_str}", "",
        ]

    # ── Inventory ────────────────────────────────────────────────────────────
    inventory = char.get("inventory", [])
    if inventory:
        L += ["## Inventory", ""]
        for item in inventory:
            L.append(f"- {item}")
        L.append("")

    # ── Portrait prompt ──────────────────────────────────────────────────────
    pp = char.get("portrait_prompt", "").strip()
    if pp:
        L += ["## Portrait Prompt", "", f"> {pp}", ""]

    L.append("")
    (chars_dir / f"{key}.md").write_text("\n".join(L), encoding="utf-8")
