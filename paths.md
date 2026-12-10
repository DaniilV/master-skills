# Installation paths

These are defaults. After installation, edit this file so the agent knows where your data lives. Keep it short: it is loaded as an instruction on every run.

- **Skill base:** the directory containing this file and `SKILL.md`. All `build/`, `run/`, `ref/`, `scripts/`, `templates/` and `systems/` paths are relative to it.
- **Campaign data root:** `GM_CAMPAIGN_ROOT`. Scripts append `/campaigns` themselves. Default: `~/open-tabletop-gm`. Examples: `GM_CAMPAIGN_ROOT=~/open-tabletop-gm`; on Windows `GM_CAMPAIGN_ROOT=D:\RPG`.
- **Campaigns:** `<GM_CAMPAIGN_ROOT>/campaigns/<Campaign>/`.
- **Active campaign:** not fixed; use the character and module named by the user. If none is named, ask.
- **Characters:** each hero sheet is `<Campaign>/<Hero>/<Hero>.md`; there is no global roster file. A sidekick with a full sheet keeps it next to the hero's (`<Campaign>/<Name>.md`); that sheet is canon, its `registry/npcs/` card is a mirror. One file, Latin name (`Tobr.md`); a Cyrillic twin (`Тобр.md`) is a defect.
- **Campaign layout:** `<Hero>/<Hero>.md` + `<Hero>/SAGA.md` + `<Hero>/<N>-<slug>/`.
- **Module layout:** core files (`DM-BIBLE.md`, `PLAYER-BRIEF.md`, `SESSION-ZERO.md`, `PLAN.md`, `MAP.md`, `CLUE-MAP.md`, `KNOWLEDGE.md`, `STATE.md`, `HANDOUTS.md`, `TRANSCRIPT.md`, `ROLLS.md`, `DEVIATIONS.md`, `CHRONICLE.md`, optional `DM-TRACE.md`); `registry/{npcs,places,scenes,clocks}/`; `state/{WHERE,MOVES,TIME-LOG,ITEMS,LEDGER,CLOCK-LOG,SOCIAL,INTENTS,COMBAT}.md`.
- **Outbox:** `<module>/_out/d<day>-<HHMM>.md` (e.g. `d3-1810.md`; `-b` if two exchanges share a minute) — the player-facing message before sending. The name is a scratch name from the scene clock; `lint_send.py` gates it, `note.py transcript --dm-file` logs the same file. `[hidden]` never goes here.
- **Post format:** `ref/post.md` — what the player-facing message is made of (fiction, open rolls, `[OOC]`, hidden blocks, the gate). One place for that contract; procedures point to it.
- **Source of truth:** `table-contract.md` for table rules; `systems/<system>/system.md` for mechanics; `ref/state-files.md` for file owners; `ref/data-model.md` for storage schema. Canon lives in the module files above; `PLAN.md` is an intent board, not canon.
- **Items and money:** `items.py` is the only writer of `state/ITEMS.md`, `state/LEDGER.md` and the sheet's `INVENTORY` excerpt; `items.py history/check` for history and reconciliation.
- **Spell slots:** `slots.py` is the only writer of the sheet's `SLOTS` block; the `[OOC]` slot line is that script's output, and `lint_send.py` rejects a line that disagrees with the sheet.
- **Where and time:** `state/WHERE.md` via `registry.py where`; `**Time:**` in `STATE.md` via `registry.py time`.
- **SAGA:** `<Hero>/SAGA.md` — DM-facing campaign memory between modules: each module's outcome, recurring NPCs, factions, places, debts and open threads. Lines are self-contained (who, status, what they want); links are optional and only to files that exist (`NPC-CAST.md` in legacy modules, `registry/npcs/` in registry mode). Not canon or chronicle; details stay in module files. Read when building the next module; updated in `run/module-end`.
- **PLAYER-BRIEF:** starting backstory of a module, not a chronicle. Frozen during play; found clues go to `CLUE-MAP → Найдено`, NPC knowledge to `KNOWLEDGE.md`, events to `CHRONICLE.md`/лог.
- **DM-TRACE:** optional audit log, default `off`. Mode in the `STATE.md` header: `**DM-TRACE:** off|compact|debug`. `off` — do not create, read or update `DM-TRACE.md`; `debug` — full field audit (12–16 lines); test runs use `debug`.
- **Scripts:** `<skill-base>/scripts/` and `<skill-base>/systems/dnd5e/`.
- **Display companion:** not included. Do not call `display/`, `send.py` or `push_stats.py`.
- **Other systems:** only D&D 5e is included and verified. If a campaign declares another system, stop and tell the user it is not supported.
