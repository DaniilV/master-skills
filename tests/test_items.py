# -*- coding: utf-8 -*-
"""Tests for scripts/items.py."""
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gmdata  # noqa: E402
import items  # noqa: E402


class ItemsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name) / "module"
        self.mod.mkdir()
        reg = gmdata.Registry(self.mod)
        reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        (self.mod / "state").mkdir()
        gmdata.TimeStore(self.mod).init(1, 8)

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **kw):
        base = dict(at=None, scene="", reason="", id=None, name=None, type="misc",
                    owner="pc", place="carried", qty=1, charges="", state="good",
                    note="", amount=0, sheet=None, limit=20)
        base.update(kw)
        return Namespace(**base)

    def test_add_move_check_and_sheet(self):
        items.cmd_add(self.args(id="item-a", name="Вещь", qty=1), self.mod)
        items.cmd_money(self.args(amount=100), self.mod)
        self.assertTrue(items.cmd_check(self.args(), self.mod)["ok"])
        items.cmd_move(self.args(id="item-a", owner="none", place="loc-a"), self.mod)
        self.assertTrue(items.cmd_check(self.args(), self.mod)["ok"])
        sheet = self.mod / "Hero.md"
        sheet.write_text("# Hero\n\n## Снаряжение\n", encoding="utf-8")
        items.cmd_sheet(self.args(sheet=str(sheet)), self.mod)
        self.assertIn("<!-- INVENTORY:START -->", sheet.read_text(encoding="utf-8"))
        self.assertNotIn("Вещь", sheet.read_text(encoding="utf-8"))

    def test_charge_decrements_and_logs(self):
        items.cmd_add(self.args(id="item-wand", name="Жезл", qty=1,
                                charges="3", type="wand"), self.mod)
        out = items.cmd_charge(self.args(id="item-wand", by=1,
                                         reason="заряд"), self.mod)
        self.assertEqual((out["old"], out["left"]), (3, 2))
        rows = items.read_items(self.mod)
        self.assertEqual(rows["item-wand"]["charges"], "2")
        self.assertEqual(rows["item-wand"]["qty"], 1)
        self.assertTrue(items.cmd_check(self.args(), self.mod)["ok"])
        ledger = (self.mod / "state" / "LEDGER.md").read_text(encoding="utf-8")
        self.assertIn("charge -1", ledger)
        with self.assertRaises(items.GmError):
            items.cmd_charge(self.args(id="item-wand", by=3), self.mod)

    def test_seed_npc_and_location_items(self):
        seed = self.mod / "items.seed"
        seed.write_text(
            "item-a|Вещь|tool|pc|carried|1||good|\n"
            "item-badge|Значок|clue|none|loc-a|1||good|не найден\n"
            "item-spear|Копьё|weapon|npc-a|carried|1||good|\n",
            encoding="utf-8")
        out = items.cmd_seed(self.args(file=str(seed), scene="start"), self.mod)
        self.assertEqual(out["added"], ["item-a", "item-badge", "item-spear"])
        rows = items.read_items(self.mod)
        self.assertEqual(rows["item-badge"]["owner"], "none")
        self.assertEqual(rows["item-badge"]["place"], "loc-a")
        self.assertEqual(rows["item-spear"]["owner"], "npc-a")
        self.assertTrue(items.cmd_check(self.args(), self.mod)["ok"])

    def test_held_item_defaults_to_carried_and_duplicate_warns(self):
        items.cmd_add(self.args(id="item-a", name="Вещь"), self.mod)
        items.cmd_move(self.args(id="item-a", owner="npc-a", place=""), self.mod)
        self.assertEqual(items.read_items(self.mod)["item-a"]["place"], "carried")
        items.cmd_add(self.args(id="item-b", name="Дубль", owner="npc-a",
                                place="loc-a"), self.mod)
        out = items.cmd_check(self.args(), self.mod)
        self.assertTrue(out["ok"])
        self.assertTrue(any("duplicates position" in w for w in out["warnings"]))

    def test_import_sheet_and_ledger(self):
        sheet = self.mod / "Hero.md"
        sheet.write_text(
            "# Hero\n\n## Снаряжение\n\n"
            "<!-- INVENTORY:START -->\n"
            "**Деньги:** 2 зм 0 см 0 мм (200 мм)\n\n"
            "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
            "|---|---|---|---|---|\n"
            "| Верёвка | 1 | — | при нём | |\n"
            "<!-- INVENTORY:END -->\n",
            encoding="utf-8")
        out = items.cmd_import_sheet(self.args(sheet=str(sheet)), self.mod)
        self.assertEqual(out["added"], 2)
        self.assertTrue(items.cmd_check(self.args(), self.mod)["ok"])

    def test_import_sheet_generates_readable_ids(self):
        sheet = self.mod / "Hero.md"
        sheet.write_text(
            "# Hero\n\n<!-- INVENTORY:START -->\n"
            "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
            "|---|---|---|---|---|\n"
            "| Верёвка | 1 | — | при нём | |\n"
            "| Ржавый меч | 1 | — | при нём | |\n"
            "<!-- INVENTORY:END -->\n",
            encoding="utf-8")
        items.cmd_import_sheet(self.args(sheet=str(sheet)), self.mod)
        rows = items.read_items(self.mod)
        self.assertIn("rope-001", rows)
        self.assertIn("sword-002", rows)
        self.assertFalse(any(i.startswith("item-000") for i in rows))

    def test_import_sheet_uses_english_id_map_and_global_counter(self):
        sheet = self.mod / "Hero.md"
        sheet.write_text(
            "# Hero\n\n<!-- INVENTORY:START -->\n"
            "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
            "|---|---|---|---|---|\n"
            "| Верёвка | 1 | — | при нём | |\n"
            "| Ржавый меч | 1 | — | при нём | |\n"
            "<!-- INVENTORY:END -->\n",
            encoding="utf-8")
        id_map = self.mod / "ids.txt"
        id_map.write_text("Верёвка|rope\nРжавый меч|rusty-sword\n", encoding="utf-8")
        items.cmd_import_sheet(self.args(sheet=str(sheet), id_map=str(id_map),
                                         id_prefix="", id_width=3), self.mod)
        rows = items.read_items(self.mod)
        self.assertEqual(rows["rope-001"]["name"], "Верёвка")
        self.assertEqual(rows["rusty-sword-002"]["name"], "Ржавый меч")

    def test_draft_id_map_lists_names(self):
        sheet = self.mod / "Hero.md"
        sheet.write_text(
            "# Hero\n\n<!-- INVENTORY:START -->\n"
            "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
            "|---|---|---|---|---|\n"
            "| Верёвка | 1 | — | при нём | |\n"
            "<!-- INVENTORY:END -->\n",
            encoding="utf-8")
        draft = self.mod / "ids.txt"
        out = items.cmd_import_sheet(
            self.args(sheet=str(sheet), draft_id_map=str(draft)), self.mod)
        self.assertEqual(out["items"], 1)
        self.assertIn("Верёвка|", draft.read_text(encoding="utf-8"))

    def test_check_finds_sheet_next_to_module(self):
        items.cmd_add(self.args(id="item-a", name="Вещь"), self.mod)
        items.cmd_money(self.args(amount=200), self.mod)
        root = self.mod.parent
        (root / "player-view").mkdir()
        sheet = root / "Hero.md"
        sheet.write_text(
            "# Hero\n\n## Снаряжение\n\n"
            "<!-- INVENTORY:START -->\n"
            "**Деньги:** 2 зм 0 см 0 мм (200 мм)\n\n"
            "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
            "|---|---|---|---|---|\n"
            "| Вещь | 1 | — | с собой | |\n"
            "<!-- INVENTORY:END -->\n",
            encoding="utf-8")
        out = items.cmd_check(self.args(), self.mod)
        self.assertTrue(out["ok"], out["errors"])
        self.assertFalse(any("not found" in w for w in out["warnings"]))

    def test_check_detects_place_not_matching_ledger(self):
        items.cmd_add(self.args(id="item-a", name="Вещь"), self.mod)
        rows = items.read_items(self.mod)
        rows["item-a"]["place"] = "loc-a"  # tamper: ledger still says carried
        items.write_items(self.mod, rows)
        out = items.cmd_check(self.args(sheet=""), self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("LEDGER ends at pc@carried" in e for e in out["errors"]))


if __name__ == "__main__":
    unittest.main()
