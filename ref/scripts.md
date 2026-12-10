# ref/scripts — индекс команд

> Windows: `python`, не `python3`. Если ломается кириллица — `$env:PYTHONIOENCODING='utf-8'`.
> **Не подавай кириллицу через пайп `|`:** PowerShell 5.1 кодирует stdin нативной команды в ASCII и заменяет буквы на `?` до того, как Python их увидит. Это касается и `--dm -`/`--text -`, и JSON (`deliver.py --input -`, `intent.py --json -`). Для длинного текста — `--dm-file`/`--text-file`/`--input FILE` (UTF-8); если пайп неизбежен, сначала `$OutputEncoding = [System.Text.UTF8Encoding]::new($false)`. `PYTHONIOENCODING` чинит только вывод, не вход.
> У большинства скриптов есть `--help`; ниже — назначение, канонический вызов и то, что в `--help` не попало.
> Полные схемы данных — `ref/data-model.md`; правила стола — `table-contract.md`.

## Что запускать

| Задача | Команда |
|---|---|
| Бросок | `roll.py`, пачка — `deliver.py`; D&D 5e: инициатива/атака/состязание/мораль — `systems/dnd5e/resolve.py` |
| Пост игроку до отправки | `lint_send.py`; запись — `note.py transcript --dm-file` |
| Закрытие сцены/модуля | `close.py` |
| НПЦ, места, сцены, часы, время, «кто где» | `registry.py`; дорога — `travel.py` |
| Вещи, деньги, заряды | `items.py` |
| Ячейки заклинаний | `slots.py` |
| Сайдкик с полным листом | `sidekick.py` |
| Чтение состояния | `brief.py` |
| Запись логов | `note.py` |
| Разбор заявки | `intent.py` |
| Уступки и поручения | `social.py`, `task.py` |
| Аудит, находки, отклонения | `trace.py`, `clue.py`, `deviation.py`, `continuity.py` |
| Бой | `roster.py`, `combat.py`, `combat_state.py` |
| D&D 5e: опыт, персонаж, справка | `xp.py`, `character.py`, `lookup.py` |
| Сборка модуля | `lint_build.py` |
| Пост-ран проверка | `lint_run.py` |

## Броски — `roll.py`, `deliver.py`

```text
roll.py roll --log <ROLLS.md> --scene "<сцена>" --who "<кто>" --check "<что>" [--notation d20+8] [--vs attack|save|check] [--dc N] [--dmg 1d8+8] [--note "..."] [--crit auto|dice|total|none] [--secret]
roll.py init --log <ROLLS.md> --scene "<сцена>" --combatants "Геук:1,Волк:2" [--visibility open|order|hidden]
deliver.py --log <ROLLS.md> --scene "<сцена>" --input rolls.json [--split-dir _out/d3-1810]
```

- `roll.py` сразу пишет `ROLLS.md`; нет вызова — нет результата. Он не знает систему: только нотация, DC/AC, урон.
- `deliver.py` — пачка: JSON `{"scene": ..., "rolls": [{who, side, kind, check, notation, dc, dmg}]}`; отдаёт `open` и `[hidden] … [/hidden]`. `--split-dir DIR` пишет `open.md` (в outbox), `hidden.md` (для `note.py hidden`), `rolls.json` (для `lint_send --rolls`).
- D&D 5e-решения — `systems/dnd5e/resolve.py` (`init/attack/contest/morale`): читает лист и статблоки, считает дистанцию/ярость/DC состязания, пишет через `roll.py`. `roll.py init` оставлен для ручного режима.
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

## Ячейки заклинаний — `slots.py`

```text
slots.py --sheet <Hero>/<Hero>.md init --levels 1:4,2:3,3:3
slots.py --sheet <Hero>/<Hero>.md show [--ooc]
slots.py --sheet <Hero>/<Hero>.md spend --level 2 [--n 1] [--spell "Flaming Sphere"]
slots.py --sheet <Hero>/<Hero>.md recover (--all | --level 2 [--n 1])
slots.py --sheet <Hero>/<Hero>.md set --level 2 (--total N | --used N)
slots.py --sheet <Hero>/<Hero>.md check
```

