import argparse
import json
import pathlib
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import roll  # noqa: E402


class RollHelpersTest(unittest.TestCase):
    def test_double_dice(self):
        self.assertEqual(roll._double_dice("1d12+3"), "2d12+3")
        self.assertEqual(roll._double_dice("2d6+3"), "4d6+3")
        self.assertEqual(roll._double_dice("1d8"), "2d8")
        self.assertEqual(roll._double_dice("4d6kh3"), "8d6kh3")

    def test_advantage_keeps_both_dice(self):
        with patch.object(roll, "roll_dice", side_effect=[[20], [5]]):
            r = roll._roll("d20+2 adv", "", None, "dnd5e")
        self.assertEqual(r["mode"], "advantage")
        self.assertEqual((r["a"][0], r["b"][0]), (20, 5))
        self.assertEqual(r["total"], 22)
        self.assertEqual(r["natural"], 20)
        self.assertEqual(roll._roll_cell(r), "20/5 (преим.)")

    def test_disadvantage_keeps_both_dice(self):
        with patch.object(roll, "roll_dice", side_effect=[[20], [5]]):
            r = roll._roll("d20+2 dis", "", None, "dnd5e")
        self.assertEqual(r["mode"], "disadvantage")
        self.assertEqual(r["total"], 7)
        self.assertEqual(r["natural"], 5)
        self.assertEqual(roll._roll_cell(r), "20/5 (помеха)")

    def test_advantage_and_disadvantage_cancel(self):
        # Side effect has only one roll: a second call would fail the test.
        with patch.object(roll, "roll_dice", side_effect=[[12]]):
            r = roll._roll("d20+2 adv dis", "", None, "dnd5e")
        self.assertEqual(r["mode"], "cancel")
        self.assertEqual(r["total"], 14)
        self.assertEqual(r["natural"], 12)
        self.assertEqual(roll._roll_cell(r), "12 (взаимно)")

    def test_note_is_sanitized(self):
        self.assertEqual(roll._note_suffix("истощение | 1"), " [истощение / 1]")
        self.assertEqual(roll._note_suffix("  "), "")

    def test_crit_mode_auto_by_system(self):
        self.assertEqual(roll._crit_mode(argparse.Namespace(crit=None, system="dnd5e", vs="attack"), "крит"), "dice")
        self.assertEqual(roll._crit_mode(argparse.Namespace(crit=None, system="pf2e", vs="attack"), "крит"), "total")
        self.assertIsNone(roll._crit_mode(argparse.Namespace(crit=None, system="cwn", vs="attack"), "крит"))
        self.assertEqual(roll._crit_mode(argparse.Namespace(crit="dice", system="cwn", vs="attack"), "попадание"), "dice")


class RollCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = pathlib.Path(self.tmp.name) / "ROLLS.md"

    def tearDown(self):
        self.tmp.cleanup()

    def _args(self, **overrides):
        data = dict(
            log=self.log,
            scene="test",
            who="Hero",
            check="Скрытность",
            notation="d20+2 dis",
            vs="",
            dc=12,
            dmg="",
            note="истощение 1",
            crit=None,
            secret=False,
            system="dnd5e",
        )
        data.update(overrides)
        return argparse.Namespace(**data)

    def test_adv_dis_and_note_are_logged(self):
        with patch.object(roll, "roll_dice", side_effect=[[20], [5]]):
            roll.cmd_roll(self._args())
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("Скрытность [истощение 1]", text)
        self.assertIn("20/5 (помеха)", text)
        self.assertIn("| 7 | провал |", text)

    def test_crit_doubles_dice_by_default_for_dnd5e(self):
        args = self._args(
            check="Атака топором",
            notation="d20+5",
            vs="attack",
            dc=10,
            dmg="1d12+3",
            note="",
        )
        with patch.object(roll, "roll_dice", side_effect=[[20], [12, 3]]):
            roll.cmd_roll(args)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("Урон: Атака топором [крит]", text)
        self.assertIn("2d12+3", text)
        self.assertIn("| 18 |", text)

    def test_crit_total_doubles_final_damage(self):
        args = self._args(
            check="Атака",
            notation="d20+5",
            vs="attack",
            dc=10,
            dmg="1d12+3",
            note="",
            crit="total",
        )
        with patch.object(roll, "roll_dice", side_effect=[[20], [12]]):
            roll.cmd_roll(args)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("1d12+3 ×2", text)
        self.assertIn("| 30 |", text)

    def test_crit_none_keeps_normal_damage(self):
        args = self._args(
            check="Атака",
            notation="d20+5",
            vs="attack",
            dc=10,
            dmg="1d12+3",
            note="",
            crit="none",
        )
        with patch.object(roll, "roll_dice", side_effect=[[20], [12]]):
            roll.cmd_roll(args)
        text = self.log.read_text(encoding="utf-8")
        self.assertNotIn("[крит]", text)
        self.assertIn("| 15 |", text)

    def test_init_order_visibility_hides_numbers(self):
        args = argparse.Namespace(
            log=self.log, scene="2",
            combatants=json.dumps([
                {"name": "Герой", "dex_mod": 2},
                {"name": "Волк", "dex_mod": 1},
            ], ensure_ascii=False),
            visibility="order", system="dnd5e")
        with patch.object(roll, "roll_dice", side_effect=[[10], [15]]):
            roll.cmd_init(args)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("| скрытый |", text)
        self.assertNotIn("| открытый |", text)

    def test_init_open_visibility_logs_open(self):
        args = argparse.Namespace(
            log=self.log, scene="2",
            combatants=json.dumps([{"name": "Герой", "dex_mod": 2}]),
            visibility="open", system="dnd5e")
        with patch.object(roll, "roll_dice", side_effect=[[10]]):
            roll.cmd_init(args)
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("| открытый |", text)

    def test_parallel_appends_keep_all_rows(self):
        def build(idx: int):
            # Hold the lock briefly: without it both workers read the same
            # index and one row overwrites the other.
            time.sleep(0.03)
            return [roll._row(idx, "test", "Hero", f"проверка {idx}", "—",
                              "10", "+0", "10", "успех", False)]

        errors = []

        def worker():
            try:
                roll._append_rows(self.log, build)
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        text = self.log.read_text(encoding="utf-8")
        indices = sorted(int(m.group(1)) for m in re.finditer(r"^\|\s*(\d+)\s*\|", text, re.M))
        self.assertEqual(indices, [1, 2, 3, 4])
        self.assertFalse(self.log.with_name(self.log.name + ".lock").exists())


if __name__ == "__main__":
    unittest.main()
