#!/usr/bin/env python3
"""
social.py — the social ledger for a scene: concessions, refusals, promises.

    python scripts/social.py --module <module> show [--scene 3] [--npc npc-x]
    python scripts/social.py --module <module> add --npc npc-helga \
        --topic "верёвка" --kind уступка --size крупная --note "ночлег за работу"
    python scripts/social.py --module <module> list

It enforces two table rules mechanically: one concession per topic/exchange and
one big concession per scene. `--force` is for a deliberate exception; the
fiction still has to justify it.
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

from gmdata import GmError, TimeStore, format_ts, read_or_empty  # noqa: E402

HEADERS = ["#", "Сцена", "НПЦ", "Тема", "Что", "Размер", "Дата", "Заметка"]
KINDS = ("уступка", "отказ", "обещание")
SIZES = ("мелкая", "крупная")
KIND_ALIASES = {"concession": "уступка", "refusal": "отказ",
                "promise": "обещание", "уступка": "уступка",
                "отказ": "отказ", "обещание": "обещание"}
SIZE_ALIASES = {"small": "мелкая", "big": "крупная", "large": "крупная",
                "мелкая": "мелкая", "крупная": "крупная"}


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _path(module: Path) -> Path:
    return module / "state" / "SOCIAL.md" if (module / "state").is_dir() \
        else module / "SOCIAL.md"


def _atomic(path: Path, text: str) -> None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _cell(value) -> str:
    s = str(value if value is not None else "").replace("|", "\\|").strip()
    return s or "—"


def _scene_from_state(module: Path) -> str:
    for name in ("STATE.md", "state.md"):
        p = module / name
        if p.exists():
            m = re.search(r"\*\*Сцена/обмен:\*\*\s*Сцена\s+(\d+)",
                          read_or_empty(p), re.IGNORECASE)
            if m:
                return m.group(1)
    return "—"


def _table_span(lines: list[str]):
    start = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if any("сцен" in c for c in cells) and any("нпц" in c for c in cells):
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


def _rows(lines: list[str], span) -> list[tuple[int, list[str]]]:
    start, last = span
    out = []
    for i in range(start + 2, last + 1):
        cells = [c.strip().replace("\\|", "|")
                 for c in lines[i].strip().strip("|").split("|")]
        if cells and not all(c in ("—", "-", "") for c in cells):
            out.append((i, cells))
    return out


def _prepare(module: Path) -> tuple[Path, str]:
    path = _path(module)
    text = read_or_empty(path)
    if not text.strip():
        text = (f"# SOCIAL — {module.name}\n\n"
                "> Журнал социальных исходов: уступки, отказы, обещания.\n"
                "> Одна уступка на тему за обмен; одна крупная за сцену.\n\n"
                "## Журнал\n\n| " + " | ".join(HEADERS) + " |\n"
                "|" + "---|" * len(HEADERS) + "\n")
    return path, text


def cmd_add(args, module: Path) -> dict:
    kind = KIND_ALIASES.get(args.kind.strip().lower(), args.kind.strip().lower())
    size = SIZE_ALIASES.get(args.size.strip().lower(), args.size.strip().lower())
    if kind not in KINDS:
        raise GmError(f"--kind must be one of: {', '.join(KINDS)}")
    if size not in SIZES:
        raise GmError(f"--size must be one of: {', '.join(SIZES)}")
    scene = args.scene or _scene_from_state(module)
    path, text = _prepare(module)
    lines = text.splitlines()
    span = _table_span(lines)
    if span is None:
        raise GmError(f"{path}: no journal table")
    rows = _rows(lines, span)
    if kind == "уступка" and not args.force:
        for _, cells in rows:
            if (len(cells) >= 4 and cells[1] == scene
                    and cells[2] == args.npc and cells[3] == args.topic
                    and cells[4] == kind):
                raise GmError("this topic already got a concession in this scene; "
                              "new leverage or --force")
        if size == "крупная":
            for _, cells in rows:
                if (len(cells) >= 6 and cells[1] == scene
                        and cells[4] == "уступка" and cells[5] == "крупная"):
                    raise GmError("a big concession already happened in this scene; "
                                  "use --force only for a deliberate exception")
    at = args.at
    if not at:
        try:
            at = format_ts(TimeStore(module).now())
        except GmError:
            at = "—"
    num = 1
    for _, cells in rows:
        try:
            num = max(num, int(cells[0]) + 1)
        except (ValueError, IndexError):
            pass
    row = [str(num), scene, args.npc, args.topic, kind, size, at, args.note or "—"]
    start, last = span
    lines.insert(last + 1, "| " + " | ".join(_cell(c) for c in row) + " |")
    _atomic(path, "\n".join(lines) + "\n")
    return {"command": "social add", "n": num, "scene": scene,
            "npc": args.npc, "topic": args.topic, "kind": kind,
            "size": size, "path": str(path)}


def cmd_show(args, module: Path) -> dict:
    path, text = _prepare(module)
    scene = args.scene or _scene_from_state(module)
    lines = text.splitlines()
    span = _table_span(lines)
    if span is None:
        return {"command": "social show", "scene": scene, "rows": [],
                "big": 0, "concessions": 0}
    rows = []
    for _, cells in _rows(lines, span):
        if scene != "—" and len(cells) > 1 and cells[1] != scene:
            continue
        if args.npc and (len(cells) < 3 or args.npc.lower() not in cells[2].lower()):
            continue
        rows.append(cells)
    big = sum(1 for c in rows if len(c) > 5 and c[4] == "уступка" and c[5] == "крупная")
    conc = sum(1 for c in rows if len(c) > 4 and c[4] == "уступка")
    return {"command": "social show", "scene": scene, "rows": rows,
            "big": big, "concessions": conc}


def cmd_list(args, module: Path) -> dict:
    path, text = _prepare(module)
    span = _table_span(text.splitlines())
    rows = [c for _, c in _rows(text.splitlines(), span)] if span else []
    return {"command": "social list", "rows": rows}


def render(obj: dict) -> str:
    if obj["command"] == "social add":
        return (f"social add: #{obj['n']} сцена {obj['scene']} — {obj['npc']}: "
                f"{obj['topic']} ({obj['kind']}, {obj['size']})")
    rows = obj["rows"]
    out = [f"Сцена {obj.get('scene', '—')}: уступок {obj.get('concessions', len(rows))}"
           + (f", крупных {obj['big']}" if "big" in obj else "")]
    if not rows:
        out.append("записей нет")
    for c in rows:
        cells = c + [""] * (len(HEADERS) - len(c))
        out.append(f"- {cells[2]}: {cells[3]} — {cells[4]} ({cells[5]})")
    if obj.get("big", 0) > 1:
        out.append("! больше одной крупной уступки за сцену")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="social.py",
                                description="Social concessions ledger.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("add")
    s.add_argument("--npc", required=True)
    s.add_argument("--topic", required=True)
    s.add_argument("--kind", default="уступка")
    s.add_argument("--size", default="мелкая")
    s.add_argument("--note", default="")
    s.add_argument("--scene", help="scene number; default from STATE")
    s.add_argument("--at", help="timestamp 'dN HH:MM'")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_add)
    s = sub.add_parser("show")
    s.add_argument("--scene")
    s.add_argument("--npc")
    s.set_defaults(func=cmd_show)
    s = sub.add_parser("list")
    s.set_defaults(func=cmd_list)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"social: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