- `slots.py` — единственный писатель блока `<!-- SLOTS:START -->` в листе. `Used` — в таблице; `spend`/`recover` печатают готовую строку `[OOC] … осталось X из Y`, её и отправляй игроку.
- `spend` отказывает, если ячеек не хватает; `recover --all` — долгий отдых, `recover --level N --n K` — короткий отдых/классовая способность; `set` — уровень, повышение, добавление нового круга.
- `check`: пропуск круга, `Used > Total`, дубли — код 1. `lint_send.py` сверяет `[OOC]`-строку с блоком (`slots_drift`).
- Нет блока — `init`; если в листе есть строка `**Ячейки:**`/`**Слоты:**`, блок встаёт под ней, иначе — в раздел `## Resources`.

## Сайдкики — `sidekick.py`

```text
sidekick.py status --sheet <Campaign>/<Name>.md [--json]
sidekick.py check --sheet <sheet> --card registry/npcs/npc-x.md [--json]
sidekick.py sync --sheet <sheet> --card registry/npcs/npc-x.md [--write]
```

- Сайдкик с полным листом: лист — канон (уровень, HP, AC, ресурсы), карточка — роль/знания и зеркало `statblock` для `resolve.py`. Имя листа — латиницей, один файл (`Tobr.md`); кириллический дубль (`Тобр.md`) — ошибка `check`.
- Лист обязан нести строку `**Уровень:** N · **HP:** X/Y · **AC:** N`; без неё `sidekick.py` отказывается читать (не угадывает).
- `sync --write` пишет в карточку `sheet:`, `level:`, `hp_max:`, `ac:`; атаки, спасброски и прозу не трогает — их правит уровень. Без `--write` — сухой прогон с расхождениями.
- `check` — те же расхождения, код 1; `close.py` вызывает его для каждой карточки с `sheet:` (код `sidekick`).
- `status` печатает строку для игрока: `[OOC] Тобр: HP 29/34, AC 17, уровень 5.`

## Вещи — `items.py`

```text
items.py list [--owner pc|npc-...|none] [--place loc-...|carried] [--type T]
items.py add --id ID --name NAME [--owner pc] [--place carried] [--qty N] [--charges N]
items.py move --id ID --owner OWNER [--place PLACE] [--qty N] --reason "..."
items.py remove --id ID --qty N | charge --id ID --by N
items.py money --amount +/-N | history --id ID | check [--sheet <Hero>.md] | sheet --sheet <Hero>.md
items.py seed --file items.seed | \
  import-sheet --sheet <Hero>.md [--id-map FILE] [--id-prefix ""] [--id-width 3] [--draft-id-map FILE]
```

- Держатель: `owner=pc|npc-...`, `place=carried`; лежит само — `owner=none`, `place=loc-...`.
- `move --qty N` (N меньше стопки) делит стопку: остаток остаётся на месте, новая строка `<id>-N` уходит; `LEDGER` получает две строки. После — `items.py sheet --sheet <Hero>.md`, иначе `check` покажет расхождение.
- `charge` меняет `charges`, не количество; `remove` — количество.
- `check` сверяет `ITEMS`, `LEDGER` и `INVENTORY`; код 1 — расхождение.
- `import-sheet` не пишет `item-0001`: база — английское слово (словарь + `--id-map`), дальше глобальный номер: `rope-001`, `sword-002`, `wallet-004` (или `item-rope-001` при `--id-prefix item-`). `--draft-id-map FILE` выводит `Имя|` строки, чтобы вписать английские базы вручную.

## Чтение — `brief.py`

```text
brief.py scene <id|номер> | scene --loc <loc> [--with-children]
brief.py place <loc> [--with-children] | clue [--loc] [--npc] [--query] | brief-facts [--loc|--npc|--query]
brief.py npc <id|имя> | know <имя> [--history N] | where [--npc|--loc] | transcript tail|last|grep|check
brief.py validate
```

## Записи — `note.py`, `intent.py`, `social.py`, `task.py`

