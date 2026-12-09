# -*- coding: utf-8 -*-
"""Tests for scripts/brief.py — compact, read-only campaign briefs."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("brief", ROOT / "scripts" / "brief.py")
brief = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(brief)

STATE = """# STATE
**System:** D&D 5e
**Scene:** 1 — тест
**Date:** день 2
---
## Где кто
| Кто | Где (факт) | С какого момента | Статус | Кто знает, где он |
|---|---|---|---|---|
| Дагна | Скит, двор | день 1 | союзник | Геук |
| Рейнхарт | Лагерь компании | день 2 | пленный | Корона |
## Задачи за кадром
| Кто | Задание | От кого | Когда выдано | Что нужно | Срок | Результат |
|---|---|---|---|---|---|---|
| Дагна | осмотреть забой | Геук | день 1 | час | день 2 | готово |
## Часы
| Часы | Сейчас | Максимум | Что значит максимум |
|---|---|---|---|
| Корона | 2 | 6 | слушание |
## Недавние события
- одно
- два
"""

KNOWLEDGE = """# KNOWLEDGE
## Кто что знает (DM)
| Кто | Знает | Источник | Может сказать? | Триггер |
|---|---|---|---|---|
| **Дагна** | грамота; крепь | клан | да | вопрос о крепи |
| **Рейнхарт** | подделка | сам | нет | плен |
## Изменения знаний
| Факт | Кто теперь знает | Канал | С какого момента | Можно говорить |
|---|---|---|---|---|
| старый факт | Дагна | сцена | день 1 | да |
| новый факт | Дагна, Геук | сцена | день 2 | да |
## Знание Героя на старте
| Факт | Источник | Можно говорить? | Кто ещё знает |
|---|---|---|---|
| герой знает это | слух | да | Дагна |
"""

CAST = """# NPC-CAST
## Скит
### Дагна Камнеплечая
**ID:** npc-dagna
**Aliases:** Дагна, клан
**Роль:** инженер
**Хочет:** вернуть жилу
**Цена:** слово
**Статблок:** Scout
"""

CLUE = """# CLUE-MAP
## 1. Жила настоящая
| | |
|---|---|
| **Где** | Скит, старый забой |
| **Как** | осмотр, Investigation DC 13 |
| **Если не найден** | второй путь |

