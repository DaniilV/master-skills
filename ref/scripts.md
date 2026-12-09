# ref/scripts — индекс команд

> Windows: `python`, не `python3`. Если ломается кириллица — `$env:PYTHONIOENCODING='utf-8'`.
> У большинства скриптов есть `--help`; ниже — назначение, канонический вызов и то, что в `--help` не попало.
> Полные схемы данных — `ref/data-model.md`; правила стола — `table-contract.md`.

## Что запускать

| Задача | Команда |
|---|---|
| Бросок, инициатива | `roll.py`, пачка — `deliver.py` |
| НПЦ, места, сцены, часы, время, «кто где» | `registry.py` |
| Вещи, деньги, заряды | `items.py` |
| Чтение состояния | `brief.py` |
| Запись логов | `note.py` |
| Разбор заявки | `intent.py` |
| Уступки и поручения | `social.py`, `task.py` |
| Аудит, находки, отклонения | `trace.py`, `clue.py`, `deviation.py`, `continuity.py` |
| Бой | `roster.py`, `combat.py`, `combat_state.py` |
| D&D 5e: опыт, персонаж, справка | `xp.py`, `character.py`, `lookup.py` |
| Пост-ран проверка | `lint_run.py` |

## Броски — `roll.py`, `deliver.py`

```text
roll.py roll --log <ROLLS.md> --scene "<сцена>" --who "<кто>" --check "<что>" [--notation d20+8] [--vs attack|save|check] [--dc N] [--dmg 1d8+8] [--note "..."] [--crit auto|dice|total|none] [--secret]
roll.py init --log <ROLLS.md> --scene "<сцена>" --combatants "Геук:1,Волк:2" [--visibility open|order|hidden]
deliver.py --log <ROLLS.md> --scene "<сцена>" --input rolls.json
```

- `roll.py` сразу пишет `ROLLS.md`; нет вызова — нет результата.
- `deliver.py` — пачка: JSON `{"scene": ..., "rolls": [{who, side, kind, check, notation, dc, dmg}]}`; отдаёт `open` и `[hidden] … [/hidden]`.
- Видимость: PC attack/save/check/damage — открыто; social (включая Запугивание), NPC/monster/ally и morale — скрыто; `visibility` переопределяет.
- `--crit`: `dice` (5e), `total` (PF2e), `none`; без флага — из системы.

### `dice.py` (без `--help`)

```text
dice.py <нотация> [--silent] [--vs check|save|attack] [--dc N] [-c КАМПАНИЯ | --system NAME]
```

Примеры: `d20+5`, `d20 adv`, `d20+3 dis`, `4d6kh3`, `d20+5 --vs attack --dc 15`.

## Реестры — `registry.py`

```text
registry.py index [--paths] | validate
registry.py npc get <id|имя> [--full] | put <file> | patch <id> --field "S=V" --meta k=v | known <id> --set true|false | statblock <id> | sync-names
registry.py npc list [--status S] [--tag T] | find "<q>"
registry.py place get <id|имя> | put <file> | list [--parent ID] | tree
registry.py link add --from A --to B --time "2ч 30м" [--type T] [--danger D] [--condition C] [--one-way]
registry.py link list [--from A] [--to B] | remove --from A --to B
registry.py route --from A --to B [--at "d10 18:00"] | --npc ID --to B
registry.py scene new --loc <id> --question "..." [--field "S=V"] [--clocks c1,c2] [--number N] [--body FILE]
registry.py scene get <id|номер> | put <file> | list [--status S] [--loc ID] | close|open <id>
registry.py clock new --name N --max M [--value V] | step <id> [--by N] --reason "..." | set <id> --value N
registry.py time get|init --day D --hour H|set ... [--force]|advance --hours N|history|verify
registry.py where get [--npc ID] [--place ID] [--with-children] | seed --file seed.txt
registry.py where move --npc ID --to LOC [--status "..."] [--reason "..."] | status --npc ID --text "..."
registry.py where fix|void|history|verify
```