```text
note.py transcript --at "dN HH:MM" --place LOC --scene N --who "PC,npc-..." \
  (--player "..." | --player-file FILE) [(--dm "..." | --dm-file FILE)] \
  [--stage scene|combat|close|final] [--allow-lossy] [--skip-lint]
note.py hidden (--text "..." | --text-file FILE) [--allow-lossy]
note.py chronicle --date "..." (--text "..." | --text-file FILE) | \
  knowledge --fact "..." --who npc-... --trigger "..." [--type факт|слух|догадка]
intent.py set --json FILE|- --from-transcript | show | status --index N --status "ждёт|разрешено|пропущено|не действие" | clear
social.py show [--scene N] [--npc] | add --npc ... --topic ... --kind уступка|отказ|обещание [--size мелкая|крупная]
task.py add --who ... --task "..." --due "..." | list [--all] | close --index N --result "..."
```

- **Вводная/recap/открытие сцены** — блок без реплики игрока: `note.py transcript ... --dm-file intro.md` (без `--player`). Не пиши псевдо-сообщение `Игрок: (вводная выдана)`.
- **DM-файл — это ровно player-facing текст.** `note.py` отвергает `[hidden]`, маркеры `<!-- @` и `**Игрок:**` внутри `--dm`; OOC и вопросы входят в тот же файл. `--skip-lint` — только для починки старого лога.
- **Длинный текст** — `--dm-file`/`--player-file`/`--text-file`, UTF-8. `note.py` отвергает текст, похожий на потерянную кириллицу (`????`), и U+FFFD; `--allow-lossy` — только если `?` действительно нужны.
- **Броски.** `roll.py`/`deliver.py` пишут только `ROLLS.md`. Скрытый бросок в `_out` не попадает: в лог он уходит блоком `[hidden] … [/hidden]` через `note.py hidden --text-file <file>`; `lint_run.py` проверяет, что ни один скрытый бросок не остался без блока.
- **Формат блока.** `note.py hidden` добавляет блок в конец лога; вызывай его после `note.py transcript` того же обмена.
- **Лог пишется только `note.py`:** `transcript` — обмен из `_out`, `hidden` — скрытый блок. `--skip-lint` — только при починке старого лога.

## Пост и закрытие

```text
lint_send.py --module M --file _out/d3-1810.md [--stage scene|combat|close|final] \
  [--rolls _out/d3-1810/rolls.json] [--strict]
close.py --module M --stage scene|module [--waive "код=причина"] [--strict]
travel.py --module M --from LOC --to LOC [--with npc-a,npc-b] [--reason "..."]
```

- `lint_send` — гейт до отправки: штампы сцены/времени, «Бросков нет», меню подходов, сводки, `[hidden]`, `ooc_crowded`, отсутствующий `Порядок ходов:` (для `combat`), не влезшие open-броски — ошибки; неизвестные имена — предупреждения (`--strict` делает их ошибками).
- `_out/dN-HHMM.md` — единственный источник player-facing текста; имя из `**Time:**` (`d3 18:10` → `_out/d3-1810.md`, `-b` при совпадении минуты). Тот же файл идёт в `note.py transcript --dm-file`.
- Порядок: `deliver.py --split-dir _out/d3-1810` (или `roll.py` для одного броска) → `open.md` в `_out/d3-1810.md`, `hidden.md` — только для `note.py hidden`, `rolls.json` — для `lint_send --rolls` → `lint_send` → отправка → `note.py transcript --dm-file` → `note.py hidden --text-file _out/d3-1810/hidden.md` (если hidden был). `deliver.py` не пишет лог, `note.py hidden` не бросает.
- `close.py` запускает `continuity`, `lint_run`, `items check`, `slots check`, `registry/time/where`, считает `DEVIATIONS`, проверяет `SAGA`, эпилог, бой. `BLOCK` — модуль не закрыт; `WARN` — `--waive "код=причина"` (пишется в `DM-TRACE`, если он включён). Коды: `continuity`, `lint`, `lint_warnings`, `items`, `slots`, `sidekick`, `registry`, `time`, `where`, `combat`, `sheet_status`, `deviations`, `saga`, `epilogue`, `player_caught`.
- `travel.py` двигает время по ребру `MAP.md` и, по `--with`, переносит НПЦ; вместо ручного `time advance` «на глаз».

## Служебные — `trace.py`, `clue.py`, `deviation.py`, `continuity.py`

