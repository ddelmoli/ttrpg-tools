"""Lore facts — the "did you know" trivia store shared by the dashboard and MCP.

A single SQLite DB (global/lore_facts.db) holds short, interesting facts shown
on the /play page during the wait for the DM's reply. This module is the one
source of truth for the schema and CRUD, used by:

  * dashboard.py  — the /api/facts REST endpoints and the /play rotation
  * the MCP tools registered below (add/list/update/delete + campaign helper)

Categories are free-form, but the curated set uses: greyhawk, monster, rules,
spell, magic, history, planes, class, and **campaign**. Campaign facts record
fun facts & achievements from ongoing campaigns; their ``campaign`` column
carries the campaign name so it can be shown alongside the fact.
"""
import sqlite3
import threading
from pathlib import Path

import _campaign as _c

BASE_DIR = Path(__file__).parent.parent
LORE_DB = BASE_DIR / "global" / "lore_facts.db"

# Serialises writes within a single process; SQLite file locking (plus the
# busy_timeout below) handles the dashboard and MCP server writing concurrently.
_lock = threading.Lock()
_ensured = False

# Base seed used ONLY when the DB is empty (fresh install). After first run the
# DB is the source of truth; additions go through the CRUD functions / MCP tools,
# not here.
SEED: list[tuple[str, str, str]] = [
    # --- original bootstrap set (kept as-is) ---
    ("Iuz, the cambion demigod who rules a cruel empire north of the Vesve Forest, is the half-fiend son of the witch-queen Iggwilv and the demon lord Graz'zt.", "greyhawk", "seed"),
    ("Vecna rose from mortal lich to god of secrets. Of his first form only two relics remain — the Hand and the Eye of Vecna — each granting terrible power at terrible cost.", "greyhawk", "seed"),
    ("The Circle of Eight, founded by the archmage Mordenkainen, works to keep any single power from dominating the Flanaess — balancing good and evil alike.", "greyhawk", "seed"),
    ("Many famous spells are named for the archmages of Oerth: Bigby's crushing hands, Tenser's floating disc, Otiluke's resilient sphere, Mordenkainen's faithful hound.", "greyhawk", "seed"),
    ("The City of Greyhawk is called the Gem of the Flanaess, a free city of guilds, thieves, and scholars at the crossroads of the central lands.", "greyhawk", "seed"),
    ("A mind flayer (illithid) devours the brains of its prey and can stun a whole party with a cone of psionic force — its mind blast.", "monster", "seed"),
    ("A lich's life is bound to its phylactery. Destroy the body and it reforms in days — to truly end a lich you must find and destroy that hidden vessel.", "monster", "seed"),
    ("Adventurers fear the lowly rust monster more than dragons: a single touch corrodes enchanted armour and weapons into worthless flakes.", "monster", "seed"),
    ("THAC0 means 'To Hit Armor Class 0' — subtract your target's AC from it to find the roll you need. In 2e, lower Armor Class is better.", "rules", "seed"),
    ("A natural 20 always hits and a natural 1 always misses, no matter the numbers — the dice can always surprise you.", "rules", "seed"),
    ("At 0 hit points a character falls unconscious; at -10 they die. The grim few points between are where heroes are made or lost.", "rules", "seed"),
    # --- Greyhawk: deities, places, world ---
    ("St. Cuthbert is the Greyhawk god of common sense, honesty, and zealous retribution; he wields a stout cudgel and has little patience for those who won't be reasoned with.", "greyhawk", "Greyhawk"),
    ("Pelor the Shining One, god of the sun and healing, is the most widely worshipped deity among the common folk of the Flanaess.", "greyhawk", "Greyhawk"),
    ("Boccob, the Lord of All Magics, is the uncaring Greyhawk god of magic and knowledge — neutral in all things, even the struggle of good and evil.", "greyhawk", "Greyhawk"),
    ("Heironeous, god of chivalry and valor, and Hextor, god of war and tyranny, are rival half-brothers — one the champion of the just, the other of the cruel.", "greyhawk", "Greyhawk"),
    ("Nerull the Reaper, Foe of All Good, is the Greyhawk god of death, darkness, and murder.", "greyhawk", "Greyhawk"),
    ("The mad archmage Zagig Yragerne built Castle Greyhawk and is said to have imprisoned nine demigods beneath it before ascending to godhood himself.", "greyhawk", "Greyhawk"),
    ("The world is called Oerth; the Flanaess, where most adventures unfold, is only the eastern third of its great continent of Oerik.", "greyhawk", "Greyhawk"),
    ("The Nyr Dyv, the 'Lake of Unknown Depths,' is the vast inland sea at the heart of the Flanaess, plied by merchants, pirates, and stranger things.", "greyhawk", "Greyhawk"),
    ("Olidammara, the Laughing Rogue, is the Greyhawk god of music, wine, and trickery — patron of bards, thieves, and anyone who lives by their wits.", "greyhawk", "Greyhawk"),
    ("The kingdom of Furyondy stands as the great bulwark of the West against the demonic Empire of Iuz across the Veng River.", "greyhawk", "Greyhawk"),
    # --- history ---
    ("The ancient Suel and Baklunish empires destroyed one another in the Twin Cataclysms — the Invoked Devastation and the answering Rain of Colorless Fire — scattering their survivors across the Flanaess.", "history", "Greyhawk"),
    ("The Common Year (CY) calendar dates from the founding of the Great Kingdom of Aerdy by the migrating Oeridians.", "history", "Greyhawk"),
    ("The Battle of Emridy Meadows broke the Horde of Elemental Evil, when the armies of Furyondy, Veluna, and their allies shattered a gathering darkness in the West.", "history", "Greyhawk"),
    ("Vecna's most trusted lieutenant, Kas, betrayed and destroyed his master's body with a sword forged for that very purpose — costing the archlich an eye and a hand.", "history", "Greyhawk"),
    ("The archmage Mordenkainen founded the Circle of Eight to keep any single power — good or evil — from dominating the Flanaess.", "history", "Greyhawk"),
    # --- monster ---
    ("A beholder bristles with eyestalks, each firing a different deadly magic, while its great central eye projects a cone that snuffs out spells entirely.", "monster", "Monstrous Manual"),
    ("A displacer beast always appears about three feet from where it truly stands, making it maddeningly hard to strike.", "monster", "Monstrous Manual"),
    ("A troll regenerates wounds round after round; only fire or acid can stop its flesh from knitting back together.", "monster", "Monstrous Manual"),
    ("A gelatinous cube is a transparent ten-foot block of acid that slides down dungeon corridors, scouring them clean and paralyzing what it touches.", "monster", "Monstrous Manual"),
    ("The owlbear, a vicious cross of bear and owl, seizes prey in its claws and crushes it in a savage hug.", "monster", "Monstrous Manual"),
    ("A carrion crawler's eight tentacles deliver a paralyzing touch, leaving victims helpless while it feeds.", "monster", "Monstrous Manual"),
    ("Meet a medusa's gaze — or a basilisk's — and your flesh turns to cold stone.", "monster", "Monstrous Manual"),
    ("Chromatic dragons (red, blue, green, black, white) are wicked; metallic dragons (gold, silver, bronze, copper, brass) are noble — and all of them are far cleverer than they look.", "monster", "Monstrous Manual"),
    ("A doppelganger can take the shape of those it has slain, slipping unseen into a party until it strikes.", "monster", "Monstrous Manual"),
    ("The umber hulk's four-eyed gaze sows confusion, and its great claws tunnel through solid stone.", "monster", "Monstrous Manual"),
    ("The tarrasque is the most fearsome beast of all — so unkillable that it takes a Wish to keep a slain one dead.", "monster", "Monstrous Manual"),
    ("A will-o-wisp lures travelers off the safe path and into bog and quicksand, dimming its light to vanish when pursued.", "monster", "Monstrous Manual"),
    # --- rules ---
    ("AD&D saving throws fall into five categories: paralyzation/poison/death, rod/staff/wand, petrification/polymorph, breath weapon, and spell.", "rules", "PHB"),
    ("Wizards practice 'Vancian' magic: a memorized spell vanishes from the mind the instant it is cast and must be studied anew before it can be used again.", "rules", "PHB"),
    ("Only warrior classes may roll exceptional Strength; 18/00 is the pinnacle, granting a mighty +3 to hit and +6 to damage.", "rules", "PHB"),
    ("A weapon's speed factor helps decide who strikes first — a quick dagger often lands before a slow two-handed sword.", "rules", "PHB"),
    ("Clerics traditionally shun edged weapons, going to war with maces, hammers, and other blunt arms.", "rules", "PHB"),
    ("A surprised party loses its chance to act in the surprise segment — a single round of advantage that can decide a fight.", "rules", "PHB"),
    ("Demihumans face level limits in most classes, while humans alone may rise without ceiling — or trade one class for another by dual-classing.", "rules", "PHB"),
    ("A fighter who specializes in a single weapon gains extra attacks and bonuses to hit and damage with it.", "rules", "PHB"),
    ("Many wizard spells need material components — a pinch of this, a bit of that — consumed in the casting.", "rules", "PHB"),
    ("Raising the dead is perilous: a frail body may fail the system shock or resurrection survival roll and stay dead.", "rules", "PHB"),
    # --- spell ---
    ("Fireball deals 1d6 damage per caster level and expands to fill its volume — cast it in a cramped room and it may roll right back over you.", "spell", "PHB"),
    ("Magic Missile never misses: each unerring dart strikes for 1d4+1, with another dart gained every two caster levels.", "spell", "PHB"),
    ("Sleep can drop a clutch of weak foes with no saving throw at all, yet becomes nearly useless against powerful creatures.", "spell", "PHB"),
    ("Wish is the mightiest of spells — it can reshape reality, but a careless wording can twist the result, and the casting can age the wizard.", "spell", "PHB"),
    ("Hold Person freezes its victims rigid, while Charm Person makes a stranger believe you a trusted friend.", "spell", "PHB"),
    ("Web fills a space with sticky strands; bring a torch and the whole mass goes up in flame.", "spell", "PHB"),
    ("Power Word, Kill slays outright with a single uttered word — provided the target has few enough hit points left.", "spell", "PHB"),
    ("Many classic spells bear the names of Oerth's archmages: Bigby's hands, Tenser's transformation, Otiluke's sphere, Melf's acid arrow, and Leomund's tiny hut.", "spell", "Greyhawk"),
    # --- magic items ---
    ("A bag of holding is bigger inside than out; tear it open and its contents are lost to the Astral Plane.", "magic", "DMG"),
    ("Never drop a bag of holding into a portable hole, or the reverse — the two extradimensional spaces rupture into a gate to the Astral that swallows everything nearby.", "magic", "DMG"),
    ("The Deck of Many Things has wrecked more campaigns than any monster: each card drawn is a sudden blessing or a sudden doom.", "magic", "DMG"),
    ("A sphere of annihilation is a hole in the fabric of reality — anything it touches is simply gone.", "magic", "DMG"),
    ("A vorpal sword can shear a foe's head clean off on a perfect strike.", "magic", "DMG"),
    ("The staff of the magi is among the most coveted items of all, able to absorb spells — and, broken in a retributive strike, to unleash them all at once.", "magic", "DMG"),
    ("Potions are quaffed and oils are applied; mixing two potions together is a gamble that can fizzle, explode, or worse.", "magic", "DMG"),
    ("The Hand and the Eye of Vecna are dread artifacts: graft them in place of your own, and the god of secrets begins to whisper.", "magic", "DMG"),
    # --- planes ---
    ("The Outer Planes ring the cosmos like a Great Wheel, each shaped by an alignment, all of them linked by the silver void of the Astral Plane.", "planes", "Planescape"),
    ("The Abyss sprawls across hundreds of layers of chaos and evil, the breeding ground of the demonic tanar'ri.", "planes", "Planescape"),
    ("The baatezu — devils — drill their legions in the Nine Hells, locked in an endless Blood War against the demons of the Abyss.", "planes", "Planescape"),
    ("Limbo is raw chaos that bends to a strong will, home to the ascetic githzerai and the frog-like slaadi.", "planes", "Planescape"),
    ("Mechanus is a realm of endless interlocking gears where the clockwork modrons enforce perfect law.", "planes", "Planescape"),
    ("At the center of it all floats Sigil, the City of Doors, whose every portal leads elsewhere and whose ruler, the Lady of Pain, suffers no worship.", "planes", "Planescape"),
    # --- class ---
    ("AD&D classes fall into four groups: warriors, wizards, priests, and rogues — each with its own strengths and forbidden ground.", "class", "PHB"),
    ("A paladin must have a Charisma of at least 17, and can detect evil, lay on hands to heal, turn undead, and never falls ill.", "class", "PHB"),
    ("A ranger fights well with two weapons, tracks across the wild, bears a special hatred for certain foes, and learns a little priestly and arcane magic in time.", "class", "PHB"),
    ("Specialist wizards such as illusionists gain an extra spell of their chosen school each level — but are barred forever from opposing schools of magic.", "class", "PHB"),
    ("A thief's backstab grows deadlier with level, multiplying the damage of a strike against an unwary foe.", "class", "PHB"),
    ("Druids draw power from nature, walk unseen through the wild, and learn to take animal shape as their mastery grows.", "class", "PHB"),
    ("Only so many druids may hold the highest ranks at once, so the ambitious must duel their elders for the privilege.", "class", "PHB"),
    ("A bard is a jack-of-all-trades rogue who gathers lore, charms crowds with music, and picks up a measure of wizard magic along the way.", "class", "PHB"),
]


