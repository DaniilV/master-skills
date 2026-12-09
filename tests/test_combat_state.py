# -*- coding: utf-8 -*-
"""Tests for scripts/combat_state.py: runtime HP/status in state/COMBAT.md."""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import combat_state  # noqa: E402


class CombatStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = pathlib.Path(self.tmp.name)
        (self.mod / "state").mkdir()
        self.combatants = [
            {"id": "pc-hero", "name": "Герой", "side": "pc",
             "initiative": 12, "hp": 16, "max_hp": 16, "ac": 14},
            {"id": "npc-wolf", "name": "Волк", "side": "monster",
             "initiative": 19, "hp": 11, "max_hp": 11, "ac": 13},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, *argv):
        return combat_state.main(["--module", str(self.mod), *argv])

    def test_init_damage_heal_status_and_condition(self):
        self.assertEqual(self.call(
            "init", "--scene", "2",
            "--combatants", json.dumps(self.combatants, ensure_ascii=False)), 0)
        state = combat_state.read_state(self.mod)
        self.assertEqual(state["turn"], "Волк")
        self.assertEqual(len(state["combatants"]), 2)

        self.assertEqual(self.call("damage", "--name", "Волк",
                                  "--amount", "6"), 0)
        self.assertEqual(combat_state.find(
            combat_state.read_state(self.mod), "Волк")["hp"], 5)

        self.assertEqual(self.call("damage", "--name", "Волк",
                                  "--amount", "99"), 0)
        wolf = combat_state.find(combat_state.read_state(self.mod), "Волк")
        self.assertEqual(wolf["hp"], 0)
        self.assertEqual(wolf["status"], "0 HP")

        self.assertEqual(self.call("status", "--name", "Волк",
                                  "--text", "dead"), 0)
        self.assertEqual(combat_state.find(
            combat_state.read_state(self.mod), "Волк")["status"], "dead")

        self.assertEqual(self.call("heal", "--name", "Герой",
                                  "--amount", "99"), 0)
        self.assertEqual(combat_state.find(
            combat_state.read_state(self.mod), "Герой")["hp"], 16)

        self.assertEqual(self.call("condition", "add", "--name", "Герой",
                                  "--text", "prone"), 0)
        self.assertIn("prone", combat_state.find(
            combat_state.read_state(self.mod), "Герой")["conditions"])
        self.assertEqual(self.call("condition", "remove", "--name", "Герой",
                                  "--text", "prone"), 0)
        self.assertNotIn("prone", combat_state.find(
            combat_state.read_state(self.mod), "Герой")["conditions"])

    def test_next_wraps_and_increments_round(self):
        self.call("init", "--scene", "2",
                  "--combatants", json.dumps(self.combatants, ensure_ascii=False))
        self.call("next")
        state = combat_state.read_state(self.mod)
        self.assertEqual(state["turn"], "Герой")
        self.assertEqual(state["round"], 1)
        self.call("next")
        state = combat_state.read_state(self.mod)
        self.assertEqual(state["turn"], "Волк")
        self.assertEqual(state["round"], 2)


if __name__ == "__main__":
    unittest.main()
