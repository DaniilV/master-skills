# -*- coding: utf-8 -*-
"""Tests for scripts/gmdata.py and scripts/registry.py (Markdown state)."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gmdata  # noqa: E402
import registry as regcli  # noqa: E402


def entity(eid, kind, name, **meta):
    fields = {"id": eid, "kind": kind, "name": name, **meta}
    body = "## Описание\nтест\n\n## Хочет\nпроверить\n"
    return gmdata.dump_front_matter(fields, body)


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        self.reg = gmdata.Registry(self.mod)

    def tearDown(self):
        self.tmp.cleanup()

    def test_front_matter_roundtrip(self):
        text = entity("npc-a", "npc", "Эй", aliases=["Эй", "А"],
                      status="active", tags=["x"])
        meta, body = gmdata.parse_front_matter(text)
        self.assertEqual(meta["id"], "npc-a")
        self.assertEqual(meta["aliases"], ["Эй", "А"])
        self.assertIn("## Описание", body)

    def test_put_get_find_list(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй", "aliases": ["Эй", "А"]}, "## Хочет\nx\n")
        self.reg.put("npc", {"id": "npc-b", "name": "Би", "status": "dead"}, "## Хочет\ny\n")
        self.assertEqual(self.reg.get("npc", "npc-a").name, "Эй")
        self.assertEqual([e.id for e in self.reg.find("npc", "А")], ["npc-a"])
        self.assertEqual([e.id for e in self.reg.list("npc", status="dead")], ["npc-b"])
        self.assertFalse((self.mod / "registry" / ".history").exists())

    def test_put_rejects_wrong_prefix(self):
        with self.assertRaises(gmdata.GmError):
            self.reg.put("npc", {"id": "loc-a", "name": "X"}, "")

    def test_resolve_by_name_alias_and_ambiguity(self):
        self.reg.put("npc", {"id": "npc-dagna", "name": "Дагна Камнеплечая",
                             "aliases": ["Дагна", "клан"]}, "")
        self.reg.put("npc", {"id": "npc-dag", "name": "Даг"}, "")
        self.assertEqual(self.reg.resolve("npc", "Дагна").id, "npc-dagna")
        self.assertEqual(self.reg.resolve("npc", "клан").id, "npc-dagna")
        with self.assertRaises(gmdata.GmError):
            self.reg.resolve("npc", "Да")
        self.reg.put("place", {"id": "loc-ford", "name": "Брод", "type": "site"}, "")
        self.reg.put("place", {"id": "loc-copper-brod", "name": "Медный Брод",
                               "type": "settlement"}, "")
        self.assertEqual(self.reg.resolve("place", "Брод").id, "loc-ford")
        self.assertEqual(self.reg.resolve("place", "Медный Брод").id, "loc-copper-brod")

    def test_place_tree(self):
        self.reg.put("place", {"id": "loc-root", "name": "Корень", "type": "settlement"}, "")
        self.reg.put("place", {"id": "loc-child", "name": "Дитя", "type": "room",
                               "parent": "loc-root"}, "")
        tree = self.reg.tree()
        self.assertIn("Корень (loc-root, settlement)", tree)
        self.assertIn("  Дитя (loc-child, room)", tree)

    def test_replace_section_preserves_other_content(self):
        text = "# STATE\n\n## Другое\nне трогать\n\n## Время\n\nстарое\n"
        new = gmdata.replace_section(text, "Время", ["| День |", "|---|", "| 2 |"])
        self.assertIn("не трогать", new)
        self.assertNotIn("старое", new)
        self.assertIn("| 2 |", new)

    def test_table_roundtrip_escapes_pipe(self):
        table = gmdata.render_table(["Кто", "Где"], [["Дагна", "a|b"]])
        parsed = gmdata.parse_tables("## X\n" + "\n".join(table))[0]
        self.assertEqual(parsed["rows"][0][1], "a|b")

    def test_time_init_advance_and_rollover(self):
        t = gmdata.TimeStore(self.mod)
        t.init(1, 23)
        self.assertEqual(gmdata.format_ts(t.now()), "d1 23:00")
        t.advance(hours=2)
        self.assertEqual(gmdata.format_ts(t.now()), "d2 01:00")
        self.assertEqual(t.load()["note"], "ночь")
        state = (self.mod / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("**Time:** d2 01:00", state)
        self.assertNotIn("## Время", state)
        self.assertIn("advance", (self.mod / "TIME-LOG.md").read_text(encoding="utf-8"))

    def test_time_cannot_go_backwards(self):
        t = gmdata.TimeStore(self.mod)
        t.init(5, 12)
        with self.assertRaises(gmdata.GmError):
            t.set(5, 11)
        t.set(5, 11, force=True)
        self.assertEqual(gmdata.format_ts(t.now()), "d5 11:00")

    def test_where_move_and_history(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "Место", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a", reason="start")
        rows = w.get(npc="npc-a")
        self.assertEqual(rows[0]["place"], "loc-a")
        self.assertEqual(rows[0]["since"], "d1 08:00")
        self.assertEqual(len(w.history("npc-a")), 1)
        state = (self.mod / "STATE.md").read_text(encoding="utf-8")
        self.assertIn("| npc-a |", state)
        self.assertIn("| ID | НПЦ | Место |", state)
        with self.assertRaises(gmdata.GmError):
            w.move("npc-a", "loc-missing")

    def test_state_where_seed_verify_and_fix(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        self.reg.put("place", {"id": "loc-b", "name": "Б", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        (self.mod / "state").mkdir()
        w = gmdata.WhereStore(self.mod)
        w.seed([{"id": "npc-a", "name": "Эй", "place": "loc-a", "status": "ok"}],
               at="d1 08:00")
        self.assertTrue((self.mod / "state" / "WHERE.md").exists())
        self.assertTrue((self.mod / "state" / "MOVES.md").exists())
        self.assertTrue(w.verify()["ok"], w.verify())
        gmdata.TimeStore(self.mod).advance(hours=1, event="wait", reason="test")
        text = (self.mod / "state" / "WHERE.md").read_text(encoding="utf-8")
        (self.mod / "state" / "WHERE.md").write_text(
            text.replace("| loc-a |", "| loc-b |"), encoding="utf-8")
        self.assertFalse(w.verify()["ok"])
        w.fix("npc-a", "loc-b", at="d1 09:00", reason="fix")
        self.assertTrue(w.verify()["ok"], w.verify())

    def test_time_verify_rejects_missing_init(self):
        (self.mod / "state").mkdir()
        t = gmdata.TimeStore(self.mod)
        t.init(1, 8)
        t.advance(hours=2, event="rest", reason="night")
        self.assertTrue(t.verify()["ok"], t.verify())
        log = self.mod / "state" / "TIME-LOG.md"
        log.write_text("\n".join([ln for ln in log.read_text(encoding="utf-8").splitlines()
                                  if "init" not in ln]), encoding="utf-8")
        self.assertFalse(t.verify()["ok"])

    def test_move_refuses_legacy_table(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "Место", "type": "room"}, "")
        (self.mod / "STATE.md").write_text(
            "# STATE\n\n## Где кто\n\n"
            "| Кто | Где (факт) | С какого момента | Статус | Кто знает, где он |\n"
            "|---|---|---|---|---|\n"
            "| Эй | Место | d1 08:00 | союзник | — |\n",
            encoding="utf-8")
        gmdata.TimeStore(self.mod).init(1, 9)
        with self.assertRaises(gmdata.GmError):
            gmdata.WhereStore(self.mod).move("npc-a", "loc-a")

    def test_duration_roundtrip(self):
        self.assertEqual(gmdata.parse_duration("3д"), 4320)
        self.assertEqual(gmdata.parse_duration("2ч 30м"), 150)
        self.assertEqual(gmdata.parse_duration("45"), 45)
        self.assertEqual(gmdata.format_duration(4320), "3д")
        self.assertEqual(gmdata.format_duration(150), "2ч 30м")
        self.assertEqual(gmdata.format_duration(5), "5м")

    def test_map_route_prefers_shortest_and_bidirectional(self):
        for pid, name in (("loc-a", "А"), ("loc-b", "Б"), ("loc-c", "В")):
            self.reg.put("place", {"id": pid, "name": name, "type": "room"}, "")
        m = gmdata.MapStore(self.mod)
        m.add("loc-a", "loc-b", 2, "дверь")
        m.add("loc-b", "loc-c", 5, "лестница")
        m.add("loc-a", "loc-c", 9, "дорога")
        r = m.route("loc-a", "loc-c")
        self.assertEqual(r["minutes"], 7)
        self.assertEqual(r["path"], ["loc-a", "loc-b", "loc-c"])
        back = m.route("loc-c", "loc-a")
        self.assertEqual(back["minutes"], 7)

    def test_map_one_way(self):
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        self.reg.put("place", {"id": "loc-b", "name": "Б", "type": "room"}, "")
        m = gmdata.MapStore(self.mod)
        m.add("loc-a", "loc-b", 3, "прыжок", bidi=False)
        self.assertIsNotNone(m.route("loc-a", "loc-b"))
        self.assertIsNone(m.route("loc-b", "loc-a"))

    def test_move_requires_route_when_map_exists(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        self.reg.put("place", {"id": "loc-b", "name": "Б", "type": "room"}, "")
        self.reg.put("place", {"id": "loc-c", "name": "В", "type": "room"}, "")
        gmdata.MapStore(self.mod).add("loc-a", "loc-c", 1, "дверь")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a")
        with self.assertRaises(gmdata.GmError):
            w.move("npc-a", "loc-b")

    def test_move_warns_when_travel_time_not_advanced(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        self.reg.put("place", {"id": "loc-b", "name": "Б", "type": "room"}, "")
        gmdata.MapStore(self.mod).add("loc-a", "loc-b", 5, "дверь")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a")
        rec = w.move("npc-a", "loc-b")
        self.assertTrue(rec["warnings"])

    def test_validate_requires_moves_for_where_rows(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        gmdata.WhereStore(self.mod).move("npc-a", "loc-a", reason="start")
        (self.mod / "MOVES.md").unlink()
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("MOVES.md" in e for e in out["errors"]), out)

    def test_validate_detects_where_drift(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        gmdata.WhereStore(self.mod).move("npc-a", "loc-a", reason="start")
        state = (self.mod / "STATE.md").read_text(encoding="utf-8")
        (self.mod / "STATE.md").write_text(
            state.replace("d1 08:00", "d1 09:00"), encoding="utf-8")
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("where drift" in e for e in out["errors"]), out)

    def test_where_status_keeps_move_log(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a", reason="start")
        before = len(w.history("npc-a"))
        rec = w.set_status("npc-a", "ранен")
        self.assertEqual(rec["status"], "ранен")
        self.assertEqual(rec["place"], "loc-a")
        self.assertEqual(len(w.history("npc-a")), before)
        self.assertTrue(gmdata.validate(self.mod)["ok"])

    def test_where_status_that_describes_departure_warns(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a", reason="start")
        w.set_status("npc-a", "ушёл на юг; лагерь пуст")
        out = w.verify()
        self.assertTrue(out["ok"], out["errors"])
        self.assertTrue(any("says it left" in x for x in out["warnings"]), out)

    def test_where_status_offscreen_marker_is_allowed(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a", reason="start")
        w.set_status("npc-a", "вне сцены — ушёл на юг")
        out = w.verify()
        self.assertEqual(out["warnings"], [])

    def test_where_status_item_return_is_not_a_move(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        w.move("npc-a", "loc-a", reason="start")
        w.set_status("npc-a", "вернула верёвку и коз")
        self.assertEqual(w.verify()["warnings"], [])
        w.set_status("npc-a", "мёртв; тело у загона")
        self.assertEqual(w.verify()["warnings"], [])
        w.set_status("npc-a", "вернулся к воротам")
        self.assertTrue(any("says it left" in x for x in w.verify()["warnings"]))

    def test_validate_requires_where_row_for_every_npc(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("npc", {"id": "npc-b", "name": "Би"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        gmdata.WhereStore(self.mod).move("npc-a", "loc-a", reason="start")
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("no row for npc-b" in e for e in out["errors"]), out)

    def test_move_accepts_status(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        w = gmdata.WhereStore(self.mod)
        rec = w.move("npc-a", "loc-a", reason="start", status="на страже")
        self.assertEqual(rec["status"], "на страже")
        self.assertEqual(w.get(npc="npc-a")[0]["status"], "на страже")

    def test_validate_unknown_edge(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.MapStore(self.mod).add("loc-a", "loc-missing", 1, "дверь")
        gmdata.TimeStore(self.mod).init(1, 8)
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("unknown place" in e for e in out["errors"]))

    def test_scene_registry_roundtrip_and_prefix(self):
        self.reg.put("place", {"id": "loc-a", "name": "Двор", "type": "room"}, "")
        self.reg.put("scene", {"id": "scene-002", "name": "Вход", "number": 2,
                               "status": "planned", "loc": "loc-a"},
                     "- **Вопрос:** как войти?\n")
        e = self.reg.get("scene", "scene-002")
        self.assertEqual(e.meta["number"], 2)
        self.assertEqual(e.name, "Вход")
        self.assertEqual([x.id for x in self.reg.list("scene")], ["scene-002"])
        with self.assertRaises(gmdata.GmError):
            self.reg.put("scene", {"id": "loc-nope", "name": "X"}, "")

    def test_scene_new_close_and_numbering(self):
        self.reg.put("place", {"id": "loc-a", "name": "Двор", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        args = SimpleNamespace(action="new", name="Вход", loc="Двор", number=None,
                               question="как войти?", field=["Улика=письмо"],
                               clocks="clock-crown", status="planned", at=None,
                               body=None)
        out = regcli.cmd_scene(args, self.mod)
        self.assertEqual(out["id"], "scene-001")
        text = (self.mod / "registry" / "scenes" / "scene-001.md").read_text(encoding="utf-8")
        self.assertIn("**Улика:** письмо", text)
        self.assertIn("clock-crown", text)
        self.assertIn("**Вопрос:** как войти?", text)

        close = SimpleNamespace(action="close", id="scene-001", at="d1 09:00")
        out = regcli.cmd_scene(close, self.mod)
        self.assertEqual(out["status"], "closed")
        text = (self.mod / "registry" / "scenes" / "scene-001.md").read_text(encoding="utf-8")
        self.assertIn("status: closed", text)

        args.name = "Второй"
        args.question = ""
        args.field = []
        self.assertEqual(regcli.cmd_scene(args, self.mod)["id"], "scene-002")

    def test_validate_scene_checks_loc_status_and_clock(self):
        self.reg.put("place", {"id": "loc-a", "name": "А", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        self.reg.put("scene", {"id": "scene-001", "name": "Сцена", "number": 1,
                               "status": "planned", "loc": "loc-missing",
                               "clocks": ["crown"]}, "")
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("loc 'loc-missing'" in e for e in out["errors"]), out)

        self.reg.put("scene", {"id": "scene-001", "name": "Сцена", "number": 1,
                               "status": "готово", "loc": "loc-a",
                               "clocks": ["crown"]}, "")
        out = gmdata.validate(self.mod)
        self.assertTrue(out["ok"], out)
        self.assertTrue(any("unknown status" in w for w in out["warnings"]), out)
        self.assertTrue(any("clock" in w for w in out["warnings"]), out)
        self.assertEqual(out["info"]["scenes"], 1)

    def test_scene_import_from_plan(self):
        self.reg.put("place", {"id": "loc-a", "name": "Брод", "type": "wild"}, "")
        self.reg.put("place", {"id": "loc-b", "name": "Постоялый двор",
                               "type": "building"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        (self.mod / "PLAN.md").write_text(
            "# PLAN\n\n## Сцены\n\n| # | Сцена | Вопрос | Статус |\n"
            "|---|---|---|---|\n"
            "| 1 | Брод | что? | не начата |\n\n"
            "### Сцена 1 — Брод\n\n"
            "- **Вопрос:** что?\n"
            "- **Место:** Брод; рядом постоялый двор.\n"
            "- **Улика:** верёвка\n", encoding="utf-8")
        args = SimpleNamespace(action="import", file=None, force=False,
                               dry_run=True, at=None)
        out = regcli.cmd_scene(args, self.mod)
        self.assertEqual(len(out["created"]), 1)
        self.assertNotIn("scene-001", self.reg.load("scene"))

        args.dry_run = False
        out = regcli.cmd_scene(args, self.mod)
        self.assertEqual(out["created"][0]["loc"], "loc-a")
        self.reg.cache.pop("scene", None)
        e = self.reg.get("scene", "scene-001")
        self.assertEqual(e.meta["number"], 1)
        self.assertEqual(e.meta["status"], "planned")
        self.assertIn("**Улика:** верёвка", e.body)

        again = regcli.cmd_scene(args, self.mod)
        self.assertEqual(again["skipped"], ["scene-001"])

    def test_clock_new_step_set_and_import(self):
        gmdata.TimeStore(self.mod).init(1, 8)
        new = SimpleNamespace(action="new", name="Зима", max=4, value=1,
                              id=None, body=None, at=None)
        out = regcli.cmd_clock(new, self.mod)
        self.assertEqual(out["id"], "clock-zima")
        self.assertEqual(out["value"], 1)
        self.assertEqual(out["max"], 4)

        step = SimpleNamespace(action="step", id="clock-zima", by=1,
                               reason="день 1", at="d1 12:00")
        out = regcli.cmd_clock(step, self.mod)
        self.assertEqual((out["old"], out["value"]), (1, 2))
        self.reg.cache.pop("clock", None)
        e = self.reg.get("clock", "clock-zima")
        self.assertEqual(int(e.meta["value"]), 2)
        self.assertIn("день 1", str(e.meta["last_tick"]))
        log = self.mod / "state" / "CLOCK-LOG.md"
        if not log.exists():
            log = self.mod / "CLOCK-LOG.md"
        self.assertIn("clock-zima: 1 → 2", log.read_text(encoding="utf-8"))
        self.assertEqual(e.body.count("| 2 |"), 1)
        self.assertIn("| 4 |", e.body)

        bad = SimpleNamespace(action="set", id="clock-zima", value=9,
                              reason="", at="d1 13:00")
        with self.assertRaises(gmdata.GmError):
            regcli.cmd_clock(bad, self.mod)

    def test_clock_import_from_state_and_plan(self):
        (self.mod / "STATE.md").write_text(
            "# STATE\n**Time:** d1 08:00\n\n## Часы\n\n"
            "| Часы | Значение | Следующий шаг | Последний тик |\n"
            "|---|---|---|---|\n"
            "| **Зима** | 1 / 4 | Лёд на перевале | день 0 |\n",
            encoding="utf-8")
        (self.mod / "PLAN.md").write_text(
            "# PLAN\n\n## Триггеры часов\n\n"
            "| Часы | Шаг | Событие шага | Триггер | Источник |\n"
            "|---|---|---|---|---|\n"
            "| Зима | 1 | Первый снег | старт | сцена 1 |\n"
            "| Зима | 2 | Лёд на перевале | день 1 | сцена 2 |\n"
            "| Зима | 3 | Снегопад | день 2 | сцена 3 |\n"
            "| Зима | 4 | Перевал закрыт | день 3 | сцена 5 |\n",
            encoding="utf-8")
        args = SimpleNamespace(action="import", state=None, plan=None,
                               force=False, dry_run=True, at=None)
        out = regcli.cmd_clock(args, self.mod)
        self.assertEqual(out["created"][0]["id"], "clock-zima")
        self.assertNotIn("clock-zima", self.reg.load("clock"))

        args.dry_run = False
        out = regcli.cmd_clock(args, self.mod)
        self.assertEqual(out["created"][0]["max"], 4)
        self.reg.cache.pop("clock", None)
        e = self.reg.get("clock", "clock-zima")
        self.assertEqual(int(e.meta["value"]), 1)
        self.assertEqual(int(e.meta["max"]), 4)
        self.assertEqual(str(e.meta["last_tick"]), "день 0")
        self.assertIn("Лёд на перевале", e.body)

    def test_npc_patch_section_and_meta(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй", "role": "страж"},
                     "## Хочет\nстарое\n\n## Речь\nтихо\n")
        args = SimpleNamespace(action="patch", id="npc-a", module=str(self.mod),
                               field=["Хочет=новое"], meta=["status=dead"])
        out = regcli.cmd_entity(args, "npc")
        self.assertIn("Хочет", out["fields"])
        self.reg.cache.pop("npc", None)
        e = self.reg.get("npc", "npc-a")
        self.assertIn("новое", e.body)
        self.assertNotIn("старое", e.body)
        self.assertEqual(e.meta["status"], "dead")

        args = SimpleNamespace(action="patch", id="npc-a", module=str(self.mod),
                               field=["Отношение=настороженно"], meta=[])
        regcli.cmd_entity(args, "npc")
        self.reg.cache.pop("npc", None)
        self.assertIn("## Отношение", self.reg.get("npc", "npc-a").body)

    def test_npc_statblock_parser(self):
        body = ("## Статблок\n\n```yaml statblock\nsystem: dnd5e\n"
                "ac: 13\nhp_max: 11\ndex_mod: 2\nspeed: 40\n"
                "morale:\n  type: none\n```\n")
        self.reg.put("npc", {"id": "npc-wolf", "name": "Волк"}, body)
        args = SimpleNamespace(action="statblock", id="npc-wolf",
                               module=str(self.mod))
        out = regcli.cmd_entity(args, "npc")
        self.assertEqual(out["data"]["ac"], 13)
        self.assertEqual(out["data"]["hp_max"], 11)
        self.assertEqual(out["data"]["dex_mod"], 2)
        self.assertEqual(out["data"]["system"], "dnd5e")

        self.reg.put("npc", {"id": "npc-plain", "name": "Без статблока"}, "")
        with self.assertRaises(regcli.GmError):
            regcli.cmd_entity(SimpleNamespace(action="statblock", id="npc-plain",
                                              module=str(self.mod)), "npc")

    def test_npc_name_known_sync_and_set(self):
        self.reg.put("npc", {"id": "npc-dag", "name": "Дагна",
                             "aliases": ["Дагна"]}, "")
        self.reg.put("npc", {"id": "npc-wolf", "name": "Волк"}, "")
        (self.mod / "PLAYER-BRIEF.md").write_text(
            "# BRIEF\nНа дороге Дагна из клана.\n", encoding="utf-8")
        args = SimpleNamespace(action="sync-names", module=str(self.mod),
                               file=None, at=None)
        out = regcli.cmd_entity(args, "npc")
        self.assertEqual(out["known"], ["npc-dag"])
        self.assertEqual(out["hidden"], ["npc-wolf"])
        self.reg.cache.pop("npc", None)
        self.assertTrue(self.reg.get("npc", "npc-dag").meta["name_known"])
        self.assertFalse(self.reg.get("npc", "npc-wolf").meta["name_known"])

        args = SimpleNamespace(action="known", module=str(self.mod),
                               id="npc-wolf", known="true")
        regcli.cmd_entity(args, "npc")
        self.reg.cache.pop("npc", None)
        self.assertTrue(self.reg.get("npc", "npc-wolf").meta["name_known"])

    def test_validate_clean_and_broken(self):
        self.reg.put("npc", {"id": "npc-a", "name": "Эй", "home": "loc-a"}, "")
        self.reg.put("place", {"id": "loc-a", "name": "Место", "type": "room"}, "")
        gmdata.TimeStore(self.mod).init(1, 8)
        gmdata.WhereStore(self.mod).move("npc-a", "loc-a")
        out = gmdata.validate(self.mod)
        self.assertTrue(out["ok"], out)

        state = (self.mod / "STATE.md").read_text(encoding="utf-8")
        (self.mod / "STATE.md").write_text(state.replace("| loc-a |", "| loc-missing |"),
                                           encoding="utf-8")
        out = gmdata.validate(self.mod)
        self.assertFalse(out["ok"])
        self.assertTrue(any("unknown place" in e for e in out["errors"]))


if __name__ == "__main__":
    unittest.main()