## 2. Подделка
| | |
|---|---|
| **Где** | Архив Скита |
| **Как** | дело Кассиану |
"""

TRANSCRIPT = "\n".join(f"line {i}" for i in range(1, 11)) + "\n"

TRANSCRIPT_MARKED = """# TRANSCRIPT
<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук, Дагна -->
**Игрок:** иду к Дагне
**DM:** она кивает
<!-- @ d10 19:00 | loc-mine | scene 2 | Геук -->
**Игрок:** спускаюсь
**DM:** темно
<!-- @ bad marker -->
мусор
"""


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Path(self.tmp.name)
        (self.mod / "STATE.md").write_text(STATE, encoding="utf-8")
        (self.mod / "KNOWLEDGE.md").write_text(KNOWLEDGE, encoding="utf-8")
        (self.mod / "NPC-CAST.md").write_text(CAST, encoding="utf-8")
        (self.mod / "CLUE-MAP.md").write_text(CLUE, encoding="utf-8")
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_state_rows_and_filter(self):
        rows = brief.state_rows(self.mod)
        self.assertEqual(len(rows), 2)
        args = SimpleNamespace(npc=None, loc="Скит")
        out = brief.cmd_where(args, self.mod)
        self.assertEqual(len(out["rows"]), 1)
        self.assertEqual(out["rows"][0]["who"], "Дагна")

    def test_knowledge_current_vs_history(self):
        out = brief.knowledge_hits(self.mod, "Дагна")
        self.assertEqual(out["current_count"], 1)
        self.assertEqual(out["history_count"], 2)
        self.assertEqual(out["hits"][0]["shape"], "npc-centric")
        self.assertFalse(out["hits"][0]["history"])

    def test_know_default_hides_history(self):
        args = SimpleNamespace(npc="Дагна", fact=None, history=None, all=False)
        out = brief.cmd_know(args, self.mod)
        self.assertEqual(len(out["hits"]), 1)
        self.assertEqual(out["truncated"], 2)

    def test_know_all_includes_history(self):
        args = SimpleNamespace(npc="Дагна", fact=None, history=None, all=True)
        out = brief.cmd_know(args, self.mod)
        self.assertEqual(len(out["hits"]), 3)

    def test_npc_card_and_brief(self):
        card = brief.npc_card(self.mod, "Дагна")
        self.assertIsNotNone(card)
        self.assertEqual(card["fields"]["Роль"], "инженер")
        args = SimpleNamespace(npc="Дагна")
        out = brief.cmd_npc(args, self.mod)
        self.assertEqual(out["where"][0]["where"], "Скит, двор")
        self.assertEqual(out["current_count"], 1)

    def test_clue_filter(self):
        items = brief.clue_sections(self.mod, loc="забой")
        self.assertEqual(len(items), 1)
        self.assertIn("Жила", items[0]["title"])

    def test_clue_canonical_single_table(self):
        (self.mod / "CLUE-MAP.md").write_text(
            "# CLUE-MAP\n\n"
            "| Факт | Локация | Где лежит | Как найти | Что стоит | Что открывает | Если не найден |\n"
            "|---|---|---|---|---|---|---|\n"
            "| **Жила** | loc-skit | старый забой | авто: блеск | время | путь | второй путь |\n"
            "| **Подделка** | loc-archive | архив | актив: дело | время | разоблачение | нет |\n"
            "\n## Найдено\n\n- Жила (loc-skit): найдена\n",
            encoding="utf-8")
        self.assertEqual(len(brief.clue_sections(self.mod)), 2)
        rows = brief.clue_sections(self.mod, loc="забой")
        self.assertEqual(len(rows), 1)
        self.assertIn("Жила", rows[0]["title"])
        self.assertEqual(rows[0]["fields"]["Локация"], "loc-skit")

    def test_hero_sheet_is_searched_next_to_module(self):
        camp = Path(self.tmp.name) / "camp"
        mod = camp / "module"
        mod.mkdir(parents=True)
        sheet = camp / "Hero.md"
        sheet.write_text("# Герой\n\n<!-- INVENTORY:START -->\n", encoding="utf-8")
        self.assertEqual(brief._find_hero_sheet(mod, "<!-- INVENTORY:START -->"), sheet)
        self.assertIsNone(brief._find_hero_sheet(mod, "<!-- NOPE -->"))

    def test_transcript_tail(self):
        args = SimpleNamespace(mode="tail", value="3", n=3, pattern=None)
        out = brief.cmd_transcript(args, self.mod)
        self.assertEqual(out["lines"][-1], "line 10")
        self.assertEqual(len(out["lines"]), 3)

    def _tr_args(self, **kw):
        base = dict(mode="grep", value=None, n=None, pattern=".",
                    place=None, scene=None, who=None, since=None, until=None,
                    limit=20, strict=False)
        base.update(kw)
        return SimpleNamespace(**base)

    def _add_registry_npc(self):
        d = self.mod / "registry" / "npcs"
        d.mkdir(parents=True)
        (d / "npc-dagna.md").write_text(
            "---\nid: npc-dagna\nname: Дагна Камнеплечая\n"
            "aliases: [\"Дагна\", \"клан\"]\n---\n", encoding="utf-8")

    def test_transcript_grep_filters_by_meta(self):
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT_MARKED, encoding="utf-8")
        args = self._tr_args(value="иду", pattern="иду", place="loc-skit",
                            since="d10 17:00", until="d10 18:30", who="Дагна")
        out = brief.cmd_transcript(args, self.mod)
        self.assertEqual(len(out["hits"]), 1)
        self.assertEqual(out["hits"][0]["meta"]["place"], "loc-skit-yard")

    def test_transcript_grep_filters_by_time(self):
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT_MARKED, encoding="utf-8")
        args = self._tr_args(since="d10 18:30")
        out = brief.cmd_transcript(args, self.mod)
        self.assertTrue(out["hits"])
        self.assertTrue(all("иду" not in h["text"] for h in out["hits"]))

    def test_transcript_check_reports_malformed(self):
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT_MARKED, encoding="utf-8")
        args = self._tr_args(mode="check", strict=True)
        out = brief.cmd_transcript(args, self.mod)
        self.assertEqual(out["markers"], 2)
        self.assertEqual(len(out["malformed"]), 1)
        self.assertFalse(out["ok"])

    def test_transcript_who_resolves_registry_id(self):
        self._add_registry_npc()
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук, npc-dagna -->\n"
            "**Игрок:** иду к ней\n", encoding="utf-8")
        for who in ("Дагна", "npc-dagna"):
            args = self._tr_args(value="иду", pattern="иду", who=who)
            out = brief.cmd_transcript(args, self.mod)
            self.assertEqual(len(out["hits"]), 1, who)

    def test_transcript_check_warns_plain_npc_name(self):
        self._add_registry_npc()
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук, Дагна -->\n"
            "**Игрок:** иду к ней\n", encoding="utf-8")
        out = brief.cmd_transcript(self._tr_args(mode="check", strict=True),
                                   self.mod)
        self.assertTrue(out["ok"])
        self.assertEqual(out["who_warnings"][0]["id"], "npc-dagna")

    def test_transcript_check_flags_unknown_npc_id(self):
        self._add_registry_npc()
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук, npc-ghost -->\n"
            "**Игрок:** иду\n", encoding="utf-8")
        out = brief.cmd_transcript(self._tr_args(mode="check", strict=True),
                                   self.mod)
        self.assertFalse(out["ok"])
        self.assertEqual(out["unknown_who"][0]["token"], "npc-ghost")

    def test_transcript_tail_starts_at_marker(self):
        (self.mod / "TRANSCRIPT.md").write_text(TRANSCRIPT_MARKED, encoding="utf-8")
        args = self._tr_args(mode="tail", value="2", n=2)
        out = brief.cmd_transcript(args, self.mod)
        self.assertTrue(out["lines"][0].startswith("<!-- @"))

    def _add_registry_scene(self):
        (self.mod / "registry" / "places").mkdir(parents=True)
        (self.mod / "registry" / "scenes").mkdir(parents=True)
        (self.mod / "registry" / "places" / "loc-yard.md").write_text(
            "---\nid: loc-yard\nname: Двор\ntype: room\n---\n\n"
            "## Описание\nПыльный двор.\n\n## Входы\nВорота на север.\n",
            encoding="utf-8")
        (self.mod / "registry" / "scenes" / "scene-001.md").write_text(
            "---\nid: scene-001\nname: Вход\nnumber: 1\nstatus: planned\n"
            "loc: loc-yard\nclocks: [clock-crown]\n---\n\n"
            "- **Вопрос:** как войти?\n- **Улика:** Жила\n- **Ставки:** стража\n",
            encoding="utf-8")
        (self.mod / "MAP.md").write_text(
            "# MAP\n\n## Переходы\n\n| От | До | Время | Тип | Опасность | Условие | Обратно |\n"
            "|---|---|---|---|---|---|---|\n"
            "| loc-yard | loc-hall | 2м | дверь | — | — | да |\n", encoding="utf-8")
        (self.mod / "state").mkdir()
        (self.mod / "state" / "WHERE.md").write_text(
            "# WHERE\n\n## Где кто\n\n| ID | НПЦ | Место | С момента | Статус | Источник |\n"
            "|---|---|---|---|---|---|\n"
            "| npc-dagna | Дагна | loc-yard | d1 08:00 | союзник | seed |\n",
            encoding="utf-8")
        (self.mod / "state" / "ITEMS.md").write_text(
            "# ITEMS\n\n## Вещи\n\n| ID | Имя | Тип | Владелец | Место | Кол-во | Заряды | Состояние | Заметки |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            "| item-chest | Сундук | chest | none | loc-yard | 1 | | good | у стены |\n",
            encoding="utf-8")
        (self.mod / "CLUE-MAP.md").write_text(
            "# CLUE-MAP\n\n| Факт | Локация | Где лежит | Как найти | Что стоит | Что открывает | Если не найден |\n"
            "|---|---|---|---|---|---|---|\n"
            "| **Жила** | loc-yard | под скамьёй | осмотр | время | путь | второй путь |\n",
            encoding="utf-8")

    def test_scene_brief_merges_registry_data(self):
        self._add_registry_scene()
        out = brief.cmd_scene(SimpleNamespace(scene="1", loc=None, with_children=False),
                              self.mod)
        self.assertEqual(out["scene"]["id"], "scene-001")
        self.assertEqual(out["place"]["name"], "Двор")
        self.assertEqual(out["place"]["links"][0]["to"], "loc-hall")
        self.assertEqual(out["who_here"][0]["who"], "Дагна")
        self.assertEqual(out["items_here"][0]["name"], "Сундук")
        self.assertTrue(out["clues_here"][0]["in_scene"])
        self.assertIn("Корона", " ".join(out["clocks"][0]["cells"]))
        self.assertIn("Триггер", out["missing"])
        text = brief.render(out)
        self.assertIn("Переходы:", text)
        self.assertIn("Вещи на месте", text)
        self.assertIn("★ Жила", text)

    def test_place_brief_merges_links_and_room(self):
        self._add_registry_scene()
        out = brief.cmd_place(SimpleNamespace(place="Двор", with_children=False), self.mod)
        self.assertEqual(out["place"]["id"], "loc-yard")
        self.assertTrue(any(l["to"] == "loc-hall" for l in out["place"]["links"]))
        self.assertEqual(out["who_here"][0]["who"], "Дагна")
        self.assertIn("Переходы:", brief.render(out))

    def test_clue_carried_by_npc_follows_the_npc(self):
        self._add_registry_scene()
        (self.mod / "CLUE-MAP.md").write_text(
            "# CLUE-MAP\n\n"
            "| Факт | Локация | Носитель | Где лежит | Как найти |\n"
            "|---|---|---|---|---|\n"
            "| **Кровь на руках** | | npc-dagna | у дворецкого | авто: заметить |\n",
            encoding="utf-8")
        out = brief.cmd_scene(SimpleNamespace(scene="1", loc=None, with_children=False),
                              self.mod)
        row = next(c for c in out["clues_here"] if c["title"] == "Кровь на руках")
        self.assertEqual(row["matched_by"], "npc")
        self.assertEqual(row["carrier"], "npc-dagna")

        picked = brief.cmd_clue(SimpleNamespace(loc=None, npc="npc-dagna", query=None),
                                self.mod)
        self.assertEqual(len(picked["items"]), 1)
        other = brief.cmd_clue(SimpleNamespace(loc=None, npc="npc-nobody", query=None),
                               self.mod)
        self.assertEqual(other["items"], [])

    def test_validate_clue_needs_exactly_one_anchor(self):
        self._add_registry_scene()
        (self.mod / "CLUE-MAP.md").write_text(
            "# CLUE-MAP\n\n"
            "| Факт | Локация | Носитель | Где лежит |\n"
            "|---|---|---|---|\n"
            "| Ни там, ни там | | | нигде |\n"
            "| И там, и там | loc-yard | npc-dagna | везде |\n",
            encoding="utf-8")
        out = brief.cmd_validate(SimpleNamespace(), self.mod)
        blob = " ".join(out["warnings"])
        self.assertIn("set either", blob)
        self.assertIn("mutually exclusive", blob)

    def test_scene_brief_reads_clocks_from_registry(self):
        self._add_registry_scene()
        (self.mod / "registry" / "clocks").mkdir()
        (self.mod / "registry" / "clocks" / "clock-crown.md").write_text(
            "---\nid: clock-crown\nkind: clock\nname: Корона\n"
            "value: 2\nmax: 6\nstatus: active\nlast_tick: день 2, слушание\n---\n\n"
            "## Когда заполнен\nСлушание назначено.\n\n"
            "## Шаги\n\n"
            "| Шаг | Событие шага | Триггер | Источник |\n"
            "|---|---|---|---|\n"
            "| 3 | Слушание назначено | день 3 | PLAN |\n", encoding="utf-8")
        out = brief.cmd_scene(SimpleNamespace(scene="1", loc=None, with_children=False),
                              self.mod)
        cells = out["clocks"][0]["cells"]
        self.assertEqual(cells[0], "Корона")
        self.assertEqual(cells[1], "2 / 6")
        self.assertIn("Слушание назначено", cells[2])
        self.assertIn("день 2", cells[3])

    def test_clue_loc_includes_present_carriers(self):
        self._add_registry_scene()
        (self.mod / "CLUE-MAP.md").write_text(
            "# CLUE-MAP\n\n"
            "| Факт | Локация | Носитель | Где лежит |\n"
            "|---|---|---|---|\n"
            "| Значок | loc-yard | | в золе |\n"
            "| Кровь | | npc-dagna | на руках |\n", encoding="utf-8")
        out = brief.cmd_clue(SimpleNamespace(loc="Двор", npc=None, query=None,
                                            with_children=False), self.mod)
        by_title = {c["title"]: c for c in out["items"]}
        self.assertIn("Значок", by_title)
        self.assertIn("Кровь", by_title)
        self.assertEqual(by_title["Кровь"]["matched_by"], "npc")
        self.assertEqual(out["who_here"][0]["who"], "Дагна")
        text = brief.render(out)
        self.assertIn("Здесь: Дагна", text)
        self.assertIn("при НПЦ 1", text)

    def test_transcript_last_returns_open_player_request(self):
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук -->\n"
            "**Игрок:** иду к Дагне\n"
            "**DM:** она кивает\n"
            "<!-- @ d10 18:10 | loc-skit-yard | scene 1 | Геук -->\n"
            "**Игрок:** спрашиваю про крепь\n", encoding="utf-8")
        out = brief.cmd_transcript(SimpleNamespace(mode="last"), self.mod)
        self.assertTrue(out["open"])
        self.assertIn("1", out["marker"]["scene"])
        self.assertIn("спрашиваю", out["player"][0])
        self.assertEqual(out["reply"], [])
        text = brief.render(out)
        self.assertIn("Последняя заявка", text)
        self.assertIn("обмен не закрыт", text)

    def test_transcript_last_after_reply_is_closed(self):
        (self.mod / "TRANSCRIPT.md").write_text(
            "# TRANSCRIPT\n"
            "<!-- @ d10 18:00 | loc-skit-yard | scene 1 | Геук -->\n"
            "**Игрок:** иду к Дагне\n"
            "**DM:** она кивает\n", encoding="utf-8")
        out = brief.cmd_transcript(SimpleNamespace(mode="last"), self.mod)
        self.assertFalse(out["open"])
        self.assertTrue(out["reply"])

    def test_name_flag_reaches_scene_and_npc_brief(self):
        self._add_registry_scene()
        (self.mod / "registry" / "npcs").mkdir()
        (self.mod / "registry" / "npcs" / "npc-dagna.md").write_text(
            "---\nid: npc-dagna\nkind: npc\nname: Дагна\n"
            "name_known: false\n---\n\n## Хочет\nвернуть жилу\n",
            encoding="utf-8")
        out = brief.cmd_scene(SimpleNamespace(scene="1", loc=None,
                                             with_children=False), self.mod)
        self.assertFalse(out["who_here"][0]["name_known"])
        self.assertIn("[имя скрыто]", brief.render(out))
        npc = brief.cmd_npc(SimpleNamespace(npc="Дагна"), self.mod)
        self.assertFalse(npc["name_known"])
        self.assertIn("нельзя", brief.render(npc))

    def test_brief_facts_filters_sections(self):
        (self.mod / "PLAYER-BRIEF.md").write_text(
            "# BRIEF\n\n## Места\nИзвестен Скит и старый забой.\n\n"
            "## Люди\nДагна — инженер клана.\n", encoding="utf-8")
        out = brief.cmd_brief_facts(SimpleNamespace(loc="Скит", npc=None,
                                                    query=None), self.mod)
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["title"], "Места")
        out = brief.cmd_brief_facts(SimpleNamespace(loc=None, npc="Дагна",
                                                    query=None), self.mod)
        self.assertEqual(out["items"][0]["title"], "Люди")
        out = brief.cmd_brief_facts(SimpleNamespace(loc=None, npc=None,
                                                    query=None), self.mod)
        self.assertEqual(len(out["items"]), 2)
        self.assertIn("## Места", brief.render(out))

    def test_validate_flags_pc_knowledge(self):
        out = brief.cmd_validate(SimpleNamespace(), self.mod)
        self.assertTrue(out["ok"])
        self.assertTrue(any("PC-facing" in w for w in out["warnings"]))
        self.assertEqual(out["info"]["state_rows"], 2)


if __name__ == "__main__":
    unittest.main()
