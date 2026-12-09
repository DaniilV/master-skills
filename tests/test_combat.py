# -*- coding: utf-8 -*-
"""Tests for combat.py initiative logging through roll.py."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import combat  # noqa: E402


class CombatInitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = pathlib.Path(self.tmp.name) / "ROLLS.md"
        self.combatants = [
            {"name": "Герой", "dex_mod": 2, "hp": 16, "ac": 14, "type": "pc"},
            {"name": "Волк", "dex_mod": 2, "hp": 11, "ac": 13, "type": "npc"},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_logs_hidden_in_policy_b(self):
        with patch.object(combat, "_d", side_effect=[10, 15]):
            rc = combat.main(["init", json.dumps(self.combatants, ensure_ascii=False),
                              "--log", str(self.log), "--scene", "2",
                              "--visibility", "order"])
        self.assertEqual(rc, 0)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("| скрытый |", text)
        self.assertNotIn("| открытый |", text)
        self.assertIn("Инициатива", text)

    def test_init_open_logs_open(self):
        with patch.object(combat, "_d", side_effect=[10, 15]):
            rc = combat.main(["init", json.dumps(self.combatants, ensure_ascii=False),
                              "--log", str(self.log), "--scene", "2",
                              "--visibility", "open"])
        self.assertEqual(rc, 0)
        self.assertIn("| открытый |", self.log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
