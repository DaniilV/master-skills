import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sidekick  # noqa: E402


SHEET = """# ТОБР — сайдкик (Воин, роль Defender)

**Тип:** сайдкик-НПЦ (полный лист). **Уровень:** 5 · **HP:** 29/34 · **AC:** 17

## Статблок

**HP** 34 · **AC** 17

- **Длинный меч** +7, 1d8+4 рубящий
"""

CARD = """---
id: npc-tobr
kind: npc
name: Тобр
status: active
tags: ["ally", "sidekick"]
---

## Статблок

**Сейчас:** бок перевязан.

```yaml statblock
system: dnd5e
ac: 17
hp_max: 34
level: 5
dex_mod: 1
attacks:
  - name: "Длинный меч"
    bonus: 7
    damage: "1d8+4"
```
"""


class SidekickTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.campaign = root / "Mimiiru"
        self.module = self.campaign / "4-cold-sun"
        (self.module / "registry" / "npcs").mkdir(parents=True)
        self.sheet = self.campaign / "Tobr.md"
        self.card = self.module / "registry" / "npcs" / "npc-tobr.md"
        self.sheet.write_text(SHEET, encoding="utf-8")
        self.card.write_text(CARD, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sidekick.main([str(a) for a in args])
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_status_prints_the_ooc_line(self):
        code, out, _err = self.run_cli("status", "--sheet", self.sheet)
        self.assertEqual(code, 0)
        self.assertEqual(out, "[OOC] Тобр: HP 29/34, AC 17, уровень 5.")

    def test_status_json(self):
        code, out, _err = self.run_cli("status", "--sheet", self.sheet, "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual((data["level"], data["hp"], data["hp_max"], data["ac"]),
                         (5, 29, 34, 17))

    def test_sheet_without_the_header_is_refused(self):
        self.sheet.write_text("# Тобр\n\n**HP** 29\n", encoding="utf-8")
        code, _out, err = self.run_cli("status", "--sheet", self.sheet)
        self.assertEqual(code, 2)
        self.assertIn("Уровень", err)

    def test_check_ok_needs_the_sheet_link(self):
        # The statblock numbers match, but the card does not point at the sheet.
        code, out, err = self.run_cli("check", "--sheet", self.sheet,
                                      "--card", self.card)
        self.assertEqual(code, 1)
        self.assertIn("sheet:", out)

    def test_check_passes_after_sync(self):
        self.run_cli("sync", "--sheet", self.sheet, "--card", self.card,
                     "--write")
        code, out, _err = self.run_cli("check", "--sheet", self.sheet,
                                       "--card", self.card)
        self.assertEqual(code, 0)
        self.assertIn("сходятся", out)

    def test_drift_is_an_error(self):
        card = self.card.read_text(encoding="utf-8").replace(
            "hp_max: 34", "hp_max: 32")
        self.card.write_text(card, encoding="utf-8")
        code, out, _err = self.run_cli("check", "--sheet", self.sheet,
                                       "--card", self.card)
        self.assertEqual(code, 1)
        self.assertIn("hp_max: в листе 34, в карточке 32", out)

    def test_sync_write_keeps_attacks_and_prose(self):
        self.run_cli("sync", "--sheet", self.sheet, "--card", self.card,
                     "--write")
        text = self.card.read_text(encoding="utf-8")
        self.assertIn("sheet: Tobr.md", text)
        self.assertIn("level: 5", text)
        self.assertIn("hp_max: 34", text)
        self.assertIn("ac: 17", text)
        self.assertIn('name: "Длинный меч"', text)
        self.assertIn("**Сейчас:** бок перевязан.", text)
        self.assertTrue(text.startswith("---\nsheet: Tobr.md\nid: npc-tobr"),
                        "front matter must stay well-formed")

    def test_second_sheet_next_to_the_first_is_flagged(self):
        # Exactly what happened: `Tobr.md` and `Тобр.md` for one character.
        (self.campaign / "Тобр.md").write_text(SHEET, encoding="utf-8")
        self.run_cli("sync", "--sheet", self.sheet, "--card", self.card,
                     "--write")
        code, out, _err = self.run_cli("check", "--sheet", self.sheet,
                                       "--card", self.card)
        self.assertEqual(code, 1)
        self.assertIn("второй лист", out)
        self.assertIn("Тобр.md", out)

    def test_sync_dry_run_does_not_write(self):
        before = self.card.read_text(encoding="utf-8")
        code, out, _err = self.run_cli("sync", "--sheet", self.sheet,
                                       "--card", self.card)
        self.assertEqual(code, 1)
        self.assertIn("DRIFT", out)
        self.assertEqual(before, self.card.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
