# -*- coding: utf-8 -*-
"""Tests for scripts/lint_run.py content checks."""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import lint_run  # noqa: E402


class LintRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = pathlib.Path(self.tmp.name) / "module"
        self.mod.mkdir()
        (self.mod / "state").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = self.mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_intents_warn_when_reply_given_but_nothing_resolved(self):
        self.write("state/INTENTS.md",
                   "**Заявка:** d3 20:00 | loc-ford | scene 3\n"
                   "**Игрок:** иду к парому\n\n"
                   "| # | Действие | Тип | Проверка | Статус |\n"
                   "|---|---|---|---|---|\n"
                   "| 1 | Идти к парому | важное | — | ждёт |\n")
        self.write("TRANSCRIPT.md",
                   "<!-- @ d3 20:00 | loc-ford | scene 3 | Мунзир -->\n"
                   "**Игрок:** иду к парому\n"
                   "**ДМ:** паром скрипит.\n")
        rep = lint_run.Report()
        lint_run.check_intents(self.mod, rep)
        self.assertEqual(rep.errors, [])
        self.assertTrue(any("no action is marked" in w for w in rep.warnings), rep.warnings)

    def test_intents_accepts_closed_actions(self):
        self.write("state/INTENTS.md",
                   "**Заявка:** d3 20:00 | loc-ford | scene 3\n"
                   "**Игрок:** иду к парому\n\n"
                   "| # | Действие | Тип | Проверка | Статус |\n"
                   "|---|---|---|---|---|\n"
                   "| 1 | Идти к парому | важное | — | разрешено |\n")
        self.write("TRANSCRIPT.md",
                   "<!-- @ d3 20:00 | loc-ford | scene 3 | Мунзир -->\n"
                   "**Игрок:** иду к парому\n"
                   "**ДМ:** паром скрипит.\n")
        rep = lint_run.Report()
        lint_run.check_intents(self.mod, rep)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.warnings, [])

    def test_registry_clocks_skip_legacy_state_check(self):
        (self.mod / "registry" / "clocks").mkdir(parents=True)
        self.write("STATE.md",
                   "# STATE\n\n## Часы\n\n"
                   "| Часы | Значение | Следующий шаг | Последний тик |\n"
                   "|---|---|---|---|\n"
                   "| Зима | 1 / 4 | лёд | день 0 |\n")
        self.write("PLAN.md",
                   "## Ходы фракций\n\n| Фракция | Ход | Триггер | Статус |\n"
                   "|---|---|---|---|\n| Зима | шаг | день 1 | сработало |\n")
        rep = lint_run.Report()
        lint_run.check_state_clocks(self.mod, rep)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.warnings, [])

    def test_open_roll_must_be_visible_in_transcript(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 2 | Герой | Атака | 13 | 18 | +5 | 23 | попадание | открытый |\n"
            "| 2 | 2 | Герой | Атака | 13 | 10 | +5 | 15 | промах | открытый |\n"))
        self.write("TRANSCRIPT.md",
                   "**ДМ:** Открытый бросок — Атака: d20 18 + 5 = 23 против AC 13 — попадание.\n")
        rep = lint_run.Report()
        lint_run.check_rolls_delivered(self.mod, "Герой", rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("#2", rep.errors[0])

    def test_hidden_block_does_not_count_as_delivery(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 2 | Герой | Атака | 13 | 18 | +5 | 23 | попадание | открытый |\n"))
        self.write("TRANSCRIPT.md",
                   "[hidden]\nd20 18 + 5 = 23\n[/hidden]\n")
        rep = lint_run.Report()
        lint_run.check_rolls_delivered(self.mod, "Герой", rep)
        self.assertEqual(len(rep.errors), 1)

    def test_hidden_roll_must_be_logged_in_hidden_block(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 1 | Волк | Укус | 14 | 16 | +4 | 20 | попадание | скрытый |\n"))
        self.write("TRANSCRIPT.md", "**ДМ:** волк кусает.\n")
        rep = lint_run.Report()
        lint_run.check_hidden_rolls_logged(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("hidden roll", rep.errors[0])

    def test_hidden_roll_in_block_is_accepted(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 1 | Волк | Укус | 14 | 16 | +4 | 20 | попадание | скрытый |\n"))
        self.write("TRANSCRIPT.md",
                   "**ДМ:** волк кусает.\n\n[hidden]\nВолк — Укус: d20 16 + 4 = 20\n[/hidden]\n")
        rep = lint_run.Report()
        lint_run.check_hidden_rolls_logged(self.mod, rep)
        self.assertEqual(rep.errors, [])

    def test_open_roll_does_not_need_hidden_block(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 1 | Герой | Атака | 13 | 18 | +5 | 23 | попадание | открытый |\n"))
        self.write("TRANSCRIPT.md", "**ДМ:** d20 18 + 5 = 23 — попадание.\n")
        rep = lint_run.Report()
        lint_run.check_hidden_rolls_logged(self.mod, rep)
        self.assertEqual(rep.errors, [])

    def test_last_player_line_and_chronicle(self):
        self.write("TRANSCRIPT.md", "**ДМ:** текст\n\n**Игрок:** иду\n")
        self.write("CHRONICLE.md", "Пока пусто: прогон не начат.\n")
        rep = lint_run.Report()
        lint_run.check_last_line(self.mod, rep)
        lint_run.check_chronicle(self.mod, rep)
        self.assertEqual(len(rep.errors), 2)

    def test_chronology_and_warnings(self):
        self.write("state/LEDGER.md", (
            "| # | Когда | Сцена | Что | Кол-во | Откуда | Куда | Остаток | Причина |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | d3 16:15 | s | item | +1 | none | pc | 1 | late |\n"
            "| 2 | d3 07:00 | s | item | +1 | none | pc | 1 | early |\n"))
        self.write("state/MOVES.md",
                   "- d3 06:15 — npc-a: loc-a → loc-b (x)\n"
                   "- d2 11:00 — npc-b: loc-a → loc-b (x)\n")
        self.write("STATE.md", (
            "## Недавние события\n\n" +
            "\n".join(f"- событие {i}" for i in range(8)) + "\n"))
        self.write("PLAN.md", (
            "## Ходы фракций\n\n"
            "| Фракция | Ход | Триггер | Статус |\n"
            "|---|---|---|---|\n"
            "| Зима | Лёд | день 1 | не сработало |\n"))
        self.write("KNOWLEDGE.md", (
            "| Факт | Тип | Кто из НПЦ знает | Откуда | С момента | Можно ли говорить | Триггер |\n"
            "|---|---|---|---|---|---|---|\n"
            "| Факт | факт | npc-a | видел | d1 | да |  |\n"))
        rep = lint_run.Report()
        lint_run.check_ledger(self.mod, rep)
        lint_run.check_moves(self.mod, rep)
        lint_run.check_recent_events(self.mod, rep)
        lint_run.check_plan(self.mod, rep)
        lint_run.check_knowledge(self.mod, rep)
        self.assertEqual(len(rep.errors), 2)
        self.assertEqual(len(rep.warnings), 3)

    def test_advantage_mode_counts_as_delivered(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 3 | Герой | Атлетика: брод | 13 | 10/20 (преим.) | +5 | 25 | успех | открытый |\n"))
        self.write("TRANSCRIPT.md",
                   "**Атлетика:** d20 10/20 (преим.) + 5 = 25 против DC 13 — успех.\n")
        rep = lint_run.Report()
        lint_run.check_rolls_delivered(self.mod, "Герой", rep)
        self.assertEqual(rep.errors, [])

    def test_hero_fallback_from_sheet_heading(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 1 | Мунзир | Атака | 13 | 18 | +5 | 23 | попадание | открытый |\n"))
        self.write("TRANSCRIPT.md", "**ДМ:** d20 18 + 5 = 23.\n")
        self.write("Hero.md", "# МУНЗИР\n")
        rep = lint_run.Report()
        lint_run.check_rolls_delivered(self.mod, "Munzir", rep)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.warnings, [])

    def test_hero_detection_ignores_parent_docs(self):
        (self.mod.parent / "PROCEDURE.md").write_text(
            "# PROCEDURE — прогон модуля\n", encoding="utf-8")
        self.assertEqual(lint_run._hero_from_sheet(self.mod), "")
        self.write("Munzir.md", "# МУНЗИР\n")
        self.assertEqual(lint_run._hero_from_sheet(self.mod), "МУНЗИР")

    def test_start_placeholders_and_hidden_balance(self):
        self.write("CLUE-MAP.md", "## Найдено\n\n- Пока ничего.\n")
        self.write("STATE.md", "| Кто | Задание |\n|---|---|\n| — | пока поручений нет |\n")
        self.write("TRANSCRIPT.md", "[hidden]\nбросок\n**ДМ:** текст\n")
        rep = lint_run.Report()
        lint_run.check_start_placeholders(self.mod, rep)
        lint_run.check_hidden_blocks(self.mod, rep)
        self.assertEqual(len(rep.errors), 3)
        self.assertTrue(any("[hidden]" in e for e in rep.errors))

    def test_scene_regression_and_time_gap(self):
        self.write("TRANSCRIPT.md",
                   "<!-- @ d1 21:00 | loc-a | scene 4 | Герой -->\n"
                   "текст\n"
                   "<!-- @ d2 17:00 | loc-a | scene 3 | Герой -->\n")
        rep = lint_run.Report()
        lint_run.check_scene_order(self.mod, rep)
        lint_run.check_marker_gaps(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertTrue(any("20 h" in w for w in rep.warnings))

    def test_roll_refs_missing_range_and_wrong_number(self):
        self.write("ROLLS.md", (
            "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            "| 1 | 2 | Герой | Выживание: следы | 10 | 2 | +3 | 5 | провал | открытый |\n"
            "| 2 | 2 | Герой | Запугивание: волки | 13 | 20 | +1 | 21 | успех | скрытый |\n"
            "| 3 | 4 | Герой | Атака | 13 | 14 | +5 | 19 | попадание | открытый |\n"))
        self.write("TRANSCRIPT.md",
                   "Запугивание: d20 20 + 1 = 21. ROLLS #1.\n"
                   "Атака и урон. ROLLS #3–3.\n"
                   "Ещё. ROLLS #9.\n")
        rep = lint_run.Report()
        lint_run.check_roll_refs(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("#9", rep.errors[0])
        self.assertEqual(len(rep.warnings), 1)
        self.assertIn("#1", rep.warnings[0])

    def test_state_clocks_against_plan(self):
        self.write("STATE.md", (
            "## Часы\n\n"
            "| Часы | Значение | Следующий шаг | Последний тик |\n"
            "|---|---|---|---|\n"
            "| **Дезертиры** | 1 / 3 | цена | d2 |\n"
            "| **Зима** | 4 / 4 | — | d3 |\n"))
        self.write("PLAN.md", (
            "## Ходы\n\n"
            "| Фракция | Ход | Триггер | Статус |\n"
            "|---|---|---|---|\n"
            "| Дезертиры | пошлина | брод | сработало |\n"
            "| Дезертиры | уход | сделка | сработало |\n"
            "| Дезертиры | засада | шум | не сработало |\n"
            "| Зима | лёд | день 1 | сработало |\n"
            "| Зима | снег | день 2 | не сработало |\n"))
        rep = lint_run.Report()
        lint_run.check_state_clocks(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("Дезертиры", rep.errors[0])
        self.assertEqual(len(rep.warnings), 1)
        self.assertIn("Зима", rep.warnings[0])

    def test_clock_at_first_tick_is_not_flagged(self):
        self.write("STATE.md", (
            "## Часы\n\n"
            "| Часы | Значение | Следующий шаг | Последний тик |\n"
            "|---|---|---|---|\n"
            "| **Зима** | 1 / 4 | лёд | старт |\n"))
        self.write("PLAN.md", (
            "## Ходы\n\n"
            "| Фракция | Ход | Триггер | Статус |\n"
            "|---|---|---|---|\n"
            "| Зима | лёд | день 1 | не сработало |\n"))
        rep = lint_run.Report()
        lint_run.check_state_clocks(self.mod, rep)
        self.assertEqual(rep.errors, [])
        self.assertEqual(rep.warnings, [])

    def test_lone_cr_detected(self):
        path = self.mod / "SHEET.md"
        path.write_bytes(b"line one\rline two\r\n")
        rep = lint_run.Report()
        lint_run.check_newlines(self.mod, rep)
        self.assertEqual(len(rep.errors), 1)
        self.assertIn("lone CR", rep.errors[0])

    def test_state_daypart(self):
        self.write("STATE.md",
                   "**Time:** d3 17:30\n**Date:** поздняя осень, день 3, ночь\n")
        rep = lint_run.Report()
        lint_run.check_state_daypart(self.mod, rep)
        self.assertEqual(len(rep.warnings), 1)
        self.assertIn("ночь", rep.warnings[0])


if __name__ == "__main__":
    unittest.main()
