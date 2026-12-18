"""Character creation (D&D-mode S2): the isekai insert — PC identity node + the starting sheet. Offline."""
import tempfile
import unittest
from pathlib import Path
from loom import create, player, sheet, state
from loom.__main__ import _flags


def _camp():
    d = Path(tempfile.mkdtemp())
    (d / "world").mkdir()
    return d


class CreateTest(unittest.TestCase):
    def test_lands_both_halves(self):
        camp = _camp()
        r = create.character(camp / "world", camp / "state.json", "Gorm", race="dragonborn",
                             role="a sellsword", skills={"melee": 25, "arcana": 10}, systems=["sorcery"],
                             description="a scarred wanderer", interests="old ruins", faults="too proud")
        pc = player.get(camp / "world")                   # the IDENTITY half
        self.assertEqual(pc["name"], "Gorm")
        self.assertIn("scarred wanderer", pc["body"])
        self.assertIn("old ruins", pc["body"])            # interests woven into the identity…
        self.assertIn("too proud", pc["body"])            # …and faults
        sh = sheet.get(sheet.load(state.load(camp / "state.json")), "Gorm")   # the MECHANICS half
        self.assertEqual((sh["race"], sh["size"]), ("dragonborn", "large"))
        self.assertEqual(sh["abilities"]["might"], 6)     # 5 + dragonborn +1
        self.assertEqual(sh["skills"]["melee"], 25)
        self.assertEqual(sh["systems"], ["sorcery"])
        self.assertEqual(r["sheet"]["name"], "Gorm")

    def test_ability_overrides_and_bogus_skill_dropped(self):
        camp = _camp()
        create.character(camp / "world", camp / "state.json", "Kel", race="human",
                         abilities={"wits": 8}, skills={"arcana": 30, "flibberjibbet": 99})
        sh = sheet.get(sheet.load(state.load(camp / "state.json")), "Kel")
        self.assertEqual(sh["abilities"]["wits"], 8)
        self.assertEqual(sh["skills"], {"arcana": 30})    # the bogus skill isn't in the bible → dropped
        self.assertEqual(sh["systems"], [])

    def test_no_name_is_a_noop(self):
        camp = _camp()
        self.assertEqual(create.character(camp / "world", camp / "state.json", "  "), {})

    def test_recreate_replaces(self):
        camp = _camp()
        create.character(camp / "world", camp / "state.json", "Wren", race="elf", skills={"stealth": 20})
        create.character(camp / "world", camp / "state.json", "Wren", race="elf", skills={"stealth": 50})
        sh = sheet.get(sheet.load(state.load(camp / "state.json")), "Wren")
        self.assertEqual(sh["skills"]["stealth"], 50)     # re-created cleanly

    def test_wrong_type_inputs_fail_soft_not_half_a_character(self):
        # red-team fix: wrong-typed skills/abilities/systems must NOT crash mid-create and leave half a PC
        camp = _camp()
        create.character(camp / "world", camp / "state.json", "Mara",
                         skills=["stealth"], abilities=["nope"], systems=5)   # all the wrong types
        self.assertEqual(player.get(camp / "world")["name"], "Mara")          # the identity landed…
        sh = sheet.get(sheet.load(state.load(camp / "state.json")), "Mara")
        self.assertEqual((sh["skills"], sh["systems"]), ({}, []))             # …and the mechanics, bad fields empty
        self.assertEqual(sh["abilities"]["might"], 5)                         # bad abilities → baseline, no crash

    def test_non_string_name_and_inf_skill_fail_soft(self):
        camp = _camp()
        create.character(camp / "world", camp / "state.json", 123, skills={"melee": float("inf")})
        sh = sheet.get(sheet.load(state.load(camp / "state.json")), "123")    # non-string name coerces, not crashes
        self.assertIsNotNone(sh)
        self.assertEqual(sh["skills"].get("melee", 0), 0)                     # inf level → coerced away, not OverflowError

    def test_a_huge_name_does_not_crash_the_write(self):
        camp = _camp()
        self.assertTrue(create.character(camp / "world", camp / "state.json", "X" * 5000))   # slug capped → no OSError


class FlagsTest(unittest.TestCase):
    def test_parses_positionals_and_flags(self):
        pos, flags = _flags(["Gorm", "dragonborn", "--skills", "melee=25,arcana=10", "--desc", "a wanderer"])
        self.assertEqual(pos, ["Gorm", "dragonborn"])
        self.assertEqual(flags["skills"], "melee=25,arcana=10")
        self.assertEqual(flags["desc"], "a wanderer")

    def test_trailing_flag_without_value(self):
        pos, flags = _flags(["X", "--role"])
        self.assertEqual((pos, flags["role"]), (["X"], ""))


if __name__ == "__main__":
    unittest.main()
