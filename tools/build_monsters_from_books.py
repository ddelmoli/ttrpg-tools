#!/usr/bin/env python3
"""Rebuild global/monsters.db from owned 1e rulebook text conversions.

Parses the labeled stat blocks (FREQUENCY:/ARMOR CLASS:/HIT DICE: ...) out of
global/reference/{monstermanual,monstermanual2,fiendfolio,deitiesanddemigods}.txt
into the monsters table the dashboard + monster_lookup already use.

Books are authoritative. Any pre-existing row (e.g. wiki-scraped) whose name is
NOT covered by the books is retained so coverage isn't lost. THAC0 is computed
from Hit Dice (1e blocks don't list it) using the 2e warrior-group progression.

Usage: python3 tools/build_monsters_from_books.py [--dry-run]
"""
from __future__ import annotations
import re
import sqlite3
import sys
from pathlib import Path

BASE = Path(__file__).parent.parent
REF = BASE / "reference" if (BASE / "reference").exists() else BASE / "global" / "reference"
DB = BASE / "global" / "monsters.db"

BOOKS = [
    ("monstermanual.txt", "MM"),
    ("monstermanual2.txt", "MM2"),
    ("fiendfolio.txt", "FF"),
    ("deitiesanddemigods.txt", "DDG"),
]

# label key -> regex (matched case-insensitively at line start, tolerant of
# ligature casing like "AttACKS" and a space before the colon)
LABELS = {
    "frequency":        r"FREQUENCY",
    "no_appearing":     r"NO\.?\s*APPEARING",
    "armor_class":      r"ARMOU?R\s*CLASS",
    "move":             r"MOVE",
    "hit_dice":         r"HIT\s*DICE",
    # the % glyph renders as "Yo" in some PDFs' text layer
    "pct_in_lair":      r"(?:%|Yo)\s*IN\s*LAIR",
    "treasure_type":    r"TREASURE\s*TYPE",
    "no_of_attacks":    r"NO\.?\s*OF\s*ATTACKS",
    # the slash in DAMAGE/ATTACK renders as I/l/1/| in some PDFs' text layer
    "damage_attack":    r"DAMAGE\s*[/Il1|]\s*ATTACK",
    "special_attacks":  r"SPECIAL\s*ATTACKS",
    "special_defenses": r"SPECIAL\s*DEFENSES",
    "magic_resistance": r"MAGIC\s*RESISTANCE",
    "intelligence":     r"INTELLIGENCE",
    "alignment":        r"ALIGNMENT",
    "size":             r"SIZE",
    "psionic_ability":  r"PSIONIC\s*ABILITY",
}
_LABEL_RE = {k: re.compile(rf"^\s*{v}\s*:\s*(.*)$", re.I) for k, v in LABELS.items()}
_ANY_LABEL = re.compile(
    r"^\s*(?:" + "|".join(LABELS.values()) + r")\s*:", re.I
)
_FREQ = re.compile(r"^\s*FREQUENCY\s*:", re.I)

_ALL_COLUMNS = (
    "id", "name", "frequency", "no_appearing", "armor_class", "move",
    "hit_dice", "thac0", "pct_in_lair", "treasure_type", "no_of_attacks",
    "damage_attack", "special_attacks", "special_defenses", "magic_resistance",
    "intelligence", "alignment", "size", "psionic_ability",
    "attack_defense_modes", "description", "climate_terrain", "morale",
    "xp_value", "categories", "source",
)


def norm_name(raw: str) -> str:
    n = re.sub(r"\s+", " ", raw).strip().strip(".,:;")
    # drop parenthetical binomials / subtype notes: "Red Dragon (Draco ...)" ->
    # "Red Dragon"; "Giant (Sumatran) Rat" -> "Giant Rat"
    n = re.sub(r"\s*\([^)]*\)", "", n).strip()
    if not n:
        return n
    n = n.title()
    # "Dragon, Red" -> "Red Dragon"; "Golem, Stone" -> "Stone Golem"
    if "," in n:
        a, b = n.split(",", 1)
        a, b = a.strip(), b.strip()
        if b and len(b.split()) <= 2 and len(a.split()) <= 2:
            n = f"{b} {a}"
    return n


