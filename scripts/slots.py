#!/usr/bin/env python3
"""slots.py — the only writer of the sheet's spell-slot block.

WHY THIS EXISTS
---------------
Spell slots used to live as prose ("2 ур 1/3") or nowhere at all. After a
fight the DM reported "осталось 2 из 3" from memory while the sheet said
something else, and nothing could notice: no command read or wrote the
numbers. That is the defect `items.py` already solved for inventory — one
writer, one machine-readable block, one line the player sees.

FORMAT
------
    <!-- SLOTS:START -->
    | Level | Total | Used |
    |---|---|---|
    | 1 | 4 | 0 |
    | 2 | 3 | 2 |
    <!-- SLOTS:END -->

`Used` is stored; the player-facing line reports what is left. Only this
script edits the block. A hand-edited table is a defect, not a shortcut.

    slots.py init --sheet <Hero>/<Hero>.md --levels 1:4,2:3,3:3
    slots.py show --sheet <Hero>.md [--ooc]
    slots.py spend --sheet <Hero>.md --level 2 [--n 1] [--spell "Flaming Sphere"]
    slots.py recover --sheet <Hero>.md (--all | --level 2 [--n 1])
    slots.py set --sheet <Hero>.md --level 2 --total 4 [--used 0]
    slots.py check --sheet <Hero>.md

Exit codes: 0 ok, 1 slot problem (overflow, bad table), 2 usage/parse error.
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

START = "<!-- SLOTS:START -->"
END = "<!-- SLOTS:END -->"
START_RE = re.compile(r"<!--\s*SLOTS:START\s*-->")
END_RE = re.compile(r"<!--\s*SLOTS:END\s*-->")
ROW_RE = re.compile(r"^\|\s*(\d{1,2})\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})\s*\|$")
HEADING_PROSE = re.compile(r"^\*\*(?:Слоты|Ячейки)[^*]*:\*\*[^\n]*", re.MULTILINE)


class SlotError(GmError):
    """A slot block problem the caller must not ignore."""


# ── block parsing and rendering ─────────────────────────────────────────────

def find_span(text: str) -> tuple[int, int, int, int] | None:
    start = START_RE.search(text)
    if not start:
        return None
    end = END_RE.search(text, start.end())
    if not end:
        raise SlotError("блок SLOTS открыт, но не закрыт — добавь "
                        f"`{END}` или почини файл")
    return start.start(), start.end(), end.start(), end.end()


def parse(text: str) -> list[dict]:
    span = find_span(text)
    if span is None:
        raise SlotError("в листе нет блока SLOTS — сначала "
                        "`slots.py init --sheet <Hero>.md --levels 1:4,2:3`")
    rows: list[dict] = []
    seen: set[int] = set()
    for line in text[span[1]:span[2]].splitlines():
        m = ROW_RE.match(line.strip())
        if not m:
            continue
        level, total, used = (int(x) for x in m.groups())
        if not 1 <= level <= 9:
            raise SlotError(f"уровень ячейки вне 1..9: {level}")
        if level in seen:
            raise SlotError(f"уровень {level} встречается дважды")
        seen.add(level)
        rows.append({"level": level, "total": total, "used": used})
    if not rows:
        raise SlotError("блок SLOTS без строк «| Level | Total | Used |»")
    rows.sort(key=lambda r: r["level"])
    return rows


def render(rows: list[dict]) -> str:
    lines = [START, "| Level | Total | Used |", "|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['level']} | {r['total']} | {r['used']} |")
    lines.append(END)
    return "\n".join(lines)


def describe(rows: list[dict]) -> str:
    return "; ".join(f"{r['level']} круг {r['total'] - r['used']}/{r['total']}"
                     for r in rows)


def ooc(rows: list[dict]) -> str:
    return f"[OOC] Ячейки: {describe(rows)}."


def _section_end(text: str, name: str) -> int | None:
    head = re.search(rf"^##\s+{re.escape(name)}\s*$", text, re.MULTILINE)
    if not head:
        return None
    nxt = re.search(r"^(?:#|##)\s+", text[head.end():], re.MULTILINE)
    return head.end() + nxt.start() if nxt else len(text)


def insert(text: str, rows: list[dict]) -> str:
    """Put the block where a reader looks for it: Resources, else the prose line."""
    block = render(rows)
    for name in ("Resources", "Ресурсы"):
        end = _section_end(text, name)
        if end is not None:
            head = text[:end].rstrip("\n")
            return text[:len(head)] + "\n\n### Spell Slots\n\n" + block + \
                "\n\n" + text[end:]
    line = HEADING_PROSE.search(text)
    if line:
        return text[:line.end()] + "\n\n" + block + text[line.end():]
    raise SlotError("не нашёл куда вставить блок: нужен раздел `## Resources` "
                    "или строка `**Слоты:**` / `**Ячейки:**` в листе")


def replace(text: str, rows: list[dict]) -> str:
    span = find_span(text)
    if span is None:
        return insert(text, rows)
    return text[:span[0]] + render(rows) + text[span[3]:]


# ── slot operations ─────────────────────────────────────────────────────────

def _row(rows: list[dict], level: int) -> dict:
    for r in rows:
        if r["level"] == level:
            return r
    raise SlotError(f"нет ячеек {level} круга — сначала "
                    f"`slots.py set --level {level} --total N`")


def spend(rows: list[dict], level: int, n: int, spell: str = "") -> str:
    if n < 1:
        raise SlotError("--n должен быть >= 1")
    row = _row(rows, level)
    if row["used"] + n > row["total"]:
        raise SlotError(
            f"не хватает ячеек: {level} круг {row['total'] - row['used']} "
            f"из {row['total']}, нужно {n}")
    row["used"] += n
    left = row["total"] - row["used"]
    what = f"{spell} ({level} круг)" if spell else f"Ячейка {level} круга"
    return (f"[OOC] {what}: осталось {left} из {row['total']}; "
            f"ячейки: {describe(rows)}.")


def recover(rows: list[dict], level: int | None, n: int) -> str:
    if level is None:
        for r in rows:
            r["used"] = 0
        return f"[OOC] Ячейки восстановлены: {describe(rows)}."
    if n < 1:
        raise SlotError("--n должен быть >= 1")
    row = _row(rows, level)
    restored = min(n, row["used"])
    row["used"] -= restored
    return (f"[OOC] Восстановлено ячеек {level} круга: {restored}; "
            f"ячейки: {describe(rows)}.")


def check(rows: list[dict]) -> list[str]:
    problems: list[str] = []
    levels = [r["level"] for r in rows]
    expected = list(range(1, max(levels) + 1))
    if levels != expected:
        problems.append("уровни идут с пропуском: " + ", ".join(map(str, levels)))
    for r in rows:
        if r["total"] < 0:
            problems.append(f"{r['level']} круг: отрицательный Total")
        if r["used"] > r["total"]:
            problems.append(
                f"{r['level']} круг: Used {r['used']} > Total {r['total']}")
        if r["used"] < 0:
            problems.append(f"{r['level']} круг: отрицательный Used")
    return problems


# ── cli ─────────────────────────────────────────────────────────────────────

def _levels(spec: str) -> list[dict]:
    rows: list[dict] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            level, total = (int(x) for x in part.split(":"))
        except ValueError:
            raise SlotError(f"плохой --levels: {part!r}; нужно `1:4,2:3`") from None
        rows.append({"level": level, "total": total, "used": 0})
    if not rows:
        raise SlotError("пустой --levels")
    rows.sort(key=lambda r: r["level"])
    return rows


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="slots.py",
                                description="sheet spell-slot writer")
    p.add_argument("--sheet", required=True, help="<Hero>/<Hero>.md")
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create the SLOTS block")
    s.add_argument("--levels", required=True, help="1:4,2:3,3:3")
    s.add_argument("--force", action="store_true",
                   help="overwrite an existing block")

    s = sub.add_parser("show", help="print the table (or the OOC line)")
    s.add_argument("--ooc", action="store_true")

    s = sub.add_parser("spend", help="spend slots and print the OOC line")
    s.add_argument("--level", type=int, required=True)
    s.add_argument("--n", type=int, default=1)
    s.add_argument("--spell", default="")

    s = sub.add_parser("recover", help="restore slots, print the OOC line")
    s.add_argument("--all", action="store_true")
    s.add_argument("--level", type=int)
    s.add_argument("--n", type=int, default=1)

    s = sub.add_parser("set", help="set totals/used (level-up, fix)")
    s.add_argument("--level", type=int, required=True)
    s.add_argument("--total", type=int)
    s.add_argument("--used", type=int)

    sub.add_parser("check", help="table sanity")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    sheet = Path(args.sheet).expanduser()
    if not sheet.is_file():
        print(f"slots: лист не найден: {sheet}", file=sys.stderr)
        return 2
    try:
        text = read_text(sheet)
        if args.command == "init":
            if find_span(text) is not None and not args.force:
                raise SlotError("блок SLOTS уже есть; `--force` заменит его")
            rows = _levels(args.levels)
            text = replace(text, rows)
            atomic_write(sheet, text)
            print(f"  блок SLOTS: {describe(rows)}")
            return 0

        rows = parse(text)
        if args.command == "show":
            if args.ooc:
                print(ooc(rows))
            else:
                print(render(rows))
            return 0
        if args.command == "spend":
            line = spend(rows, args.level, args.n, args.spell)
            atomic_write(sheet, replace(text, rows))
            print(line)
            return 0
        if args.command == "recover":
            if not args.all and args.level is None:
                raise SlotError("укажи `--all` или `--level N`")
            line = recover(rows, None if args.all else args.level, args.n)
            atomic_write(sheet, replace(text, rows))
            print(line)
            return 0
        if args.command == "set":
            if args.total is None and args.used is None:
                raise SlotError("нужен `--total` и/или `--used`")
            try:
                row = _row(rows, args.level)
            except SlotError:
                rows.append({"level": args.level, "total": 0, "used": 0})
                rows.sort(key=lambda r: r["level"])
                row = _row(rows, args.level)
                if args.total is None:
                    raise SlotError("новый уровень требует `--total`") from None
            if args.total is not None:
                row["total"] = args.total
            if args.used is not None:
                row["used"] = args.used
            if row["used"] > row["total"]:
                raise SlotError(
                    f"{args.level} круг: Used {row['used']} > Total {row['total']}")
            atomic_write(sheet, replace(text, rows))
            print(f"  {describe(rows)}")
            return 0
        problems = check(rows)
        if args.as_json:
            print(json.dumps({"command": "slots check", "ok": not problems,
                              "errors": problems, "slots": rows},
                             ensure_ascii=False))
            return 1 if problems else 0
        for problem in problems:
            print(f"ERROR: {problem}")
        if problems:
            return 1
        print(f"OK: ячейки сходятся — {describe(rows)}")
        return 0
    except GmError as exc:
        print(f"slots: {exc}", file=sys.stderr)
        return 1 if isinstance(exc, SlotError) else 2


if __name__ == "__main__":
    raise SystemExit(main())
