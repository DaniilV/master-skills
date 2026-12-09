#!/usr/bin/env python3
"""
clue.py — mark a clue as found in CLUE-MAP.md.

    python scripts/clue.py --module <module> found --clue "Жила" \
        --note "осмотрел забой"
    python scripts/clue.py --module <module> list

The writer only appends to `## Найдено`; the clue table itself is not edited.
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

from gmdata import GmError, parse_tables, read_text  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brief  # noqa: E402


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _path(module: Path) -> Path:
    return module / "CLUE-MAP.md"


def _atomic(path: Path, text: str) -> None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _clues(module: Path) -> list[dict]:
    try:
        return brief.clue_sections(module)
    except Exception as e:
        raise GmError(f"cannot read CLUE-MAP: {e}") from None


def _found_section(text: str) -> str:
    m = re.search(r"^##\s+Найдено\s*$", text, re.MULTILINE)
    return text[m.start():] if m else ""


def _append_found(text: str, line: str) -> str:
    m = re.search(r"^##\s+Найдено\s*$", text, re.MULTILINE)
    if not m:
        return text.rstrip() + "\n\n## Найдено\n\n" + line + "\n"
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.MULTILINE)
    end = start + nxt.start() if nxt else len(text)
    body = text[start:end].rstrip()
    body = body + "\n" + line if body.strip() else "\n" + line
    return text[:start] + body + "\n\n" + text[end:].lstrip("\n")


def cmd_found(args, module: Path) -> dict:
    path = _path(module)
    if not path.exists():
        raise GmError("CLUE-MAP.md not found")
    text = read_text(path)
    clues = _clues(module)
    query = args.clue.strip()
    q = brief.norm(query)
    hits = [c for c in clues if q in brief.norm(c.get("title", ""))]
    if not hits:
        raise GmError(f"clue not found: {query!r}")
    if len(hits) > 1:
        names = ", ".join(c["title"] for c in hits[:8])
        raise GmError(f"ambiguous clue {query!r}: {names}")
    clue = hits[0]
    found = _found_section(text)
    if brief.norm(clue["title"]) in brief.norm(found):
        return {"command": "clue found", "title": clue["title"],
                "already": True, "path": str(path)}
    where = clue.get("fields", {}).get("Локация") or clue.get("carrier") or ""
    line = f"- **{clue['title']}**"
    if where:
        line += f" — {where}"
    if args.note:
        line += f"; {args.note.strip()}"
    _atomic(path, _append_found(text, line))
    return {"command": "clue found", "title": clue["title"],
            "already": False, "path": str(path)}


def cmd_list(args, module: Path) -> dict:
    clues = _clues(module)
    return {"command": "clue list", "items": clues}


def render(obj: dict) -> str:
    if obj["command"] == "clue found":
        if obj.get("already"):
            return f"clue found: {obj['title']} — уже отмечена"
        return f"clue found: {obj['title']} → {obj['path']}"
    out = [f"Улик: {len(obj['items'])}"]
    for c in obj["items"]:
        where = c.get("fields", {}).get("Локация") or c.get("carrier") or ""
        out.append(f"- {c['title']}" + (f" — {where}" if where else ""))
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="clue.py", description="CLUE-MAP found marker.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("found", help="mark a clue in '## Найдено'")
    s.add_argument("--clue", required=True, help="title or unique substring")
    s.add_argument("--note", default="", help="how it was found")
    s.set_defaults(func=cmd_found)
    s = sub.add_parser("list", help="list clue titles")
    s.set_defaults(func=cmd_list)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"clue: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
