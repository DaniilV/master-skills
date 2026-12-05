import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class ConditionsDocsTest(unittest.TestCase):
    def test_character_sheet_has_conditions_table(self):
        text = read("templates/character-sheet.md")
        self.assertIn("## Conditions", text)
        self.assertIn("| Condition | Value | Source | Until / trigger |", text)
        self.assertIn("канон", text)

    def test_generic_procedures_point_to_conditions(self):
        for rel in ("run/character.md", "run/continuity.md", "run/combat.md", "run/module-end.md"):
            self.assertIn("Conditions", read(rel), rel)

    def test_conditions_are_not_duplicated_in_state(self):
        text = read("templates/state.md")
        self.assertNotIn("## Conditions", text)


if __name__ == "__main__":
    unittest.main()
