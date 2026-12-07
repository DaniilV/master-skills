# ref/scripts — что запускать за столом

Короткая справка по скриптам, которые реально нужны в игре. Не заменяет `--help` у тех команд, где он есть, и не описывает внутренние утилиты.

Запускать из корня папки скилла (там, где лежит `SKILL.md`).

На Windows — `python`, не `python3`. Если кириллица в выводе ломается — `set PYTHONIOENCODING=utf-8` (PowerShell: `$env:PYTHONIOENCODING='utf-8'`).

## Броски и ROLLS — обязательный путь

```text
python scripts\roll.py roll --log "<модуль>\ROLLS.md" --scene "<сцена>" --who "<кто>" --check "<что>" [--notation d20+8] [--vs attack|save|check] [--dc N] [--dmg 1d8+8] [--note "истощение 1"] [--crit auto|dice|total|none] [--secret]
python scripts\roll.py init --log "<модуль>\ROLLS.md" --scene "<сцена>" --combatants "Геук:1,Тобин:1,Гальт:3"
```

`roll.py` бросает через `dice.py` и **сразу пишет строку в `ROLLS.md`**. Это единственный разрешённый путь для броска за столом: нет вызова — нет результата. `--dmg` добавляет строку урона при попадании/крите. `init` бросает инициативу каждому и печатает порядок.

Запись в `ROLLS.md` сериализуется файловой блокировкой: не запускай два `roll.py` параллельно. Если строка потерялась, но tool output известен — re-add её с `[restored]` и ссылкой на вызов, запись в `DEVIATIONS.md` как `fix log`; если output неизвестен — переброс/retcon, не выдумывай числа.

Преимущество/помеха пишутся в колонку «Бросок» обоими числами и режимом: `20/7 (помеха)`, `18/4 (преим.)`; взаимное погашение — `12 (взаимно)`. Причина (`--note "истощение 1"`) добавляется к проверке: `Скрытность [истощение 1]`.

`--crit` задаёт режим критического урона: `dice` — удвоить кости (5e), `total` — удвоить итог (PF2e), `none` — без крита. Без флага режим берётся из системы (`dnd5e → dice`, `pf2e → total`, `cwn/brp → none`); срабатывает только на критическом результате атаки. Явный `--crit dice|total` форсирует крит на попавшей атаке.

`roll.py` — d20-first. Для не-d20 систем передавай `--notation` с кубиками системы и `--dc` как порог; `--vs attack|save|check` и авто-крит — d20-специфичные. Порядок инициативы для не-d20 систем бери из `systems/<system>/system.md` → `initiative`.

Пример вывода:

```text
Геук — Атака мечом: d20 18 + 8 = 26  vs AC 18 — HIT; урон 1d8+8 = 9
Мунзир — Скрытность: d20 20/7 (помеха) + 2 = 9  vs DC 12 — FAILURE
[init] 1. Геук 21; 2. Гальт 7; 3. Тобин 2
```

`dice.py` — сырой роллер без записи; для игры не использовать напрямую, только для проверки и генерации.

## Броски

```text
python scripts\dice.py <нотация> [--silent] [--vs check|save|attack] [--dc N] [-c КАМПАНИЯ | --system NAME]
```

| Пример | Что делает |
|---|---|
| `python scripts\dice.py d20+5` | d20 + 5 |
| `python scripts\dice.py d20 adv` | преимущество |
| `python scripts\dice.py d20+3 dis` | помеха с +3 |
| `python scripts\dice.py d20 adv dis` | преимущество и помеха гасятся: один d20 |
| `python scripts\dice.py 2d6+3` | 2d6 + 3 |
| `python scripts\dice.py 4d6kh3` | генерация характеристик |
| `python scripts\dice.py d20+5 --vs attack --dc 15` | атака против AC |
| `python scripts\dice.py d20+3 --vs save --dc 13` | спасбросок |
| `python scripts\dice.py d20+5 --dc 14` | проверка против DC |

`dice.py` не поддерживает `--help`; синтаксис — выше. Натуральные 20/1 помечаются только там, где система даёт им значение (`--vs`).

## Деньги и снаряжение — обязательный путь

```text
python scripts\inventory.py init --sheet "<Hero>\<Hero>.md" --money 3gp --item "Кольчуга|1|—|надето|"
python scripts\inventory.py add --sheet "<Hero>\<Hero>.md" --item "Зелье лечения" --qty 2 --comment "лут"
python scripts\inventory.py remove --sheet "<Hero>\<Hero>.md" --item "Зелье лечения" --qty 1 --comment "выпито"
python scripts\inventory.py remove --sheet "<Hero>\<Hero>.md" --item "Wand of Secrets" --charges 1 --comment "заряд"
python scripts\inventory.py recharge --sheet "<Hero>\<Hero>.md" --item "Wand of Secrets" --to 3 --comment "рассвет"
python scripts\inventory.py money --sheet "<Hero>\<Hero>.md" --spend 5cp --comment "обед"
python scripts\inventory.py money --sheet "<Hero>\<Hero>.md" --receive 2gp --comment "награда"
python scripts\inventory.py check --sheet "<Hero>\<Hero>.md" --ledger "<Hero>\LEDGER.md" --write
python scripts\inventory.py snapshot --sheet "<Hero>\<Hero>.md" --ledger "<Hero>\LEDGER.md"
python scripts\inventory.py transfer --from-sheet "<Hero>\<Hero>.md" --to-sheet "<модуль>\NPC-CAST.md" --to-npc "<Имя>" --item "Ключ" --qty 1 --comment "отдал"
python scripts\inventory.py list --sheet "<Hero>\<Hero>.md"
```

