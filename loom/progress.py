"""loom.progress — skill progression (D&D-mode S4): a character grows by DOING, on blessed outcomes.

A resolved check (resolve.check — the engine's dice result, never the narrator's prose) feeds progress here:
the skill used earns sub-level XP scaled by (a) how hard the opposition was RELATIVE to the doer — so beating
trivial challenges teaches nothing, the anti-grind — and (b) the outcome band — a success teaches more than a
failure, but even a hard failure teaches a little. XP accumulates and bumps the skill level on the sheet via
sheet.progress_skill — the diode's write side. The narrator only ever READS the resulting level to colour how
practised a character is; it never grants a level in prose.

Default-OFF with the rest of rpg_mode: play (S3b) calls this only when the mode is on, so loom is byte-identical
when off. The INPUT is always a deterministic check result, so progression can never self-propagate off model text.

The residual leak (bounded, documented): the model proposes the check's FRAME, so it could over-claim difficulty
to inflate the opposition. challenge() caps gain once opposition meets the doer, and a static difficulty tops out
at 'deadly' (resolve.DIFFICULTY) — so a doer already past that band can't be farmed on dummies, and inflating
difficulty makes checks genuinely hard to PASS (mostly failure-XP, plainly narrated). Scene-warrant gating on the
frame is S3b's job; here the floor is challenge + the difficulty ceiling.
"""
from __future__ import annotations
from . import sheet as _sheet, state

# the outcome band → base XP (a success teaches more; even a hard failure teaches a little)
_BAND_XP = {"critical success": 5, "strong success": 4, "success": 3,
            "partial": 2, "failure": 1, "critical failure": 1}
_CHALLENGE_WINDOW = 20   # opposition this far BELOW the doer's skill teaches nothing (anti-grind); at/above → full
_COST_BASE = 5           # XP to leave level 0; rises by 1 per level, so mastery is slow (the anti-grind's twin)


def level_cost(level) -> int:
    """XP needed to advance FROM `level` to level+1 — rises with level so the climb to mastery is slow."""
    try:
        return _COST_BASE + max(0, int(level))
    except (TypeError, ValueError, ArithmeticError):     # ArithmeticError covers int(inf)'s OverflowError
        return _COST_BASE


def challenge(doer_skill, opp_skill) -> float:
    """0..1: how much this opposition can teach the doer. Full at opp ≥ doer; 0 once opp is a full window below
    (nothing to learn from a foe far beneath you). From the check's own skills — a blessed, engine-side signal."""
    try:
        gap = int(doer_skill) - int(opp_skill)
    except (TypeError, ValueError, ArithmeticError):
        return 0.0
    gap = max(-_CHALLENGE_WINDOW, min(_CHALLENGE_WINDOW, gap))   # bound BEFORE the float division — a huge int
    return max(0.0, min(1.0, 1.0 - gap / _CHALLENGE_WINDOW))     # overflows gap/WINDOW; the clamp makes it identical


def gain(doer_skill, opp_skill, band_label) -> int:
    """The XP one check earns its doer's skill: the band's base × the challenge factor, half-up rounded. 0 for a
    trivial opposition (anti-grind) or an unknown band. Pure — a deterministic function of the check result."""
    base = _BAND_XP.get(str(band_label or "").strip().lower(), 0)
    if base <= 0:
        return 0
    return int(base * challenge(doer_skill, opp_skill) + 0.5)


def apply(spath, name, skill, doer_skill, opp_skill, band_label) -> dict:
    """Grant a character the XP a check earned on `skill` and bump the level if the XP crossed the cost. Returns
    {skill, before, after, gained, leveled} — gained 0 / leveled False when nothing was earned (a no-op write)."""
    before = _sheet.skill_level(_sheet.get(_sheet.load(state.load(spath)), name), skill)
    g = gain(doer_skill, opp_skill, band_label)
    noop = {"skill": skill, "before": before, "after": before, "gained": 0, "leveled": False}
    if g <= 0:
        return noop
    sh = _sheet.progress_skill(spath, name, skill, g, level_cost)
    if not sh:                                           # nothing written (unknown char / empty skill) → no gain,
        return noop                                      # never report gained>0 on a no-op write (phantom progress)
    after = _sheet.skill_level(sh, skill)
    return {"skill": skill, "before": before, "after": after, "gained": g, "leveled": after > before}


def from_check(spath, name, result) -> dict:
    """Apply progression straight from a resolve.check() result dict (the S3b entry point): it already carries
    doer_skill, opp_skill and the band. A no-op ({}) if the result is malformed / lacks a skill."""
    if not isinstance(result, dict) or not str(result.get("skill") or "").strip():
        return {}
    return apply(spath, name, result["skill"], result.get("doer_skill", 0),
                 result.get("opp_skill", 0), result.get("band"))
