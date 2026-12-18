"""loom.peril — peril + backlash (D&D-mode S6): wielding a dangerous power strains you, and overreach bites back.

Some magic systems (bible.MagicSystem.peril) carry BACKLASH — the power resists its wielder, held in check only
by a 'control' skill. Each perilous casting is paced by a blessed CONTROL check (resolve.check on the system's
control skill); peril.accrue moves the caster's peril track from that check's band: mastery (a success) eases it,
overreach (a failure) spikes it, and casting UNGATED — without the system's required skills leveled — spikes it
twice as hard. When the track reaches the ceiling it DISCHARGES: the strain resets and a backlash fires per the
system's severity, struck through danger (S5) so the lethality slider governs how deadly it is — at
'catastrophic', the mind gutters out.

This is the "gated behind leveled skills" of the brief: you can always TRY to wield psionics, but without the
required skills (gate) your overreach accrues peril twice as fast, so an untrained mind courts the backlash a
trained one holds off.

The diode: the control band is the engine's (a resolved check), the peril math + the discharge are deterministic,
the backlash damage is engine-computed and applied through the blessed danger.strike; the narrator only READS the
peril track (sheet.clause) to colour the strain — it never writes peril or a backlash in prose. Default-OFF with
rpg_mode; a safe system (no peril — e.g. sorcery) or a non-caster is INERT, so those paths are byte-identical.
"""
from __future__ import annotations
from . import sheet as _sheet, bible, danger, state

_THRESHOLD = _sheet.PERIL_CAP     # discharge when the track reaches the ceiling (shared with the sheet clamp)
_UNGATED_MULT = 2                 # casting without the required skills leveled doubles the peril a failure accrues
# a blessed control-check band → peril delta (mastery eases, overreach spikes)
_BAND_PERIL = {"critical success": -30, "strong success": -15, "success": -8,
               "partial": 15, "failure": 30, "critical failure": 50}
# a system's peril severity → backlash damage as a multiple of the caster's hp_max (danger applies it under the slider)
_SEVERITY_DMG = {"minor": 0.5, "severe": 1.0, "catastrophic": 2.0}


def gate(sheet, system) -> dict:
    """Can this character wield `system` SAFELY? {ok, missing, unknown} — ok iff every required skill (bible
    'requires') is leveled (>0). An unknown system is not ok; a conventional system (no requires) always is. You
    can still TRY while ungated — it just accrues peril twice as fast (see accrue)."""
    m = bible.magic_system(system)
    if not m:
        return {"ok": False, "missing": [], "unknown": True}
    missing = [s for s in m.requires if _sheet.skill_level(sheet, s) <= 0]
    return {"ok": not missing, "missing": missing, "unknown": False}


def backlash_damage(system, hp_max) -> int:
    """The backlash a discharge of `system` deals — its severity × the caster's hp_max (an unknown severity →
    a full hp_max hit). Pure; danger.strike then applies it under the lethality slider."""
    sev = str(bible.peril_of(system).get("severity", "")).strip().lower()
    try:
        hm = min(max(0, int(hp_max)), _sheet.HP_MAX_CAP)   # bound BEFORE the float multiply — a huge hp_max would
        return int(round(_SEVERITY_DMG.get(sev, 1.0) * hm))  # overflow it to inf and silently zero the backlash out
    except (TypeError, ValueError, ArithmeticError):
        return 0


def accrue(spath, name, system, control_band, lethality=None) -> dict:
    """Move a caster's peril from a blessed CONTROL-check band after wielding `system`, and discharge a backlash
    if it reaches the ceiling. A safe/unknown system is inert. Returns {system, peril, delta, discharged, backlash,
    event}; backlash is the danger.strike result on a discharge, else None. event ∈ safe | eased | strained |
    steady | discharged. A no-op ({}) for an unknown character."""
    sh = _sheet.get(_sheet.load(state.load(spath)), name)
    if not sh:
        return {}
    if not bible.has_peril(system):                            # sorcery, a non-caster, an unknown system → inert
        return {"system": system, "peril": _sheet.peril(sh), "delta": 0,
                "discharged": False, "backlash": None, "event": "safe"}
    delta = _BAND_PERIL.get(str(control_band or "").strip().lower(), 0)
    if delta > 0 and not gate(sh, system)["ok"]:               # ungated overreach bites twice as hard
        delta *= _UNGATED_MULT
    _sheet.adjust_peril(spath, name, delta)
    peril_now = _sheet.peril(_sheet.get(_sheet.load(state.load(spath)), name))
    if peril_now >= _THRESHOLD:                                # DISCHARGE: reset the strain, fire the backlash
        _sheet.adjust_peril(spath, name, -peril_now)
        back = danger.strike(spath, name, backlash_damage(system, sh["hp_max"]), lethality)
        return {"system": system, "peril": 0, "delta": delta, "discharged": True,
                "backlash": back, "event": "discharged"}
    event = "eased" if delta < 0 else ("strained" if delta > 0 else "steady")
    return {"system": system, "peril": peril_now, "delta": delta, "discharged": False,
            "backlash": None, "event": event}


def from_control(spath, name, system, control_result, lethality=None) -> dict:
    """Accrue peril straight from a resolve.check() result for the system's control skill (the S3b entry point):
    it carries the band. A no-op ({}) if the result is malformed."""
    if not isinstance(control_result, dict):
        return {}
    return accrue(spath, name, system, control_result.get("band"), lethality)