def parse_hd(s: str):
    if not s:
        return None
    s = s.strip().lower().replace("½", ".5")
    if "hit point" in s:
        m = re.search(r"(\d+)", s)
        return max(1.0, round(int(m.group(1)) / 4.5)) if m else None
    m = re.match(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None


def thac0_from_hd(hd) -> int | None:
    if hd is None:
        return None
    if hd < 1:
        return 20
    h = int(hd)
    return max(1, 19 - 2 * ((h - 1) // 2))


# Two-column OCR splices adjacent stat-block labels into a value (e.g. a hit-dice
# value ends up "9 % IN LAIR 40%"). Cut a value at the first such absorbed label.
_FRAG = re.compile(r"(%\s*I|\bYo\s*IN|\bMOV\s*E|\bDAMAG|\bSPEC\s*I|\bHIT\s*D|"
                   r"\bNO\.?\s*OF|\bDEFEN|\bMAGIC\s*R|\bINTEL|\bPSION)", re.I)


def _sani(v):
    """Strip an absorbed-label fragment and tidy whitespace."""
    if not v:
        return v
    m = _FRAG.search(v)
    if m:
        v = v[:m.start()]
    return re.sub(r"\s+", " ", v).strip().strip(".,;:")


def _sani_hd(v):
    v = _sani(v)
    if not v:
        return v
    v = re.sub(r"(\d)\s*\+\s*(\d)", r"\1+\2", v)   # "3 + 3" -> "3+3"
    v = re.sub(r"(?<=\d)\s+(?=\d)", "", v)          # "1 0" -> "10"
    return v.strip()


def _sani_dmg(v):
    v = _sani(v)
    if not v:
        return v
    v = re.sub(r"(\d)\s*[Il]\s*(?=[-\d])", r"\1/", v)   # slash glyph: "1-3 I -3" -> "1-3/-3"->fixed below
    v = re.sub(r"//", "/", v)
    v = re.sub(r"(\d)(or|by)\b", r"\1 \2", v, flags=re.I)  # "1-10or" -> "1-10 or"
    return v.strip()


def _sani_att(v):
    v = _sani(v)
    if not v:
        return v
    return re.sub(r"^I$", "1", v.strip())


def _ac_ok(v):
    """True if v is a clean AC (single number or slash-list, optional negatives)."""
    return bool(v and re.fullmatch(r"-?\d+(\s*/\s*-?\d+){0,3}", v.strip()))


def _hd_ok(v):
    """True if v is a single clean hit-dice expression (e.g. 4, 6+6, 1-1)."""
    return bool(v and re.fullmatch(r"\d+([+-]\d+)?", v.strip()))


def _lead_int(v):
    m = re.match(r"(\d+)", v.strip()) if v else None
    return int(m.group(1)) if m else None


# Words a real monster name never STARTS with (articles, conjunctions,
# prepositions, pronouns, aux/common verbs, and recurring OCR-fragment leads).
_NAME_STOP_FIRST = {
    "the", "a", "an", "of", "and", "or", "but", "by", "with", "without", "within",
    "during", "around", "through", "is", "are", "was", "were", "be", "been", "being",
    "has", "have", "had", "will", "would", "can", "could", "may", "might", "must",
    "do", "does", "did", "they", "them", "their", "there", "it", "its", "he", "she",
    "his", "her", "this", "that", "these", "those", "when", "where", "which", "who",
    "while", "as", "at", "to", "in", "on", "for", "from", "into", "onto", "per", "so",
    "such", "each", "only", "also", "then", "than", "because", "clearly", "combat",
    "damage", "attack", "attacks", "spells", "forms", "creatures", "powerful",
    "seriously", "slain", "needs", "encountered", "inflicted", "languages",
    "condition", "cold", "crushing", "become", "breaking", "munities", "number",
    "experience", "exoerience", "level", "common", "nil", "base", "type",
}
# Words that never appear inside a real monster name (sentence connectors).
_NAME_BAD_WORDS = {"or", "nor", "etc", "versus"}


def _name_ok(n: str) -> bool:
    """Reject parse artifacts (XP-value lines, prose fragments, OCR splinters)
    masquerading as a monster name, so only plausible names are kept as book-only
    rows. Tuned to keep real multi-word names (e.g. 'Eye of Fear and Flame',
    'Hound of Ill Omen') while dropping sentence fragments."""
    if not n:
        return False
    n = n.strip()
    if len(n) < 2 or len(n) > 30:
        return False
    if not n[0].isalpha() or not n[0].isupper():
        return False
    if re.search(r'[\d,."()/\\:;%]', n):          # digits / sentence punctuation
        return False
    if re.search(r"\b[A-Z]( [A-Z])+\b", n):        # OCR spaced single caps: "A D H", "I T S"
        return False
    words = n.split()
    if len(words) > 5:
        return False
    if words[0].lower() in _NAME_STOP_FIRST:
        return False
    if any(w.lower().strip(".") in _NAME_BAD_WORDS for w in words):
        return False
    return True


def parse_book(path: Path, source: str) -> list[dict]:
    lines = [l for l in path.read_text(encoding="utf-8", errors="replace").split("\n")]
    # strip injected page headers
    lines = [l for l in lines if not re.match(r"^##\s+p\.\d+\s*$", l)]
    freq_idx = [i for i, l in enumerate(lines) if _FREQ.match(l)]

    def name_above(fi: int) -> tuple[str, int]:
        for j in range(fi - 1, max(fi - 5, -1), -1):
            l = lines[j].strip()
            if l and not _ANY_LABEL.match(lines[j]):
                return l, j
        return lines[fi - 1].strip(), fi - 1

    records = []
    name_lines = [name_above(fi) for fi in freq_idx]
    for k, fi in enumerate(freq_idx):
        raw_name, ni = name_lines[k]
        span_end = name_lines[k + 1][1] if k + 1 < len(name_lines) else len(lines)
        span = lines[ni:span_end]
        rec = {c: None for c in _ALL_COLUMNS}
        rec["name"] = norm_name(raw_name)
        rec["source"] = f"{source} (1e)"
        # Per-label scan: find each label's line anywhere in the span (robust to
        # two-column jumble and stray mid-block blank lines), and read its value
        # as the same-line remainder plus wrapped continuation lines, stopping at
        # the next label or a blank line.
        label_offs = []
        for off, ln in enumerate(span):
            for key, rx in _LABEL_RE.items():
                m = rx.match(ln)
                if m:
                    label_offs.append(off)
                    if not rec.get(key):
                        val = m.group(1).strip()
                        o2 = off + 1
                        while o2 < len(span) and span[o2].strip() != "" and not _ANY_LABEL.match(span[o2]):
                            val = (val + " " + span[o2].strip()).strip()
                            o2 += 1
                        rec[key] = val
                    break
        # description: prose after the last label's value block (skip the last
        # field's continuation up to the first blank, then take the rest)
        last_off = max(label_offs) if label_offs else (fi - ni)
        after = span[last_off + 1:]
        desc = ""
        blanks = [i for i, s in enumerate(after) if s.strip() == ""]
        if blanks:
            desc = " ".join(s.strip() for s in after[blanks[0] + 1:]
                            if s.strip() and not _ANY_LABEL.match(s))
        rec["description"] = (desc[:1200] if desc else None)
        rec["thac0"] = thac0_from_hd(parse_hd(rec.get("hit_dice") or ""))
        if rec["name"] and rec.get("frequency"):
            records.append(rec)
    return records


def main():
    dry = "--dry-run" in sys.argv
    book_recs: list[dict] = []
    for fn, src in BOOKS:
        p = REF / fn
        if not p.exists():
            print(f"  skip {fn}: not found", file=sys.stderr)
            continue
        recs = parse_book(p, src)
        # coverage report
        cov = {c: sum(1 for r in recs if r.get(c)) for c in
               ("armor_class", "hit_dice", "thac0", "alignment", "no_of_attacks",
                "damage_attack", "intelligence", "size", "description")}
        print(f"  {src:4} {fn:26} parsed={len(recs):4}  " +
              " ".join(f"{c}={cov[c]}" for c in ("armor_class", "hit_dice", "thac0", "alignment", "damage_attack")))
        book_recs.extend(recs)

    def _clean(v):
        return bool(v and re.search(r"\d", v))

    # Pristine wiki baseline. Prefer the immutable snapshot (monsters_wiki.db) so
    # the build is idempotent — DB itself is overwritten each run and would
    # otherwise lose the wiki rows that book rows override. Fall back to DB's
    # non-(1e) rows if no snapshot exists.
    WIKI_SNAP = DB.parent / "monsters_wiki.db"
    src_db = WIKI_SNAP if WIKI_SNAP.exists() else DB
    wiki: dict[str, dict] = {}
    if src_db.exists():
        conn = sqlite3.connect(src_db)
        conn.row_factory = sqlite3.Row
        try:
            for row in conn.execute("SELECT * FROM monsters").fetchall():
                d = dict(row); d["id"] = None
                if str(d.get("source") or "").endswith("(1e)"):
                    continue
                wiki.setdefault(d.get("name", "").lower(), d)
        except sqlite3.OperationalError:
            pass
        conn.close()

    # Merge: a book row OVERRIDES a same-name prior (wiki) row only when its AC
    # and HD sanitize to clean single values AND (if a wiki row exists) its HD
    # agrees with the wiki HD within 2 — so garbled multi-column entries and
    # misaligned parses (e.g. Troll grabbing a neighbor's block) fall back to the
    # clean wiki row. Book-only monsters (no wiki) are kept, sanitized best-effort.
    # Clean book overrides carry over fields the 1e blocks lack (terrain/morale/xp).
    final: dict[str, dict] = dict(wiki)
    overrides = fills = weak_kept = dropped = 0
    for r in book_recs:
        key = r["name"].lower()
        ac, hd = _sani(r.get("armor_class")), _sani_hd(r.get("hit_dice"))
        ok = _ac_ok(ac) and _hd_ok(hd)
        w = wiki.get(key)
        if ok and w:  # guard against misalignment by cross-checking HD vs wiki
            bi, wi = _lead_int(hd), _lead_int(_sani_hd(w.get("hit_dice") or ""))
            if bi is not None and wi is not None and abs(bi - wi) > 2:
                ok = False

        def _apply(row):
            row["armor_class"] = ac
            row["hit_dice"] = hd
            row["damage_attack"] = _sani_dmg(row.get("damage_attack"))
            row["no_of_attacks"] = _sani_att(row.get("no_of_attacks"))
            row["thac0"] = thac0_from_hd(parse_hd(hd))

        if ok and w:                       # clean override of a real wiki monster
            _apply(r)
            for f in ("climate_terrain", "morale", "xp_value", "categories"):
                if not r.get(f) and w.get(f):
                    r[f] = w[f]
            final[key] = r; overrides += 1
        elif ok and _name_ok(r["name"]):   # clean book-only add with a sane name
            _apply(r)
            final[key] = r; fills += 1
        elif w:
            weak_kept += 1                  # keep the cleaner wiki row
        else:
            dropped += 1                    # garbled/misaligned/junk-named — drop it
    rows = list(final.values())

    print(f"\n  book rows: {len(book_recs)} | overrode wiki: {overrides} | "
          f"book-only added: {fills} | fell back to wiki: {weak_kept} | "
          f"dropped (garbled/junk): {dropped} | total: {len(rows)}")
    if dry:
        print("  --dry-run: not writing.")
        return

    conn = sqlite3.connect(DB)
    cols = [c for c in _ALL_COLUMNS if c != "id"]
    defs = ["id INTEGER PRIMARY KEY"] + [f"{c} TEXT" for c in cols]
    conn.execute("DROP TABLE IF EXISTS monsters")
    conn.execute("CREATE TABLE monsters (" + ", ".join(defs) + ")")
    qs = ", ".join("?" for _ in cols)
    nid = 1
    for r in rows:
        vals = [r.get(c) for c in cols]
        conn.execute(f"INSERT INTO monsters (id, {', '.join(cols)}) VALUES (?, {qs})",
                     [nid] + [str(v) if v is not None else None for v in vals])
        nid += 1
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM monsters").fetchone()[0]
    conn.close()
    print(f"  wrote {total} monsters -> {DB}")


if __name__ == "__main__":
    main()
