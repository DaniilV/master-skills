import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import slots  # noqa: E402


SHEET = """# Hero

**HP** 20/33

## Resources
- **Fate:** 1 / 1

## Saves / Resistances
| STR |
|---|
"""


class SlotsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.dir.name) / "Hero.md"
        self.path.write_text(SHEET, encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = slots.main(["--sheet", str(self.path), *args])
        return code, out.getvalue().strip(), slots.read_text(self.path)

    def test_init_creates_block_inside_resources(self):
        code, _out, text = self.run_cli("init", "--levels", "1:4,2:3,3:3")
        self.assertEqual(code, 0)
        self.assertIn("### Spell Slots", text)
        self.assertIn("<!-- SLOTS:START -->", text)
        rows = slots.parse(text)
        self.assertEqual([(r["level"], r["total"], r["used"]) for r in rows],
                         [(1, 4, 0), (2, 3, 0), (3, 3, 0)])
        # the rest of the sheet is untouched
        self.assertIn("**HP** 20/33", text)
        self.assertIn("## Saves / Resistances", text)
        # the block lands before the next section, not after it
        self.assertLess(text.index("SLOTS:END"), text.index("## Saves"))

    def test_init_refuses_to_overwrite(self):
        self.run_cli("init", "--levels", "1:4")
        code, _out, _text = self.run_cli("init", "--levels", "1:9")
        self.assertEqual(code, 1)

    def test_spend_prints_the_ooc_line_and_writes_used(self):
        self.run_cli("init", "--levels", "1:4,2:3")
        code, out, text = self.run_cli("spend", "--level", "2",
                                       "--spell", "Flaming Sphere")
        self.assertEqual(code, 0)
        self.assertIn("[OOC] Flaming Sphere (2 круг)", out)
        self.assertIn("осталось 2 из 3", out)
        self.assertIn("2 круг 2/3", out)
        rows = {r["level"]: r for r in slots.parse(text)}
        self.assertEqual(rows[2]["used"], 1)

    def test_spend_refuses_to_go_over_total(self):
        self.run_cli("init", "--levels", "1:1")
        self.run_cli("spend", "--level", "1")
        code, _out, text = self.run_cli("spend", "--level", "1")
        self.assertEqual(code, 1)
        self.assertIn("| 1 | 1 | 1 |", text)

    def test_recover_all_and_one_level(self):
        self.run_cli("init", "--levels", "1:4,2:3")
        self.run_cli("spend", "--level", "2", "--n", "2")
        code, out, text = self.run_cli("recover", "--all")
        self.assertEqual(code, 0)
        self.assertIn("восстановлены", out)
        self.assertTrue(all(r["used"] == 0 for r in slots.parse(text)))
        self.run_cli("spend", "--level", "1", "--n", "2")
        code, _out, text = self.run_cli("recover", "--level", "1", "--n", "1")
        self.assertEqual(code, 0)
        rows = {r["level"]: r for r in slots.parse(text)}
        self.assertEqual(rows[1]["used"], 1)

    def test_set_adds_a_new_level(self):
        self.run_cli("init", "--levels", "1:4")
        code, _out, text = self.run_cli("set", "--level", "2", "--total", "3")
        self.assertEqual(code, 0)
        rows = {r["level"]: r for r in slots.parse(text)}
        self.assertEqual(rows[2]["total"], 3)
        self.assertEqual(rows[2]["used"], 0)

    def test_show_ooc_uses_remaining_over_total(self):
        self.run_cli("init", "--levels", "1:4,2:3")
        self.run_cli("spend", "--level", "2")
        code, out, _text = self.run_cli("show", "--ooc")
        self.assertEqual(code, 0)
        self.assertEqual(out, "[OOC] Ячейки: 1 круг 4/4; 2 круг 2/3.")

    def test_check_flags_gap_and_overflow(self):
        self.run_cli("init", "--levels", "1:2,3:3")
        code, out, _text = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("пропуском", out)

        text = self.path.read_text(encoding="utf-8")
        text = text.replace("| 1 | 2 | 0 |", "| 1 | 2 | 5 |")
        self.path.write_text(text, encoding="utf-8")
        code, out, _text = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("Used 5 > Total 2", out)

    def test_init_without_anchor_fails_loudly(self):
        self.path.write_text("# Hero\n\nНет ни раздела, ни строки.\n",
                             encoding="utf-8")
        code, _out, _text = self.run_cli("init", "--levels", "1:2")
        self.assertEqual(code, 1)

    def test_check_json_for_close_py(self):
        import json
        self.run_cli("init", "--levels", "1:2,3:3")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = slots.main(["--sheet", str(self.path), "--json", "check"])
        self.assertEqual(code, 1)
        data = json.loads(out.getvalue())
        self.assertFalse(data["ok"])
        self.assertEqual(data["slots"],
                         [{"level": 1, "total": 2, "used": 0},
                          {"level": 3, "total": 3, "used": 0}])


if __name__ == "__main__":
    unittest.main()
