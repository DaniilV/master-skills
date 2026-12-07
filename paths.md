# Installation paths

These are defaults. After installation, edit this file so the agent knows where your data lives. Keep it short: it is loaded as an instruction on every run.

- **Skill base:** the directory that contains this file and `SKILL.md`. All `build/`, `run/`, `ref/`, `scripts/`, `templates/` and `systems/` paths are relative to it.
- **Campaign data root:** the `GM_CAMPAIGN_ROOT` environment variable. Scripts append `/campaigns` themselves. Default: `~/open-tabletop-gm`. Example: `GM_CAMPAIGN_ROOT=~/open-tabletop-gm`; on Windows: `GM_CAMPAIGN_ROOT=D:\RPG`.
- **Campaigns:** `<GM_CAMPAIGN_ROOT>/campaigns/<Campaign>/`.
- **Active campaign:** not fixed; use the character and module named by the user. If none is named, ask.
- **Characters:** per-hero sheets live in each hero's folder (`<Campaign>/<Hero>/<Hero>.md`); there is no single global roster file.
- **Campaign layout:** `<Hero>/<Hero>.md` + `<Hero>/SAGA.md` + `<Hero>/LEDGER.md` + `<Hero>/<N>-<slug>/`. Older campaigns may use the framework layout: `state.md`, `world.md`, `npcs.md`, `npcs-full.md`, `session-log.md`, `characters/<Name>.md`.
- **Source of truth:** `table-contract.md` for table rules; `ref/state-files.md` for file owners; module files (`DM-BIBLE.md`, `PLAN.md`, `MAP.md`, `NPC-CAST.md`, `KNOWLEDGE.md`, `STATE.md`, `TRANSCRIPT.md`, `CHRONICLE.md`, `DEVIATIONS.md`) for canon; `<Hero>/LEDGER.md` for the history of money and equipment operations; `scripts/inventory.py` is the single writer of the sheet's `INVENTORY` block and the ledger (the block stays the current state). If an older module has `SESSION-PLAN.md` / `SESSION-LOG.md`, read them as legacy aliases for `PLAN.md` / `CHRONICLE.md`, do not create new ones.
- **SAGA:** `<Hero>/SAGA.md` — DM-facing память кампании между модулями: итог каждого модуля, постоянные НПЦ, фракции, места, долги и открытые нити со ссылками. Не канон и не хроника; детали — в файлах модулей. Читается при создании следующего модуля, обновляется в `run/module-end`.
- **PLAYER-BRIEF:** стартовая предыстория модуля, а не хроника. В ходе игры не обновляется; добытая улика — в `CLUE-MAP → Найдено`, знание НПЦ — в `KNOWLEDGE.md`, события — в `CHRONICLE.md`/`TRANSCRIPT.md`.
- **DM-TRACE:** optional audit log; default `off`. Per-campaign mode in the `STATE.md` header: `**DM-TRACE:** off|compact|debug`. `off` means do not create, read or update `DM-TRACE.md`; `debug` is a full field audit (12–16 lines), and test runs use `debug`.
- **Scripts:** `<skill-base>/scripts/` and `<skill-base>/systems/dnd5e/`.
- **Display companion:** not included. Do not call `display/`, `send.py` or `push_stats.py`.
- **Other systems:** only D&D 5e is included and verified. If a campaign declares another system, stop and tell the user it is not supported.