def _ensure(conn: sqlite3.Connection) -> None:
    """Create the table on first use, migrate in the ``campaign`` column for
    older DBs, and seed when empty. Idempotent; runs once per process."""
    global _ensured
    if _ensured:
        return
    with _lock:
        if _ensured:
            return
        conn.execute(
            "CREATE TABLE IF NOT EXISTS facts ("
            "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  text TEXT NOT NULL,"
            "  category TEXT NOT NULL DEFAULT '',"
            "  source TEXT NOT NULL DEFAULT '',"
            "  campaign TEXT NOT NULL DEFAULT '',"
            "  enabled INTEGER NOT NULL DEFAULT 1,"
            "  created_at TEXT NOT NULL DEFAULT (datetime('now'))"
            ")"
        )
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(facts)")}
        if "campaign" not in cols:
            conn.execute("ALTER TABLE facts ADD COLUMN campaign TEXT NOT NULL DEFAULT ''")
        if conn.execute("SELECT COUNT(*) AS c FROM facts").fetchone()["c"] == 0:
            conn.executemany(
                "INSERT INTO facts (text, category, source) VALUES (?, ?, ?)",
                SEED,
            )
        conn.commit()
        _ensured = True


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(LORE_DB), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 3000")
    _ensure(conn)
    return conn