`inventory.py` — единственный писатель блока `INVENTORY` в листе и `LEDGER.md`. Он обновляет оба в одном вызове: текущее состояние и историю. `check` сверяет деньги и контрольные расходники; код 1 — расхождение. `snapshot` добавляет строки открытия предметам, у которых ещё нет строки в журнале (миграция старого листа).

`transfer` пишет обе стороны — блок и журнал источника и получателя — и переносит заряды вместе с предметом. Если у получателя уже есть такая строка, обычный предмет добавляется в неё, а заряды в существующую строку не переносятся: для этого нужен отдельный `add`/`remove`. Имена владельцев для журнала — `--from-name`/`--to-name`; без них берётся имя файла или НПЦ.

Для денег используй `--spend`/`--receive`, а не отрицательный `--amount`: PowerShell принимает `-5cp` за флаг. Если нужен знак — `--amount=-5cp`. Без единицы сумма в меди. Старые `зм`/`ср`/`мм` принимаются; на письме суммы нормализуются в `зм`/`см`/`мм`.

НПЦ: `--sheet "<модуль>\NPC-CAST.md" --npc "<Имя>" --ledger "<модуль>\NPC-LEDGER-<id>.md"`. Скрипт создаст блок `INVENTORY:npc-<id>` в карточке и отдельный журнал.

Заряды — только у одного предмета; для стопки `—`. `--charges N` добавляет/тратит заряд, `--to N` ставит точное число.

## Бой

```text
python scripts\combat.py init '<json>'
python scripts\combat.py tracker '<json>'
python scripts\combat.py attack --atk <бонус> --ac <AC> --dmg <нотация> [--crit]
```

`init` сортирует по инициативе системы. Для боя с записью в `ROLLS.md` используй `roll.py init` (см. выше); `combat.py init` — когда лог не нужен. Пример:

```text
python scripts\combat.py init '[{"name":"Мира","dex_mod":3,"hp":24,"ac":14,"type":"pc"},{"name":"Гончая","dex_mod":1,"hp":11,"ac":12,"type":"npc"}]'
```

`attack` разрешает атаку и урон; `--crit` — только когда критический эффект уже подтверждён правилами/ситуацией. `combat.py` не поддерживает `--help`; синтаксис — выше.

## Состояния, эффекты, поражение

```text
python scripts\tracker.py -c <кампания> status
python scripts\tracker.py -c <кампания> condition add "Мира" "prone"
python scripts\tracker.py -c <кампания> condition remove "Мира" "prone"
python scripts\tracker.py -c <кампания> saves "Мира" failure
```

`tracker.py -h` — подкоманды и аргументы. Не запускай `clear`, пока бой действительно не закончен.

## Календарь

```text
python scripts\calendar.py -c <кампания> now
python scripts\calendar.py -c <кампания> rest long
python scripts\calendar.py -c <кампания> advance 2 days
python scripts\calendar.py -c <кампания> events
```

`calendar.py -h` — `init`, `advance`, `rest`, `now`, `set`, `time`, `events`. Даты и время — для DM; игроку показывай последствия, а не цифры.

## Поиск по кампании

```text
python scripts\campaign_search.py -c <кампания> <ключевые слова>
python scripts\campaign_search.py -c <кампания> --files state,log,npcs <ключевые слова>
```

Ключевые слова — через пробел, логика AND. `--files` — какие файлы искать. `-C` — контекст.

## D&D 5e: опыт, персонаж, справка

```text
python systems\dnd5e\xp.py calc --level 3 --players 2 --monsters "goblin:1/4:3,orc:1/2:2"
python systems\dnd5e\xp.py award --campaign <кампания> --characters "Мира" --monsters "goblin:1/4:3"
python systems\dnd5e\xp.py check --campaign <кампания>

python systems\dnd5e\character.py calc --class fighter --level 1 STR=15 DEX=10 CON=14 INT=9 WIS=11 CHA=13 --hp-bonus 2
python systems\dnd5e\character.py levelup --class fighter --from 1 --con-mod 2 --hp-bonus 2
python systems\dnd5e\character.py levelup --class fighter --from 1 --hp-roll 7 --con-mod 2 --hp-bonus 2
python systems\dnd5e\lookup.py spell "fireball"
python systems\dnd5e\lookup.py monster "goblin"
```

`--hp-bonus` — пер-уровневый бонус HP (Tough, классовая особенность, домашнее правило). На уровне DM предлагает игроку выбор: **среднее** (`levelup` без `--hp-roll`) или **бросок** (сначала открытый hit die через `roll.py`, затем `--hp-roll N`; N — кость, не итог). Не хардкодь фиксированное HP в `SESSION-ZERO` без выбора игрока: сначала метод, потом формула/скрипт. Полная процедура — `systems/dnd5e/advancement.md`.

`xp.py -h`, `tracker.py -h`, `calendar.py -h`, `campaign_search.py -h` — полные команды. `dice`, `combat`, `character`, `lookup` не поддерживают `-h`; синтаксис — здесь и в `systems\dnd5e\system.md`.

`lookup.py` требует сгенерированный SRD-датасет в `systems\dnd5e\data\`; если его нет, сначала смотри `systems\dnd5e\system.md`. `build_srd.py` — утилита подготовки, не игровая команда.

## Не использовать

`paths.py`, `utf8io.py`, `build_srd.py`, `build_supplemental.py`, `sync_srd.py` — внутренние утилиты, не игровые команды.
