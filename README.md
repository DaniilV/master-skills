# Master Skills

Набор мастерских инструкций для соло-игры в **D&D 5e** с агентом: OpenCode, Claude Code или любым другим LLM-агентом, который умеет читать Markdown и запускать Python.

Один зарегистрированный скилл-роутер, узкие процедуры для подготовки и ведения, общие справки и локальные скрипты для механики. Кампания хранится в обычных Markdown-файлах и продолжается между сообщениями.

> **Происхождение.** Проект — производная от [open-tabletop-gm](https://github.com/Bobby-Gray/open-tabletop-gm) (v0.18.0, commit `9d5acb6`). Оттуда взяты `systems/` и `scripts/`; нарративные процедуры переработаны под этот набор. Если нужны другие системы, display-компаньон или исходная архитектура — смотрите upstream.

> **Статус.** Публичная версия проверена только на D&D 5e. PF2e, BRP и CWN исключены: в этом наборе они не тестировались.

## Что внутри

```text
master-skills/
  SKILL.md                 # вход: инварианты и роутер «ситуация → файл»
  table-contract.md        # правила стола: ввод, броски, логи, файлы
  paths.md                 # пути установки и данных (отредактируйте под себя)
  build/                   # конструкторы: модуль, сцена, НПЦ, фракция, тайна...
  run/                     # циклы за столом: старт, сцена, агентность, социалка, бой...
  ref/                     # справки: скрипты, состояние, голос
  scripts/                 # dice, roll, inventory, combat, tracker, calendar, search
  templates/               # шаблоны файлов кампании
  systems/dnd5e/           # правила, персонаж, XP, SRD lookup
  LICENSE                  # AGPL-3.0-or-later
  NOTICE                   # атрибуция upstream и SRD
```

`SKILL.md` — единственный зарегистрированный скилл. `build/npc.md`, `run/combat.md` и остальные — процедуры внутри него, а не отдельные скиллы. Агент читает только тот файл, который нужен текущей ситуации.

Generic-процедуры (`table-contract.md`, `run/*`, `build/*`, `templates/*`) не содержат механику напрямую: они вызывают хуки из `systems/<system>/system.md` → `## Runtime Hooks`. Кубики, здоровье, защита, сложности и состояния живут в системном файле, а не в общих процедурах.

## Требования

- [OpenCode](https://opencode.ai) V2 или другой агент с доступом к файлам и shell.
- Python 3.10+ для скриптов. Внешних зависимостей у игровых скриптов нет; `PyYAML` нужен только для сборки SRD-датасета.
- Переменная `GM_CAMPAIGN_ROOT` — корень данных кампаний.

### Установка Python

Скрипты рассчитаны на Python 3.10+. Игровые скрипты не требуют внешних пакетов; `PyYAML` нужен только для сборки SRD-датасета.

**Windows**

1. Установите Python с [python.org](https://www.python.org/downloads/windows/) или через winget:

   ```powershell
   winget install Python.Python.3.12
   ```

2. При установке с python.org включите **Add python.exe to PATH**.
3. Проверьте:

   ```powershell
   python --version
   ```

   Если `python` не найден, попробуйте `py --version`.

**macOS**

```bash
brew install python
python3 --version
```

Можно также установить с python.org.

**Linux (Debian/Ubuntu)**

```bash
sudo apt update
sudo apt install python3 python3-pip
python3 --version
```

Проверка игровых скриптов:

```bash
python scripts/dice.py d20+5
```

На macOS/Linux, если `python` не найден, используйте `python3`; в примерах ниже заменяйте команду соответственно.

Для SRD-датасета (обязательно для `lookup.py`):

```bash
python -m pip install pyyaml
```

## Установка

### 1. Клонируйте репозиторий

```bash
git clone https://github.com/<your-account>/master-skills.git
```

Замените `<your-account>` на свой GitHub-аккаунт.

### 2. Подключите скилл к OpenCode

**Вариант A — проектный (рекомендуется).** Положите папку в `.opencode/skills/master-skills`:

```text
<project>/
  .opencode/
    skills/
      master-skills/
        SKILL.md
        ...
```

OpenCode найдёт `SKILL.md` автоматически. Чтобы агент всегда видел `paths.md`, добавьте его в `instructions` проекта:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "instructions": [".opencode/skills/master-skills/paths.md"]
}
```

**Вариант B — папка рядом с проектом.** Оставьте репозиторий там, где удобно, и зарегистрируйте его явно:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["./master-skills"],
  "instructions": ["master-skills/paths.md"]
}
```

Пути в `skills` и `instructions` считаются от активной рабочей директории, а не от файла конфигурации.

**Глобальная установка.** Скопируйте папку в `~/.config/opencode/skills/master-skills` (Windows: `%USERPROFILE%\.config\opencode\skills\master-skills`) и добавьте `instructions` с абсолютным путём в глобальный `opencode.json`.

После подключения начните новый диалог. Скилл появится в списке как **Master Skills**; его можно вызвать явно через `@master-skills`.

### 3. Настройте пути и данные

Укажите корень данных кампаний. Скрипты сами добавляют `/campaigns`.

PowerShell:

```powershell
$env:GM_CAMPAIGN_ROOT = "D:\RPG"
```

Постоянно (новые терминалы):

```powershell
setx GM_CAMPAIGN_ROOT "D:\RPG"
```

bash:

```bash
export GM_CAMPAIGN_ROOT=~/open-tabletop-gm
```

Затем откройте `paths.md` и поправьте пути под свою установку. Этот файл загружается как инструкция, поэтому он должен оставаться коротким и честным.

Ожидаемая раскладка данных:

```text
<GM_CAMPAIGN_ROOT>/
  campaigns/
    <Campaign>/
      <Hero>/
        <Hero>.md            # лист персонажа + выписка INVENTORY
        SAGA.md              # память кампании между модулями
        <N>-<slug>/          # модуль: DM-BIBLE, STATE, PLAN, CHRONICLE, ROLLS...
          state/             # WHERE/MOVES/TIME-LOG/ITEMS/LEDGER (registry)
```

Старые кампании могут использовать фреймворк-раскладку: `state.md`, `world.md`, `npcs.md`, `npcs-full.md`, `session-log.md`, `characters/<Name>.md`.

### 4. Соберите SRD-датасет

Обязательный этап установки: без датасета `lookup.py` не работает. Соберите его один раз после клонирования:

```bash
python -m pip install pyyaml
python systems/dnd5e/build_srd.py
```

Проверка:

```bash
python systems/dnd5e/lookup.py spell "fireball"
```

Датасет не входит в git: он генерируется из upstream-источников в `systems/dnd5e/data/`. Для сборки нужен интернет. Обновление — `python systems/dnd5e/sync_srd.py`.

## Быстрый старт: создать и запустить модуль

После установки скилла и настройки `GM_CAMPAIGN_ROOT` начните новый диалог и вызовите скилл:

```text
@master-skills
```

Дальше говорите обычным текстом, что хотите сделать. Скилл сам выберет нужную процедуру.

### 1. Создайте героя, если его ещё нет

```text
@master-skills Создай героя для D&D 5e.
Кампания: Серебряный Предел.
Имя: Ронан. Полуэльф, паладин, уровень 5.
Коротко: бывший наёмник, упрямый, боится потерять контроль.
```

Агент задаст вопросы по персонажу: концепция, внешность, личность, снаряжение и каждый стартовый выбор. Сначала предложит варианты, затем даст вписать своё; лист сохраняется только после подтверждения. Путь к листу:

```text
<GM_CAMPAIGN_ROOT>/campaigns/<Campaign>/<Hero>/<Hero>.md
```

В registry-режиме вещи/деньги модуля живут в `state/ITEMS.md` + `state/LEDGER.md` и пишутся `scripts/items.py`; блок `INVENTORY` в листе — выписка. В legacy — `<Hero>/LEDGER.md` и `scripts/inventory.py`. В момент операции игрок видит строку `[OOC]`.

### 2. Создайте модуль

```text
@master-skills Создай модуль для D&D 5e.
Кампания: Серебряный Предел. Герой: Ронан.
Идея: закрытый шахтёрский скит, пропавшая серебряная жила, конфликт с горной компанией.
Тон: тёмное фэнтези, расследование и социальные сцены важнее боёв.
Уровень: 5. Ограничение: 3–4 узла.
```

Агент задаст вопросы настройки стола — тон, жёсткость, броски, темп, число «Судьбы» на модуль и режим `DM-TRACE` — и создаст модуль:

```text
<GM_CAMPAIGN_ROOT>/campaigns/<Campaign>/<Hero>/<N>-<slug>/
```

Файлы `DM-BIBLE.md`, `STATE.md`, `PLAN.md`, `CHRONICLE.md`, `KNOWLEDGE.md`, `ROLLS.md` и остальные создаются по шаблонам. Вручную готовить их не нужно.

### 3. Начните игру

```text
@master-skills Начинаем модуль. Дай вводную.
```

Дальше пишите, что делает герой. Агент ведёт сцену, проверяет, что герой знает, и не играет за него. Броски идут через `scripts/roll.py` и пишутся в `ROLLS.md`; деньги и снаряжение — через `scripts/inventory.py` (блок `INVENTORY` в листе + `LEDGER.md`).

### 4. Сделайте паузу или вернитесь

Отдельный обряд «конца игры» не нужен: `STATE.md`, `CHRONICLE.md`, `ROLLS.md` и лист персонажа обновляются по ходу сцены. Когда вернётесь, напишите:

```text
@master-skills Продолжаем модуль. Дай recap.
```

Агент сверит логи, допишет недостающие строки хроники и даст recap в трёх пунктах: что изменилось, что потеряно, что открыто. Если модуль закончен — `@master-skills Завершаем модуль.`

## Скрипты

Запускайте из корня папки скилла — там, где лежит `SKILL.md`.

```bash
python scripts/roll.py roll --log "<module>/ROLLS.md" --scene "<scene>" --who "<who>" --check "<what>" --dc 15
python scripts/deliver.py --log "<module>/ROLLS.md" --scene "<scene>" --input rolls.json
python scripts/dice.py d20+5
python scripts/combat.py init '<json>' --log "<module>/ROLLS.md" --scene "<scene>" --visibility order
python scripts/combat_state.py --module "<module>" damage --name "<NPC>" --amount 6
python scripts/items.py --module "<module>" seed --file items.seed --at "d1 08:00" --scene start
python scripts/items.py --module "<module>" import-sheet --sheet "<Hero>.md" --id-map ids.txt
python scripts/lint_build.py --module "<module>" --json
python scripts/lint_run.py --module "<module>" --hero "<Hero>" --strict
python scripts/inventory.py money --sheet "<Hero>/<Hero>.md" --spend 5cp --comment "обед"
python scripts/inventory.py check --sheet "<Hero>/<Hero>.md" --ledger "<Hero>/LEDGER.md"
python scripts/tracker.py -c <campaign> status
python scripts/calendar.py -c <campaign> now
python systems/dnd5e/xp.py calc --level 3 --players 2 --monsters "goblin:1/4:3"
python systems/dnd5e/lookup.py spell "fireball"
```

`roll.py` — единственный разрешённый путь для броска за столом: он сразу пишет строку в `ROLLS.md`. Пачка бросков в обмене — `deliver.py`: он пишет все строки и отдаёт блоки `open` и `[hidden] … [/hidden]`. `combat_state.py` держит runtime `state/COMBAT.md`; `lint_run.py` проверяет доставку бросков, стартовые заглушки, `[hidden]`, сцены/время, часы и хронологию после прогона; `lint_build.py` — межфайловую сборку модуля. В registry-модуле `items.py` — единственный писатель реестра вещей/денег и выписки `INVENTORY`; `items.py seed` засевает стартовые вещи, `items.py import-sheet --id-map` даёт читаемые ID (`sword-001`, `wallet-004`); в legacy — `inventory.py`. Подробный синтаксис — в `ref/scripts.md`.

`registry.py` — реестры НПЦ и мест, время, «кто где» и карта переходов; `brief.py` — компактные read-only выборки по модулю. Оба описаны в `ref/scripts.md`, схема — в `ref/data-model.md`.

### SRD-датасет

Датасет не хранится в git: он генерируется и попадает в `systems/dnd5e/data/`.

```bash
python -m pip install pyyaml
python systems/dnd5e/build_srd.py
```

Или обновление из upstream:

```bash
python systems/dnd5e/sync_srd.py
```

Без датасета `lookup.py` не работает; остальная игра работает.

## Windows

- Используйте `python`, а не `python3`.
- Если кириллица в выводе ломается: `set PYTHONIOENCODING=utf-8` (PowerShell: `$env:PYTHONIOENCODING='utf-8'`).
- Пути в `paths.md` можно писать в Windows-формате: `D:\RPG`.

## Тесты и git-хуки

Юнит-тесты скриптов и контрактные проверки документации:

```bash
python -m unittest discover -s tests
```

Что именно проверяется и чего эти тесты не ловят — `TESTING.md`.

CI (`.github/workflows/smoke.yml`) запускает те же проверки на каждый push и pull request. Чтобы узнавать о падении до GitHub, включите локальные хуки один раз:

```bash
python scripts/install_hooks.py
```

- `pre-commit` — юнит-тесты перед коммитом;
- `pre-push` — компиляция скриптов, dice smoke, юнит-тесты и XP smoke перед пушем.

Обход на один раз: `git commit --no-verify` или `git push --no-verify`. Подробнее — `.githooks/README.md`.

## Лицензия и атрибуция

Проект распространяется под [AGPL-3.0-or-later](LICENSE). Copyright (c) 2026 Neural Initiative LLC; изменения этого форка — под той же лицензией.

Проект основан на [open-tabletop-gm](https://github.com/Bobby-Gray/open-tabletop-gm). Атрибуция upstream и источников SRD — в [NOTICE](NOTICE).

D&D — торговая марка Wizards of the Coast. Проект не связан с Wizards of the Coast и не одобрен ими.

## Участие

Issues и pull requests приветствуются. Сейчас принимаются изменения, проверенные на D&D 5e. Для новой системы сначала нужен протестированный `systems/<system>/system.md`; непроверенные модули не добавляются.

---

## English

**Master Skills** is a solo tabletop GM skill for **D&D 5e**, built for OpenCode and other file-capable LLM agents. One router skill, focused procedures for prep and play, persistent Markdown campaign files, and local Python scripts for dice, combat, tracking, calendar and SRD lookup.

It is a derivative of [open-tabletop-gm](https://github.com/Bobby-Gray/open-tabletop-gm) (v0.18.0, commit `9d5acb6`). The `systems/` and `scripts/` directories come from that project; the narrative procedures were reworked here. Only D&D 5e is included and verified in this repository.

### Install

```bash
git clone https://github.com/<your-account>/master-skills.git
```

Put the folder at `.opencode/skills/master-skills` (recommended) or register it explicitly:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["./master-skills"],
  "instructions": ["master-skills/paths.md"]
}
```

Set `GM_CAMPAIGN_ROOT` to the parent of your `campaigns/` directory, then edit `paths.md`:

```bash
export GM_CAMPAIGN_ROOT=~/open-tabletop-gm   # bash
setx GM_CAMPAIGN_ROOT "D:\RPG"               # Windows, persistent
```

Start a new conversation and invoke the skill as `@master-skills`.

### Requirements

Python 3.10+ is required. Game scripts have no third-party dependencies; `PyYAML` is only for the SRD build.

- **Windows:** install from [python.org](https://www.python.org/downloads/windows/) or run `winget install Python.Python.3.12`; enable **Add python.exe to PATH**; check `python --version`.
- **macOS:** `brew install python`; check `python3 --version`.
- **Linux (Debian/Ubuntu):** `sudo apt install python3 python3-pip`; check `python3 --version`.
- If `python` is not found, use `python3` (or `py` on Windows).

Quick check:

```bash
python scripts/dice.py d20+5
```

The SRD dataset is required for `lookup.py`. Build it once after cloning:

```bash
python -m pip install pyyaml
python systems/dnd5e/build_srd.py
python systems/dnd5e/lookup.py spell "fireball"
```

It is generated from upstream sources, not committed, and requires internet access.

### Create and run a module

After the skill is connected and `GM_CAMPAIGN_ROOT` is set, start a new conversation and invoke `@master-skills`.

1. Create a hero if needed:

   ```text
   @master-skills Create a D&D 5e character.
   Campaign: Silver Reach.
   Name: Ronan. Half-elf paladin, level 5.
   ```

   The skill asks about concept, appearance, personality, equipment, and each starting choice. It offers options first and always allows your own version; the sheet is written only after you confirm.

2. Create a module:

   ```text
   @master-skills Create a D&D 5e module.
   Campaign: Silver Reach. Hero: Ronan.
   Idea: a sealed mining settlement, a missing silver vein, a conflict with a mining company.
   Tone: dark fantasy, investigation and social scenes over combat.
   Level 5. Limit: 3–4 nodes.
   ```

   The skill asks setup questions (tone, lethality, rolls, pacing, number of “Fate” uses per module, `DM-TRACE` mode) and writes the module to:

   ```text
   <GM_CAMPAIGN_ROOT>/campaigns/<Campaign>/<Hero>/<N>-<slug>/
   ```

3. Start play:

   ```text
   @master-skills Start the module. Give me the opening.
   ```

4. Pause or return:

   ```text
   @master-skills We continue the module. Give me a recap.
   ```

   There is no separate end-of-play step: `STATE.md`, `CHRONICLE.md`, `ROLLS.md` and the character sheet are updated as play goes. On return the skill audits the logs, fills missing chronicle lines and gives a three-point recap. When the module is over: `@master-skills Close the module.`

The skill creates and updates the campaign files; you do not need to prepare them by hand.

### License

[AGPL-3.0-or-later](LICENSE). Derived from open-tabletop-gm; see [NOTICE](NOTICE). D&D is a trademark of Wizards of the Coast; this project is not affiliated with or endorsed by Wizards of the Coast.
