#!/usr/bin/env python3
"""
resolve.py — D&D 5e decisions, kept out of the generic roller.

`scripts/roll.py` only rolls and logs; `scripts/deliver.py` only splits a batch.
Everything that needs the system — initiative ties, weapon range, rage,
contests, morale — lives here:

    python systems/dnd5e/resolve.py --module <m> init \
        --scene 2 --npcs npc-wolf-pack:2
    python systems/dnd5e/resolve.py --module <m> attack \
        --scene 2 --weapon "Метательное копьё" --target npc-wolf-pack:1 \
        --dist 60 --rage
    python systems/dnd5e/resolve.py --module <m> contest \
        --scene 3 --who npc-senn --skill perception --against-roll 35
    python systems/dnd5e/resolve.py --module <m> morale \
        --scene 3 --npc npc-wolf-pack

The resolver reads the hero sheet and the NPC statblocks, decides the notation,
mode and DC, and writes the row through `roll.perform_roll` / `append_initiative`.
It never narrates. The output line is what goes into the outbox; `--json` is for
tooling.

Sheet/statblock parsing is deliberately narrow: the attack table, DEX/CON, AC,
HP, the fenced `yaml statblock` (ac, hp_max, dex_mod, attacks, skills, morale).
If a card uses a different shape, the resolver says so instead of guessing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import combat as combatmod  # noqa: E402
import roll as rollmod  # noqa: E402
from gmdata import GmError, Registry, WhereStore, read_text  # noqa: E402

NON_HERO = {
    "README", "STATE", "DM-BIBLE", "PLAN", "MAP", "KNOWLEDGE", "HANDOUTS",
    "TRANSCRIPT", "ROLLS", "DEVIATIONS", "CHRONICLE", "SESSION-ZERO",
    "PLAYER-BRIEF", "SAGA", "DM-TRACE", "CLUE-MAP", "EPILOGUE",
    "MANIFEST", "PROCEDURE", "PLAYER-INSTRUCTIONS", "NPC-CAST", "npcs",
    "npcs-full", "world", "session-log", "SESSION-PLAN", "SESSION-LOG",
}

SKILL_ALIASES = {
    "восприятие": "perception", "скрытность": "stealth",
    "проницательность": "insight", "атлетика": "athletics",
    "выживание": "survival", "запугивание": "intimidation",
    "убеждение": "persuasion", "обман": "deception",
    "обращение с животными": "animal handling", "природа": "nature",
    "медицина": "medicine", "расследование": "investigation",
    "история": "history", "магия": "arcana", "религия": "religion",
    "выступление": "performance", "ловкость рук": "sleight of hand",
    "акробатика": "acrobatics",
}


def _find_sheet(module: Path) -> Path:
    folders = [module]
    if (module.parent / "player-view").is_dir():
        folders.append(module.parent)
    for folder in folders:
        for path in sorted(folder.glob("*.md")):
            if path.stem in NON_HERO:
                continue
            if re.search(r"^#\s+\S", read_text(path), re.MULTILINE):
                return path
    raise GmError("hero sheet not found; pass --pc <sheet.md>")


def _mod(cell: str) -> int:
    m = re.search(r"([+-]?\d+)", cell.strip())
    if not m:
        raise GmError(f"no modifier in {cell!r}")
    return int(m.group(1))


def read_sheet(path: Path) -> dict:
    text = read_text(path)
    name_m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    name = name_m.group(1).strip() if name_m else path.stem
    # PC display name: "МУНЗИР" -> "Мунзир"; keep already-mixed names as-is.
    name = name.title() if name.isupper() else name

    stats: dict[str, int] = {}
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        head = cells[0].lower()
        for key, needle in (("dex", "ловкость"), ("con", "телосложение"),
                            ("str", "сила"), ("wis", "мудрость")):
            if needle in head and key not in stats:
                for cell in cells[2:]:
                    if re.fullmatch(r"[+-]\d+", cell):
                        stats[key] = int(cell)
                        break
    if "dex" not in stats or "con" not in stats:
        raise GmError(f"{path}: cannot read DEX/CON modifier from the stat table")

    ac_m = re.search(r"\*\*Защита \(AC\):\*\*\s*(\d+)", text)
    hp_m = re.search(r"\*\*Здоровье:\*\*\s*(\d+)\s*/\s*(\d+)", text)
    lvl_m = re.search(r"\*\*Класс:\*\*\s*\S+\s+(\d+)", text)
    ac = int(ac_m.group(1)) if ac_m else 10
    hp = int(hp_m.group(1)) if hp_m else 1
    hp_max = int(hp_m.group(2)) if hp_m else hp
    level = int(lvl_m.group(1)) if lvl_m else 1

    attacks = _read_attack_table(text)
    return {"path": str(path), "name": name, "ac": ac, "hp": hp,
            "hp_max": hp_max, "level": level, **stats, "attacks": attacks}


def _read_attack_table(text: str) -> list[dict]:
    m = re.search(r"(?ims)^##\s*Атаки\s*$(.*?)(?=^##\s|\Z)", text)
    if not m:
        raise GmError("sheet has no '## Атаки' table")
    out: list[dict] = []
    for line in m.group(1).splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        raw_name, bonus, damage, notes = cells[:4]
        if raw_name.lower().startswith("оружие") or set(raw_name) <= {"-", ":", " "}:
            continue
        name = re.sub(r"[*_]", "", raw_name)
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
        bm = re.search(r"([+-]?\d+)", bonus)
        dm = re.search(r"\d*d\d+(?:\s*[+-]\s*\d+)?", damage, re.I)
        if not name or not bm or not dm:
            continue
        out.append({
            "name": name,
            "bonus": int(bm.group(1)),
            "damage": re.sub(r"\s+", "", dm.group(0)),
            "notes": notes,
        })
    if not out:
        raise GmError("sheet has an '## Атаки' table but no parsable weapons")
    return out


def parse_statblock(body: str) -> dict:
    """A narrow parser for the fenced ```yaml statblock block."""
    m = re.search(r"```yaml\s+statblock\s*\n(.*?)```", body, re.S)
    if not m:
        return {}
    lines = m.group(1).splitlines()
    flat: dict[str, object] = {}
    sections: dict[str, list[str]] = {}
    i = 0
    while i < len(lines):
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        if raw[0] not in " -" and ":" in raw:
            key, value = raw.split(":", 1)
            value = value.strip()
            if value:
                flat[key.strip()] = _scalar(value)
                i += 1
                continue
            # nested section: collect indented lines
            body_lines: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and nxt[0] not in " -":
                    break
                body_lines.append(nxt)
                i += 1
            sections[key.strip()] = body_lines
            continue
        i += 1

    skills: dict[str, int] = {}
    for raw in sections.get("skills", []):
        if ":" in raw:
            k, v = raw.split(":", 1)
            try:
                skills[k.strip().lower()] = int(v.strip())
            except ValueError:
                pass
    flat["skills"] = skills

    morale: dict[str, str] = {}
    for raw in sections.get("morale", []):
        if ":" in raw:
            k, v = raw.split(":", 1)
            morale[k.strip().lower()] = v.strip().strip('"')
    if morale:
        flat["morale"] = morale

    attacks: list[dict] = []
    item: dict | None = None
    for raw in sections.get("attacks", []):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("- "):
            if item:
                attacks.append(item)
            item = {}
            line = line[2:].strip()
        if ":" in line and item is not None:
            k, v = line.split(":", 1)
            item[k.strip().lower()] = v.strip().strip('"')
    if item:
        attacks.append(item)
    if attacks:
        for a in attacks:
            for key in ("bonus",):
                if key in a:
                    try:
                        a[key] = int(a[key])
                    except ValueError:
                        pass
        flat["attacks"] = attacks
    return flat


def _scalar(raw: str) -> object:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    if raw in ("{}",):
        return {}
    if raw in ("[]",):
        return []
    return raw


def _card(module: Path, npc_id: str) -> tuple[object, dict]:
    reg = Registry(module)
    card = reg.get("npc", npc_id)
    return card, parse_statblock(card.body)


def _roll(log: Path, scene: str, who: str, check: str, *, notation: str,
          vs: str, dc: int | None, dmg: str = "", note: str = "",
          secret: bool) -> dict:
    return rollmod.perform_roll(
        log, scene, who, check, notation=notation, vs=vs, dc=dc, dmg=dmg,
        note=note, secret=secret, system="dnd5e")


def _weapon(sheet: dict, name: str) -> dict:
    hits = [a for a in sheet["attacks"]
            if a["name"].casefold() == name.casefold()]
    if len(hits) == 1:
        return hits[0]
    partial = [a for a in sheet["attacks"] if name.casefold() in a["name"].casefold()]
    if len(partial) == 1:
        return partial[0]
    known = ", ".join(a["name"] for a in sheet["attacks"])
    raise GmError(f"weapon not found: {name!r}; sheet has: {known}")


def _add_flat(notation: str, amount: int) -> str:
    m = re.fullmatch(r"(\d*d\d+)([+-]\d+)?", notation)
    if not m:
        return notation
    base, flat = m.group(1), int(m.group(2) or 0)
    return f"{base}{flat + amount:+d}"


def _range(notes: str) -> tuple[int, int] | None:
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*фт", notes, re.I)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _sidekick_hp(card, sb: dict, module: Path) -> tuple[int, int]:
    """A sidekick's current HP lives on its sheet, not in the card.

    `resolve.py` starts NPCs at full HP. A companion with a full sheet is not an
    anonymous NPC: if the card links `sheet: Name.md`, the sheet's
    `**HP:** X/Y` header wins, so a wounded sidekick enters the next fight
    wounded instead of silently healing between scenes.
    """
    full = int(sb.get("hp_max", 1))
    link = str(card.meta.get("sheet") or "").strip()
    if not link:
        return full, full
    for base in (module.parent, module):
        path = (base / link)
        if not path.exists():
            continue
        try:
            text = read_text(path)
        except GmError:
            break
        m = re.search(r"\*\*HP:\*\*\s*(\d+)\s*/\s*(\d+)", text)
        if m:
            return int(m.group(1)), int(m.group(2))
    return full, full


def cmd_init(args, module: Path) -> dict:
    sheet = read_sheet(Path(args.pc) if args.pc else _find_sheet(module))
    combatants = [{
        "name": sheet["name"], "dex_mod": sheet["dex"], "hp": sheet["hp"],
        "max_hp": sheet["hp_max"], "ac": sheet["ac"], "type": "pc",
    }]
    specs: list[str] = []
    if args.npcs:
        specs = [s for s in args.npcs.split(",") if s.strip()]
    elif args.loc:
        reg = Registry(module)
        for row in WhereStore(module).get(place=args.loc):
            status = str(row.get("status") or "").lower()
            if any(w in status for w in ("мёртв", "вне сцены", "пропал")):
                continue
            specs.append(str(row["npc"]))
    else:
        raise GmError("init needs --npcs 'id:count,...' or --loc <loc-id>")
    for spec in specs:
        npc_id, _, count = spec.strip().partition(":")
        count = int(count or 1)
        card, sb = _card(module, npc_id)
        if not sb:
            raise GmError(f"{npc_id}: no fenced yaml statblock")
        for i in range(count):
            base_name = re.sub(r"\s*\(\d+\)\s*$", "", card.name)
            name = base_name if count == 1 else f"{base_name} {i + 1}"
            hp, hp_max = _sidekick_hp(card, sb, module)
            combatants.append({
                "name": name,
                "dex_mod": int(sb.get("dex_mod", 0)),
                "hp": hp,
                "max_hp": hp_max,
                "ac": int(sb.get("ac", 10)),
                "type": "npc",
            })
    ordered = combatmod.initiative_order(combatants, "dnd5e")
    log = Path(args.log)
    rollmod.append_initiative(log, args.scene, ordered, "dnd5e",
                              args.visibility)
    ties = []
    for left, right in zip(ordered, ordered[1:]):
        if (left["initiative"] == right["initiative"]
                and left.get("dex_mod", 0) == right.get("dex_mod", 0)):
            ties.append(f"{left['name']}/{right['name']}")
    print("Порядок ходов: " + "; ".join(
        f"{i}. {c['name']}" for i, c in enumerate(ordered, 1)))
    if ties:
        print("ничья: " + ", ".join(ties) +
              " — DEX равен; порядок решает DM и записывает причину")
    print("STATE_JSON: " + json.dumps(ordered, ensure_ascii=False))
    return {"command": "resolve init", "order": [c["name"] for c in ordered],
            "ties": ties, "state": ordered}


def cmd_attack(args, module: Path) -> dict:
    sheet = read_sheet(Path(args.pc) if args.pc else _find_sheet(module))
    weapon = _weapon(sheet, args.weapon)
    notes = str(weapon["notes"])
    damage = str(weapon["damage"])
    mode = ""
    warnings: list[str] = []
    rng = _range(notes)
    if args.dist:
        if not rng:
            warnings.append("в листе нет дальности оружия; проверь помеху вручную")
        elif args.dist > rng[1]:
            raise GmError(f"дистанция {args.dist} фт больше предела {rng[1]} фт")
        elif args.dist > rng[0]:
            mode = "dis"
            warnings.append(f"дальняя дистанция {args.dist} фт: помеха")
    if args.adv and args.dis:
        raise GmError("--adv and --dis cancel; pick one")
    if args.dis:
        mode = "dis"
    elif args.adv:
        mode = "adv"
    if args.rage:
        if "метательное" in notes.lower() and args.dist:
            warnings.append("ярость не даёт +2 к брошенному оружию; урон без бонуса")
        else:
            m = re.search(r"в ярости\s*\+(\d+)", notes, re.I)
            if m:
                damage = _add_flat(damage, int(m.group(1)))
            else:
                warnings.append("в листе у оружия нет пометки «в ярости +N»; "
                                "бонус не добавлен")
    target_id = (args.target or "").split(":")[0]
    if not target_id:
        raise GmError("attack needs --target npc-id")
    card, sb = _card(module, target_id)
    ac = int(sb.get("ac", 10))
    notation = f"d20{weapon['bonus']:+d}" + (f" {mode}" if mode else "")
    note = "; ".join(warnings)
    res = _roll(Path(args.log), args.scene, sheet["name"],
                f"Атака: {weapon['name']}", notation=notation, vs="attack",
                dc=ac, dmg=damage, note=note, secret=False)
    print(res["line"])
    for w in warnings:
        print(f"warning: {w}")
    return {"command": "resolve attack", "line": res["line"],
            "target": card.name, "ac": ac, "weapon": weapon["name"],
            "warnings": warnings, "rows": res["rows"]}


def _roll_total(module: Path, index: int) -> int:
    path = module / "ROLLS.md"
    if not path.exists():
        raise GmError("ROLLS.md not found; --against-roll needs a logged roll")
    from gmdata import parse_tables
    for table in parse_tables(read_text(path)):
        heads = [h.strip().lower() for h in table["header"]]
        if "#" not in heads or not any("итог" in h for h in heads):
            continue
        i_id = heads.index("#")
        i_total = next(i for i, h in enumerate(heads) if "итог" in h)
        for row in table["rows"]:
            if row[i_id].strip() == str(index):
                try:
                    return int(row[i_total].strip())
                except ValueError:
                    raise GmError(f"ROLLS #{index}: bad total "
                                  f"{row[i_total]!r}") from None
    raise GmError(f"ROLLS #{index} not found")


def cmd_contest(args, module: Path) -> dict:
    skill = SKILL_ALIASES.get(args.skill.strip().lower(), args.skill.strip().lower())
    card, sb = _card(module, args.who)
    skills = sb.get("skills") or {}
    bonus = int(skills.get(skill, 0))
    dc = _roll_total(module, args.against_roll) if args.against_roll else args.dc
    if dc is None:
        raise GmError("contest needs --against-roll #N or --dc N")
    notation = f"d20{bonus:+d}"
    res = _roll(Path(args.log), args.scene, card.name,
                f"{skill} против #{args.against_roll}" if args.against_roll
                else f"{skill}", notation=notation, vs="check", dc=int(dc),
                note="состязание", secret=True)
    print(f"DC {dc}" + (f" (#{args.against_roll})" if args.against_roll else "")
          + f" — {res['line']}")
    return {"command": "resolve contest", "dc": dc, "line": res["line"],
            "rows": res["rows"]}


def cmd_morale(args, module: Path) -> dict:
    card, sb = _card(module, args.npc)
    morale = sb.get("morale") or {}
    kind = str(morale.get("type") or "none").lower()
    if kind == "none":
        print(f"{card.name}: морали нет — не отступает автоматически")
        return {"command": "resolve morale", "type": "none"}
    if kind == "threshold":
        print(f"{card.name}: порог — {morale.get('trigger') or '—'}; "
              f"проверь HP/условие, броска нет")
        return {"command": "resolve morale", "type": "threshold",
                "trigger": morale.get("trigger")}
    bonus = int(morale.get("check") or args.bonus or 0)
    dc = args.dc if args.dc is not None else 10
    res = _roll(Path(args.log), args.scene, card.name,
                f"Мораль: {morale.get('trigger') or args.trigger or 'проверка'}",
                notation=f"d20{bonus:+d}", vs="check", dc=dc, secret=True)
    print(f"{card.name}: {res['line']}")
    return {"command": "resolve morale", "type": "check", "line": res["line"],
            "rows": res["rows"]}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="resolve.py",
                                description="D&D 5e initiative/attack/contest/morale")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)

    s = sub.add_parser("init", help="roll initiative and print the order")
    s.add_argument("--scene", required=True)
    s.add_argument("--pc", help="hero sheet; default: auto-find")
    s.add_argument("--npcs", help="'npc-id:count,...'")
    s.add_argument("--loc", help="all active NPCs at this place")
    s.add_argument("--visibility", choices=["open", "order", "hidden"],
                   default="order")
    s.add_argument("--log", default="", help="default: <module>/ROLLS.md")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("attack", help="PC attack from the sheet")
    s.add_argument("--scene", required=True)
    s.add_argument("--pc")
    s.add_argument("--weapon", required=True)
    s.add_argument("--target", required=True, help="npc-id[:index]")
    s.add_argument("--dist", type=int, default=0)
    s.add_argument("--rage", action="store_true")
    s.add_argument("--adv", action="store_true")
    s.add_argument("--dis", action="store_true")
    s.add_argument("--log", default="")
    s.set_defaults(func=cmd_attack)

    s = sub.add_parser("contest", help="NPC check against a PC roll")
    s.add_argument("--scene", required=True)
    s.add_argument("--who", required=True, help="npc-id")
    s.add_argument("--skill", required=True)
    s.add_argument("--against-roll", type=int, dest="against_roll")
    s.add_argument("--dc", type=int)
    s.add_argument("--log", default="")
    s.set_defaults(func=cmd_contest)

    s = sub.add_parser("morale", help="read the statblock morale")
    s.add_argument("--scene", required=True)
    s.add_argument("--npc", required=True)
    s.add_argument("--trigger", default="")
    s.add_argument("--dc", type=int)
    s.add_argument("--bonus", type=int, default=0)
    s.add_argument("--log", default="")
    s.set_defaults(func=cmd_morale)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = Path(args.module).expanduser()
    if not module.is_dir():
        print(f"resolve: module not found: {module}", file=sys.stderr)
        return 2
    module = module.resolve()
    if not getattr(args, "log", ""):
        args.log = str(module / "ROLLS.md")
    try:
        obj = args.func(args, module)
    except GmError as exc:
        print(f"resolve: {exc}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