def _row(r: sqlite3.Row) -> dict:
    keys = r.keys()
    return {
        "id": r["id"],
        "text": r["text"],
        "category": r["category"],
        "source": r["source"],
        "campaign": r["campaign"] if "campaign" in keys else "",
        "enabled": bool(r["enabled"]),
        "created_at": r["created_at"],
    }


def _active_campaign_name() -> str:
    """Best-effort name of the active campaign, for campaign-fact tagging."""
    try:
        cfg = _c.load_campaign()
        return (cfg.get("name") or cfg.get("_name") or "").strip()
    except Exception:
        return ""


# ── CRUD (used by both the dashboard endpoints and the MCP tools) ───────────

def list_facts(category=None, enabled=None, campaign=None, limit=None) -> list[dict]:
    conn = _connect()
    try:
        clauses, params = [], []
        if category:
            clauses.append("category = ?"); params.append(category)
        if enabled is not None:
            clauses.append("enabled = ?"); params.append(1 if enabled else 0)
        if campaign:
            clauses.append("campaign = ?"); params.append(campaign)
        q = "SELECT * FROM facts"
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY id"
        if limit:
            q += " LIMIT ?"; params.append(int(limit))
        return [_row(r) for r in conn.execute(q, params)]
    finally:
        conn.close()


