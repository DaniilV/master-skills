#!/usr/bin/env python3
"""
deviation.py — append one residual deviation to DEVIATIONS.md.

    python scripts/deviation.py --module <module> add \
        --expected "волк отступит после крика" \
        --happened "волк атаковал сразу" \
        --decision fiat --who DM \
        --reason "кубик не бросали" --effect "раунд боя"

Only residual deviations go here: fixed mistakes and player choices do not.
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

DECISIONS = ("fiat", "retcon", "house rule", "open", "compensate",
             "fix sheet", "fix log")
WHO = ("DM", "player", "system", "table")
HEADER = ["#", "Дата/сцена", "Ожидалось", "Произошло", "Причина", "Кто",
          "Последствие", "Решение"]


class GmError(Exception):
    pass


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _atomic(path: Path, text: str) -> None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _cell(value: str) -> str:
    return str(value or "—").replace("|", "\\|").replace("\n", " ").strip() or "—"


def _append_row(text: str, row: list[str]) -> str:
    lines = text.splitlines()
    header_i = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if any("ожида" in c for c in cells) and any("произош" in c for c in cells):
            header_i = i
            break
    if header_i is None:
        raise GmError("DEVIATIONS: no journal table with 'Ожидалось'/'Произошло'")
    last = header_i
    placeholder = None
    for i in range(header_i + 1, len(lines)):
        if lines[i].strip().startswith("|"):
            last = i
            cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            if cells and all(c in ("—", "-", "") for c in cells):
                placeholder = i
        elif lines[i].strip():
            break
    rendered = "| " + " | ".join(_cell(c) for c in row) + " |"
    if placeholder is not None:
        lines[placeholder] = rendered
    else:
        lines.insert(last + 1, rendered)
    return "\n".join(lines).rstrip() + "\n"


def _next_number(text: str) -> int:
    nums = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        first = line.strip().strip("|").split("|")[0].strip()
        if re.fullmatch(r"\d+", first):
            nums.append(int(first))
    return max(nums) + 1 if nums else 1


def cmd_add(args, module: Path) -> dict:
    if not args.expected or not args.happened:
        raise GmError("--expected and --happened are required")
    decision = args.decision.strip().lower()
    if decision not in DECISIONS:
        raise GmError(f"--decision must be one of: {', '.join(DECISIONS)}")
    who = args.who.strip()
    if who not in WHO:
        raise GmError(f"--who must be one of: {', '.join(WHO)}")
    path = module / "DEVIATIONS.md"
    if path.exists():
        text = _read(path)
    else:
        text = (f"# ОТКЛОНЕНИЯ — {module.name}\n\n"
                "> Только residual: что нельзя или не стали исправлять сразу.\n\n"
                "## Журнал\n\n| " + " | ".join(HEADER) + " |\n"
                "|" + "---|" * len(HEADER) + "\n")
    num = _next_number(text)
    scene = args.scene or "—"
    row = [str(num), scene, args.expected, args.happened,
           args.reason or "—", who, args.effect or "—", decision]
    _atomic(path, _append_row(text, row))
    return {"command": "deviation add", "n": num, "path": str(path),
            "decision": decision, "who": who}


def cmd_list(args, module: Path) -> dict:
    path = module / "DEVIATIONS.md"
    if not path.exists():
        return {"command": "deviation list", "lines": []}
    rows = [l for l in _read(path).splitlines()
            if l.strip().startswith("|") and not re.fullmatch(r"\|[-: |]+\|", l.strip())]
    return {"command": "deviation list", "lines": rows}


def render(obj: dict) -> str:
    if obj["command"] == "deviation add":
        return (f"deviation add: #{obj['n']} — {obj['decision']} "
                f"({obj['who']})\n→ {obj['path']}")
    return "\n".join(obj["lines"]) or "no deviations"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="deviation.py",
                                description="Append residual deviations.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("add", help="append one deviation row")
    s.add_argument("--expected", required=True)
    s.add_argument("--happened", required=True)
    s.add_argument("--reason", default="")
    s.add_argument("--who", default="DM")
    s.add_argument("--effect", default="")
    s.add_argument("--decision", default="fiat")
    s.add_argument("--scene", help="date/scene label; default '—'")
    s.set_defaults(func=cmd_add)
    s = sub.add_parser("list", help="show journal rows")
    s.set_defaults(func=cmd_list)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"deviation: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
