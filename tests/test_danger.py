"""Danger + lethality (D&D-mode S5): the blessed blow, the 4-step slider, setting-gated recovery. Offline."""
import tempfile
import unittest
from pathlib import Path
from loom import danger, sheet, state, provenance


def _camp():
    d = Path(tempfile.mkdtemp())
    (d / "world").mkdir()
    return d


def _seed(spath, name="Gorm", hp=20, hp_max=20, status="alive"):
    sh = sheet.blank(name, "human")
    sh["hp"], sh["hp_max"], sh["status"] = hp, hp_max, status
    return sheet.put(spath, sh)


def _get(spath, name="Gorm"):
    return sheet.get(sheet.load(state.load(spath)), name)


class SliderTest(unittest.TestCase):
    def test_normalize(self):
        for s in danger.LETHALITY:
            self.assertEqual(danger.normalize(s), s)
        self.assertEqual(danger.normalize("DOWNED "), "downed")
        self.assertEqual(danger.normalize("garbage"), "downed")   # unknown → the default
        self.assertEqual(danger.normalize(None), "downed")

    def test_can_recover_only_mortal(self):
        self.assertTrue(danger.can_recover("mortal"))
        for s in ("none", "downed", "permadeath", "garbage"):
            self.assertFalse(danger.can_recover(s))


class NoneLethalityTest(unittest.TestCase):
    def test_plot_armour_never_below_1(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=20)
        r = danger.strike(spath, "Gorm", 999, "none")
        self.assertEqual((r["hp"], r["status"], r["event"], r["fatal"]), (1, "alive", "hurt", False))
        self.assertEqual(_get(spath)["hp"], 1)


class DownedLethalityTest(unittest.TestCase):
    def test_zero_hp_downs_never_kills(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10)
        r = danger.strike(spath, "Gorm", 10, "downed")
        self.assertEqual((r["status"], r["event"], r["fatal"]), ("downed", "downed", False))
        r2 = danger.strike(spath, "Gorm", 999, "downed")         # a further blow does no worse than down
        self.assertEqual((r2["status"], r2["event"], r2["fatal"]), ("downed", "already-down", False))

    def test_heal_revives_a_downed_character(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10)
        danger.strike(spath, "Gorm", 10, "downed")               # → downed at 0
        r = danger.heal(spath, "Gorm", 5)
        self.assertEqual((r["status"], r["event"]), ("alive", "revived"))
        self.assertEqual(_get(spath)["hp"], 5)


