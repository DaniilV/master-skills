# -*- coding: utf-8 -*-
"""Tests for scripts/lint_build.py — cross-file checks for a draft module."""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import lint_build  # noqa: E402


class LintBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = pathlib.Path(self.tmp.name) / "module"
        self.mod.mkdir()
        (self.mod / "state").mkdir()
        (self.mod / "registry" / "npcs").mkdir(parents=True)
        (self.mod / "registry" / "places").mkdir(parents=True)
        (self.mod / "registry" / "scenes").mkdir(parents=True)
        (self.mod / "registry" / "clocks").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = self.mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_bare_numeric_item_id_is_an_error(self):
        self.write("state/ITEMS.md",
                   "## Вещи\n\n"
                   "| ID | Имя | Тип | Владелец | Место | Кол-во | Заряды | Состояние | Заметки |\n"
                   "|---|---|---|---|---|---|---|---|---|\n"
                   "| item-0001 | Топор | misc | pc | carried | 1 | | good | |\n")
        rep = lint_build.Report()
        lint_build.check_item_ids(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("bare numeric", rep.errors[0])

    def test_final_doors_require_condition_and_price(self):
        self.write("DM-BIBLE.md",
                   "## Финальные двери\n\n"
                   "| Дверь | Кто | Условие | Цена | Последствие |\n"
                   "|---|---|---|---|---|\n"
                   "| Стража | Вельт |  | 5 ср | патруль |\n")
        rep = lint_build.Report()
        lint_build.check_final_doors(self.mod, rep)
        self.assertTrue(any("Условие" in e for e in rep.errors), rep.errors)

    def test_npc_item_conflict_is_reported(self):
        self.write("state/ITEMS.md",
                   "## Вещи\n\n"
                   "| ID | Имя | Тип | Владелец | Место | Кол-во | Заряды | Состояние | Заметки |\n"
                   "|---|---|---|---|---|---|---|---|---|\n"
                   "| token-001 | Солдатский жетон | trinket | npc-rolf | carried | 1 | | good | |\n")
        self.write("registry/npcs/npc-rolf.md",
                   "---\nid: npc-rolf\nkind: npc\nname: Рольф\n---\n\n"
                   "## Не отдаст\nОружие и жетон.\n\n"
                   "## Цена\nЕда, деньги, жетон.\n")
        rep = lint_build.Report()
        lint_build.check_item_status_conflicts(self.mod, rep)
        self.assertTrue(any("жетон" in w for w in rep.warnings), rep.warnings)

    def test_clue_second_path_must_be_in_knowledge(self):
        self.write("registry/npcs/npc-tobin.md",
                   "---\nid: npc-tobin\nkind: npc\nname: Тобин\n---\n")
        self.write("registry/npcs/npc-helga.md",
                   "---\nid: npc-helga\nkind: npc\nname: Хельга\n---\n")
        self.write("CLUE-MAP.md",
                   "| Факт | Локация | Носитель | Где лежит | Как найти | Что стоит | Что открывает | Если не найден |\n"
                   "|---|---|---|---|---|---|---|---|\n"
                   "| Признание Тобина | | npc-tobin | у парома | спросить Хельгу | время | верёвка | нет |\n")
        self.write("KNOWLEDGE.md",
                   "| Факт | Тип | Кто из НПЦ знает | Откуда | С какого момента | Можно ли говорить | Триггер |\n"
                   "|---|---|---|---|---|---|---|\n"
                   "| Верёвку забрали | факт | npc-tobin | видел | с d0 | да | вопрос о верёвке |\n")
        rep = lint_build.Report()
        lint_build.check_clue_sources(self.mod, rep)
        self.assertTrue(any("npc-helga" in w for w in rep.warnings), rep.warnings)

    def test_clock_source_must_be_the_event_location(self):
        self.write("registry/places/loc-ford.md",
                   "---\nid: loc-ford\nkind: place\nname: Брод\n---\n")
        self.write("registry/places/loc-gates.md",
                   "---\nid: loc-gates\nkind: place\nname: Ворота\n---\n")
        self.write("registry/scenes/scene-003.md",
                   "---\nid: scene-003\nkind: scene\nname: Брод\nnumber: 3\nloc: loc-ford\n---\n")
        self.write("registry/scenes/scene-004.md",
                   "---\nid: scene-004\nkind: scene\nname: Ворота\nnumber: 4\nloc: loc-gates\n---\n")
        self.write("registry/clocks/clock-deserters.md",
                   "---\nid: clock-deserters\nkind: clock\nname: Дезертиры\n---\n\n"
                   "## Шаги\n\n"
                   "| Шаг | Событие шага | Триггер | Источник |\n"
                   "|---|---|---|---|\n"
                   "| 1 | Засада у брода | шум | сцена 4 |\n")
        rep = lint_build.Report()
        lint_build.check_clock_sources(self.mod, rep)
        self.assertTrue(any("clock-deserters" in w for w in rep.warnings), rep.warnings)

    def test_morale_threshold_and_d20_are_a_warning(self):
        self.write("SESSION-ZERO.md",
                   "| Правило | Системный дефолт | У нас | Почему |\n"
                   "|---|---|---|---|\n"
                   "| Мораль | опция | d20 + мод против DC 10 | люди |\n")
        self.write("registry/npcs/npc-rolf.md",
                   "---\nid: npc-rolf\nkind: npc\nname: Рольф\n---\n\n"
                   "## Статблок\n```yaml statblock\nmorale:\n  type: threshold\n```\n")
        rep = lint_build.Report()
        lint_build.check_morale(self.mod, rep)
        self.assertTrue(any("one morale mechanic" in w for w in rep.warnings), rep.warnings)

    def test_hardcoded_hp_is_a_warning(self):
        self.write("DM-BIBLE.md",
                   "**Уровень 2.** HP +1d12+4 (или 10), Безрассудная атака.\n")
        rep = lint_build.Report()
        lint_build.check_hp_formula(self.mod, rep)
        self.assertTrue(any("advancement" in w for w in rep.warnings), rep.warnings)

    def test_calendar_trigger_is_a_warning(self):
        self.write("PLAN.md",
                   "## Ходы фракций\n\n"
                   "| Фракция | Ход | Триггер | Статус |\n"
                   "|---|---|---|---|\n"
                   "| Зима | Лёд | день 1 | не сработало |\n")
        rep = lint_build.Report()
        lint_build.check_calendar_triggers(self.mod, rep)
        self.assertTrue(any("calendar trigger" in w for w in rep.warnings), rep.warnings)

    def test_document_without_item_is_a_warning(self):
        self.write("HANDOUTS.md", "## 1. Записка Хельги Корену\n\ntext\n")
        self.write("state/ITEMS.md",
                   "## Вещи\n\n"
                   "| ID | Имя | Тип | Владелец | Место | Кол-во | Заряды | Состояние | Заметки |\n"
                   "|---|---|---|---|---|---|---|---|---|\n"
                   "| rope-001 | Верёвка | misc | pc | carried | 1 | | good | |\n")
        rep = lint_build.Report()
        lint_build.check_document_items(self.mod, rep)
        self.assertTrue(any("Записка" in w for w in rep.warnings), rep.warnings)

    def test_missing_npc_with_where_is_a_warning(self):
        self.write("registry/npcs/npc-koren.md",
                   "---\nid: npc-koren\nkind: npc\nname: Корен\nstatus: missing\n---\n")
        self.write("state/WHERE.md",
                   "## Где кто\n\n"
                   "| ID | НПЦ | Место | С момента | Статус | Источник |\n"
                   "|---|---|---|---|---|---|\n"
                   "| npc-koren | Корен | loc-city | d0 10:00 | не пишет | старт |\n")
        self.write("registry/places/loc-city.md",
                   "---\nid: loc-city\nkind: place\nname: Город\n---\n")
        rep = lint_build.Report()
        lint_build.check_offstage(self.mod, rep)
        self.assertTrue(any("npc-koren" in w for w in rep.warnings), rep.warnings)

    def test_saga_stub_is_an_error(self):
        self.write("SAGA.md", "# SAGA\n\n## Долги\n\n- Пока нет.\n")
        rep = lint_build.Report()
        lint_build.check_saga_stubs(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)

    def test_visible_item_show_trigger_is_a_warning(self):
        self.write("Munzir.md",
                   "<!-- INVENTORY:START -->\n"
                   "| Предмет | Кол-во | Заряды | Где | Примечание |\n"
                   "|---|---|---|---|---|\n"
                   "| Медный обруч племени | 1 | — | надето | на правом запястье |\n"
                   "<!-- INVENTORY:END -->\n")
        self.write("KNOWLEDGE.md",
                   "| Факт | Тип | Кто из НПЦ знает | Откуда | С какого момента | Можно ли говорить | Триггер |\n"
                   "|---|---|---|---|---|---|---|\n"
                   "| Слух о горце | факт | npc-darn | память | с d0 | да | покажи обруч |\n")
        rep = lint_build.Report()
        lint_build.check_visible_item_trigger(self.mod, rep)
        self.assertTrue(any("обруч" in w for w in rep.warnings), rep.warnings)


if __name__ == "__main__":
    unittest.main()
