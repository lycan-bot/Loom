"""Peril + backlash (D&D-mode S6): strain from a perilous power, discharge gated behind leveled skills. Offline."""
import tempfile
import unittest
from pathlib import Path
from loom import peril, sheet, state


def _camp():
    d = Path(tempfile.mkdtemp())
    (d / "world").mkdir()
    return d


def _caster(spath, name="Psi", gated=True, hp=20, hp_max=20):
    sh = sheet.blank(name, "human")
    sh["hp"], sh["hp_max"] = hp, hp_max
    sh["systems"] = ["psionics"]
    if gated:
        sh["skills"] = {"psionics": 30, "perception": 20, "control": 40}   # the three requires, leveled
    return sheet.put(spath, sh)


def _get(spath, name="Psi"):
    return sheet.get(sheet.load(state.load(spath)), name)


class GateTest(unittest.TestCase):
    def test_ungated_psionics_lists_missing_required_skills(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=False)
        g = peril.gate(_get(spath), "psionics")
        self.assertFalse(g["ok"])
        self.assertEqual(set(g["missing"]), {"psionics", "perception", "control"})

    def test_gated_psionics_is_ok(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        g = peril.gate(_get(spath), "psionics")
        self.assertEqual((g["ok"], g["missing"]), (True, []))

    def test_unknown_system_not_ok(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath)
        g = peril.gate(_get(spath), "nonsense")
        self.assertEqual((g["ok"], g["unknown"]), (False, True))


class AccrueTest(unittest.TestCase):
    def test_safe_system_is_inert(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        r = peril.accrue(spath, "Psi", "sorcery", "critical failure", "mortal")   # sorcery carries no peril
        self.assertEqual((r["event"], r["delta"], r["discharged"]), ("safe", 0, False))
        self.assertEqual(_get(spath)["peril"], 0)                                 # nothing accrued

    def test_unknown_character_noop(self):
        camp = _camp(); spath = camp / "state.json"
        self.assertEqual(peril.accrue(spath, "Nobody", "psionics", "failure", "mortal"), {})

    def test_success_eases_failure_spikes(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        peril.accrue(spath, "Psi", "psionics", "failure", "mortal")               # +30
        self.assertEqual(_get(spath)["peril"], 30)
        peril.accrue(spath, "Psi", "psionics", "critical success", "mortal")      # -30
        self.assertEqual(_get(spath)["peril"], 0)                                 # eased (clamped at 0)

    def test_ungated_failure_doubles(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=False)
        peril.accrue(spath, "Psi", "psionics", "failure", "mortal")               # +30 ×2 (ungated) = 60
        self.assertEqual(_get(spath)["peril"], 60)

    def test_gated_crit_fail_does_not_discharge(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        r = peril.accrue(spath, "Psi", "psionics", "critical failure", "mortal")  # +50, no ×2 — below the ceiling
        self.assertEqual((r["peril"], r["discharged"], r["event"]), (50, False, "strained"))


class DischargeTest(unittest.TestCase):
    def test_ungated_crit_fail_discharges_and_backlashes(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=False, hp=20, hp_max=20)
        r = peril.accrue(spath, "Psi", "psionics", "critical failure", "mortal")  # +50×2 = 100 → discharge
        self.assertTrue(r["discharged"])
        self.assertEqual(r["peril"], 0)                                           # the strain resets
        self.assertIsNotNone(r["backlash"])
        self.assertEqual(r["backlash"]["status"], "dead")                         # catastrophic 2×hp_max from full → slain
        self.assertEqual(_get(spath)["status"], "dead")

    def test_backlash_respects_the_slider(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=False, hp=20, hp_max=20)
        r = peril.accrue(spath, "Psi", "psionics", "critical failure", "downed")  # same discharge, 'downed' slider
        self.assertTrue(r["discharged"])
        self.assertEqual(r["backlash"]["status"], "downed")                       # downed, not slain

    def test_gated_caster_discharges_slower(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True, hp=20, hp_max=20)
        self.assertFalse(peril.accrue(spath, "Psi", "psionics", "critical failure", "mortal")["discharged"])  # 50
        self.assertTrue(peril.accrue(spath, "Psi", "psionics", "critical failure", "mortal")["discharged"])   # 100


class BacklashDamageTest(unittest.TestCase):
    def test_catastrophic_is_double_hp_max(self):
        self.assertEqual(peril.backlash_damage("psionics", 20), 40)

    def test_unknown_severity_defaults_to_full(self):
        self.assertEqual(peril.backlash_damage("nonsense", 20), 20)               # peril_of {} → 1.0× hp_max


class FromControlTest(unittest.TestCase):
    def test_pulls_band_from_a_resolve_result(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        r = peril.from_control(spath, "Psi", "psionics", {"band": "failure", "skill": "control"}, "mortal")
        self.assertEqual(r["delta"], 30)                                          # read the 'failure' band

    def test_malformed_noop(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath)
        self.assertEqual(peril.from_control(spath, "Psi", "psionics", "not a dict", "mortal"), {})


class ClauseStrainTest(unittest.TestCase):
    def test_high_peril_colours_strain_never_the_number(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        sheet.adjust_peril(spath, "Psi", 75)
        cl = sheet.clause(_get(spath))
        self.assertIn("fraying", cl)                                              # near-discharge strain shown…
        self.assertNotIn("75", cl)                                                # …never the raw number

    def test_mid_peril_colours_strain(self):
        camp = _camp(); spath = camp / "state.json"; _caster(spath, gated=True)
        sheet.adjust_peril(spath, "Psi", 50)
        self.assertIn("straining to hold", sheet.clause(_get(spath)))


class RedTeamFixesTest(unittest.TestCase):
    def test_huge_hp_max_is_capped_and_backlash_still_slays(self):
        # red-team: a catastrophic backlash must not silently deal 0 damage for an astronomical hand-edited hp_max
        camp = _camp(); spath = camp / "state.json"
        sh = sheet.blank("Psi", "human")
        sh["hp"], sh["hp_max"], sh["systems"] = 10 ** 400, 10 ** 400, ["psionics"]   # absurd hand-edit, ungated
        sheet.put(spath, sh)
        self.assertLessEqual(_get(spath)["hp_max"], sheet.HP_MAX_CAP)                 # capped on clean
        r = peril.accrue(spath, "Psi", "psionics", "critical failure", "mortal")      # +50×2 = 100 → discharge
        self.assertTrue(r["discharged"])
        self.assertEqual(r["backlash"]["status"], "dead")                            # slain, NOT silently 'unharmed'

    def test_backlash_damage_bounded_for_huge_hp_max(self):
        d = peril.backlash_damage("psionics", 10 ** 400)                              # must not overflow → 0
        self.assertEqual(d, 2 * sheet.HP_MAX_CAP)                                     # clamped to 2× the cap


if __name__ == "__main__":
    unittest.main()