class MortalLethalityTest(unittest.TestCase):
    def test_down_then_die(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        r = danger.strike(spath, "Gorm", 10, "mortal")           # from full → downed (not a one-shot)
        self.assertEqual((r["status"], r["event"]), ("downed", "downed"))
        r2 = danger.strike(spath, "Gorm", 1, "mortal")           # a blow while down → slain
        self.assertEqual((r2["status"], r2["event"], r2["fatal"]), ("dead", "slain", True))

    def test_catastrophic_one_shot_from_full(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        r = danger.strike(spath, "Gorm", 25, "mortal")           # raw = 10-25 = -15 <= -hp_max(10) → slain outright
        self.assertEqual((r["status"], r["event"], r["fatal"]), ("dead", "slain", True))

    def test_not_quite_catastrophic_only_downs(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        r = danger.strike(spath, "Gorm", 19, "mortal")           # raw = -9 > -10 → downed, not dead
        self.assertEqual((r["status"], r["fatal"]), ("downed", False))

    def test_resurrect_allowed_at_mortal(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        danger.strike(spath, "Gorm", 25, "mortal")               # dead
        r = danger.resurrect(spath, "Gorm")
        self.assertEqual((r["ok"], r["status"], r["hp"]), (True, "alive", 1))
        self.assertEqual(_get(spath)["status"], "alive")


class PermadeathTest(unittest.TestCase):
    def test_death_is_final(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        danger.strike(spath, "Gorm", 25, "permadeath")           # slain (catastrophic)
        self.assertEqual(_get(spath)["status"], "dead")
        r = danger.resurrect(spath, "Gorm")
        self.assertEqual((r["ok"], r.get("refused")), (False, True))
        self.assertEqual(_get(spath)["status"], "dead")          # still dead — the resurrection was refused


class EdgeTest(unittest.TestCase):
    def test_strike_unknown_character_is_noop(self):
        camp = _camp(); spath = camp / "state.json"
        self.assertEqual(danger.strike(spath, "Nobody", 5, "mortal"), {})

    def test_strike_already_dead_is_noop_event(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10, status="dead")
        r = danger.strike(spath, "Gorm", 5, "mortal")
        self.assertEqual((r["status"], r["event"], r["fatal"]), ("dead", "already-dead", False))

    def test_zero_and_negative_damage_unharmed(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10)
        self.assertEqual(danger.strike(spath, "Gorm", 0, "mortal")["event"], "unharmed")
        self.assertEqual(danger.strike(spath, "Gorm", -5, "mortal")["event"], "unharmed")
        self.assertEqual(_get(spath)["hp"], 10)                  # untouched

    def test_inf_damage_coerced_not_crashed(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        r = danger.strike(spath, "Gorm", float("inf"), "mortal")  # inf → _int catches → 0 → unharmed
        self.assertEqual(r["event"], "unharmed")

    def test_heal_does_not_raise_a_corpse(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10, status="dead")
        r = danger.heal(spath, "Gorm", 5)
        self.assertEqual((r["status"], r["event"]), ("dead", "beyond-healing"))

    def test_resurrect_noop_if_not_dead(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10)
        r = danger.resurrect(spath, "Gorm")
        self.assertEqual((r["ok"], r["reason"]), (False, "not slain"))


class DiodeTest(unittest.TestCase):
    def test_strike_logs_hp_and_status(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        danger.strike(spath, "Gorm", 10, "mortal")               # hp 10->0 AND status alive->downed
        hp_rows = provenance.history(spath, name="Gorm", field="hp")
        st_rows = provenance.history(spath, name="Gorm", field="status")
        self.assertTrue(hp_rows and hp_rows[0]["new"] == "0")
        self.assertTrue(st_rows and st_rows[0]["new"] == "downed")


class RedTeamFixesTest(unittest.TestCase):
    def test_none_strike_does_not_revive_a_downed_character(self):
        # red-team: a downed character struck under 'none' (slider moved mid-game) must NOT stand back up
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=0, hp_max=10, status="downed")           # downed from an earlier, harsher fight
        r = danger.strike(spath, "Gorm", 4, "none")              # the slider is now 'none'; an enemy hits
        self.assertEqual((r["status"], r["event"], r["fatal"]), ("downed", "already-down", False))
        self.assertEqual(_get(spath)["status"], "downed")        # still down — an attack never revives

    def test_permadeath_is_stamped_and_survives_a_slider_downgrade(self):
        # red-team: permadeath finality is stamped AT death, so lowering the slider to 'mortal' can't undo it
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        danger.strike(spath, "Gorm", 25, "permadeath")           # slain under permadeath
        self.assertEqual(_get(spath)["death_lethality"], "permadeath")   # the durable death-time stamp…
        r = danger.resurrect(spath, "Gorm")                      # …which resurrect reads, not the live slider
        self.assertEqual((r["ok"], r.get("refused")), (False, True))
        self.assertEqual(_get(spath)["status"], "dead")

    def test_mortal_death_is_recoverable_and_the_stamp_clears_on_revival(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, hp=10, hp_max=10)
        danger.strike(spath, "Gorm", 25, "mortal")               # slain under mortal
        self.assertEqual(_get(spath)["death_lethality"], "mortal")
        r = danger.resurrect(spath, "Gorm")
        self.assertEqual((r["ok"], r["status"]), (True, "alive"))
        self.assertEqual(_get(spath)["death_lethality"], "")     # cleared on revival


if __name__ == "__main__":
    unittest.main()
