# System Module — D&D 5e

Read this file when mechanics are needed — combat, character, rules questions. It defines the mechanical rules, character structure, and dice conventions for D&D 5th Edition. Everything here is specific to 5e — generic GM principles are in `SKILL.md`.

---

## Runtime Hooks

> Generic procedures call these hooks. D&D 5e specifics live here, not in
> `run/*`. The `2014`/`2024` differences are noted where they matter.

| Hook | D&D 5e |
|---|---|
| `resolution` | d20 + ability modifier + proficiency (if proficient) vs DC, AC or save DC. A contest's DC is the other side's check total (record it as `9 (#35)`), never an invented number. Ranged/thrown attacks beyond normal range are at disadvantage; beyond long range they are impossible. Rage adds +2 only to melee weapon attacks using Strength — not to a thrown javelin. |
| `modifiers` | Advantage/disadvantage = roll 2d20, keep the higher/lower. Bonuses and penalties stack per 5e. |
| `critical` | Natural 20 on an attack = critical hit: roll damage dice twice, add modifiers once. Dice that are part of the attack's damage are doubled; separate riders are doubled only if their rule says so. |
| `fumble` | None. Natural 1 on an attack = automatic miss. No equipment damage or critical fumble unless the table records it as a house rule. |
| `initiative` | d20 + DEX modifier; highest first. Ties: higher DEX; if still tied, the DM decides and records the reason in `ROLLS`. Player-facing: the order only, not the numbers (policy B); initiative rolls are logged `скрытый`, with full numbers in `ROLLS.md`. |
| `defense` | AC = 10 + DEX (if unarmored) + armor/shield; attacks target AC. |
| `health` | HP; damage reduces HP; temporary HP is tracked separately. |
| `defeat` | 0 HP = unconscious; death saves 3 successes/failures; death by player choice or after 3 failures. |
| `conditions` | **2014:** exhaustion 1 = disadvantage on ability checks. **2024:** exhaustion 1 = −2 to d20 tests and −5 ft speed per level. Other conditions per the Conditions table. |
| `morale` | Optional table rule: when the leader falls, half the group is down, or the group is bloodied, roll d20 + morale modifier vs DC 10–15; failure = retreat or surrender. `threshold` in a statblock is a condition (e.g. 4 HP), no roll; `none` = no automatic retreat. No morale stat = no automatic retreat. |
| `surprise` | Determine before initiative. There is no surprise round: roll initiative for all. A surprised creature cannot move, act or react on its first turn, and cannot take reactions until that turn ends. Do not give a free attack before initiative and then a normal turn in round 1. |
| `auto_detection` | Passive Perception/Investigation = 10 + modifier (+5 with advantage, −5 with disadvantage). |
| `rest` | Short rest 1 hour (player chooses any number of Hit Dice, including zero; DM asks and does not auto-spend); long rest 8 hours (HP, Hit Dice, slots, exhaustion −1). 2024: all Hit Dice on a long rest. |
| `resources` | Spell slots, Hit Dice, class resources, Inspiration; module resources (Fate/Luck) are set in `SESSION-ZERO.md`. |
| `advancement` | XP thresholds or milestones; see `systems/dnd5e/advancement.md` for the full level-up procedure: HP method (average/roll), Hit Dice, features, ASI, spells and `character.py levelup --hp-bonus N`. |
| `statblock` | AC, HP, attacks, saves, skills, senses, traits, optional morale. Keep it as a structured block in the NPC card; live HP/status/conditions go to `state/COMBAT.md` via `combat_state.py`, not back into the card. |
| `encounter_budget` | Solo heuristic: rounds-to-drop and damage-per-round; see `build/encounter.md`. |

### Resolver

`systems/dnd5e/resolve.py` applies these hooks for initiative, attacks, contests and morale: it reads the hero sheet and the NPC statblocks, decides the notation/mode/DC, and writes through `roll.py` (`init/attack/contest/morale`). `scripts/roll.py` stays system-agnostic; do not add 5e arithmetic there.

### Module resources in D&D 5e

- **Fate («Судьба»)** — module resource, default 1 per module. The player declares it after a failed roll and before the outcome; reroll any failed d20 test, not damage.
- **Luck («Везучий»)** — 3 points per long rest. Spend one to roll an extra d20 on your attack, check or save and take the better result; or when attacked, roll a d20 and choose whether the attack uses the enemy's result or the new one. Declare after the result, before the outcome.

---

## System Versions

Two ruleset versions are supported. The campaign's chosen version is recorded on the `state.md` header line as `**System Version:** <value>` and read by `paths.campaign_system_version()`.

