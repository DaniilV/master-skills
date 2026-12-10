import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import lint_send  # noqa: E402


class LintSendTest(unittest.TestCase):
    def codes(self, text, **kw):
        return {code for _sev, code, _msg in lint_send.scan_text(text, **kw)}

    def test_service_stamps_and_ooc_defects(self):
        text = ("Сцена 2 закрыта, открыта сцена 3 «Брод».\n"
                "Сейчас d2 09:30.\n"
                "[OOC] Бросков нет. Подходы: надавить или прочитать.\n"
                "Итого: верёвка у тебя.\n")
        codes = self.codes(text)
        self.assertIn("scene_stamp", codes)
        self.assertIn("scene_state", codes)
        self.assertIn("time_stamp", codes)
        self.assertIn("no_roll", codes)
        self.assertIn("hints", codes)
        self.assertIn("summary", codes)

    def test_clean_fiction_and_rolls_pass(self):
        text = ("Ты выходишь из-за ивы. Топор идёт сверху.\n"
                "[OOC] Атака топором: d20 17 + 5 = 22  vs AC 13 — "
                "попадание; урон 1d12+3 = 11.\n")
        errors = [i for i in lint_send.scan_text(text) if i[0] == "error"]
        self.assertEqual(errors, [])

    def test_rules_ooc_is_allowed(self):
        text = "Ты выходишь из-за ивы.\n[OOC] Это бонусное действие: удар и отход.\n"
        errors = [i for i in lint_send.scan_text(text) if i[0] == "error"]
        self.assertEqual(errors, [])

    def test_ooc_blocks_must_not_share_a_paragraph(self):
        crowded = ("Ты выходишь из-за ивы.\n"
                   "[OOC] Мимииру: 13 урона, HP 20/33.\n"
                   "[OOC] Мефиты обожжены.\n"
                   "[OOC] Ячейки: осталось 2 из 3.\n")
        self.assertIn("ooc_crowded", self.codes(crowded))
        merged = ("Ты выходишь из-за ивы.\n"
                  "[OOC] Мимииру: 13 урона, HP 20/33; мефиты обожжены; "
                  "ячейки: осталось 2 из 3.\n")
        self.assertNotIn("ooc_crowded", self.codes(merged))
        split = ("Ты выходишь из-за ивы.\n"
                 "[OOC] Мимииру: 13 урона, HP 20/33.\n\n"
                 "[OOC] Мефиты обожжены.\n")
        self.assertNotIn("ooc_crowded", self.codes(split))
        inline = "Ты выходишь. [OOC] Атака: d20 17 + 5 = 22.\n"
        self.assertNotIn("ooc_crowded", self.codes(inline))

    def test_combat_requires_order_line(self):
        text = "Ты выходишь на тропу. Волк поднимает голову.\n"
        self.assertIn("no_order", self.codes(text, stage="combat"))
        text = "Порядок ходов: 1. Волк; 2. Мунзир.\nТы выходишь на тропу.\n"
        self.assertNotIn("no_order", self.codes(text, stage="combat"))

    def test_unknown_name_is_a_warning_until_introduced(self):
        gated = {"Хельга": ["Хельга", "хозяйка"]}
        self.assertIn("name_unknown", self.codes("Хельга кивает.", gated=gated))
        self.assertNotIn("name_unknown",
                         self.codes("Меня зовут Хельга.", gated=gated))

    def test_missing_open_roll_is_an_error(self):
        text = "Ты выходишь. [OOC] Атака: d20 17 + 5 = 22.\n"
        issues = lint_send.scan_text(
            text, roll_lines=["Открытый бросок — Атака: d20 4 + 5 = 9"], strict=False)
        self.assertIn("roll_missing", {c for _s, c, _m in issues})


class SlotsDriftTest(unittest.TestCase):
    """The OOC slot line is the player's only view of a limited resource.

    If it is typed from memory instead of printed by `slots.py`, it drifts
    from the sheet — exactly what happened in the cold-sun fight.
    """

    SHEET = """# Hero

## Resources
<!-- SLOTS:START -->
| Level | Total | Used |
|---|---|---|
| 1 | 4 | 0 |
| 2 | 3 | 2 |
<!-- SLOTS:END -->
"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.module = root / "Camp" / "4-cold-sun"
        self.module.mkdir(parents=True)
        hero = root / "Camp" / "Hero"
        hero.mkdir()
        (hero / "Hero.md").write_text(self.SHEET, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def codes(self, text):
        return {code for _sev, code, _msg in lint_send.scan_text(text, self.module)}

    def test_slot_line_must_match_the_sheet(self):
        self.assertNotIn("slots_drift", self.codes(
            "Ты выходишь.\n[OOC] Ячейки: 1 круг 4/4; 2 круг 1/3.\n"))
        self.assertIn("slots_drift", self.codes(
            "Ты выходишь.\n[OOC] Ячейки: 2 круг 2/3.\n"))

    def test_iz_form_is_checked_too(self):
        self.assertIn("slots_drift", self.codes(
            "[OOC] Ячейки: 2 круг — осталось 2 из 3.\n"))
        self.assertNotIn("slots_drift", self.codes(
            "[OOC] Ячейки: 2 круг — осталось 1 из 3.\n"))

    def test_no_slot_line_means_no_check(self):
        self.assertNotIn("slots_drift", self.codes(
            "Ты выходишь.\n[OOC] Это бонусное действие: удар и отход.\n"))


if __name__ == "__main__":
    unittest.main()
