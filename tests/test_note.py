# -*- coding: utf-8 -*-
"""Tests for scripts/note.py — append-only writers for the prose logs."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("note", ROOT / "scripts" / "note.py")
note = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(note)


class NoteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "state").mkdir()
        (self.mod / "registry" / "npcs").mkdir(parents=True)
        (self.mod / "registry" / "places").mkdir(parents=True)
        (self.mod / "STATE.md").write_text(
            "# STATE\n**Time:** d3 20:00\n", encoding="utf-8")
        (self.mod / "registry" / "npcs" / "npc-tobin.md").write_text(
            "---\nid: npc-tobin\nkind: npc\nname: Тобин\n---\n", encoding="utf-8")
        (self.mod / "registry" / "places" / "loc-ford.md").write_text(
            "---\nid: loc-ford\nkind: place\nname: Брод\ntype: wild\n---\n",
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_transcript_marker_and_labels(self):
        args = SimpleNamespace(at="d3 20:00", place="loc-ford", scene="3",
                               who="Мунзир,npc-tobin", player="подхожу",
                               dm="он отводит глаза")
        note.cmd_transcript(args, self.mod)
        text = (self.mod / "TRANSCRIPT.md").read_text(encoding="utf-8")
        self.assertIn("<!-- @ d3 20:00 | loc-ford | scene 3 | Мунзир, npc-tobin -->",
                      text)
        self.assertIn("**Игрок:** подхожу", text)
        self.assertIn("**ДМ:** он отводит глаза", text)

    def test_intro_is_dm_only_without_fake_player(self):
        args = SimpleNamespace(at="d3 20:00", place="loc-ford", scene="1",
                               who="Мунзир", player=None,
                               dm="Ты стоишь на пепелище.")
        note.cmd_transcript(args, self.mod)
        text = (self.mod / "TRANSCRIPT.md").read_text(encoding="utf-8")
        self.assertIn("**ДМ:** Ты стоишь на пепелище.", text)
        self.assertNotIn("**Игрок:**", text)

    def test_transcript_reads_dm_file(self):
        intro = self.mod / "intro.md"
        # PowerShell's `Set-Content -Encoding UTF8` writes a BOM; drop it.
        intro.write_text("Привет, Мунзир.\n", encoding="utf-8-sig")
        args = SimpleNamespace(at="d3 20:00", place="loc-ford", scene="1",
                               who="Мунзир", player=None, dm=None,
                               dm_file=str(intro))
        note.cmd_transcript(args, self.mod)
        text = (self.mod / "TRANSCRIPT.md").read_text(encoding="utf-8")
        self.assertIn("**ДМ:** Привет, Мунзир.", text)
        self.assertNotIn("\ufeff", text)

    def test_lossy_cyrillic_is_rejected(self):
        with self.assertRaises(note.GmError):
            note._guard_lossy("?????? ???, ?????????", "--dm")
        self.assertEqual(note._guard_lossy("Что делаешь?", "--dm"),
                         "Что делаешь?")

    def test_transcript_rejects_unknown_npc(self):
        args = SimpleNamespace(at="d3 20:00", place="loc-ford", scene="3",
                               who="Мунзир,npc-ghost", player="иду", dm=None)
        with self.assertRaises(note.GmError):
            note.cmd_transcript(args, self.mod)

    def test_chronicle_appends_to_same_date(self):
        note.cmd_chronicle(SimpleNamespace(
            date="день 3 — брод", text=["первая строка"], text_file=None), self.mod)
        note.cmd_chronicle(SimpleNamespace(
            date="день 3 — брод", text=["вторая строка"], text_file=None), self.mod)
        text = (self.mod / "CHRONICLE.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("## день 3 — брод"), 1)
        self.assertLess(text.index("первая строка"), text.index("вторая строка"))

    def test_chronicle_text_file(self):
        f = self.mod / "lines.txt"
        f.write_text("- одна\n- две\n", encoding="utf-8")
        note.cmd_chronicle(SimpleNamespace(
            date="день 1", text=None, text_file=str(f)), self.mod)
        text = (self.mod / "CHRONICLE.md").read_text(encoding="utf-8")
        self.assertIn("- одна", text)
        self.assertIn("- две", text)

    def test_hidden_block(self):
        (self.mod / "TRANSCRIPT.md").write_text("# TRANSCRIPT\n", encoding="utf-8")
        note.cmd_hidden(SimpleNamespace(text="d20 12 + 3 = 15"), self.mod)
        text = (self.mod / "TRANSCRIPT.md").read_text(encoding="utf-8")
        self.assertIn("[hidden]\nd20 12 + 3 = 15\n[/hidden]", text)

    def test_knowledge_row_and_trigger_guard(self):
        (self.mod / "KNOWLEDGE.md").write_text(
            "# KNOWLEDGE\n\n| Факт | Тип | Кто из НПЦ знает | Откуда | "
            "С какого момента | Можно ли говорить | Триггер |\n"
            "|---|---|---|---|---|---|---|\n", encoding="utf-8")
        note.cmd_knowledge(SimpleNamespace(
            fact="верёвку забрали дезертиры", who="npc-tobin",
            source="признался", since="d3 20:00", type="факт", can_say="да",
            trigger="Мунзир спрашивает про верёвку"), self.mod)
        text = (self.mod / "KNOWLEDGE.md").read_text(encoding="utf-8")
        self.assertIn("| верёвку забрали дезертиры | факт | npc-tobin |", text)
        with self.assertRaises(note.GmError):
            note.cmd_knowledge(SimpleNamespace(
                fact="плохой", who="npc-tobin", source="", since="",
                type="факт", can_say="да", trigger="доверие"), self.mod)


if __name__ == "__main__":
    unittest.main()
