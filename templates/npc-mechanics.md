### Mechanics

> Если морали нет — `Мораль: none`, остальные поля морали `—`; проверку не выдумывать.

- **Система:** <system> <version>
- **Роль:** minion / standard / elite / boss
- **Защита:** <Defense / Parry / ... — по системе>
- **Здоровье:** <Health / wounds / stress — по системе>
- **Атаки / способности:**
- **Спасброски / сопротивление:**
- **Навыки / восприятие:**
- **Сложность / умения:**
- **Мораль:** <none / threshold / check / score / custom>
- **Триггер морали:** <— / лидер пал / половина группы / первый убитый / порог здоровья ≤ 4>
- **Проверка или порог:** <порог здоровья / проверка + мод vs сложность / 2d6 vs 8 / ... — по системе>
- **Провал морали:** <— / отход / сдача / паника>
- **Лут:**

### Статблок (structured, registry)

> Машиночитаемые числа для `combat_state.py`/`deliver.py`; проза выше — для голоса. Отдельный `<npc>_sys.md` не нужен.

```yaml statblock
system: <system>
ac: 0
hp_max: 0
dex_mod: 0
speed: 30
attacks:
  - name: "<атака>"
    bonus: 0
    damage: "1d6+0"
    notes: ""
saves: {}
skills: {}
morale:
  type: none        # none | threshold | check | score | custom
  trigger: ""
  check: ""
  failure: ""
loot: []
```
