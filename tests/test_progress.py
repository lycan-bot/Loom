"""Skill progression (D&D-mode S4): grow by DOING, on blessed check outcomes. Offline, deterministic."""
import random
import tempfile
import unittest
from pathlib import Path
from loom import progress, sheet, resolve, state, provenance


def _camp():
    d = Path(tempfile.mkdtemp())
    (d / "world").mkdir()
    return d


def _seed(spath, name="Gorm", race="human", skills=None):
    sh = sheet.blank(name, race)
    sh["skills"] = skills or {}
    return sheet.put(spath, sh)


class GainTest(unittest.TestCase):
    def test_trivial_opposition_teaches_nothing(self):
        # a full window below → 0, even on a crit success — THE anti-grind
        self.assertEqual(progress.gain(80, 60, "critical success"), 0)   # gap 20 == window
        self.assertEqual(progress.gain(80, 10, "critical success"), 0)   # far below → 0

    def test_at_or_above_opposition_is_full(self):
        self.assertEqual(progress.gain(30, 30, "success"), 3)            # equal → full base
        self.assertEqual(progress.gain(30, 90, "success"), 3)            # stronger foe → still clamped to full

    def test_band_scales_the_gain(self):
        crit = progress.gain(30, 30, "critical success")
        succ = progress.gain(30, 30, "success")
        fail = progress.gain(30, 30, "failure")
        self.assertGreater(crit, succ)
        self.assertGreater(succ, fail)
        self.assertGreaterEqual(fail, 1)                                 # even a hard failure teaches a little

    def test_unknown_or_missing_band_is_zero(self):
        self.assertEqual(progress.gain(30, 30, "whatever"), 0)
        self.assertEqual(progress.gain(30, 30, None), 0)

    def test_challenge_clamped_0_1(self):
        self.assertEqual(progress.challenge(50, 50), 1.0)
        self.assertEqual(progress.challenge(50, 90), 1.0)                # above → clamped to 1
        self.assertEqual(progress.challenge(50, 30), 0.0)               # a full window below → 0
        self.assertEqual(progress.challenge(50, 40), 0.5)


class ApplyTest(unittest.TestCase):
    def test_accumulates_xp_then_levels(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 10})                              # cost to leave 10 is 5+10 = 15
        for _ in range(4):                                             # 4 successes = 12 xp banked, not yet 15
            r = progress.apply(spath, "Gorm", "melee", 10, 10, "success")
            self.assertFalse(r["leveled"])
        r = progress.apply(spath, "Gorm", "melee", 10, 10, "success")   # 15 → bump
        self.assertTrue(r["leveled"])
        self.assertEqual((r["before"], r["after"]), (10, 11))
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 11)
        self.assertEqual(sh["skill_xp"]["melee"], 0)                    # 15 - 15 consumed exactly

    def test_trivial_check_is_a_noop(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 40})
        r = progress.apply(spath, "Gorm", "melee", 40, 10, "critical success")   # foe far below → 0
        self.assertEqual((r["gained"], r["leveled"]), (0, False))
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 40)
        self.assertEqual(sh.get("skill_xp", {}).get("melee", 0), 0)     # nothing banked

    def test_big_gain_bumps_multiple_levels_and_carries_remainder(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 0})
        # cost(0)+cost(1)+cost(2) = 5+6+7 = 18 to reach level 3; give 20 → level 3, remainder 2
        sheet.progress_skill(spath, "Gorm", "melee", 20, progress.level_cost)
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 3)
        self.assertEqual(sh["skill_xp"]["melee"], 2)

    def test_level_caps_at_100_no_overflow(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 99})
        sheet.progress_skill(spath, "Gorm", "melee", 10 ** 9, progress.level_cost)   # absurd gain
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 100)                    # capped
        self.assertEqual(sh["skill_xp"]["melee"], 0)                    # cleared at the ceiling

    def test_inf_gain_coerced_not_crashed(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 10})
        # an inf xp_gain must coerce away (not raise OverflowError) → gain 0 → a no-op {}
        self.assertEqual(sheet.progress_skill(spath, "Gorm", "melee", float("inf"), progress.level_cost), {})


