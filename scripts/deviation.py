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
KINDS = ("open", "style", "table", "fix")
REPORTED = ("dm", "player", "lint")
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


def _append_section(path: Path, heading: str, bullet: str) -> None:
    text = _read(path) if path.exists() else (
        f"# SESSION ZERO — {path.parent.name}\n\n"
        "> Договор стола на этот модуль.\n")
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().lower() == heading.lower():
            start = i
            break
    if start is None:
        text = text.rstrip() + f"\n\n{heading}\n\n- {bullet}\n"
    else:
        end = len(lines)
        for i in range(start + 1, len(lines)):
            if lines[i].startswith("## "):
                end = i
                break
        body = lines[start + 1:end]
        while body and not body[-1].strip():
            body.pop()
        body.append(f"- {bullet}")
        text = "\n".join(lines[:start + 1] + body + [""] + lines[end:]).rstrip() + "\n"
    _atomic(path, text)


def cmd_add(args, module: Path) -> dict:
    if not args.expected or not args.happened:
        raise GmError("--expected and --happened are required")
    kind = (getattr(args, "kind", "open") or "open").strip().lower()
    if kind not in KINDS:
        raise GmError(f"--kind must be one of: {', '.join(KINDS)}")
    if kind == "fix":
        raise GmError("--kind fix: поймал до действия — исправь; в журнал не пиши")
    reported = (getattr(args, "reported_by", "dm") or "dm").strip().lower()
    if reported not in REPORTED:
        raise GmError(f"--reported-by must be one of: {', '.join(REPORTED)}")
    scene = args.scene or "—"
    if kind in ("style", "table"):
        heading = "## Стиль" if kind == "style" else "## Решения стола"
        bullet = (f"{scene}: {args.expected} → {args.happened}"
                  + (f" ({args.reason})" if args.reason else "")
                  + (f" [поймал: {reported}]" if reported != "dm" else ""))
        _append_section(module / "SESSION-ZERO.md", heading, bullet)
        return {"command": "deviation route", "kind": kind, "heading": heading,
                "path": str(module / "SESSION-ZERO.md")}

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
    reason = args.reason or "—"
    if reported != "dm":
        reason = f"{reason} (поймал: {reported})"
    row = [str(num), scene, args.expected, args.happened,
           reason, who, args.effect or "—", decision]
    _atomic(path, _append_row(text, row))
    rows = _next_number(text) - 1
    if rows > 3:
        print(f"deviation: {rows} строк — больше 3. Закрой их или перенеси "
              f"стиль/правила в SESSION-ZERO; close.py заблокирует модуль.",
              file=sys.stderr)
    return {"command": "deviation add", "n": num, "path": str(path),
            "decision": decision, "who": who, "reported_by": reported}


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
    if obj["command"] == "deviation route":
        return (f"deviation {obj['kind']}: {obj['heading']}\n→ {obj['path']}")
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
    s.add_argument("--kind", default="open", choices=list(KINDS),
                   help="open=journal; style=SESSION-ZERO checklist; "
                        "table=SESSION-ZERO ruling; fix=refused")
    s.add_argument("--reported-by", default="dm", choices=list(REPORTED),
                   help="who detected it (metric, not blame)")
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
