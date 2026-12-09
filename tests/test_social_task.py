# -*- coding: utf-8 -*-
"""Tests for scripts/task.py and scripts/social.py."""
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


task = load("task")
social = load("social")

STATE = """# STATE
**Time:** d3 20:00
**Сцена/обмен:** Сцена 3 — «Брод»

## Задачи за кадром

| Кто | Задание | От кого | Когда выдано | Что нужно | Срок | Результат |
|---|---|---|---|---|---|---|
| — | пока поручений нет | — | — | — | — | — |
"""


class TaskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "state").mkdir()
        (self.mod / "STATE.md").write_text(STATE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_list_close(self):
        task.cmd_add(SimpleNamespace(who="npc-helga", task="вернуть верёвку",
                                     from_="pc", need="день", due="d5",
                                     at=None), self.mod)
        text = (self.mod / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("| npc-helga | вернуть верёвку |", text)
        self.assertNotIn("пока поручений нет", text)
        listed = task.cmd_list(SimpleNamespace(who=None, all=False), self.mod)
        self.assertEqual(len(listed["rows"]), 1)
        task.cmd_close(SimpleNamespace(index=1, task=None, result="вернула"),
                       self.mod)
        listed = task.cmd_list(SimpleNamespace(who=None, all=False), self.mod)
        self.assertEqual(listed["rows"], [])
        all_rows = task.cmd_list(SimpleNamespace(who=None, all=True), self.mod)
        self.assertIn("вернула", all_rows["rows"][0]["cells"][-1])

    def test_close_missing(self):
        with self.assertRaises(task.GmError):
            task.cmd_close(SimpleNamespace(index=9, task=None, result="x"),
                           self.mod)


class SocialTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "state").mkdir()
        (self.mod / "STATE.md").write_text(STATE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, **kw):
        base = dict(npc="npc-helga", topic="верёвка", kind="уступка",
                    size="мелкая", note="", scene=None, at=None, force=False)
        base.update(kw)
        return social.cmd_add(SimpleNamespace(**base), self.mod)

    def test_add_and_show(self):
        out = self.add()
        self.assertEqual(out["scene"], "3")
        shown = social.cmd_show(SimpleNamespace(scene=None, npc=None), self.mod)
        self.assertEqual(shown["scene"], "3")
        self.assertEqual(len(shown["rows"]), 1)
        self.assertEqual(shown["concessions"], 1)
        self.assertIn("npc-helga", social.render(shown))

    def test_one_concession_per_topic(self):
        self.add()
        with self.assertRaises(social.GmError):
            self.add()
        self.add(force=True)

    def test_one_big_concession_per_scene(self):
        self.add(topic="верёвка", size="крупная")
        with self.assertRaises(social.GmError):
            self.add(topic="козы", size="крупная")
        self.add(topic="козы", size="крупная", force=True)
        shown = social.cmd_show(SimpleNamespace(scene=None, npc=None), self.mod)
        self.assertEqual(shown["big"], 2)
        self.assertIn("больше одной", social.render(shown))


if __name__ == "__main__":
    unittest.main()
