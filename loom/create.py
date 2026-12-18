"""loom.create — character creation (D&D-mode S2): the isekai insert.

The player authors who they are — a race (from the bible), their abilities and a few starting skills, an
optional self-description and their interests + faults — and it lands as BOTH halves of a character: the
IDENTITY (the player-character canon node, via player.save, so the narrator knows and addresses them) and
the MECHANICS (the sheet, via sheet.put, seeded from the race). Trusted player/operator authorship — the
up-front shaping of who you are, not the mid-play rewrite the referee guards. Only REAL skills/systems from
the bible are seeded; everything coerces fail-soft.
"""
from __future__ import annotations
from . import player, sheet, bible


def character(world, spath, name, race="human", role="", abilities=None, skills=None, systems=None,
              description="", interests="", faults="", wants="", location="") -> dict:
    """Create (or re-create) the player character: write the PC identity node AND the starting sheet. Returns
    {node, sheet} (or {} if no name). `abilities` overrides per-ability scores; `skills`/`systems` seed the
    sheet (only bible-real ones); interests + faults colour the identity, woven into the self-description the
    narrator reads."""
    name = str(name or "").strip()
    if not name:
        return {}
    # coerce EVERY caller-controlled field to its type BEFORE any write, so a malformed input (a wrong-typed
    # skills/abilities from the API, a non-string field) never crashes mid-create and leaves HALF a character
    race = str(race or "human").strip() or "human"
    abilities = abilities if isinstance(abilities, dict) else {}
    skills = skills if isinstance(skills, dict) else {}
    systems = [systems] if isinstance(systems, str) else (systems if isinstance(systems, list) else [])
    interests, faults = str(interests or "").strip(), str(faults or "").strip()
    # the IDENTITY: fold interests + faults into the self-description so the narrator reads them as character
    desc = str(description or "").strip()
    extra = []
    if interests:
        extra.append("Drawn to " + interests + ".")
    if faults:
        extra.append("Their flaw: " + faults + ".")
    body = (desc + (" " if desc and extra else "") + " ".join(extra)).strip()
    player.save(world, name, role=str(role or ""), description=body, wants=str(wants or ""),
                location=str(location or ""))

    # the MECHANICS: a sheet seeded from the race, with the chosen starting skills + known magic systems
    sh = sheet.blank(name, race, abilities=abilities)
    for sk, lv in skills.items():
        if bible.skill(sk):                                 # only a real skill from the bible is seeded
            try:
                sh["skills"][sheet._norm(sk)] = max(0, min(sheet.SKILL_CAP, int(lv)))
            except (TypeError, ValueError, ArithmeticError):
                pass
    sh["systems"] = [sheet._norm(s) for s in systems if bible.magic_system(s)]   # only real systems
    stored = sheet.put(spath, sh)
    return {"node": player.get(world), "sheet": stored}