```text
trace.py show [--lines N] | add --scene "..." [--audit] --field "Итог=..." | audit
clue.py list | found --clue "..." --note "..."
deviation.py list | add --expected "..." --happened "..." \
  --kind open|style|table|fix --reported-by dm|player|lint \
  --decision fiat|retcon|open|... --who DM|player|system|table
continuity.py check [--scene N]
close.py --stage scene|module [--waive "код=причина"] [--strict]
```

`continuity.py` — механический Scene close: маркеры, where/time, items, social, intents, clocks, validate; `BLOCK` — до следующей сцены, `WARN` — долг. `close.py` — тот же чек-лист плюс `DEVIATIONS`, `SAGA`, эпилог, бой, `player-caught`; `BLOCK` не даёт закрыть модуль.

## Бой — `roster.py`, `combat.py`, `combat_state.py`

```text
roster.py --loc LOC [--with-children] [--no-pc] | --npc NPC:COUNT ...
combat.py init '<json>' --log ROLLS.md --scene N --visibility order
combat.py attack --atk BONUS --ac AC --dmg "1d8+3" [--crit]
combat_state.py --module M init --scene N --input fight.json
combat_state.py --module M damage|heal --name X --amount N | status --name X --text "..."
combat_state.py --module M condition add|remove --name X --text "..." | next|show|end
```

`combat.py` без `--help`: JSON — `[{"name","hp","max_hp","ac","type":"pc|npc","dex_mod"}]`; `STATE_JSON` из `init` передаётся в `combat_state.py init --combatants`. Для D&D 5e предпочтителен `systems/dnd5e/resolve.py init/attack/contest/morale`: он читает лист и статблоки и сам решает дистанцию/ярость/DC.

## D&D 5e — `xp.py`, `character.py`, `lookup.py`, `resolve.py`

```text
xp.py calc --level 3 --players 2 --monsters "goblin:1/4:3" | award --campaign ... | check --campaign ...
character.py calc --class fighter --level 1 STR=15 DEX=10 CON=14 INT=9 WIS=11 CHA=13 [--race ...]
character.py levelup --class fighter --from 1 [--hp-roll N|--hp-bonus N] [--sheet Hero.md [--write]]
resolve.py --module M init --scene N --npcs "npc-wolf-pack:2" | --loc LOC
resolve.py --module M attack --scene N --weapon "Метательное копьё" --target npc-wolf-pack:1 [--dist 60] [--rage]
resolve.py --module M contest --scene N --who npc-senn --skill perception --against-roll 35
resolve.py --module M morale --scene N --npc npc-wolf-pack [--dc N] [--bonus N]
lookup.py spell "fireball" | monster "goblin"
```

`resolve.py` — D&D 5e-решения: инициатива с ничьими, атака по листу (дальность → помеха, ярость только рукопашная), состязание (DC = итог другого броска), мораль по статблоку. Он пишет `ROLLS` через `roll.py`; `roll.py` остаётся чистым роллером. `character.py levelup --sheet` читает лист, сам учитывает «Крепкий»/Tough и печатает HP; `--write` обновляет HP, уровень и кость хитов.

## Сборка — `lint_build.py`

```text
lint_build.py --module M [--strict] [--json]
```

Межфайловая сверка черновика: финальные двери без условия/цены, предмет в `Не отдаст` и одновременно в `Цена`/луте, второй путь улики без строки `KNOWLEDGE`, две механики морали, захардкоженный HP уровня, календарные триггеры, источник шага часов не там, документ без `ITEMS`, `status: missing` в `WHERE`, `до dN` в `KNOWLEDGE`, заглушки `SAGA`, неполная таблица ID, «показать» для видимой вещи, голые `item-0001`. Часть проверок — review-предупреждения, а не доказанные ошибки.

## Пост-ран — `lint_run.py`

```text
lint_run.py --module M [--hero "<Hero>"] [--strict] [--json]
```

Проверяет доставку открытых бросков, неотвеченную реплику, заглушки, `[hidden]` (включая скрытый бросок без блока), сцены/время, `ROLLS #N`, часы против `PLAN`, `Date`, одиночные `CR`, стиль player-facing (штампы, «бросков нет», подсказки, сводки), неизвестные имена, `rd_level` против листа, ходы `where` после последней сцены, улики без `Найдено`, эпилог, статус листа, размер `DEVIATIONS`. Ошибки — код 1.
