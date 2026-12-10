# -*- coding: utf-8 -*-
"""Tests for scripts/deliver.py: batch rolls -> open/hidden blocks + ROLLS."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import deliver  # noqa: E402
import roll  # noqa: E402


class DeliverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = pathlib.Path(self.tmp.name) / "ROLLS.md"

    def tearDown(self):
        self.tmp.cleanup()

    def test_visibility_contract(self):
        self.assertEqual(deliver.decide_visibility(
            {"side": "pc", "kind": "attack"}), "open")
        self.assertEqual(deliver.decide_visibility(
            {"side": "monster", "kind": "attack"}), "hidden")
        self.assertEqual(deliver.decide_visibility(
            {"side": "pc", "kind": "social", "check": "Убеждение"}), "hidden")
        self.assertEqual(deliver.decide_visibility(
            {"side": "pc", "kind": "social", "check": "Запугивание"}), "hidden")
        self.assertEqual(deliver.decide_visibility(
            {"side": "npc", "kind": "social", "check": "Запугивание"}), "hidden")
        self.assertEqual(deliver.decide_visibility(
            {"side": "pc", "kind": "attack", "visibility": "hidden"}), "hidden")

    def test_batch_splits_open_and_hidden_and_logs_every_row(self):
        specs = [
            {"who": "Мунзир", "side": "pc", "kind": "attack",
             "check": "Атака топором", "notation": "d20+5",
             "dc": 13, "dmg": "1d12+3"},
            {"who": "Волк 2", "side": "monster", "kind": "attack",
             "check": "Укус", "notation": "d20+4",
             "dc": 14, "dmg": "2d4+2"},
            {"who": "Мунзир", "side": "pc", "kind": "social",
             "check": "Убеждение", "notation": "d20+1", "dc": 12},
        ]
        # PC attack, PC damage, wolf attack, wolf damage, social check.
        with patch.object(roll, "roll_dice",
                          side_effect=[[18], [9], [17], [1, 2], [10]]):
            result = deliver.run_batch(self.log, "2", "dnd5e", specs)

        self.assertEqual(len(result["open"]), 1)
        self.assertEqual(len(result["hidden"]), 2)
        self.assertIn("урон 1d12+3", result["open"][0])

        text = self.log.read_text(encoding="utf-8")
        self.assertIn("| 1 | 2 | Мунзир |", text)
        self.assertIn("| 5 | 2 | Мунзир |", text)
        self.assertIn("| скрытый |", text)
        self.assertIn("| открытый |", text)

    def test_pc_attack_forced_hidden_warns(self):
        specs = [{"who": "Мунзир", "side": "pc", "kind": "attack",
                  "check": "Атака", "notation": "d20+5", "dc": 13,
                  "visibility": "hidden"}]
        with patch.object(roll, "roll_dice", side_effect=[[18]]):
            result = deliver.run_batch(self.log, "2", "dnd5e", specs)
        self.assertEqual(len(result["hidden"]), 1)
        self.assertTrue(result["warnings"])
        self.assertIn("forced hidden", result["warnings"][0])

    def test_split_dir_writes_open_hidden_and_json(self):
        inp = pathlib.Path(self.tmp.name) / "rolls.json"
        inp.write_text(json.dumps({
            "scene": "2",
            "rolls": [
                {"who": "Мунзир", "side": "pc", "kind": "attack",
                 "check": "Атака", "notation": "d20+5", "dc": 13,
                 "dmg": "1d12+3"},
                {"who": "Волк", "side": "monster", "kind": "attack",
                 "check": "Укус", "notation": "d20+4", "dc": 14,
                 "dmg": "2d4+2"},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        out = pathlib.Path(self.tmp.name) / "out"
        rc = deliver.main(["--log", str(self.log), "--input", str(inp),
                           "--split-dir", str(out)])
        self.assertEqual(rc, 0)
        self.assertTrue((out / "open.md").read_text(encoding="utf-8").strip())
        self.assertTrue((out / "hidden.md").read_text(encoding="utf-8").strip())
        data = json.loads((out / "rolls.json").read_text(encoding="utf-8"))
        self.assertTrue(data["open"] and data["hidden"])


if __name__ == "__main__":
    unittest.main()
