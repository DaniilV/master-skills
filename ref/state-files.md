# State Files — схема и владельцы

> Registry-режим: карточки НПЦ/мест/сцен/часов — `registry/`, переходы — `MAP.md → ## Переходы`, время — `**Time:**` в `STATE.md`, позиции и вещи — `state/`. Схема — `ref/data-model.md`.
> Один факт — один файл-владелец. Остальные ссылаются, а не копируют.

## Раскладка

```text
<Hero>/
  <Hero>.md
  SAGA.md
  <N>-<slug>/
    DM-BIBLE.md
    PLAYER-BRIEF.md
    SESSION-ZERO.md
    PLAN.md
    MAP.md
    KNOWLEDGE.md
    STATE.md
    CLUE-MAP.md
    HANDOUTS.md
    TRANSCRIPT.md
    ROLLS.md
    DEVIATIONS.md
    DM-TRACE.md          # опционально, off по умолчанию
    CHRONICLE.md
    registry/
      npcs/<id>.md
      places/<id>.md
      scenes/<id>.md
      clocks/<id>.md
    state/
      WHERE.md
      MOVES.md
      TIME-LOG.md
      ITEMS.md
      LEDGER.md
      CLOCK-LOG.md
      SOCIAL.md
      INTENTS.md
      COMBAT.md          # только на время боя
    _backup/original/
    _backup/MANIFEST.md
```

`README.md` не создавать. Старые `NPC-CAST.md`, `MAP.md` прозой и `<Hero>/LEDGER.md` — legacy старого слоя: читать можно, новые модули их не создают. `SAGA` в legacy-кампании ссылается на `NPC-CAST.md`, а не на `registry/npcs/`.

## Владельцы

| Файл | Что хранит | Кто пишет |
|---|---|---|
| `DM-BIBLE.md` | премиса, правда, канон, фракции, угрозы, таймлайн, определения часов, факт-лист, финал | `build/module` |
| `PLAYER-BRIEF.md` | player-facing предыстория на старт модуля: места, НПЦ, публичная история; в игре не обновляется | `build/player-brief` |
| `SESSION-ZERO.md` | настройки стола; домашние правила — только отличия от системы | `build/module` |
| `PLAN.md` | доска: вводная, сцены-ссылки, намерения, ходы фракций, потери | `build/module`/`scene`, `run/continuity` |
| `MAP.md` | правда DM: переходы (от/до, время, опасность, условие) | `build/location`/`scene`, `registry.py link` |
| `registry/npcs/<id>.md` | карточка НПЦ, статблок, `name_known` | `build/npc`, `registry.py npc` |
| `registry/places/<id>.md` | место: описание, входы, опасности | `build/location` |
| `registry/scenes/<id>.md` | сцена: вопрос, `loc`, ставки, `clocks`, статус | `build/scene`, `registry.py scene` |
| `registry/clocks/<id>.md` | часы: `value`/`max`, `last_tick`, `## Шаги` | `registry.py clock` |
| `KNOWLEDGE.md` | значимый факт, кто из НПЦ знает, канал, момент, можно ли говорить, триггер | `build/npc`, `note.py knowledge` |
| `STATE.md` | сцена/обмен, дата, `Time`, вводная, задачи, флаги, нити | `run/start`, `task.py`, `run/continuity` |
| `state/WHERE.md` | текущие позиции всех НПЦ и групп; единственный источник | `registry.py where seed/move/status/fix` |
| `state/MOVES.md` | история перемещений | `registry.py where move` |
| `state/TIME-LOG.md` | логические отрезки времени | `registry.py time advance` |
| `state/ITEMS.md` | текущие вещи/деньги всех владельцев | `items.py` |
| `state/LEDGER.md` | история движения вещей/денег | `items.py` |
| `state/CLOCK-LOG.md` | история тиков часов | `registry.py clock step/set` |
| `state/SOCIAL.md` | уступки/отказы/обещания сцены | `social.py add` |
| `state/INTENTS.md` | текущая заявка игрока и разбор | `intent.py set/status` |
| `state/COMBAT.md` | runtime боя: HP/статусы/очередь | `combat_state.py` |
| `TRANSCRIPT.md` | дословный лог; `[hidden]` — скрытые броски | `note.py transcript/hidden` |
| `ROLLS.md` | все броски: кубики, режим, модификатор, итог, причина, скрытый | `roll.py`/`deliver.py` |
| `DEVIATIONS.md` | residual fiat/нерешённые отклонения | `deviation.py add` |
| `DM-TRACE.md` | опциональный аудит; режим `off` по умолчанию | `trace.py add` |
| `CHRONICLE.md` | выжимка по сценам и датам | `note.py chronicle` |
| `CLUE-MAP.md` | факт → локация/носитель → как найти → цена → что открывает | `build/mystery`, `clue.py found` |
| `HANDOUTS.md` | DM-банк текстов хендаутов | `build/handout` |
| `<Hero>/<Hero>.md` | лист: механика, способности, `INVENTORY`-выписка, `SLOTS`, личность | `build/character`, `run/character`, `items.py`, `slots.py` |
| `<Campaign>/<Name>.md` | лист сайдкика: уровень, HP, AC, атаки, ресурсы, `Conditions`; канон, карточка — зеркало | `run/companion`, `sidekick.py`, `slots.py` |
| `SAGA.md` | память кампании: итог модуля, НПЦ, фракции, места, долги, нити; самодостаточные строки, ссылки необязательны | `build/module`/`run/module-end` |

## Вещи и деньги