- `place get` печатает карточку и переходы; `npc get` — карточку.
- `npc statblock` читает fenced ` ```yaml statblock ` (`ac`, `hp_max`, `dex_mod`, ...).
- `scene new` создаёт скелет; `scene import` — разовый перенос из `PLAN.md`.
- `clock step/set` — единственный путь менять часы; пишут `state/CLOCK-LOG.md`.
- `where move` проверяет маршрут и время; `where verify`/`time verify` — блокеры.

## Вещи — `items.py`

```text
items.py list [--owner pc|npc-...|none] [--place loc-...|carried] [--type T]
items.py add --id ID --name NAME [--owner pc] [--place carried] [--qty N] [--charges N]
items.py move --id ID --owner OWNER [--place PLACE] --reason "..."
items.py remove --id ID --qty N | charge --id ID --by N
items.py money --amount +/-N | history --id ID | check [--sheet <Hero>.md] | sheet --sheet <Hero>.md
items.py seed --file items.seed | import-sheet --sheet <Hero>.md
```

- Держатель: `owner=pc|npc-...`, `place=carried`; лежит само — `owner=none`, `place=loc-...`.
- `charge` меняет `charges`, не количество; `remove` — количество.
- `check` сверяет `ITEMS`, `LEDGER` и `INVENTORY`; код 1 — расхождение.

## Чтение — `brief.py`

```text
brief.py scene <id|номер> | scene --loc <loc> [--with-children]
brief.py place <loc> [--with-children] | clue [--loc] [--npc] [--query] | brief-facts [--loc|--npc|--query]
brief.py npc <id|имя> | know <имя> [--history N] | where [--npc|--loc] | transcript tail|last|grep|check
brief.py validate
```

## Записи — `note.py`, `intent.py`, `social.py`, `task.py`

```text
note.py transcript --at "dN HH:MM" --place LOC --scene N --who "PC,npc-..." --player "..." [--dm "..."]
note.py hidden --text "..."
note.py chronicle --date "..." --text "..." | knowledge --fact "..." --who npc-... --trigger "..." [--type факт|слух|догадка]
intent.py set --json FILE|- --from-transcript | show | status --index N --status "ждёт|разрешено|пропущено|не действие" | clear
social.py show [--scene N] [--npc] | add --npc ... --topic ... --kind уступка|отказ|обещание [--size мелкая|крупная]
task.py add --who ... --task "..." --due "..." | list [--all] | close --index N --result "..."
```

## Служебные — `trace.py`, `clue.py`, `deviation.py`, `continuity.py`

```text
trace.py show [--lines N] | add --scene "..." --field "Итог=..."
clue.py list | found --clue "..." --note "..."
deviation.py list | add --expected "..." --happened "..." --decision fiat|retcon|open|... --who DM|player|system|table
continuity.py check [--scene N]
```

`continuity.py` — механический Scene close: маркеры, where/time, items, social, intents, clocks, validate; `BLOCK` — до следующей сцены, `WARN` — долг.

## Бой — `roster.py`, `combat.py`, `combat_state.py`

```text
roster.py --loc LOC [--with-children] [--no-pc] | --npc NPC:COUNT ...
combat.py init '<json>' --log ROLLS.md --scene N --visibility order
combat.py attack --atk BONUS --ac AC --dmg "1d8+3" [--crit]
combat_state.py --module M init --scene N --input fight.json
combat_state.py --module M damage|heal --name X --amount N | status --name X --text "..."
combat_state.py --module M condition add|remove --name X --text "..." | next|show|end
```

`combat.py` без `--help`: JSON — `[{"name","hp","max_hp","ac","type":"pc|npc","dex_mod"}]`; `STATE_JSON` из `init` передаётся в `combat_state.py init --combatants`.

## D&D 5e — `xp.py`, `character.py`, `lookup.py`

```text
xp.py calc --level 3 --players 2 --monsters "goblin:1/4:3" | award --campaign ... | check --campaign ...
character.py calc --class fighter --level 1 STR=15 DEX=10 CON=14 INT=9 WIS=11 CHA=13 [--race ...]
character.py levelup --class fighter --from 1 [--hp-roll N|--hp-bonus N]
lookup.py spell "fireball" | monster "goblin"
```

`character.py`/`lookup.py` без `--help`; уровня HP — выбор игрока: среднее или бросок через `roll.py`. Полная процедура — `systems/dnd5e/advancement.md`.

## Пост-ран — `lint_run.py`

```text
lint_run.py --module M [--hero "<Hero>"] [--strict] [--json]
```

Проверяет доставку открытых бросков, неотвеченную реплику, заглушки, `[hidden]`, сцены/время, `ROLLS #N`, часы против `PLAN`, `Date`, одиночные `CR`. Ошибки — код 1.
