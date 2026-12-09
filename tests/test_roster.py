# -*- coding: utf-8 -*-
"""Tests for scripts/roster.py — combat roster from registries + sheet."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("roster", ROOT / "scripts" / "roster.py")
roster = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(roster)

SHEET = """# Мунзир

## Характеристики

| СИЛ | ЛОВ |
|---|---|
| 17 (+3) | 14 (+2) |

## Здоровье и защита

- **Здоровье:** 16 / 16
- **Защита (AC):** 14  **Инициатива:** +2  **Скорость:** 30 фт
"""

WOLF = """---
id: npc-wolf
kind: npc
name: Волк
---
## Статблок

```yaml statblock
system: dnd5e
ac: 13
hp_max: 11
dex_mod: 2
speed: 40
```
"""


class RosterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name) / "module"
        (self.mod / "state").mkdir(parents=True)
        (self.mod / "registry" / "npcs").mkdir(parents=True)
        (self.mod / "registry" / "places").mkdir(parents=True)
        (self.mod / "STATE.md").write_text(
            "# STATE\n**Time:** d1 08:00\n", encoding="utf-8")
        (self.mod / "Munzir.md").write_text(SHEET, encoding="utf-8")
        (self.mod / "registry" / "npcs" / "npc-wolf.md").write_text(
            WOLF, encoding="utf-8")
        (self.mod / "registry" / "places" / "loc-a.md").write_text(
            "---\nid: loc-a\nkind: place\nname: Двор\ntype: room\n---\n",
            encoding="utf-8")
        (self.mod / "state" / "WHERE.md").write_text(
            "# WHERE\n\n## Где кто\n\n"
            "| ID | НПЦ | Место | С момента | Статус | Источник |\n"
            "|---|---|---|---|---|---|\n"
            "| npc-wolf | Волк | loc-a | d1 08:00 | голоден | seed |\n",
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **kw):
        base = dict(loc=None, npc=None, with_children=False,
                    pc_sheet=None, no_pc=False)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_pc_and_npc_count(self):
        out = roster.cmd_build(self.args(npc=["npc-wolf:2"]), self.mod)
        names = [c["name"] for c in out["combatants"]]
        self.assertEqual(out["combatants"][0]["type"], "pc")
        self.assertEqual(out["combatants"][0]["ac"], 14)
        self.assertEqual(out["combatants"][0]["max_hp"], 16)
        self.assertIn("Волк 1", names)
        self.assertIn("Волк 2", names)
        self.assertEqual(out["combatants"][1]["hp"], 11)

    def test_loc_collects_present_npcs(self):
        out = roster.cmd_build(self.args(loc="loc-a", no_pc=True), self.mod)
        self.assertEqual(len(out["combatants"]), 1)
        self.assertEqual(out["combatants"][0]["name"], "Волк")
        self.assertEqual(out["combatants"][0]["dex_mod"], 2)

    def test_missing_statblock_raises(self):
        (self.mod / "registry" / "npcs" / "npc-plain.md").write_text(
            "---\nid: npc-plain\nkind: npc\nname: Без статблока\n---\n",
            encoding="utf-8")
        with self.assertRaises(roster.GmError):
            roster.cmd_build(self.args(npc=["npc-plain"], no_pc=True), self.mod)


if __name__ == "__main__":
    unittest.main()
