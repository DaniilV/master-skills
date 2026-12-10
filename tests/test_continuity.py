# -*- coding: utf-8 -*-
"""Tests for scripts/continuity.py — mechanical Scene close audit."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("continuity",
                                             ROOT / "scripts" / "continuity.py")
continuity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(continuity)


class ContinuityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "STATE.md").write_text(
            "# STATE\n**Time:** d1 08:00\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_healthy_module_passes(self):
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d1 08:00 | loc-a | scene 1 | Герой -->\n"
            "**Игрок:** иду\n"
            "**ДМ:** дорога\n", encoding="utf-8")
        out = continuity.cmd_check(SimpleNamespace(scene=None), self.mod)
        self.assertTrue(out["ok"], out)
        self.assertIn("transcript", [c["name"] for c in out["checks"]])

    def test_hidden_roll_without_block_blocks_scene_close(self):
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d1 08:00 | loc-a | scene 1 | Герой -->\n"
            "**Игрок:** иду\n"
            "**ДМ:** дорога\n", encoding="utf-8")
        (self.mod / "ROLLS.md").write_text(
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 1 | Волк | Укус | 14 | 16 | +4 | 20 | попадание | скрытый |\n",
            encoding="utf-8")
        out = continuity.cmd_check(SimpleNamespace(scene=None), self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any(c["status"] == "BLOCK" and c["name"] == "hidden rolls"
                            for c in out["checks"]))

    def test_malformed_marker_blocks(self):
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n<!-- @ bad marker -->\n", encoding="utf-8")
        out = continuity.cmd_check(SimpleNamespace(scene=None), self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any(c["status"] == "BLOCK" and c["name"] == "transcript"
                            for c in out["checks"]))


if __name__ == "__main__":
    unittest.main()
