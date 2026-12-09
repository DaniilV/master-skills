#!/usr/bin/env python3
"""
note.py — append-only writers for the three prose logs.

    python scripts/note.py --module <module> transcript \
        --at "d3 20:00" --place loc-ford --scene 3 --who "Мунзир,npc-tobin" \
        --player "подхожу к Тобину" --dm "он отводит глаза"

    python scripts/note.py --module <module> chronicle \
        --date "день 3 — брод" --text "Верёвку вернули; Хельга дала ночлег."

    python scripts/note.py --module <module> knowledge \
        --fact "верёвку забрали дезертиры" --who npc-tobin \
        --source "признался в сцене" --since "d3 20:00" \
        --trigger "Геук спрашивает про верёвку"

Scripts own the mechanical records (registry, items, clocks); these logs are
prose canon, but appending them through one writer keeps markers and table
shapes consistent. Reads stay in brief.py.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gmdata import (GmError, Registry, TimeStore, format_ts, parse_ts,  # noqa: E402
                    read_text, read_or_empty)

TS_RE = re.compile(r"^d\d{1,5} \d{1,2}:\d{2}$")


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _now(module: Path) -> str:
    return format_ts(TimeStore(module).now())


def _who(args, module: Path) -> str:
    raw = args.who or ""
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    if not tokens:
        raise GmError("--who needs at least the PC name")
    try:
        reg = Registry(module)
        npcs = reg.load("npc")
    except GmError:
        npcs = {}
    for token in tokens:
        if token.startswith("npc-") and npcs and token not in npcs:
            raise GmError(f"unknown npc id in --who: {token}")
    return ", ".join(tokens)


def cmd_transcript(args, module: Path) -> dict:
    at = args.at or _now(module)
    if not TS_RE.match(at):
        raise GmError(f"--at must look like 'd3 20:00': {at!r}")
    if not args.place:
        raise GmError("--place is required (loc-id)")
    try:
        Registry(module).get("place", args.place)
    except GmError:
        if (module / "registry").exists():
            raise GmError(f"unknown place: {args.place}") from None
    who = _who(args, module)
    player = sys.stdin.read() if args.player == "-" else (args.player or "")
    if not player.strip():
        raise GmError("--player is required ('-' reads stdin)")
    marker = f"<!-- @ {at} | {args.place} | scene {args.scene or '?'} | {who} -->"
    block = marker + "\n**Игрок:** " + player.strip() + "\n"
    if args.dm:
        dm = sys.stdin.read() if args.dm == "-" else args.dm
        block += "**ДМ:** " + dm.strip() + "\n"
    path = module / "TRANSCRIPT.md"
    text = read_or_empty(path)
    if not text.strip():
        text = (f"# TRANSCRIPT — {module.name}\n\n"
                "> Дословный лог: `Игрок:` и `ДМ:`; скрытые броски — `[hidden] … [/hidden]`.\n\n")
    _atomic(path, text.rstrip() + "\n\n" + block)
    return {"command": "note transcript", "path": str(path), "marker": marker}


def _insert_in_section(text: str, heading: str, lines: list[str]) -> str:
    """Append bullets at the end of one '## heading' section."""
    src = text.splitlines()
    start = None
    for i, line in enumerate(src):
        if line.strip() == heading:
            start = i
            break
    if start is None:
        return text.rstrip() + "\n\n" + heading + "\n\n" + \
            "\n".join(f"- {l}" for l in lines) + "\n"
    end = len(src)
    for i in range(start + 1, len(src)):
        if src[i].startswith("## "):
            end = i
            break
    body = src[start + 1:end]
    while body and not body[-1].strip():
        body.pop()
    body += [f"- {l}" for l in lines]
    return "\n".join(src[:start + 1] + body + [""] + src[end:]).rstrip() + "\n"


def cmd_chronicle(args, module: Path) -> dict:
    if not args.date:
        raise GmError("--date is required, e.g. 'день 3 — брод'")
    texts = args.text or []
    if args.text_file:
        raw = sys.stdin.read() if args.text_file == "-" else read_text(Path(args.text_file))
        texts += [l.strip("- ").strip() for l in raw.splitlines() if l.strip()]
    if not texts:
        raise GmError("--text (repeatable) or --text-file is required")
    path = module / "CHRONICLE.md"
    text = read_or_empty(path)
    if not text.strip():
        text = (f"# Хроника — {module.name}\n\n"
                "> DM-facing. Дословный лог — `TRANSCRIPT.md`.\n\n")
    heading = "## " + args.date.strip()
    _atomic(path, _insert_in_section(text, heading, texts))
    return {"command": "note chronicle", "path": str(path),
            "date": args.date, "lines": len(texts)}


def _append_table_row(text: str, row: list[str]) -> str:
    lines = text.splitlines()
    header_i = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if "факт" in cells and any("кто" in c for c in cells):
            header_i = i
            break
    if header_i is None:
        raise GmError("KNOWLEDGE: no canonical table with 'Факт' and 'Кто' columns")
    last = header_i
    for i in range(header_i + 1, len(lines)):
        if lines[i].strip().startswith("|"):
            last = i
        elif lines[i].strip():
            break
    cells = [str(c).replace("|", "\\|").strip() for c in row]
    lines.insert(last + 1, "| " + " | ".join(cells) + " |")
    return "\n".join(lines).rstrip() + "\n"


def cmd_knowledge(args, module: Path) -> dict:
    if not args.fact:
        raise GmError("--fact is required")
    trigger = (args.trigger or "").strip()
    if not trigger:
        raise GmError("--trigger is required: 'доверие' and 'дело' are not triggers")
    if trigger.lower() in ("доверие", "дело", "если спросят"):
        raise GmError(f"{trigger!r} is not a trigger; name the question or event")
    who = args.who or ""
    if not who:
        raise GmError("--who is required (npc id or name)")
    try:
        reg = Registry(module)
        npcs = reg.load("npc")
    except GmError:
        npcs = {}
    tokens = [t.strip() for t in who.split(",") if t.strip()]
    for token in tokens:
        if token.startswith("npc-") and npcs and token not in npcs:
            raise GmError(f"unknown npc id: {token}")
    path = module / "KNOWLEDGE.md"
    text = read_or_empty(path)
    if not text.strip():
        text = (f"# KNOWLEDGE — {module.name}\n\n"
                "| Факт | Тип | Кто из НПЦ знает | Откуда | С какого момента | "
                "Можно ли говорить | Триггер |\n"
                "|---|---|---|---|---|---|---|\n")
    row = [args.fact, args.type, who, args.source or "", args.since or "",
           args.can_say, trigger]
    _atomic(path, _append_table_row(text, row))
    return {"command": "note knowledge", "path": str(path), "fact": args.fact,
            "who": who, "trigger": trigger}


def cmd_hidden(args, module: Path) -> dict:
    payload = sys.stdin.read() if args.text == "-" else (args.text or "")
    if not payload.strip():
        raise GmError("--text is required ('-' reads stdin)")
    path = module / "TRANSCRIPT.md"
    text = read_or_empty(path)
    if not text.strip():
        text = (f"# TRANSCRIPT — {module.name}\n\n"
                "> Дословный лог: `Игрок:` и `ДМ:`; скрытые броски — `[hidden] … [/hidden]`.\n\n")
    block = "[hidden]\n" + payload.strip() + "\n[/hidden]\n"
    _atomic(path, text.rstrip() + "\n\n" + block)
    return {"command": "note hidden", "path": str(path)}


def render(obj: dict) -> str:
    cmd = obj["command"]
    if cmd == "note transcript":
        return f"note transcript: {obj['marker']}\n→ {obj['path']}"
    if cmd == "note hidden":
        return f"note hidden → {obj['path']}"
    if cmd == "note chronicle":
        return f"note chronicle: {obj['date']} — {obj['lines']} line(s)\n→ {obj['path']}"
    if cmd == "note knowledge":
        return f"note knowledge: {obj['fact']} ({obj['who']})\n→ {obj['path']}"
    return str(obj)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="note.py",
                                description="Append-only writers for TRANSCRIPT/CHRONICLE/KNOWLEDGE.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)

    t = sub.add_parser("transcript", help="append one exchange block")
    t.add_argument("--at", help="timestamp 'dN HH:MM'; default module time")
    t.add_argument("--place", required=True, help="loc-id")
    t.add_argument("--scene", help="scene number/id")
    t.add_argument("--who", required=True, help="PC name and npc-<id>s, comma-separated")
    t.add_argument("--player", required=True, help="verbatim player text; '-' for stdin")
    t.add_argument("--dm", help="DM reply text; '-' for stdin")
    t.set_defaults(func=cmd_transcript)

    h = sub.add_parser("hidden", help="append a [hidden] block to TRANSCRIPT")
    h.add_argument("--text", required=True, help="text; '-' for stdin")
    h.set_defaults(func=cmd_hidden)

    c = sub.add_parser("chronicle", help="append scene lines")
    c.add_argument("--date", required=True, help="section title, e.g. 'день 3 — брод'")
    c.add_argument("--text", action="append", help="one line; repeatable")
    c.add_argument("--text-file", help="file with lines, or '-' for stdin")
    c.set_defaults(func=cmd_chronicle)

    k = sub.add_parser("knowledge", help="append a KNOWLEDGE row")
    k.add_argument("--fact", required=True)
    k.add_argument("--who", required=True, help="NPC id/name, comma-separated")
    k.add_argument("--source", default="", help="how the NPC knows")
    k.add_argument("--since", default="", help="timestamp or scene")
    k.add_argument("--type", default="факт", choices=("факт", "слух", "догадка"))
    k.add_argument("--can-say", default="да", choices=("да", "нет", "торг", "позже"))
    k.add_argument("--trigger", required=True,
                   help="question or observable event; 'доверие' is not a trigger")
    k.set_defaults(func=cmd_knowledge)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"note: {e}", file=sys.stderr)
        return 1
    print(__import__("json").dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