`state/ITEMS.md` — текущее состояние; `state/LEDGER.md` — история; `INVENTORY` в листе — выписка `owner=pc`. Ячейки — блок `SLOTS` в листе, пишет `slots.py`; `Used` — потрачено, игроку — остаток.

- **Писатель один — `items.py`**: `add`, `move`, `remove`, `money`, `charge`, `seed`, `check`, `sheet`.
- **ID вещи — читаемый:** английская база + глобальный номер (`sword-001`, `rusty-sword-002`, `wallet-004`); `item-0001` — дефект импорта, не стиль.
- Позиция: у кого-то — `owner=pc|npc-...`, `place=carried`; лежит само — `owner=none`, `place=loc-...`; `loc-...` у владельца не дублировать.
- Деньги — медь; `money --amount` (минус — трата); заряд — `charge --by N`.
- В конце сцены — `items.py check`; расхождение — пропущенная операция или `[fix]`, история не переписывается.

## Знание НПЦ

`KNOWLEDGE.md` отвечает: **может ли этот НПЦ сослаться на факт?** Что знает PC — не логируется.

- Строка нужна, если факт знает НПЦ, он влияет на выбор/отношение/сделку/угрозу и это не рутина.
- Поля: факт, тип (`факт`/`слух`/`догадка`), кто из НПЦ, откуда, с какого момента, можно ли говорить, триггер.
- Канал: был при этом / сказали в сцене / общедоступно. Нет канала — не знает.
- «Знать» ≠ «сказать»: без вопроса или наблюдаемого триггера — молчание. «Доверие»/«дело» — не триггер.
- Слух не становится фактом без сцены-подтверждения; новый канон — в `DM-BIBLE`/карточку до использования.
- 0–3 строки за сцену; больше — дефект. Противоречащих строк быть не должно: старая обновляется или `устарело: см. ...`.
- Улика PC — `CLUE-MAP → Найдено` (`clue.py found`); в `KNOWLEDGE` — только если о ней узнал НПЦ.

## STATE, «где кто», задачи

- `STATE.md`: шапка (`Сцена/обмен`, `Time`, `Date`, `DM-TRACE`), вводная, флаги, активные нити, недавние события (5–7). Здоровье/ресурсы/деньги — в листе.
- Флаги конкретные: сущность + состояние (`rd_pen_wolves`), не общий `rd_wolf`.
- «Где кто» — `state/WHERE.md`, доступ только `registry.py where`; статус — колонка, не отдельная таблица. Место — `loc-id`.
- «Кто знает, где он» — `KNOWLEDGE`, не `WHERE`.
- Задачи за кадром — `STATE → ## Задачи за кадром`, пишет `task.py`: кто, что, от кого, срок, результат. Нет поручения/срока — нет результата.
- Часы — `registry/clocks`, `clock step`; `STATE` не дублирует значения. Задачи/флаги — структурные заметки, не повод дублировать лист.

## Что где

| Тип факта | Файл |
|---|---|
| Черта НПЦ: страх, цель, секрет | `registry/npcs/<id>.md` |
| Лист: механика, внешность, личность, крючки | `<Hero>/<Hero>.md` |
| Текущие вещи/деньги | `state/ITEMS.md` + `INVENTORY` |
| История вещей/денег | `state/LEDGER.md` (`items.py history`) |
| Память кампании между модулями | `SAGA.md` |
| Домашнее правило | `SESSION-ZERO.md` |
| Состояние/эффект | лист `## Conditions`; `tracker.py` — миррор |
| Знание НПЦ | `KNOWLEDGE.md` |
| Стартовое публичное знание | `PLAYER-BRIEF.md` |
| Новое публичное знание | `KNOWLEDGE.md`; улика — `CLUE-MAP` |
| Тайное знание | `DM-BIBLE`/карточка/`CLUE-MAP` |
| Улика: где/носитель/цена/путь | `CLUE-MAP.md` |
| Хендаут | `HANDOUTS.md` (DM); игроку — в сцене |
| Правда мира | `DM-BIBLE.md` |
| Текущее состояние | `STATE.md` |
| Запись сцены | `registry/scenes/<id>.md` |
| Часы | `registry/clocks/<id>.md` |
| История тиков | `state/CLOCK-LOG.md` |
| Задача за кадром | `STATE → ## Задачи за кадром` (`task.py`) |
| Бросок | `ROLLS.md` |
| Итог для игрока | recap/epilogue в `TRANSCRIPT`, не `STATE` |
| Отклонение/fiat | `DEVIATIONS.md` |

## Книжная проверка

- один факт — один владелец: письмо/жетон/ключ/предмет не может быть «отдан» и «при нём»;
- `PLAN → ## Ходы фракций`: `сработало` только если триггер реально произошёл;
- «Недавние события» — без дублей; одна строка на событие;
- `Деньги: старт − траты + лут + выплаты = итог`; каждая операция — `items.py`; `items.py check` сходится;
- `CHRONICLE` — блок по дате/сцене, 1–2 строки, не «где получилось»;
- статусы `PLAN`/`CHRONICLE` обновлены в конце сцены, а не «когда вспомним».

## Минимальный набор для игры

- `SAGA.md` (между модулями), `state/WHERE.md`, `state/MOVES.md`, `state/ITEMS.md`, `state/LEDGER.md`, `STATE.md`;
- `registry/` (НПЦ/места/сцены/часы по мере появления), `KNOWLEDGE.md`, `PLAN.md`, `CHRONICLE.md`, `TRANSCRIPT.md`, `ROLLS.md`, `DEVIATIONS.md`;
- `DM-TRACE.md` — только при `compact`/`debug`.
