#!/usr/bin/env python3
"""
intent.py — the current player message and its explicit action breakdown.

One rolling file, overwritten each exchange: the verbatim words stay in
TRANSCRIPT.md; this file is the DM's working split of what the player declared
and which of those steps the world has already answered.

    python scripts/intent.py --module <module> set --json intents.json
    python scripts/intent.py --module <module> set --from-transcript --json -
    python scripts/intent.py --module <module> show
    python scripts/intent.py --module <module> status --index 2 --status разрешено
    python scripts/intent.py --module <module> clear

With **DM-TRACE:** debug, the previous block is copied into DM-TRACE.md before
overwriting, so the history of intent splits survives the run.

Storage: state/INTENTS.md (or INTENTS.md in a legacy module without state/).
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

KINDS = ("описание", "важное", "проверка", "мета")
STATUSES = ("ждёт", "разрешено", "пропущено", "не действие")

TRACE_RE = re.compile(r"^\*\*DM-TRACE:\*\*\s*(\w+)", re.IGNORECASE | re.MULTILINE)
PLAYER_RE = re.compile(
    r"^\s*(?:\*\*)?(?:игрок|pc|player)\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.+)$",
    re.IGNORECASE)
HEADERS = ["#", "Действие", "Тип", "Проверка", "Статус"]


class GmError(Exception):
    pass


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        raise GmError(f"cannot read {path}: {e}") from None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _intent_path(module: Path) -> Path:
    return module / "state" / "INTENTS.md" if (module / "state").is_dir() \
        else module / "INTENTS.md"


def _trace_mode(module: Path) -> str:
    p = module / "STATE.md"
    if not p.exists():
        return "off"
    m = TRACE_RE.search(_read(p))
    return m.group(1).lower() if m else "off"


def _cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().lower()


def _render(state: dict) -> str:
    lines = [
        f"# INTENTS — {state.get('module') or ''}".rstrip(),
        "",
        "> Текущая заявка игрока и её разбор. Слова — в `TRANSCRIPT.md`; это рабочая",
        "> разметка, не канон. Перезаписывается каждым обменом; при `DM-TRACE: debug`",
        "> старый блок уходит в `DM-TRACE.md`.",
        "",
        f"**Заявка:** {state.get('time') or '—'} | {state.get('place') or '—'} | "
        f"scene {state.get('scene') or '—'}",
        f"**Игрок:** {state.get('player') or '—'}",
        "",
        "| " + " | ".join(HEADERS) + " |",
        "|" + "---|" * len(HEADERS),
    ]
    for i, a in enumerate(state.get("actions") or [], 1):
        lines.append("| " + " | ".join([
            str(i), _cell(a.get("text", "")), _cell(a.get("kind", "важное")),
            _cell(a.get("check", "") or "—"), _cell(a.get("status", "ждёт")),
        ]) + " |")
    return "\n".join(lines) + "\n"


def _parse(text: str, module: Path) -> dict:
    state = {"module": module.name, "time": "", "place": "", "scene": "",
             "player": "", "actions": []}
    m = re.search(r"^\*\*Заявка:\*\*\s*(.*)$", text, re.MULTILINE)
    if m:
        parts = [p.strip() for p in m.group(1).split("|")]
        if len(parts) >= 1:
            state["time"] = parts[0].replace("—", "")
        if len(parts) >= 2:
            state["place"] = parts[1].replace("—", "")
        if len(parts) >= 3:
            state["scene"] = parts[2].replace("scene", "").replace("—", "").strip()
    m = re.search(r"^\*\*Игрок:\*\*\s*(.*)$", text, re.MULTILINE)
    if m:
        state["player"] = m.group(1).strip()
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().replace("\\|", "|") for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or cells[0] in ("#", ""):
            continue
        if not re.fullmatch(r"\d+", cells[0]):
            continue
        state["actions"].append({
            "text": cells[1], "kind": cells[2],
            "check": "" if cells[3] in ("—", "-") else cells[3],
            "status": cells[4] or "ждёт",
        })
    return state


def _last_player_line(module: Path) -> str:
    p = module / "TRANSCRIPT.md"
    if not p.exists():
        raise GmError("TRANSCRIPT.md not found")
    last = ""
    for line in _read(p).splitlines():
        m = PLAYER_RE.match(line)
        if m:
            last = m.group(1).strip()
    if not last:
        raise GmError("TRANSCRIPT.md has no 'Игрок:' line yet")
    return last


def _archive(module: Path, old_text: str) -> str | None:
    if _trace_mode(module) != "debug":
        return None
    body = old_text.strip()
    if not body:
        return None
    body = re.sub(r"^# INTENTS.*$", "", body, flags=re.MULTILINE).strip()
    body = "\n".join(l for l in body.splitlines()
                     if not l.strip().startswith(">")).strip()
    if not body:
        return None
    p = module / "DM-TRACE.md"
    text = _read(p) if p.exists() else (
        f"# DM-TRACE — {module.name}\n\n"
        "> Опциональный аудит; включён режимом `debug` в `STATE.md`.\n\n")
    if "## Заявки игрока" not in text:
        text = text.rstrip() + "\n\n## Заявки игрока\n"
    old = _parse(old_text, module)
    head = " | ".join(x for x in (
        old.get("time"), old.get("place"),
        f"scene {old['scene']}" if old.get("scene") else "") if x) or "заявка"
    block = "\n\n### " + head + "\n\n" + body
    _write(p, text.rstrip() + block + "\n")
    return str(p)


def cmd_set(args, module: Path) -> dict:
    raw = sys.stdin.read() if args.json == "-" else _read(Path(args.json))
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise GmError(f"bad JSON: {e}") from None
    actions = data.get("actions") or []
    if not actions:
        raise GmError("JSON needs a non-empty 'actions' list")
    clean_actions = []
    for i, a in enumerate(actions, 1):
        text = str(a.get("text") or "").strip()
        if not text:
            raise GmError(f"action #{i}: empty 'text'")
        kind = str(a.get("kind") or "важное").strip().lower()
        if kind not in KINDS:
            raise GmError(f"action #{i}: kind must be one of {', '.join(KINDS)}")
        status = str(a.get("status") or "ждёт").strip().lower()
        if status not in STATUSES:
            raise GmError(f"action #{i}: status must be one of {', '.join(STATUSES)}")
        clean_actions.append({"text": text, "kind": kind,
                              "check": str(a.get("check") or "").strip(),
                              "status": status})
    player = str(data.get("player") or "").strip()
    if args.from_transcript:
        player = _last_player_line(module)
    if not player:
        raise GmError("JSON needs 'player' (or use --from-transcript)")

    path = _intent_path(module)
    archived = None
    if path.exists():
        archived = _archive(module, _read(path))
    state = {
        "module": module.name,
        "time": args.at or str(data.get("time") or ""),
        "place": str(data.get("place") or ""),
        "scene": str(data.get("scene") or ""),
        "player": player,
        "actions": clean_actions,
    }
    _write(path, _render(state))
    waiting = sum(1 for a in clean_actions if a["status"] == "ждёт")
    return {"command": "intent set", "path": str(path), "count": len(clean_actions),
            "waiting": waiting, "archived": archived, "state": state}


def cmd_show(args, module: Path) -> dict:
    path = _intent_path(module)
    if not path.exists():
        raise GmError(f"{path} not found; run 'intent.py set'")
    state = _parse(_read(path), module)
    state["command"] = "intent show"
    state["path"] = str(path)
    state["waiting"] = sum(1 for a in state["actions"] if a["status"] == "ждёт")
    return state


def cmd_status(args, module: Path) -> dict:
    path = _intent_path(module)
    if not path.exists():
        raise GmError(f"{path} not found")
    state = _parse(_read(path), module)
    index = args.index
    if index < 1 or index > len(state["actions"]):
        raise GmError(f"action #{index} out of range 1..{len(state['actions'])}")
    status = args.status.strip().lower()
    if status not in STATUSES:
        raise GmError(f"status must be one of {', '.join(STATUSES)}")
    state["actions"][index - 1]["status"] = status
    _write(path, _render(state))
    return {"command": "intent status", "index": index, "status": status,
            "path": str(path)}


def cmd_clear(args, module: Path) -> dict:
    path = _intent_path(module)
    if path.exists():
        path.unlink()
    return {"command": "intent clear", "path": str(path)}


def render(obj: dict) -> str:
    if obj["command"] == "intent set":
        out = [f"intent set: {obj['count']} actions, waiting {obj['waiting']}",
               f"→ {obj['path']}"]
        if obj.get("archived"):
            out.append(f"previous block archived in {obj['archived']}")
        return "\n".join(out)
    if obj["command"] == "intent status":
        return f"intent status: #{obj['index']} → {obj['status']}"
    if obj["command"] == "intent clear":
        return f"intent clear: {obj['path']}"
    out = [f"Заявка: {obj.get('time') or '—'} | {obj.get('place') or '—'} | "
           f"scene {obj.get('scene') or '—'}"]
    out.append(f"  Игрок: «{obj.get('player') or ''}»")
    for i, a in enumerate(obj.get("actions") or [], 1):
        check = f" — {a['check']}" if a.get("check") else ""
        out.append(f"  {i}. [{a['kind']}] {a['text']}{check} — {a['status']}")
    out.append(f"  Ждут: {obj.get('waiting', 0)}/{len(obj.get('actions') or [])}")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="intent.py",
                                description="Current player message and its action split.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)

    s = sub.add_parser("set", help="write the current intent block from JSON")
    s.add_argument("--json", dest="json", required=True,
                   help="path to JSON, or - for stdin")
    s.add_argument("--from-transcript", action="store_true",
                   help="take the player text from the last TRANSCRIPT 'Игрок:' line")
    s.add_argument("--at", help="timestamp 'dN HH:MM' (default: from JSON)")
    s.set_defaults(func=cmd_set)

    s = sub.add_parser("show", help="read the current intent block")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("status", help="set one action status")
    s.add_argument("--index", type=int, required=True)
    s.add_argument("--status", required=True,
                   help=" / ".join(STATUSES))
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("clear", help="remove the current intent block")
    s.set_defaults(func=cmd_clear)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"intent: {e}", file=sys.stderr)
        return 1
    if getattr(args, "as_json", False):
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        print(render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
