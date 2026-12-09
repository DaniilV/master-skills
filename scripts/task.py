#!/usr/bin/env python3
"""
task.py — the "Задачи за кадром" journal in STATE.md.

    python scripts/task.py --module <module> add --who npc-helga \
        --task "вернуть верёвку" --from pc --due "d5" --need "день"
    python scripts/task.py --module <module> list [--all] [--who npc-helga]
    python scripts/task.py --module <module> close --index 1 --result "вернула"

Rule: no assignment or no time — no result. This writer only records; the DM
decides whether the result is possible.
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

from gmdata import GmError, TimeStore, find_table, format_ts, read_or_empty  # noqa: E402

HEADERS = ["Кто", "Задание", "От кого", "Когда выдано", "Что нужно", "Срок", "Результат"]


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _state(module: Path) -> Path:
    p = module / "STATE.md"
    return p if p.exists() else module / "state.md"


def _atomic(path: Path, text: str) -> None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _cell(value) -> str:
    s = str(value if value is not None else "").replace("|", "\\|").strip()
    return s or "—"


def _table_span(lines: list[str]):
    start = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if any("задан" in c for c in cells) and any("срок" in c for c in cells):
            start = i
            break
    if start is None:
        return None
    last = start
    for i in range(start + 1, len(lines)):
        if lines[i].strip().startswith("|"):
            last = i
        elif lines[i].strip():
            break
    return start, last


def _rows(lines: list[str], span) -> list[list[str]]:
    start, last = span
    out = []
    for i in range(start + 2, last + 1):
        cells = [c.strip().replace("\\|", "|")
                 for c in lines[i].strip().strip("|").split("|")]
        if not cells or all(c in ("—", "-", "") for c in cells):
            continue
        if "пока поручений нет" in " ".join(cells).lower():
            continue
        out.append((i, cells))
    return out


def _ensure_section(text: str) -> str:
    if re.search(r"^##\s+Задачи за кадром\s*$", text, re.MULTILINE):
        return text
    body = "\n".join([
        "## Задачи за кадром", "",
        "| " + " | ".join(HEADERS) + " |",
        "|" + "---|" * len(HEADERS),
    ])
    return text.rstrip() + "\n\n" + body + "\n"


def _open_mask(cells: list[str]) -> bool:
    result = cells[-1].strip().lower() if cells else ""
    return result in ("", "—", "-", "ждёт", "в работе")


def cmd_add(args, module: Path) -> dict:
    if not args.who or not args.task:
        raise GmError("--who and --task are required")
    path = _state(module)
    text = _ensure_section(read_or_empty(path))
    at = args.at
    if not at:
        try:
            at = format_ts(TimeStore(module).now())
        except GmError:
            at = "—"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    span = _table_span(lines)
    if span is None:
        raise GmError("STATE: no '## Задачи за кадром' table")
    row = [_cell(args.who), _cell(args.task), _cell(args.from_ or "pc"),
           _cell(at), _cell(args.need), _cell(args.due), _cell("—")]
    start, last = span
    # replace a placeholder row instead of growing a second one
    for i in range(start + 2, last + 1):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        placeholder = all(c in ("—", "-", "") for c in cells if c)
        if "пока поручений нет" in " ".join(cells).lower():
            placeholder = True
        if cells and placeholder:
            lines[i] = "| " + " | ".join(row) + " |"
            _atomic(path, "\n".join(lines) + "\n")
            return {"command": "task add", "path": str(path), "task": args.task}
    lines.insert(last + 1, "| " + " | ".join(row) + " |")
    _atomic(path, "\n".join(lines) + "\n")
    return {"command": "task add", "path": str(path), "task": args.task}


def cmd_list(args, module: Path) -> dict:
    path = _state(module)
    text = read_or_empty(path).replace("\r\n", "\n")
    lines = text.splitlines()
    span = _table_span(lines)
    if span is None:
        return {"command": "task list", "rows": []}
    rows = []
    for n, (i, cells) in enumerate(_rows(lines, span), 1):
        if args.who and args.who.lower() not in " ".join(cells).lower():
            continue
        if not args.all and not _open_mask(cells):
            continue
        rows.append({"n": n, "line": i + 1, "cells": cells})
    return {"command": "task list", "rows": rows, "all": bool(args.all)}


def cmd_close(args, module: Path) -> dict:
    path = _state(module)
    text = read_or_empty(path).replace("\r\n", "\n")
    lines = text.splitlines()
    span = _table_span(lines)
    if span is None:
        raise GmError("STATE: no '## Задачи за кадром' table")
    rows = _rows(lines, span)
    target = None
    if args.index:
        if args.index < 1 or args.index > len(rows):
            raise GmError(f"--index out of range 1..{len(rows)}")
        target = rows[args.index - 1]
    elif args.task:
        for item in rows:
            if args.task.lower() in " ".join(item[1]).lower():
                target = item
                break
    if target is None:
        raise GmError("task not found; use --index or --task")
    i, cells = target
    cells = cells + [""] * (len(HEADERS) - len(cells))
    cells[-1] = _cell(args.result or "готово")
    lines[i] = "| " + " | ".join(_cell(c) for c in cells) + " |"
    _atomic(path, "\n".join(lines) + "\n")
    return {"command": "task close", "n": args.index, "result": cells[-1],
            "path": str(path)}


def render(obj: dict) -> str:
    if obj["command"] == "task add":
        return f"task add: {obj['task']}\n→ {obj['path']}"
    if obj["command"] == "task close":
        return f"task close: {obj['result']}"
    rows = obj["rows"]
    if not rows:
        return "no tasks"
    out = []
    for r in rows:
        c = r["cells"] + [""] * (len(HEADERS) - len(r["cells"]))
        out.append(f"{r['n']}. {c[0]} — {c[1]} | от {c[2]} | срок: {c[5]} | {c[6]}")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="task.py",
                                description="Behind-the-scenes tasks in STATE.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("add")
    s.add_argument("--who", required=True)
    s.add_argument("--task", required=True)
    s.add_argument("--from", dest="from_", default="pc")
    s.add_argument("--need", default="—")
    s.add_argument("--due", default="—")
    s.add_argument("--at", help="timestamp 'dN HH:MM'")
    s.set_defaults(func=cmd_add)
    s = sub.add_parser("list")
    s.add_argument("--who")
    s.add_argument("--all", action="store_true")
    s.set_defaults(func=cmd_list)
    s = sub.add_parser("close")
    s.add_argument("--index", type=int)
    s.add_argument("--task")
    s.add_argument("--result", default="готово")
    s.set_defaults(func=cmd_close)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"task: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
