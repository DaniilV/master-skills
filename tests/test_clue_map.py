import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class ClueMapDocsTest(unittest.TestCase):
    def test_template_has_location_auto_and_consequence(self):
        text = read("templates/clue-map.md")
        for field in ("Локация", "Как найти", "авто:", "актив:", "Если не найден"):
            self.assertIn(field, text)
        self.assertNotIn("Гейт?", text)
        self.assertNotIn("## Гейты", text)

    def test_build_mystery_uses_new_schema(self):
        text = read("build/mystery.md")
        self.assertIn("Локация", text)
        self.assertIn("авто", text)
        self.assertIn("Если не найден", text)
        self.assertNotIn("улики-гейты", text.lower())

    def test_scene_scans_all_clues(self):
        text = read("run/scene.md")
        self.assertIn("## Улики", text)
        self.assertIn("auto_detection", text)
        self.assertNotIn("Улики-гейты", text)

    def test_mystery_and_state_files_have_no_gate_flag(self):
        self.assertNotIn("улика-гейт", read("run/mystery.md").lower())
        self.assertNotIn("улика-гейт", read("ref/state-files.md").lower())


if __name__ == "__main__":
    unittest.main()
