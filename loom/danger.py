"""loom.danger — danger + lethality (D&D-mode S5): what a blessed blow does, and whether death is final.

A resolved attack (resolve.check → a damage number the engine computes, never the narrator's prose) feeds
danger.strike here; it applies the hit to the sheet's HP under the LETHALITY SLIDER and decides the character's
fate. The slider is the operator's dial on stakes:

  none       — plot armour: HP never drops below 1; a character can be hurt, never downed or slain.
  downed     — a lost fight DOWNS you (unconscious, out of the scene) but never kills; healing revives you.
  mortal     — downed first; a further blow while down, or a catastrophic single hit, SLAYS you — but death is
               recoverable (an in-fiction resurrection, or an out-of-fiction checkpoint reload of an earlier save).
  permadeath — the same road to death, but it is FINAL: no resurrection.

The diode: the damage is the engine's (a resolved check), the fate is the slider's deterministic rule; the
narrator only READS hp/status (sheet.clause already colours wounded / downed / dead) to show how a character
fares — it never writes a wound or a death in prose. Default-OFF with rpg_mode: danger.* is called only in play
when the mode is on, so loom is byte-identical when off. strike takes the lethality string from the caller (the
play layer passes cfg['lethality']), so danger.py needs no config import — it mirrors resolve taking a difficulty.
"""
from __future__ import annotations
from . import sheet as _sheet, state

LETHALITY = ("none", "downed", "mortal", "permadeath")
_DEFAULT = "downed"       # the gentlest sane stake for an RPG: a lost fight has teeth, but nothing is permanent


def normalize(lethality) -> str:
    """Coerce a lethality setting to one of the four steps; an unknown/garbled value → the default (fail-soft)."""
    s = str(lethality or "").strip().lower()
    return s if s in LETHALITY else _DEFAULT


def can_recover(lethality) -> bool:
    """Whether a slain character may be brought back under this slider. Only at 'mortal' — 'permadeath' forbids
    it, and 'none'/'downed' never produce a corpse to recover."""
    return normalize(lethality) == "mortal"


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError, ArithmeticError):   # ArithmeticError covers int(inf)'s OverflowError
        return default


def strike(spath, name, damage, lethality) -> dict:
    """Apply a blessed `damage` number to a character under the lethality slider, writing HP (and status, if the
    fate changed) through the sheet's chokepoints. Returns {hp, status, event, fatal}; a no-op ({}) for an unknown
    character. event ∈ unharmed | hurt | downed | already-down | slain | already-dead — the narrator colours it."""
    lethality = normalize(lethality)
    dmg = max(0, _int(damage))                                  # a negative 'damage' is not healing — see heal()
    sh = _sheet.get(_sheet.load(state.load(spath)), name)
    if not sh:
        return {}
    hp, hp_max, status = sh["hp"], sh["hp_max"], sh["status"]
    if status == "dead":
        return {"hp": hp, "status": "dead", "event": "already-dead", "fatal": False}
    if dmg <= 0:
        return {"hp": hp, "status": status, "event": "unharmed", "fatal": False}

    raw = hp - dmg                                              # may fall below 0 — the overkill measures a lethal blow
    if status == "downed":
        # already down: a hit can't stand you up, and down is as low as the gentle sliders go — only a lethal
        # slider finishes you (the down→die road). This is what stops a 'none'/'downed' strike reviving you.
        if lethality in ("mortal", "permadeath"):
            new_hp, new_status, event = 0, "dead", "slain"
        else:
            new_hp, new_status, event = 0, "downed", "already-down"
    elif lethality == "none":
        new_hp, new_status, event = max(1, raw), "alive", "hurt"    # plot armour: an upright character never falls
    elif raw > 0:
        new_hp, new_status, event = raw, "alive", "hurt"
    elif lethality == "downed":
        new_hp, new_status, event = 0, "downed", "downed"
    else:                                                      # mortal / permadeath, from alive → 0
        new_hp = 0
        catastrophic = raw <= -hp_max                          # a single blow past -max is unsurvivable, even from full
        new_status, event = ("dead", "slain") if catastrophic else ("downed", "downed")

    _sheet.adjust_hp(spath, name, new_hp - hp)                 # the blessed HP write (clamps 0..max)
    if new_status != status:
        _sheet.set_status(spath, name, new_status)
    if new_status == "dead" and status != "dead":             # stamp finality AT death — resurrect reads THIS, not
        _sheet.set_death_stamp(spath, name, lethality)        # the live slider, so permadeath survives a downgrade
    return {"hp": new_hp, "status": new_status, "event": event, "fatal": new_status == "dead"}


def heal(spath, name, amount) -> dict:
    """Restore HP. A DOWNED character healed above 0 stands back up; a dead character is beyond healing (see
    resurrect). Returns {hp, status, event ∈ healed | revived | beyond-healing}; a no-op ({}) if unknown."""
    amt = max(0, _int(amount))
    sh = _sheet.get(_sheet.load(state.load(spath)), name)
    if not sh:
        return {}
    if sh["status"] == "dead":
        return {"hp": sh["hp"], "status": "dead", "event": "beyond-healing"}
    _sheet.adjust_hp(spath, name, amt)
    sh2 = _sheet.get(_sheet.load(state.load(spath)), name)
    if sh["status"] == "downed" and sh2["hp"] > 0:             # back on your feet
        _sheet.set_status(spath, name, "alive")
        return {"hp": sh2["hp"], "status": "alive", "event": "revived"}
    return {"hp": sh2["hp"], "status": sh2["status"], "event": "healed"}


def resurrect(spath, name, hp=None) -> dict:
    """Bring a SLAIN character back — the in-fiction recovery, gated by the DEATH-TIME lethality stamp (the sheet's
    death_lethality), NOT the live slider: a character slain under 'permadeath' stays unrecoverable even if the
    operator later lowers the slider to 'mortal'. Allowed only when the death itself was recoverable (slain under
    'mortal'), restoring them to alive at `hp` (default 1) and clearing the stamp. A no-op if not actually dead.
    Returns {ok, status, hp, event} or {ok: False, refused?, reason}."""
    sh = _sheet.get(_sheet.load(state.load(spath)), name)
    if not sh:
        return {"ok": False, "reason": "no such character"}
    if sh["status"] != "dead":
        return {"ok": False, "reason": "not slain", "status": sh["status"]}
    stamp = sh.get("death_lethality", "")
    if not can_recover(stamp):                                 # the DURABLE death-time slider — never the live config
        return {"ok": False, "refused": True,
                "reason": "death is final" + (" (slain under '" + stamp + "')" if stamp else "")}
    back = max(1, _int(hp, 1))
    _sheet.set_status(spath, name, "alive")
    _sheet.set_death_stamp(spath, name, "")                    # revived → clear the stamp
    _sheet.adjust_hp(spath, name, back - sh["hp"])             # from 0 up to `back` (adjust_hp clamps to hp_max)
    return {"ok": True, "status": "alive", "hp": min(back, sh["hp_max"]), "event": "resurrected"}
