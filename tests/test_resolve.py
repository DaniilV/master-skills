import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "systems" / "dnd5e"))

import resolve  # noqa: E402

SHEET = """# МУНЗИР

**Здоровье:** 27 / 27 · **Защита (AC):** 14 · **Инициатива:** +2
**Класс:** варвар 2

| Характеристика | Значение | Модификатор | Спасбросок |
|---|---|---|---|
| **Сила (STR)** | 17 | +3 | +5 |
| **Ловкость (DEX)** | 14 | +2 | +2 |
| **Телосложение (CON)** | 15 | +2 | +4 |

## Атаки

| Оружие | Бонус | Урон | Примечание |
|---|---|---|---|
| **Отцовский топор** (greataxe) | +5 | 1d12+3 рубящий | двуручное; в ярости +2 к урону |
| **Метательное копьё** (javelin) | +5 | 1d6+3 колющий | метательное 30/120 фт |
"""

STATBLOCK = """```yaml statblock
system: dnd5e 2014
ac: 13
hp_max: 11
dex_mod: 2
attacks:
  - name: "Укус"
    bonus: 4
    damage: "2d4+2"
    notes: "DC 11 STR"
skills:
  perception: 3
  stealth: 4
morale:
  type: threshold
  trigger: "4 HP"
  check: ""
  failure: "отход"
```"""


class ParsingTest(unittest.TestCase):
    def test_read_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "Hero.md"
            path.write_text(SHEET, encoding="utf-8")
            sheet = resolve.read_sheet(path)
        self.assertEqual(sheet["name"], "Мунзир")
        self.assertEqual((sheet["dex"], sheet["con"]), (2, 2))
        self.assertEqual((sheet["hp"], sheet["hp_max"], sheet["ac"]), (27, 27, 14))
        self.assertEqual(sheet["level"], 2)
        self.assertEqual(sheet["attacks"][0]["damage"], "1d12+3")
        self.assertEqual(sheet["attacks"][1]["name"], "Метательное копьё")

    def test_statblock(self):
        sb = resolve.parse_statblock(STATBLOCK)
        self.assertEqual((sb["ac"], sb["hp_max"], sb["dex_mod"]), (13, 11, 2))
        self.assertEqual(sb["skills"]["perception"], 3)
        self.assertEqual(sb["morale"]["type"], "threshold")
        self.assertEqual(sb["attacks"][0]["bonus"], 4)

    def test_sidekick_starts_at_the_sheet_hp(self):
        # A wounded companion must not enter the next fight at full HP.
        class Card:
            meta = {"sheet": "Tobr.md"}

        with tempfile.TemporaryDirectory() as d:
            campaign = pathlib.Path(d) / "Mimiiru"
            module = campaign / "4-cold-sun"
            module.mkdir(parents=True)
            (campaign / "Tobr.md").write_text(
                "# ТОБР\n\n**Уровень:** 5 · **HP:** 29/34 · **AC:** 17\n",
                encoding="utf-8")
            hp, hp_max = resolve._sidekick_hp(Card(), {"hp_max": 34}, module)
        self.assertEqual((hp, hp_max), (29, 34))

    def test_npc_without_sheet_uses_the_statblock(self):
        class Card:
            meta = {}

        with tempfile.TemporaryDirectory() as d:
            hp, hp_max = resolve._sidekick_hp(Card(), {"hp_max": 11},
                                              pathlib.Path(d))
        self.assertEqual((hp, hp_max), (11, 11))

    def test_range_and_rage_math(self):
        self.assertEqual(resolve._range("метательное 30/120 фт"), (30, 120))
        self.assertIsNone(resolve._range("двуручное"))
        self.assertEqual(resolve._add_flat("1d12+3", 2), "1d12+5")
        self.assertEqual(resolve._add_flat("1d6+3", 2), "1d6+5")


if __name__ == "__main__":
    unittest.main()
