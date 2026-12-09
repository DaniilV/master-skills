# -*- coding: utf-8 -*-
"""Tests for scripts/trace.py, clue.py and deviation.py writers."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


trace = load("trace")
clue = load("clue")
deviation = load("deviation")


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "STATE.md").write_text(
            "# STATE\n**DM-TRACE:** debug\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_show_mode(self):
        out = trace.cmd_show(SimpleNamespace(lines=5), self.mod)
        self.assertEqual(out["mode"], "debug")
        self.assertFalse(out["exists"])

    def test_add_creates_entry_and_journal_row(self):
        out = trace.cmd_add(SimpleNamespace(
            scene="3 — Брод", id=None, field=["Итог=верёвку вернули"],
            text=None), self.mod)
        self.assertEqual(out["id"], "1")
        text = (self.mod / "DM-TRACE.md").read_text(encoding="utf-8")
        self.assertIn("## 1 — 3 — Брод", text)
        self.assertIn("- **Итог:** верёвку вернули", text)
        self.assertIn("| 1 | 3 — Брод |", text)

        out = trace.cmd_add(SimpleNamespace(
            scene="4 — Ночь", id=None, field=[], text="волки у загона"),
            self.mod)
        self.assertEqual(out["id"], "2")
        self.assertIn("## 2 — 4 — Ночь", text + (
            self.mod / "DM-TRACE.md").read_text(encoding="utf-8"))

    def test_off_refuses_and_does_not_create(self):
        (self.mod / "STATE.md").write_text(
            "# STATE\n**DM-TRACE:** off\n", encoding="utf-8")
        with self.assertRaises(trace.GmError):
            trace.cmd_add(SimpleNamespace(scene="1", id=None,
                                          field=["Итог=x"], text=None), self.mod)
        self.assertFalse((self.mod / "DM-TRACE.md").exists())


CLUE = """# CLUE-MAP

| Факт | Локация | Носитель | Где лежит | Как найти |
|---|---|---|---|---|
| **Жила настоящая** | loc-mine | | в забое | авто: блеск |
| **Кровь на руках** | | npc-butler | на манжетах | авто |
"""


class ClueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "CLUE-MAP.md").write_text(CLUE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_found_appends_once(self):
        out = clue.cmd_found(SimpleNamespace(clue="Жила", note="осмотрел"),
                             self.mod)
        self.assertFalse(out["already"])
        text = (self.mod / "CLUE-MAP.md").read_text(encoding="utf-8")
        self.assertIn("## Найдено", text)
        self.assertIn("**Жила настоящая** — loc-mine; осмотрел", text)

        again = clue.cmd_found(SimpleNamespace(clue="Жила", note=""), self.mod)
        self.assertTrue(again["already"])

    def test_carried_clue_uses_carrier(self):
        clue.cmd_found(SimpleNamespace(clue="Кровь", note=""), self.mod)
        text = (self.mod / "CLUE-MAP.md").read_text(encoding="utf-8")
        self.assertIn("**Кровь на руках** — npc-butler", text)

    def test_unknown_and_ambiguous(self):
        with self.assertRaises(clue.GmError):
            clue.cmd_found(SimpleNamespace(clue="ничего", note=""), self.mod)
        with self.assertRaises(clue.GmError):
            clue.cmd_found(SimpleNamespace(clue="", note=""), self.mod)


DEVIATIONS = """# ОТКЛОНЕНИЯ

## Журнал

| # | Дата/сцена | Ожидалось | Произошло | Причина | Кто | Последствие | Решение |
|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — |
"""


class DeviationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "DEVIATIONS.md").write_text(DEVIATIONS, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_replaces_placeholder_and_numbers(self):
        out = deviation.cmd_add(SimpleNamespace(
            expected="волк отступит", happened="волк атаковал",
            reason="без броска", who="DM", effect="раунд", decision="fiat",
            scene="3 — брод"), self.mod)
        self.assertEqual(out["n"], 1)
        text = (self.mod / "DEVIATIONS.md").read_text(encoding="utf-8")
        self.assertIn("| 1 | 3 — брод | волк отступит | волк атаковал |", text)
        self.assertNotIn("| — | — | — |", text)

        out = deviation.cmd_add(SimpleNamespace(
            expected="x", happened="y", reason="", who="system",
            effect="", decision="open", scene=""), self.mod)
        self.assertEqual(out["n"], 2)

    def test_bad_decision(self):
        with self.assertRaises(deviation.GmError):
            deviation.cmd_add(SimpleNamespace(
                expected="x", happened="y", reason="", who="DM",
                effect="", decision="magic", scene=""), self.mod)


if __name__ == "__main__":
    unittest.main()
