import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class SessionZeroDocsTest(unittest.TestCase):
    def test_template_is_delta_only(self):
        text = read("templates/session-zero.md")
        self.assertIn("только отличия от системы", text)
        self.assertIn("Пустая таблица — норма", text)
        self.assertIn("| Правило | Системный дефолт | У нас | Почему |", text)

    def test_build_module_does_not_duplicate_system_rules(self):
        text = read("build/module.md")
        self.assertIn("только отличия от системы", text)
        self.assertIn("пустая таблица — норма", text.lower())

    def test_start_allows_empty_house_rules(self):
        text = read("run/start.md")
        self.assertIn("пустая таблица — норма", text.lower())

    def test_table_contract_points_to_session_zero(self):
        text = read("table-contract.md")
        self.assertIn("Домашние правила — только отличия от системы", text)
        self.assertIn("SESSION-ZERO.md", text)


if __name__ == "__main__":
    unittest.main()