| Value | Description | Default? |
|-------|-------------|----------|
| `2014` | Classic 5e (Player's Handbook 2014, original SRD). | yes |
| `2024` | 2024 revision (weapon mastery, expanded class features). |  |

`2014` is the default for legacy campaigns predating the field; treat a missing value as `2014`.

Per-version data files (when built) live under `systems/dnd5e/data/`:
- `dnd5e_srd.json` — 2014 dataset
- `dnd5e_srd_2024.json` — 2024 dataset (build via `build_srd.py --version 2024`; see `lookup.py --version`)

System-version-aware scripts (`lookup.py`, `build_srd.py`, etc.) accept a `--campaign <name>` flag (resolves the version from state.md) or an explicit `--version <value>` override. When neither is given, they fall back to `2014`.

---

## Dice Convention

- Most checks, attacks, and saves: `d20 + ability modifier + proficiency bonus (if applicable)` vs a Difficulty Class (DC) or Armor Class (AC)
- Damage: dice expression defined per weapon/spell (e.g. `1d8+3 slashing`)
- Advantage: roll `d20` twice, take higher — `dice.py d20 adv`
- Disadvantage: roll `d20` twice, take lower — `dice.py d20 dis`
- Critical hit on natural 20: double all damage dice

Example inline combat narration:
`Goblin attacks Aldric: d20+4 = 17 vs AC 16 — hit! 1d6+2 = 5 piercing damage`

---

## Combat Round

- **Initiative:** d20 + DEX modifier; highest first. Roll once per combat.
- **Turn:** one action, one bonus action, one reaction, movement up to speed. Extra Attack (fighter/paladin 5+) gives two attacks with the Attack action.
- **Attack:** d20 + ability modifier + proficiency vs AC; natural 20 = critical (double damage dice), natural 1 = automatic miss.
- **Damage:** weapon/spell dice + modifier; apply resistances and immunities.
- **HP:** track on the character sheet; 0 HP = unconscious (death saves) or capture.
- **Resolution requires dice.** No hit, miss, save, or damage without a roll. At the table every roll goes through `scripts/roll.py` (or `scripts/deliver.py` for a batch), which writes the row to `ROLLS.md`.

## Ability Scores

Six scores: **STR, DEX, CON, INT, WIS, CHA**

Modifier = `floor((score - 10) / 2)`. Ranges: score 1 = −5, score 10/11 = +0, score 20 = +5.

Proficiency bonus by level: +2 (1–4), +3 (5–8), +4 (9–12), +5 (13–16), +6 (17–20).

**Generation scripts:**
```bash
python systems/dnd5e/ability-scores.py roll                       # 3 arrays of 4d6kh3
python systems/dnd5e/ability-scores.py pointbuy                   # show 27-point cost table
python systems/dnd5e/ability-scores.py pointbuy --check STR=15 DEX=10 CON=14 INT=8 WIS=12 CHA=13
python systems/dnd5e/ability-scores.py modifiers STR=15 DEX=10 CON=14 INT=8 WIS=12 CHA=13
```

---

## Character Structure

Key fields on every character sheet:

| Field | Notes |
|-------|-------|
| Race / Class / Level | Class determines hit die, features, spell progression |
| HP / Max HP / Temp HP | Hit die = class die (d6–d12) + CON mod per level |
| AC | Armor + DEX mod (if applicable) + shield + magic |
| Proficiency Bonus | See table above |
| Saving Throws | Proficiency in two saves per class |
| Spell Slots | Levels 1–9; used and max tracked per level |
| Hit Dice | Remaining / max; spent on short rest for HP recovery |
| Second Wind | Fighter feature; tracked boolean |
| Death Saves | 3 successes = stable; 3 failures = dead |
| Conditions | See conditions list below |
| Concentration | One sustained spell at a time |
| Inventory | Items, currency, attunement slots |
| XP | Current / threshold for next level |

**Character scripts:**

Pass `--race` (and `--subrace`, where the race has one) and the script applies
the racial ability bonuses itself, printing base / race / final. **Do not add
them by hand before calling it.** The scores you pass are the BASE array; an
unknown race exits non-zero rather than applying nothing, so a typo cannot
produce a sheet that is quietly missing its bonuses.

```bash
python systems/dnd5e/character.py calc --class fighter --level 1 \
    STR=15 DEX=10 CON=14 INT=9 WIS=11 CHA=13 \
    --proficient STR CON Athletics Intimidation

python systems/dnd5e/character.py calc --class cleric --level 1 \
    --race dwarf --subrace hill-dwarf \
    STR=15 DEX=10 CON=14 INT=9 WIS=13 CHA=11

python systems/dnd5e/character.py levelup --class fighter --from 1 --hp-roll 7 --con-mod 2
python systems/dnd5e/character.py xp --level 1 --gained 150
```

---

## XP Thresholds

| Level | XP | Level | XP |
|-------|----|-------|----|
| 2 | 300 | 11 | 85,000 |
| 3 | 900 | 12 | 100,000 |
| 4 | 2,700 | 13 | 120,000 |
| 5 | 6,500 | 14 | 140,000 |
| 6 | 14,000 | 15 | 165,000 |
| 7 | 23,000 | 16 | 195,000 |
| 8 | 34,000 | 17 | 225,000 |
| 9 | 48,000 | 18 | 265,000 |
| 10 | 64,000 | 19 | 305,000 |
|    |        | 20 | 355,000 |

---

## Rests

**Short rest (1 hour):** The player chooses any number of Hit Dice, including zero; the DM asks and does not auto-spend. Roll each spent die + CON mod → recover that much HP. A player may decline; zero is legal. Second Wind and some class features recharge. Advance time: `calendar.py rest short` (timed effects count the hour down; conditions and concentration are not cleared).

**Long rest (8 hours):** A character must have **at least 1 HP** to gain a long rest's benefits — one at 0 HP regains nothing until they are healed or stabilise and recover. Otherwise:
- Regain all lost HP.
- Regain spent Hit Dice: **2014** — up to half the character's total, rounded down, minimum 1; **2024** — all of them. Read `**System Version:**` in state.md.
- Regain all spell slots and most features.
- Reduce **exhaustion by 1** (2014: only if the character has had food and water).
- **Concentration ends** — sleep breaks it. `calendar.py rest long` ends it in the tracker.
- **Lasting conditions stay.** A curse, a disease, a poison with its own duration, petrification — a rest does not cure them, and a character's death-save tally is cleared by regaining HP, not by sleeping. Do **not** run `tracker.py clear` or `clear --all` for a rest.

Advance time: `calendar.py rest long` — it also counts the eight hours down on timed effects, so a one-hour spell cast before the rest has expired when the party wakes.

---

## Death Saves

At 0 HP a PC is unconscious and must roll death saves at the start of each turn (`d20`, no modifiers):
- **10+:** success (3 = stable)
- **9 or lower:** failure (3 = dead)
- **Natural 20:** regain 1 HP, regain consciousness
- **Natural 1:** counts as 2 failures

Track via `tracker.py saves <name> success/failure/stable/reset`

### Defeat: capture vs dying

- **`dying`:** 0 HP, roll death saves as above.
- **`captured` / `stable`:** if the table resolves defeat as capture, the PC is stabilized as part of the capture. Do **not** roll death saves. Record `Defeat state: captured`; `Conditions`: Unconscious (stable) → Restrained. The PC wakes after 1d4 hours or at the start of the next scene. Capture is the cost, not a free save.
- **`dead`:** only by player choice or 3 failed death saves.

---

## Conditions

| Condition | Severity |
|-----------|----------|
| Unconscious, Paralyzed, Petrified, Stunned | Critical (red) |
| Incapacitated, Frightened, Poisoned, Charmed, Exhausted | Warning (amber) |
| Grappled, Restrained, Prone, Blinded, Deafened | Info (blue) |
| Invisible | Buff (green) |

Apply via `tracker.py condition add <name> <condition>`.

---

## Inspiration

Award Inspiration immediately when a player makes a bold roleplay choice, acts on their character's flaws/bonds, or does something that elevates the scene. Say why, then move on. A character can hold only one Inspiration — they lose it if they haven't used it when the next one would be awarded.

---

## SRD Data Lookup

The dataset is not committed. Build it once before using `lookup.py`:

```bash
python -m pip install pyyaml
python systems/dnd5e/build_srd.py
```

The generated dataset covers 1,467 records: spells, equipment, magic items, conditions, monsters, races, subraces, class features.

```bash
python systems/dnd5e/lookup.py spell "fireball"
python systems/dnd5e/lookup.py race "dwarf"            # incl. ability_bonuses
python systems/dnd5e/lookup.py subrace "hill dwarf"    # bonuses STACK on the race's
python systems/dnd5e/lookup.py item "cloak of protection"
python systems/dnd5e/lookup.py feature "sneak attack"
python systems/dnd5e/lookup.py condition "poisoned"
python systems/dnd5e/lookup.py monster "goblin"
python systems/dnd5e/lookup.py monster "dragon" --all
```

Sync dataset from upstream sources when needed:
```bash
python systems/dnd5e/sync_srd.py           # rebuild if upstream has new commits
python systems/dnd5e/sync_srd.py --force   # always rebuild
python systems/dnd5e/build_srd.py --status # show current dataset metadata
```

---

## Bold Play Reward

Award **Inspiration** in the fiction and mark it on the character sheet.

**Hard mechanical trigger (the table-visible backstop for SKILL.md Standard 12).** Alongside the judgment calls, keep one automatic reward so bold play never goes unrewarded because the GM forgot: when a player character rolls a **natural 20** on any d20 test — or a natural 20 to stabilize on a death save — award that character Inspiration on the spot, unless they already hold it (Inspiration does not stack). The natural 20 is a moment everyone at the table sees, which is exactly what makes it a reliable anchor for the reward. Name it in a single beat and move on.