def random_facts(n=1, category=None, campaign=None) -> list[dict]:
    conn = _connect()
    try:
        try:
            n = max(1, min(100, int(n)))
        except (TypeError, ValueError):
            n = 1
        clauses, params = ["enabled = 1"], []
        if category:
            clauses.append("category = ?"); params.append(category)
        if campaign:
            clauses.append("campaign = ?"); params.append(campaign)
        q = ("SELECT * FROM facts WHERE " + " AND ".join(clauses)
             + " ORDER BY RANDOM() LIMIT ?")
        params.append(n)
        return [_row(r) for r in conn.execute(q, params)]
    finally:
        conn.close()


def create_fact(text, category="", source="", campaign="") -> dict:
    text = (text or "").strip()
    if not text:
        return {"error": "text is required"}
    conn = _connect()
    try:
        with _lock:
            cur = conn.execute(
                "INSERT INTO facts (text, category, source, campaign) VALUES (?, ?, ?, ?)",
                (text, (category or "").strip(), (source or "").strip(), (campaign or "").strip()),
            )
            conn.commit()
            return {"ok": True, "id": cur.lastrowid}
    finally:
        conn.close()


def update_fact(fid, **fields) -> dict:
    sets, params = [], []
    for col in ("text", "category", "source", "campaign"):
        if col in fields and fields[col] is not None:
            val = str(fields[col]).strip()
            if col == "text" and not val:
                return {"error": "text cannot be empty"}
            sets.append(f"{col} = ?"); params.append(val)
    if fields.get("enabled") is not None:
        sets.append("enabled = ?"); params.append(1 if fields["enabled"] else 0)
    if not sets:
        return {"error": "no updatable fields provided"}
    params.append(fid)
    conn = _connect()
    try:
        with _lock:
            cur = conn.execute(f"UPDATE facts SET {', '.join(sets)} WHERE id = ?", params)
            conn.commit()
        if cur.rowcount == 0:
            return {"error": f"no fact {fid}"}
        return {"ok": True, "id": fid}
    finally:
        conn.close()


