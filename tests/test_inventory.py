import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import inventory  # noqa: E402


SHEET = """# Тест

## Снаряжение

Старое описание.

---
## Другое

Текст.
"""


class InventoryCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.sheet = self.dir / "Test.md"
        self.ledger = self.dir / "LEDGER.md"
        self.sheet.write_text(SHEET, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = inventory.main(list(args))
        return code, out.getvalue()

    def init(self, *extra):
        return self.run_cli(
            "init",
            "--sheet", str(self.sheet),
            "--ledger", str(self.ledger),
            "--money", "3gp",
            "--item", "Кольчуга|1|—|надето|",
            "--item", "Зелье|2|—|при нём|2d4+2",
            "--replace-section", "Снаряжение",
            *extra,
        )

    def test_money_add_remove_and_check(self):
        code, _ = self.init()
        self.assertEqual(code, 0)
        self.assertIn("**Деньги:** 3 зм 0 см 0 мм (300 мм)", self.sheet.read_text(encoding="utf-8"))

        code, _ = self.run_cli(
            "money", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--spend", "5cp", "--comment", "обед",
        )
        self.assertEqual(code, 0)
        self.assertIn("2 зм 9 см 5 мм (295 мм)", self.sheet.read_text(encoding="utf-8"))

        code, _ = self.run_cli(
            "add", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Факел", "--qty", "2", "--comment", "купил",
        )
        self.assertEqual(code, 0)

        code, _ = self.run_cli(
            "remove", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Зелье", "--qty", "1", "--comment", "выпито",
        )
        self.assertEqual(code, 0)

        code, _ = self.run_cli(
            "check", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
        )
        self.assertEqual(code, 0)
        ledger = self.ledger.read_text(encoding="utf-8")
        self.assertIn("| 1 |", ledger)
        self.assertIn("| 2 |", ledger)
        self.assertIn("обед", ledger)
        self.assertIn("выпито", ledger)

    def test_insufficient_money_is_refused(self):
        self.init()
        before = self.sheet.read_text(encoding="utf-8")
        code, out = self.run_cli(
            "money", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--spend", "1000gp", "--comment", "нет денег",
        )
        self.assertEqual(code, 2)
        self.assertIn("Не хватает денег", out)
        self.assertEqual(before, self.sheet.read_text(encoding="utf-8"))

    def test_charges_and_recharge(self):
        self.init()
        code, _ = self.run_cli(
            "add", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Wand of Secrets", "--charges", "3", "--comment", "лут",
        )
        self.assertEqual(code, 0)
        self.assertIn("| Wand of Secrets | 1 | 3 |", self.sheet.read_text(encoding="utf-8"))

        code, _ = self.run_cli(
            "remove", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Wand of Secrets", "--charges", "1", "--comment", "заряд",
        )
        self.assertEqual(code, 0)
        self.assertIn("| Wand of Secrets | 1 | 2 |", self.sheet.read_text(encoding="utf-8"))

        code, _ = self.run_cli(
            "recharge", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Wand of Secrets", "--to", "3", "--comment", "рассвет",
        )
        self.assertEqual(code, 0)
        self.assertIn("| Wand of Secrets | 1 | 3 |", self.sheet.read_text(encoding="utf-8"))

        code, _ = self.run_cli(
            "check", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
        )
        self.assertEqual(code, 0)

    def test_check_detects_manual_drift(self):
        self.init()
        text = self.sheet.read_text(encoding="utf-8").replace(
            "**Деньги:** 3 зм 0 см 0 мм (300 мм)",
            "**Деньги:** 2 зм 0 см 0 мм (200 мм)",
        )
        self.sheet.write_text(text, encoding="utf-8")
        code, out = self.run_cli(
            "check", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
        )
        self.assertEqual(code, 1)
        self.assertIn("РАСХОЖДЕНИЕ", out)

    def test_check_detects_item_drift(self):
        self.init()
        text = self.sheet.read_text(encoding="utf-8").replace(
            "| Зелье | 2 |", "| Зелье | 1 |"
        )
        self.sheet.write_text(text, encoding="utf-8")
        code, out = self.run_cli(
            "check", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
        )
        self.assertEqual(code, 1)
        self.assertIn("Зелье", out)

    def test_snapshot_restores_missing_opening_rows(self):
        self.init()
        ledger = self.ledger.read_text(encoding="utf-8")
        head = ledger.split("## Снаряжение", 1)[0]
        tail = "## Сверка" + ledger.split("## Сверка", 1)[1]
        stripped = (
            head
            + "## Снаряжение\n\n"
            + inventory.ITEM_HEADER + "\n" + inventory.ITEM_SEP + "\n\n"
            + tail
        )
        self.ledger.write_text(stripped, encoding="utf-8")
        code, _ = self.run_cli(
            "snapshot", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--comment", "открытие",
        )
        self.assertEqual(code, 0)
        code, _ = self.run_cli(
            "check", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
        )
        self.assertEqual(code, 0)

    def test_transfer_between_owners(self):
        self.init()
        npc_sheet = self.dir / "NPC-CAST.md"
        npc_sheet.write_text("# NPC\n\n### Север\n\nГлава.\n", encoding="utf-8")
        npc_ledger = self.dir / "NPC-LEDGER-sever.md"
        code, _ = self.run_cli(
            "init", "--sheet", str(npc_sheet), "--npc", "Север",
            "--ledger", str(npc_ledger), "--money", "1gp",
        )
        self.assertEqual(code, 0)

        code, _ = self.run_cli(
            "transfer", "--from-sheet", str(self.sheet), "--from-ledger", str(self.ledger),
            "--to-sheet", str(npc_sheet), "--to-npc", "Север", "--to-ledger", str(npc_ledger),
            "--item", "Зелье", "--qty", "1", "--comment", "дал Северу",
        )
        self.assertEqual(code, 0)
        self.assertIn("| Зелье | 1 |", self.sheet.read_text(encoding="utf-8"))
        self.assertIn("| Зелье | 1 |", npc_sheet.read_text(encoding="utf-8"))
        self.assertEqual(self.run_cli("check", "--sheet", str(self.sheet), "--ledger", str(self.ledger))[0], 0)
        self.assertEqual(
            self.run_cli(
                "check", "--sheet", str(npc_sheet), "--npc", "Север",
                "--ledger", str(npc_ledger),
            )[0],
            0,
        )

        # Full transfer merges into the recipient's existing row.
        code, _ = self.run_cli(
            "transfer", "--from-sheet", str(self.sheet), "--from-ledger", str(self.ledger),
            "--to-sheet", str(npc_sheet), "--to-npc", "Север", "--to-ledger", str(npc_ledger),
            "--item", "Зелье", "--qty", "1", "--comment", "второе",
        )
        self.assertEqual(code, 0)
        self.assertNotIn("| Зелье |", self.sheet.read_text(encoding="utf-8"))
        self.assertIn("| Зелье | 2 |", npc_sheet.read_text(encoding="utf-8"))

        # Charged item moves with its charges.
        code, _ = self.run_cli(
            "add", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Wand", "--charges", "3", "--comment", "тест",
        )
        self.assertEqual(code, 0)
        code, _ = self.run_cli(
            "transfer", "--from-sheet", str(self.sheet), "--from-ledger", str(self.ledger),
            "--to-sheet", str(npc_sheet), "--to-npc", "Север", "--to-ledger", str(npc_ledger),
            "--item", "Wand", "--qty", "1", "--comment", "жезл",
        )
        self.assertEqual(code, 0)
        self.assertIn("| Wand | 1 | 3 |", npc_sheet.read_text(encoding="utf-8"))

        # A second charged item cannot silently merge into the first.
        self.run_cli(
            "add", "--sheet", str(self.sheet), "--ledger", str(self.ledger),
            "--item", "Wand", "--charges", "2", "--comment", "второй",
        )
        code, out = self.run_cli(
            "transfer", "--from-sheet", str(self.sheet), "--from-ledger", str(self.ledger),
            "--to-sheet", str(npc_sheet), "--to-npc", "Север", "--to-ledger", str(npc_ledger),
            "--item", "Wand", "--qty", "1",
        )
        self.assertEqual(code, 2)
        self.assertIn("уже есть", out)

    def test_transfer_rejects_insufficient_quantity(self):
        self.init()
        npc_sheet = self.dir / "NPC-CAST.md"
        npc_sheet.write_text("# NPC\n\n### Север\n\nГлава.\n", encoding="utf-8")
        npc_ledger = self.dir / "NPC-LEDGER-sever.md"
        self.run_cli(
            "init", "--sheet", str(npc_sheet), "--npc", "Север",
            "--ledger", str(npc_ledger), "--money", "0gp",
        )
        code, out = self.run_cli(
            "transfer", "--from-sheet", str(self.sheet), "--from-ledger", str(self.ledger),
            "--to-sheet", str(npc_sheet), "--to-npc", "Север", "--to-ledger", str(npc_ledger),
            "--item", "Зелье", "--qty", "5",
        )
        self.assertEqual(code, 2)
        self.assertIn("только 2", out)

    def test_npc_block_is_scoped_to_section(self):
        npc_sheet = self.dir / "NPC-CAST.md"
        npc_sheet.write_text(
            "# КАСТ\n\n## Скит\n\n### Север\n\nГлава.\n\n### Юг\n\nСлепой.\n",
            encoding="utf-8",
        )
        ledger = self.dir / "NPC-LEDGER-sever.md"
        code, _ = self.run_cli(
            "init", "--sheet", str(npc_sheet), "--ledger", str(ledger),
            "--npc", "Север", "--money", "2gp",
            "--item", "Ключ|1|—|при нём|",
        )
        self.assertEqual(code, 0)
        text = npc_sheet.read_text(encoding="utf-8")
        self.assertIn("INVENTORY:npc-север:START", text)
        self.assertLess(text.index("INVENTORY:npc-север:START"), text.index("### Юг"))

        code, _ = self.run_cli(
            "add", "--sheet", str(npc_sheet), "--ledger", str(ledger),
            "--npc", "Север", "--item", "Свеча", "--qty", "3", "--comment", "из кладовой",
        )
        self.assertEqual(code, 0)
        text = npc_sheet.read_text(encoding="utf-8")
        self.assertIn("| Свеча | 3 |", text)
        self.assertLess(text.index("| Свеча | 3 |"), text.index("### Юг"))

    def test_money_text_does_not_double_count_total(self):
        self.assertEqual(inventory.parse_money_text("3 зм 0 см 0 мм (300 мм)"), 300)
        self.assertEqual(inventory.parse_money_text("300 мм"), 300)
        self.assertEqual(inventory.parse_money_text("13 зм 15 ср"), 1450)
        self.assertEqual(inventory.parse_amount("-5cp"), -5)
        self.assertEqual(inventory.parse_amount("+2gp"), 200)
        self.assertEqual(inventory.parse_amount("5ср"), 50)


if __name__ == "__main__":
    unittest.main()
