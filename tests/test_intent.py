# -*- coding: utf-8 -*-
"""Tests for scripts/intent.py — current player message and its action split."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("intent", ROOT / "scripts" / "intent.py")
intent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(intent)

STATE = """# STATE
**Time:** d3 20:00
**DM-TRACE:** {mode}
"""

TRANSCRIPT = """# TRANSCRIPT
<!-- @ d3 20:00 | loc-ford | scene 3 | Мунзир -->
**Игрок:** смотрю на волка и кричу «убирайся!»
"""

ACTIONS = [
    {"text": "Внимательно посмотреть на волка", "kind": "важное",
     "check": "Perception (WIS)"},
    {"text": "Покрепче схватить топор", "kind": "описание"},
    {"text": "Крикнуть «Убирайся прочь!»", "kind": "проверка",
     "check": "Intimidation (CHA)"},
]


class IntentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "state").mkdir()
        (self.mod / "STATE.md").write_text(STATE.format(mode="off"), encoding="utf-8")
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT, encoding="utf-8")
        self.json = self.mod / "intents.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write_json(self, player="смотрю на волка и кричу «убирайся!»", actions=None):
        import json
        self.json.write_text(json.dumps({
            "time": "d3 20:00", "place": "loc-ford", "scene": "3",
            "player": player, "actions": actions or ACTIONS}, ensure_ascii=False),
            encoding="utf-8")

    def set_args(self, **kw):
        base = dict(json=str(self.json), from_transcript=False, at=None)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_set_show_status_and_overwrite(self):
        self.write_json()
        out = intent.cmd_set(self.set_args(), self.mod)
        self.assertEqual((out["count"], out["waiting"]), (3, 3))
        state = intent.cmd_show(SimpleNamespace(), self.mod)
        self.assertEqual(state["player"], "смотрю на волка и кричу «убирайся!»")
        self.assertEqual(state["actions"][0]["check"], "Perception (WIS)")
        self.assertIn("Ждут: 3/3", intent.render(state))

        intent.cmd_status(SimpleNamespace(index=1, status="разрешено"), self.mod)
        state = intent.cmd_show(SimpleNamespace(), self.mod)
        self.assertEqual(state["actions"][0]["status"], "разрешено")
        self.assertEqual(state["waiting"], 2)

        self.write_json(player="новый ход", actions=[{
            "text": "Выхожу из комнаты", "kind": "важное"}])
        intent.cmd_set(self.set_args(), self.mod)
        state = intent.cmd_show(SimpleNamespace(), self.mod)
        self.assertEqual(len(state["actions"]), 1)
        self.assertEqual(state["player"], "новый ход")

    def test_from_transcript_takes_verbatim_player_line(self):
        self.write_json(player="пересказ своими словами")
        out = intent.cmd_set(self.set_args(from_transcript=True), self.mod)
        self.assertEqual(out["state"]["player"], "смотрю на волка и кричу «убирайся!»")

    def test_debug_archives_previous_block(self):
        (self.mod / "STATE.md").write_text(STATE.format(mode="debug"), encoding="utf-8")
        self.write_json()
        intent.cmd_set(self.set_args(), self.mod)
        self.write_json(player="второй ход", actions=[{
            "text": "Бегу к костру", "kind": "важное"}])
        out = intent.cmd_set(self.set_args(), self.mod)
        self.assertTrue(out["archived"])
        trace = (self.mod / "DM-TRACE.md").read_text(encoding="utf-8")
        self.assertIn("## Заявки игрока", trace)
        self.assertIn("Внимательно посмотреть на волка", trace)
        current = (self.mod / "state" / "INTENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("Внимательно посмотреть", current)

    def test_off_does_not_create_trace(self):
        self.write_json()
        intent.cmd_set(self.set_args(), self.mod)
        self.write_json(player="второй ход")
        intent.cmd_set(self.set_args(), self.mod)
        self.assertFalse((self.mod / "DM-TRACE.md").exists())

    def test_rejects_unknown_kind(self):
        self.write_json(actions=[{"text": "x", "kind": "магия"}])
        with self.assertRaises(intent.GmError):
            intent.cmd_set(self.set_args(), self.mod)


if __name__ == "__main__":
    unittest.main()
