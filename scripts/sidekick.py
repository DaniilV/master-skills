#!/usr/bin/env python3
"""sidekick.py — keep a sidekick's full sheet and its NPC card in agreement.

WHY THIS EXISTS
---------------
A sidekick is not a plain NPC: it has a full sheet next to the hero's
(`<Campaign>/<Name>.md`) and its own level, HP, resources and conditions. In
the cold-sun run the DM updated the NPC card's "**Сейчас:** HP 29/34" and never
touched the sheet, which still said level 4 / 32 HP. Two files, two answers, no
command to compare them — the same defect class as spell slots.

CONTRACT
--------
The sheet is canon for the character. The card holds role, knowledge and a
mirror statblock for `resolve.py`. The card's statblock must not invent a level
or a maximum HP the sheet disagrees with.

The sheet header carries the machine-readable line:

    **Уровень:** 5 · **HP:** 29/34 · **AC:** 17

Commands:

    sidekick.py status --sheet <Name>/<Name>.md [--json]
    sidekick.py check  --sheet <sheet> --card registry/npcs/npc-x.md
    sidekick.py sync   --sheet <sheet> --card ... [--write]

`check` exits 1 on drift, 2 when the sheet cannot be parsed. `sync` without
`--write` is a dry run that prints the same diff.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gmdata import GmError, atomic_write, read_text  # noqa: E402

LEVEL_RE = re.compile(r"\*\*Уровень:\*\*\s*(\d{1,2})")
HP_RE = re.compile(r"\*\*HP:\*\*\s*(\d+)\s*/\s*(\d+)")
AC_RE = re.compile(r"\*\*AC:\*\*\s*(\d{1,2})")
TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
STATBLOCK_RE = re.compile(r"```yaml\s+statblock\s*\n(.*?)```", re.S)
SHEET_META_RE = re.compile(r"^sheet:\s*(.+?)\s*$", re.MULTILINE)
FRONT_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)


class SidekickError(GmError):
    """A sidekick sheet/card problem the caller must not ignore."""


def parse_sheet(text: str, path: Path) -> dict:
    """Read the canonical header line; refuse rather than guess."""
    level = LEVEL_RE.search(text)
    hp = HP_RE.search(text)
    ac = AC_RE.search(text)
    if not (level and hp and ac):
        raise SidekickError(
            f"{path.name}: нет строки `**Уровень:** N · **HP:** X/Y · **AC:** N` "
            "(она нужна, чтобы карточка и лист не разъезжались)")
    title = TITLE_RE.search(text)
    name = title.group(1).split("—")[0].strip() if title else path.stem
    return {
        "name": name.title(),
        "level": int(level.group(1)),
        "hp": int(hp.group(1)),
        "hp_max": int(hp.group(2)),
        "ac": int(ac.group(1)),
    }


def parse_card(text: str) -> dict:
    meta = {}
    fm = FRONT_RE.match(text)
    if fm:
        for line in fm.group(1).splitlines():
            if ":" in line and not line.startswith((" ", "\t", "-")):
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip().strip("\"'")
    fields: dict = {}
    sb = STATBLOCK_RE.search(text)
    if sb:
        for key in ("level", "ac", "hp_max"):
            m = re.search(rf"^{key}:\s*(\d+)\s*$", sb.group(1), re.MULTILINE)
            if m:
                fields[key] = int(m.group(1))
    fields["meta"] = meta
    return fields


def diff(sheet: dict, card: dict, sheet_path: Path, card_path: Path) -> list[str]:
    bad: list[str] = []
    expected_link = sheet_path.name
    link = str(card["meta"].get("sheet") or "")
    if not link:
        bad.append(f"в карточке нет `sheet: {expected_link}` — карточка не знает "
                   "о листе и живёт своей жизнью")
    elif Path(link).name != expected_link:
        bad.append(f"карточка ссылается на лист {link!r}, а проверяем "
                   f"{expected_link!r}")
    twin = _second_sheet(sheet_path, str(card["meta"].get("name") or ""))
    if twin:
        bad.append(f"рядом лежит второй лист {twin.name!r} — оставь один файл "
                   f"({expected_link}) и перенеси в него содержимое")
    for key, label in (("level", "level"), ("hp_max", "hp_max"), ("ac", "ac")):
        if key not in card:
            bad.append(f"в statblock карточки нет `{label}:`")
        elif card[key] != sheet[key]:
            bad.append(f"{label}: в листе {sheet[key]}, в карточке {card[key]}")
    return bad


def _second_sheet(sheet_path: Path, name: str) -> Path | None:
    """`Тобр.md` next to `Tobr.md` is the same character, not a second one."""
    if not name:
        return None
    twin = sheet_path.parent / f"{name}.md"
    if twin.exists() and twin.resolve() != sheet_path.resolve():
        return twin
    return None


def sync_card(text: str, sheet: dict, sheet_path: Path) -> str:
    """Write level/hp_max/ac and the sheet link; leave attacks and prose alone."""
    link = sheet_path.name
    fm = FRONT_RE.match(text)
    if fm:
        block = fm.group(1)
        if SHEET_META_RE.search(block):
            block = SHEET_META_RE.sub(f"sheet: {link}", block, count=1)
        else:
            block = f"sheet: {link}\n" + block
        text = text[:fm.start(1)] + block + text[fm.end(1):]

    sb = STATBLOCK_RE.search(text)
    if not sb:
        raise SidekickError("в карточке нет блока ```yaml statblock```")
    body = sb.group(1)
    for key, value in (("level", sheet["level"]), ("hp_max", sheet["hp_max"]),
                       ("ac", sheet["ac"])):
        if re.search(rf"^{key}:\s*\d+\s*$", body, re.MULTILINE):
            body = re.sub(rf"^{key}:\s*\d+\s*$", f"{key}: {value}", body,
                          count=1, flags=re.MULTILINE)
        else:
            body = f"{key}: {value}\n" + body
    return text[:sb.start(1)] + body + text[sb.end(1):]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sidekick.py",
                                description="sidekick sheet <-> NPC card")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status", help="print HP/AC/level and the OOC line")
    s.add_argument("--sheet", required=True)
    s.add_argument("--json", dest="as_json", action="store_true")

    for name, hlp in (("check", "compare the card with the sheet"),
                      ("sync", "write level/hp_max/ac from the sheet")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("--sheet", required=True)
        s.add_argument("--card", required=True)
        s.add_argument("--json", dest="as_json", action="store_true")
        if name == "sync":
            s.add_argument("--write", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    sheet_path = Path(args.sheet).expanduser()
    if not sheet_path.is_file():
        print(f"sidekick: лист не найден: {sheet_path}", file=sys.stderr)
        return 2
    try:
        sheet = parse_sheet(read_text(sheet_path), sheet_path)
        if args.command == "status":
            line = (f"[OOC] {sheet['name']}: HP {sheet['hp']}/{sheet['hp_max']}, "
                    f"AC {sheet['ac']}, уровень {sheet['level']}.")
            print(json.dumps(sheet, ensure_ascii=False) if args.as_json else line)
            return 0

        card_path = Path(args.card).expanduser()
        if not card_path.is_file():
            print(f"sidekick: карточка не найдена: {card_path}", file=sys.stderr)
            return 2
        text = read_text(card_path)
        card = parse_card(text)
        problems = diff(sheet, card, sheet_path, card_path)

        if args.command == "sync":
            if not args.write:
                for problem in problems:
                    print(f"DRIFT: {problem}")
                return 1 if problems else 0
            atomic_write(card_path, sync_card(text, sheet, sheet_path))
            print(f"  карточка {card_path.name}: level {sheet['level']}, "
                  f"hp_max {sheet['hp_max']}, ac {sheet['ac']}, "
                  f"sheet {sheet_path.name}")
            return 0

        if args.as_json:
            print(json.dumps({"ok": not problems, "errors": problems},
                             ensure_ascii=False))
        else:
            for problem in problems:
                print(f"ERROR: {problem}")
            if not problems:
                print(f"OK: {sheet_path.name} и {card_path.name} сходятся — "
                      f"уровень {sheet['level']}, HP {sheet['hp_max']}, "
                      f"AC {sheet['ac']}")
        return 1 if problems else 0
    except GmError as exc:
        print(f"sidekick: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, SidekickError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
