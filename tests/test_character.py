import os
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHARACTER = ROOT / "systems" / "dnd5e" / "character.py"


def run_character(*args):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, str(CHARACTER), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


class CharacterHpBonusTest(unittest.TestCase):
    def test_levelup_average_includes_hp_bonus(self):
        out = run_character(
            "levelup", "--class", "barbarian", "--from", "1",
            "--con-mod", "2", "--hp-bonus", "2",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("HP gained (avg): 11", out.stdout)

    def test_levelup_roll_includes_hp_bonus(self):
        out = run_character(
            "levelup", "--class", "barbarian", "--from", "1",
            "--hp-roll", "8", "--con-mod", "2", "--hp-bonus", "2",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("HP gained: d12(8) + CON(+2) + bonus(+2) = 12", out.stdout)

    def test_calc_level_one_includes_hp_bonus(self):
        out = run_character(
            "calc", "--class", "barbarian", "--level", "1",
            "STR=17", "DEX=14", "CON=15", "INT=13", "WIS=13", "CHA=13",
            "--hp-bonus", "2",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("HP (level 1): 16", out.stdout)


if __name__ == "__main__":
    unittest.main()
