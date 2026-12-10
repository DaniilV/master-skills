#!/usr/bin/env python3
"""
note.py — append-only writers for the three prose logs.

    python scripts/note.py --module <module> transcript \
        --at "d3 20:00" --place loc-ford --scene 3 --who "Мунзир,npc-tobin" \
        --player "подхожу к Тобину" --dm "он отводит глаза"

    # Intro / recap / scene opening: no player line. Use a file (UTF-8) for
    # long prose; do not pipe Cyrillic through Windows PowerShell.
    python scripts/note.py --module <module> transcript \
        --at "d0 18:00" --place loc-camp --scene 1 --who "Мунзир" \
        --dm-file intro.md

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


def _read_stdin_text() -> str:
    """Read stdin as UTF-8, never as the Windows console codepage."""
    try:
        return sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GmError(
            "stdin is not UTF-8; do not pipe Cyrillic through Windows PowerShell. "
            "Use --player-file/--dm-file/--text-file, or set "
            "$OutputEncoding = [System.Text.UTF8Encoding]::new($false) first."
        ) from exc


def _guard_lossy(text: str, label: str, allow_lossy: bool = False) -> str:
    """Refuse text whose Cyrillic was already replaced by '?' before we saw it.

    PowerShell 5.1 pipes a native command's stdin as ASCII by default, so
    `'Привет' | python note.py ... --dm -` arrives here as `??????`. The bytes
    are valid UTF-8 at this point; the damage cannot be undone, only stopped.
    """
    if "\ufffd" in text:
        raise GmError(
            f"{label}: text contains U+FFFD (decoded with replacement). "
            "Fix the source and re-run; do not write a lossy log."
        )
    if allow_lossy:
        return text
    questions = text.count("?")
    if questions >= 4 and questions / max(1, len(text)) >= 0.15:
        raise GmError(
            f"{label}: looks like lost Cyrillic ({questions} '?' of {len(text)} "
            "characters). PowerShell pipes default to ASCII. Use "
            "--player-file/--dm-file/--text-file (UTF-8), or set "
            "$OutputEncoding = [System.Text.UTF8Encoding]::new($false). "
            "If the question marks are intentional, pass --allow-lossy."
        )
    return text


def _text_arg(value, file_value, label: str, *, required: bool = False,
              allow_lossy: bool = False) -> str:
    """Take text from an argument, a UTF-8 file, or UTF-8 stdin."""
    if (value not in (None, "")) and file_value:
        raise GmError(f"{label}: use either the text or its --*-file form, not both")
    if value == "-" and file_value == "-":
        raise GmError(f"{label}: stdin can only be read once")
    if file_value == "-":
        raw = _read_stdin_text()
    elif file_value:
        raw = read_text(Path(file_value))
    elif value == "-":
        raw = _read_stdin_text()
    else:
        raw = value or ""
    raw = raw.lstrip("\ufeff")
    if required and not raw.strip():
        raise GmError(f"{label} is required ('-' reads stdin)")
    if not raw.strip():
        return ""
    return _guard_lossy(raw.strip(), label, allow_lossy)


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
    allow_lossy = bool(getattr(args, "allow_lossy", False))
    player = _text_arg(getattr(args, "player", None),
                       getattr(args, "player_file", None),
                       "--player", allow_lossy=allow_lossy)
    dm = _text_arg(getattr(args, "dm", None),
                   getattr(args, "dm_file", None),
                   "--dm", allow_lossy=allow_lossy)
    if not player and not dm:
        raise GmError("give --player/--player-file or --dm/--dm-file")
    if dm:
        if re.search(r"(?i)\[/?hidden\]", dm):
            raise GmError("--dm/--dm-file contains [hidden]; use `note.py hidden` "
                          "for hidden rolls, never the player-facing text")
        if "<!-- @" in dm:
            raise GmError("--dm/--dm-file contains a transcript marker; "
                          "the marker is added by this command")
        if "**Игрок:**" in dm:
            raise GmError("--dm/--dm-file contains **Игрок:**; the player line "
                          "goes through --player/--player-file")
        if not getattr(args, "skip_lint", False):
            from lint_send import gated_names, scan_text
            issues = scan_text(dm, module,
                               stage=getattr(args, "stage", "scene"),
                               gated=gated_names(module))
            errors = [msg for sev, _code, msg in issues if sev == "error"]
            if errors:
                raise GmError(
                    "player-facing text failed lint_send: "
                    + "; ".join(errors)
                    + " (fix the outbox; --skip-lint only for log repair)")
    marker = f"<!-- @ {at} | {args.place} | scene {args.scene or '?'} | {who} -->"
    block = marker + "\n"
    if player:
        block += "**Игрок:** " + player + "\n"
    if dm:
        block += "**ДМ:** " + dm + "\n"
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
    allow_lossy = bool(getattr(args, "allow_lossy", False))
    texts = [_guard_lossy(t, "--text", allow_lossy) for t in (args.text or [])]
    if args.text_file:
        raw = _read_stdin_text() if args.text_file == "-" else read_text(Path(args.text_file))
        texts += [_guard_lossy(l.strip("- ").strip(), "--text-file", allow_lossy)
                  for l in raw.splitlines() if l.strip()]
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
    allow_lossy = bool(getattr(args, "allow_lossy", False))
    if not args.fact:
        raise GmError("--fact is required")
    fact = _guard_lossy(args.fact, "--fact", allow_lossy)
    trigger = _guard_lossy((args.trigger or "").strip(), "--trigger", allow_lossy)
    source = _guard_lossy((args.source or "").strip(), "--source", allow_lossy)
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
    row = [fact, args.type, who, source, args.since or "",
           args.can_say, trigger]
    _atomic(path, _append_table_row(text, row))
    return {"command": "note knowledge", "path": str(path), "fact": args.fact,
            "who": who, "trigger": trigger}


def cmd_hidden(args, module: Path) -> dict:
    payload = _text_arg(getattr(args, "text", None),
                        getattr(args, "text_file", None),
                        "--text", required=True,
                        allow_lossy=bool(getattr(args, "allow_lossy", False)))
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
    t.add_argument("--player", help="verbatim player text; '-' for stdin (UTF-8)")
    t.add_argument("--player-file", help="UTF-8 file with player text; '-' for stdin")
    t.add_argument("--dm", help="DM reply text; '-' for stdin (UTF-8)")
    t.add_argument("--dm-file", help="UTF-8 file with DM text; '-' for stdin")
    t.add_argument("--allow-lossy", action="store_true",
                   help="write text even if it looks like lost Cyrillic")
    t.add_argument("--stage", choices=["scene", "combat", "close", "final"],
                   default="scene",
                   help="lint_send stage: combat needs 'Порядок ходов:'")
    t.add_argument("--skip-lint", action="store_true",
                   help="skip lint_send (only for repairing an existing log)")
    t.set_defaults(func=cmd_transcript)

    h = sub.add_parser("hidden", help="append a [hidden] block to TRANSCRIPT")
    h.add_argument("--text", help="text; '-' for stdin (UTF-8)")
    h.add_argument("--text-file", help="UTF-8 file with text; '-' for stdin")
    h.add_argument("--allow-lossy", action="store_true",
                   help="write text even if it looks like lost Cyrillic")
    h.set_defaults(func=cmd_hidden)

    c = sub.add_parser("chronicle", help="append scene lines")
    c.add_argument("--date", required=True, help="section title, e.g. 'день 3 — брод'")
    c.add_argument("--text", action="append", help="one line; repeatable")
    c.add_argument("--text-file", help="file with lines, or '-' for stdin")
    c.add_argument("--allow-lossy", action="store_true",
                   help="write text even if it looks like lost Cyrillic")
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
    k.add_argument("--allow-lossy", action="store_true",
                   help="write text even if it looks like lost Cyrillic")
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
