# <Name>
**Player:** <player>  **Campaign:** <campaign>  **Last Updated:** <date>

> Схема ниже — единственный источник структуры листа. Не добавляй разделов вне этой схемы и не копируй структуру из листов других героев: они не образец. Для других систем сохраняй смысл разделов, а поля и механику бери из `systems/<system>/system.md` → `## Runtime Hooks`.

## Identity
- **Race:** | **Class:** | **Level:** | **Background:**
- **Alignment:** | **XP:** / <next level threshold>

## Appearance
- **Player's description:** <the player's own words; keep them, do not rewrite>
- **Source:** player | player approved a DM option | delegated to DM | skipped — leave blank

## Starting Choices
- **Race / Class / Background:**
- **Skills:**
- **Domain / Subclass:**
- **Starting Equipment:**
- **Confirmed with player:** <yes — date; list any choices the player delegated>

## Personality
- **Player's sentence:** *"<the raw one-sentence answer to "what should the DM know about you?">"*
- **Ideal:**
- **Bond:**
- **Flaw:**
- **Fear:**
- **Line not crossed:**
- **Hope:**
- **Mannerism / voice:**
- **Source:** player | player approved a DM option | delegated to DM | skipped — leave blank
- **Active hooks:** <how the DM is currently using this in play — update as it changes>

*(Leave blank if player skipped — do not invent one.)*

## Campaign History
- **Origin campaign:** <campaign name this character was created in>
- **Previous campaigns:** <list any prior campaigns, in order>

## Ability Scores
| STR | DEX | CON | INT | WIS | CHA |
|-----|-----|-----|-----|-----|-----|
| XX (+X) | XX (+X) | XX (+X) | XX (+X) | XX (+X) | XX (+X) |

*Base scores: по методу системы. D&D 5e по умолчанию — 6 × 4d6kh3 (отбросить меньший) или point buy; игрок сам распределяет значения. Переброс — только всего набора. Расовые бонусы применяет скрипт.*

## Health & Defense
- **Health:** current / max | **Temp:** 0
- **Defense:** | **Initiative:** | **Speed:**
- **Hit Dice / recovery:** Xd[Y] (remaining: X)
- **Defeat state:** none | dying | stable | captured | dead
- **Defeat track:** (только при `dying`) Successes: 0 | Failures: 0

## Conditions

> Лист — канон; `tracker.py` — миррор. Обновляй сразу после эффекта и читай перед каждым броском.
> В таблице — только состояние, влияющее на механику: условие, значение, до когда. Кто/что вызвало — в лог/`STATE`, не в листе.

| Condition | Value | Until / trigger |
|---|---|---|
| — | — | — |

## Resources

> Ячейки заклинаний — блок `SLOTS`, пишет только `slots.py` (`init`/`spend`/`recover`/`set`/`check`). В таблице — `Used`; игроку показывай остаток из вывода скрипта. Ручная правка блока — дефект, а не ярлык.
> Для систем без ячеек сохрани смысл: ресурс, его максимум и потраченное.

### Spell Slots

<!-- SLOTS:START -->
| Level | Total | Used |
|---|---|---|
| 1 | 0 | 0 |
<!-- SLOTS:END -->

### Class resources

- **<resource>:** <remaining> / <max> (<recovery>)

### Module resources

- **Fate (Судьба):** <remaining> / <per module; default 1>
- **System luck / bonus resource:** <remaining> / <per system> (if applicable)

## Saves / Resistances
| STR | DEX | CON | INT | WIS | CHA |
|-----|-----|-----|-----|-----|-----|
| +X | +X | +X | +X | +X | +X |

*\* = proficient (proficiency bonus +X)*

## Skills
| Skill | Ability | Bonus | Proficient |
|-------|---------|-------|-----------|
| Acrobatics | DEX | +0 | — |
| Animal Handling | WIS | +0 | — |
| Athletics | STR | +0 | — |
| Arcana | INT | +0 | — |
| Deception | CHA | +0 | — |
| History | INT | +0 | — |
| Insight | WIS | +0 | — |
| Intimidation | CHA | +0 | — |
| Investigation | INT | +0 | — |
| Medicine | WIS | +0 | — |
| Nature | INT | +0 | — |
| Perception | WIS | +0 | — |
| Performance | CHA | +0 | — |
| Persuasion | CHA | +0 | — |
| Religion | INT | +0 | — |
| Sleight of Hand | DEX | +0 | — |
| Stealth | DEX | +0 | — |
| Survival | WIS | +0 | — |

## Attacks
| Name | Attack Bonus | Damage | Type | Notes |
|------|-------------|--------|------|-------|
| | | | | |

## Spells / Powers

> 2–3 lines per spell: what it does, range/target, save/attack, duration. Group by level.

### Cantrips

- **<Spell>** — <what it does; range/target; save/attack; duration>.

### 1st level

- **<Spell>** — <what it does; range/target; save/attack; duration>.

## Prepared Spells / Loaded

> Currently prepared. Same 2–3 line descriptions. Group by level.

### Cantrips

- **<Spell>** — <what it does; range/target; save/attack; duration>.

### 1st level

- **<Spell>** — <what it does; range/target; save/attack; duration>.

## Features & Traits

### <Class>
-

### <Race> Racial
-

### <Background> Background
-

## Equipment & Inventory

> Текущее состояние — только в блоке `INVENTORY` ниже. История операций — `state/LEDGER.md`. Оба пишет `scripts/items.py`; вручную не правь. Заряды — `items.py charge`.
> `**Деньги:**` и таблица — машинный блок. Формат: `Предмет | Кол-во | Заряды | Где | Примечание`. Заряды — только у одного предмета; для стопки `—`.

<!-- INVENTORY:START -->
**Деньги:** 0 зм 0 см 0 мм (0 мм)

| Предмет | Кол-во | Заряды | Где | Примечание |
|---|---|---|---|---|
| | | | | |
<!-- INVENTORY:END -->

## Backstory & Notes
