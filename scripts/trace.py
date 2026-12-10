#!/usr/bin/env python3
"""
trace.py — read the DM-TRACE mode and append one scene entry.

    python scripts/trace.py --module <module> show
    python scripts/trace.py --module <module> add --scene "3 — Брод" \
        --field "Итог=верёвку вернули" --field "Проверки=Intimidation 13"

`show` is the only way run/scene checks the mode; `add` refuses when the mode
is `off`, so an audit file is never created by accident.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

TRACE_RE = re.compile(r"^\*\*DM-TRACE:\*\*\s*(\w+)", re.IGNORECASE | re.MULTILINE)
MODES = ("off", "compact", "debug")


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


def _mode(module: Path) -> str:
    state = module / "STATE.md"
    if not state.exists():
        return "off"
    m = TRACE_RE.search(_read(state))
    return m.group(1).lower() if m else "off"


def _trace_path(module: Path) -> Path:
    return module / "DM-TRACE.md"


def _tail(text: str, n: int) -> list[str]:
    lines = text.rstrip().splitlines()
    return lines[-n:] if n > 0 else lines


def _append_journal_row(text: str, cid: str, scene: str, summary: str,
                        mode: str) -> str:
    lines = text.splitlines()
    header_i = None
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if "id" in cells and any("сцен" in c for c in cells):
            header_i = i
            break
    if header_i is None:
        return text
    last = header_i
    for i in range(header_i + 1, len(lines)):
        if lines[i].strip().startswith("|"):
            last = i
        elif lines[i].strip():
            break
    row = [cid, scene, summary.replace("|", "\\|"), mode]
    lines.insert(last + 1, "| " + " | ".join(row) + " |")
    return "\n".join(lines).rstrip() + "\n"


def cmd_show(args, module: Path) -> dict:
    mode = _mode(module)
    path = _trace_path(module)
    out = {"command": "trace show", "mode": mode,
           "path": str(path), "exists": path.exists()}
    if path.exists():
        out["lines"] = _tail(_read(path), args.lines or 20)
    return out


def _run_json(script: str, args: list[str]) -> dict:
    path = Path(__file__).resolve().parent / script
    try:
        p = subprocess.run([sys.executable, str(path), *args],
                           capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(p.stdout or "")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _count_rows(text: str, column: str, value: str) -> int:
    from gmdata import parse_tables
    n = 0
    for table in parse_tables(text):
        heads = [h.strip().lower() for h in table["header"]]
        if not any(column in h for h in heads):
            continue
        i = next(i for i, h in enumerate(heads) if column in h)
        for row in table["rows"]:
            if i < len(row) and row[i].strip().lower() == value:
                n += 1
    return n


def audit(module: Path) -> dict:
    hero = ""
    try:
        from lint_run import _hero_from_sheet
        hero = _hero_from_sheet(module)
    except Exception:
        pass
    lint_args = ["--module", str(module), "--json"]
    if hero:
        lint_args += ["--hero", hero]
    lint = _run_json("lint_run.py", lint_args)
    cont = _run_json("continuity.py", ["--module", str(module),
                                       "--json", "check"])
    rolls_path = module / "ROLLS.md"
    transcript = module / "TRANSCRIPT.md"
    rolls = rolls_path.read_text(encoding="utf-8") if rolls_path.exists() else ""
    text = transcript.read_text(encoding="utf-8") if transcript.exists() else ""
    dev = module / "DEVIATIONS.md"
    dev_text = dev.read_text(encoding="utf-8") if dev.exists() else ""
    out = {
        "open": _count_rows(rolls, "скрытый", "открытый"),
        "hidden": _count_rows(rolls, "скрытый", "скрытый"),
        "hidden_blocks": len(re.findall(r"(?m)^\s*\[hidden\]\s*$", text)),
        "order": len(re.findall(r"(?im)^\s*Порядок\s+ходов\s*:", text)),
        "lint_errors": len(lint.get("errors") or []),
        "lint_warnings": len(lint.get("warnings") or []),
        "continuity_blockers": int(cont.get("blockers") or 0),
        "player_caught": len(re.findall(r"(?i)поймал:\s*player", dev_text)),
    }
    out["line"] = (
        f"open {out['open']}, hidden {out['hidden']}, "
        f"hidden-blocks {out['hidden_blocks']}, order {out['order']}, "
        f"lint {out['lint_errors']}/{out['lint_warnings']}, "
        f"continuity {out['continuity_blockers']}, "
        f"player-caught {out['player_caught']}")
    return out


def cmd_audit(args, module: Path) -> dict:
    out = audit(module)
    return {"command": "trace audit", "audit": out}


def cmd_add(args, module: Path) -> dict:
    mode = _mode(module)
    if mode == "off":
        raise GmError("DM-TRACE is off in STATE.md; do not create the file")
    if not args.scene:
        raise GmError("--scene is required, e.g. '3 — Брод'")
    fields = []
    for pair in args.field or []:
        if "=" not in pair:
            raise GmError(f"--field must be KEY=VALUE: {pair!r}")
        key, value = pair.split("=", 1)
        fields.append((key.strip(), value.strip()))
    if args.text:
        fields.append(("Итог", args.text.strip()))
    if not fields:
        raise GmError("add needs --field and/or --text")
    if getattr(args, "audit", False):
        fields.insert(0, ("Аудит", audit(module)["line"]))
    path = _trace_path(module)
    text = _read(path) if path.exists() else (
        f"# DM-TRACE — {module.name}\n\n"
        "> Опциональный аудит; включён режимом в `STATE.md`.\n\n"
        "## Журнал сцен\n\n"
        "| ID | Сцена | Итог | Режим |\n|---|---|---|---|\n")
    cid = args.id or str(max([int(x) for x in re.findall(r"^##\s+(\d+)", text,
                                                        re.MULTILINE)] or [0]) + 1)
    entry = f"\n## {cid} — {args.scene.strip()}\n\n"
    entry += "\n".join(f"- **{k}:** {v}" for k, v in fields) + "\n"
    summary = next((v for k, v in fields if k.lower() == "итог"), fields[0][1])
    text = _append_journal_row(text, cid, args.scene.strip(),
                               summary[:80], mode)
    _write(path, text.rstrip() + "\n" + entry)
    return {"command": "trace add", "id": cid, "mode": mode,
            "path": str(path), "fields": [k for k, _ in fields]}


def render(obj: dict) -> str:
    if obj["command"] == "trace show":
        out = [f"DM-TRACE: {obj['mode']}"]
        if not obj["exists"]:
            out.append("файла нет")
        elif obj["mode"] != "off":
            out.append(obj["path"])
            out.append("")
            out.extend(obj.get("lines") or [])
        return "\n".join(out)
    if obj["command"] == "trace audit":
        return "Аудит: " + obj["audit"]["line"]
    return (f"trace add: {obj['id']} ({obj['mode']}) — "
            f"{', '.join(obj['fields'])}\n→ {obj['path']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="trace.py",
                                description="DM-TRACE mode and scene audit entries.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("show", help="print the mode and the tail")
    s.add_argument("--lines", type=int, default=20)
    s.set_defaults(func=cmd_show)
    s = sub.add_parser("add", help="append one scene entry")
    s.add_argument("--scene", required=True)
    s.add_argument("--id", help="entry number; default: next")
    s.add_argument("--field", action="append", metavar="KEY=VALUE")
    s.add_argument("--text", help="shortcut for --field 'Итог=...'")
    s.add_argument("--audit", action="store_true",
                   help="prepend the computed 'Аудит' line")
    s.set_defaults(func=cmd_add)
    s = sub.add_parser("audit", help="computed delivery/counts line")
    s.set_defaults(func=cmd_audit)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"trace: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
