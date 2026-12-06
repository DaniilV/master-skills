import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class BookkeepingDocsTest(unittest.TestCase):
    def test_continuity_has_bookkeeping_check(self):
        text = read("run/continuity.md")
        for needle in ("Книжная проверка", "один факт — один владелец", "сработало", "без дублей", "Деньги", "CHRONICLE"):
            self.assertIn(needle, text)

    def test_state_files_schema_has_bookkeeping_rule(self):
        text = read("ref/state-files.md")
        self.assertIn("Книжная проверка", text)
        self.assertIn("сработало", text)
        self.assertIn("старт − траты + лут + выплаты", text)


if __name__ == "__main__":
    unittest.main()