def delete_fact(fid) -> dict:
    conn = _connect()
    try:
        with _lock:
            cur = conn.execute("DELETE FROM facts WHERE id = ?", (fid,))
            conn.commit()
        if cur.rowcount == 0:
            return {"error": f"no fact {fid}"}
        return {"ok": True, "id": fid}
    finally:
        conn.close()


def counts_by_category() -> dict:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT category, COUNT(*) AS c FROM facts GROUP BY category ORDER BY c DESC"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) AS c FROM facts").fetchone()["c"]
        return {"total": total, "by_category": {r["category"]: r["c"] for r in rows}}
    finally:
        conn.close()


# ── MCP tools ───────────────────────────────────────────────────────────────

def register(mcp):

    @mcp.tool()
    def add_lore_fact(text: str, category: str = "", source: str = "") -> dict:
        """Add a 'did you know' lore fact to the shared trivia pool shown on the
        dashboard /play page while the DM composes a reply.

        Keep it short (one or two sentences) and genuinely interesting.
        category: free-form, but the curated set uses greyhawk, monster, rules,
                  spell, magic, history, planes, class. Use add_campaign_fact()
                  for campaign achievements instead of this.
        Returns {ok, id} or {error}."""
        return create_fact(text, category=category, source=source)

    @mcp.tool()
    def add_campaign_fact(text: str, campaign: str = "") -> dict:
        """Record a fun fact or achievement from an ongoing campaign — a great
        victory, a memorable death, a clever escape, a milestone reached. These
        join the 'did you know' rotation tagged with the campaign name, so
        players see highlights from current and past campaigns between turns.

        text:     the fact/achievement, phrased so it reads well standalone.
        campaign: campaign name to attribute it to; defaults to the active
                  campaign. Stored in the 'campaign' category.
        Returns {ok, id} or {error}."""
        name = (campaign or "").strip() or _active_campaign_name()
        return create_fact(text, category="campaign", source="campaign", campaign=name)

    @mcp.tool()
    def list_lore_facts(category: str = "", campaign: str = "", limit: int = 50) -> dict:
        """List lore facts, optionally filtered by category (e.g. 'campaign',
        'monster') and/or campaign name. Returns {facts, count}."""
        rows = list_facts(category=category or None,
                          campaign=campaign or None, limit=limit or None)
        return {"facts": rows, "count": len(rows)}

    @mcp.tool()
    def random_lore_facts(n: int = 3, category: str = "") -> dict:
        """Draw n random enabled lore facts (max 100), optionally from one
        category. Returns {facts, count}."""
        rows = random_facts(n=n, category=category or None)
        return {"facts": rows, "count": len(rows)}

    @mcp.tool()
    def update_lore_fact(fact_id: int, text: str = "", category: str = "",
                         source: str = "", campaign: str = "", enabled: int = -1) -> dict:
        """Edit an existing lore fact. Only non-empty arguments are applied;
        pass enabled=0 to hide a fact from the rotation or enabled=1 to show it.
        Returns {ok, id} or {error}."""
        fields: dict = {}
        if text:
            fields["text"] = text
        if category:
            fields["category"] = category
        if source:
            fields["source"] = source
        if campaign:
            fields["campaign"] = campaign
        if enabled in (0, 1):
            fields["enabled"] = enabled
        if not fields:
            return {"error": "nothing to update (pass at least one field)"}
        return update_fact(fact_id, **fields)

    @mcp.tool()
    def delete_lore_fact(fact_id: int) -> dict:
        """Permanently delete a lore fact by id. Returns {ok, id} or {error}."""
        return delete_fact(fact_id)