class DiodeTest(unittest.TestCase):
    def test_farming_a_trivial_foe_never_levels(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 50})
        for _ in range(50):                                            # hammer an 'easy' (25) foe; gap 25 > window
            r = progress.apply(spath, "Gorm", "melee", 50, resolve.difficulty_skill("easy"), "critical success")
            self.assertEqual(r["gained"], 0)
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 50)                     # the grind is dead

    def test_from_check_levels_off_a_real_resolve_result(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 20})
        doer = sheet.get(sheet.load(state.load(spath)), "Gorm")
        rng = random.Random(1)
        total = 0
        for _ in range(20):                                            # an appropriate 'hard' (65) foe
            res = resolve.check(doer, "melee", difficulty="hard", rng=rng)
            total += progress.from_check(spath, "Gorm", res).get("gained", 0)
        self.assertGreater(total, 0)                                    # it DID teach…
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertGreater(sh["skills"]["melee"], 20)                   # …and the skill grew

    def test_from_check_noop_on_malformed(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 20})
        self.assertEqual(progress.from_check(spath, "Gorm", {"no": "skill"}), {})
        self.assertEqual(progress.from_check(spath, "Gorm", "not a dict"), {})

    def test_level_up_is_logged_sub_level_xp_is_quiet(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 0})
        progress.apply(spath, "Gorm", "melee", 0, 0, "partial")          # +2 xp, cost(0)=5 → no level, no log
        self.assertEqual(len(provenance.history(spath, field="skill:melee")), 0)
        progress.apply(spath, "Gorm", "melee", 0, 0, "critical success")  # +5 → 7 ≥ 5 → level 1, logged
        rows = provenance.history(spath, field="skill:melee")
        self.assertEqual(len(rows), 1)                                   # only the level-up logged
        self.assertEqual((rows[0]["old"], rows[0]["new"]), ("0", "1"))


class RedTeamFixesTest(unittest.TestCase):
    def test_huge_int_skill_does_not_overflow(self):
        # a hand-edited/corrupt huge skill value must coerce fail-soft, NOT raise OverflowError at the float division
        self.assertEqual(progress.challenge(10 ** 400, 0), 0.0)          # trivial foe, gap clamped
        self.assertEqual(progress.challenge(-(10 ** 400), 0), 1.0)       # overwhelming foe, clamped to full
        self.assertEqual(progress.gain(10 ** 400, 0, "success"), 0)      # propagates through gain without crashing

    def test_direct_level_write_clears_banked_xp(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 50})
        sheet.progress_skill(spath, "Gorm", "melee", 40, progress.level_cost)   # bank 40 xp at level 50 (cost 55)
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual((sh["skills"]["melee"], sh["skill_xp"]["melee"]), (50, 40))
        sheet.bump_skill(spath, "Gorm", "melee", 3)                      # operator drains the skill to 3
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skill_xp"]["melee"], 0)                     # the banked xp is cleared…
        progress.apply(spath, "Gorm", "melee", 3, 3, "failure")          # +1 xp, cost(3)=8
        sh = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(sh["skills"]["melee"], 3)                       # …so no snap-back up (was rebounding to 7)

    def test_clean_drops_orphan_skill_xp(self):
        camp = _camp(); spath = camp / "state.json"
        sh = sheet.blank("Gorm", "human")
        sh["skills"] = {"melee": 10}
        sh["skill_xp"] = {"melee": 3, "ghost": 999}                      # 'ghost' isn't a skill on the sheet
        sheet.put(spath, sh)
        stored = sheet.get(sheet.load(state.load(spath)), "Gorm")
        self.assertEqual(stored["skill_xp"], {"melee": 3})               # the orphan is dropped on clean

    def test_whitespace_skill_is_a_truthful_noop(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 20})
        r = progress.apply(spath, "Gorm", "   ", 30, 30, "critical success")   # writes nothing…
        self.assertEqual((r["gained"], r["leveled"]), (0, False))              # …so reports nothing (no phantom)
        self.assertEqual(                                                     # from_check rejects it at the door
            progress.from_check(spath, "Gorm", {"skill": "  ", "doer_skill": 30, "opp_skill": 30, "band": "success"}), {})

    def test_apply_on_unknown_character_is_a_truthful_noop(self):
        camp = _camp(); spath = camp / "state.json"
        _seed(spath, skills={"melee": 20})
        r = progress.apply(spath, "Nobody", "melee", 30, 30, "success")  # no such character → nothing written
        self.assertEqual((r["gained"], r["leveled"], r["after"]), (0, False, 0))


if __name__ == "__main__":
    unittest.main()
