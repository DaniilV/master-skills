import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class MoraleDocsTest(unittest.TestCase):
    def test_npc_template_has_structured_morale(self):
        text = read("templates/npc-mechanics.md")
        for field in ("Мораль", "Триггер морали", "Проверка или порог", "Провал морали"):
            self.assertIn(field, text)
        self.assertNotIn("Значение морали", text)

    def test_build_npc_requires_trigger_and_failure(self):
        text = read("build/npc.md")
        self.assertIn("триггер", text.lower())
        self.assertIn("провал", text.lower())
        self.assertIn("не выдумывать", text.lower())

    def test_combat_uses_morale_fields(self):
        text = read("run/combat.md")
        self.assertIn("карточке НПЦ", text)
        self.assertIn("threshold", text)
        self.assertIn("check", text)
        self.assertIn("none", text)

    def test_system_hooks_are_explicit(self):
        hooks = {
            "systems/dnd5e/system.md": "No morale stat = no automatic retreat",
            "systems/cwn/system.md": "2d6 vs Morale",
            "systems/brp/system.md": "No core morale",
            "systems/pf2e/system.md": "No core morale",
        }
        for rel, expected in hooks.items():
            with self.subTest(system=rel):
                path = ROOT / rel
                if not path.exists():
                    self.skipTest(f"{rel} is not part of this checkout")
                self.assertIn(expected, path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
