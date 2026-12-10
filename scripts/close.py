#!/usr/bin/env python3
"""
close.py — one checklist for Scene close and module close.

`run/continuity.md` and `run/module-end.md` are long on purpose; the DM reads
them once and then forgets a step. This script runs the mechanical checks and
prints one list. A `[BLOCK]` stops the close until it is fixed or explicitly
waived.

    python scripts/close.py --module <m> --stage scene
    python scripts/close.py --module <m> --stage module --strict
    python scripts/close.py --module <m> --stage module --waive "elog=см. пост-мортем"

Waivers are written to `DM-TRACE.md` when that file exists (mode not `off`),
otherwise they are printed for the post-mortem. `--json` is machine-readable.

Why a separate command: `lint_run.py` checks the log, `continuity.py` checks
the scene mechanics; neither knows whether the module was actually closed,
whether `DEVIATIONS` was cleared, or whether the three epilogue questions and
their answer reached the transcript.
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
SCRIPTS = Path(__file__).resolve().parent

NON_HERO = {
    "README", "STATE", "DM-BIBLE", "PLAN", "MAP", "KNOWLEDGE", "HANDOUTS",
    "TRANSCRIPT", "ROLLS", "DEVIATIONS", "CHRONICLE", "SESSION-ZERO",
    "PLAYER-BRIEF", "SAGA", "DM-TRACE", "CLUE-MAP", "EPILOGUE",
    "MANIFEST", "PROCEDURE", "PLAYER-INSTRUCTIONS", "NPC-CAST", "npcs",
    "npcs-full", "world", "session-log", "SESSION-PLAN", "SESSION-LOG",
}
CLOSE_RE = re.compile(r"(?i)\bмодуль\s+закрыт\b")


class Item:
    def __init__(self, code: str, name: str, status: str, detail: str = ""):
        self.code = code
        self.name = name
        self.status = status
        self.detail = detail

    def as_dict(self) -> dict:
        return {"code": self.code, "name": self.name,
                "status": self.status, "detail": self.detail}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _find_sheet(module: Path) -> Path | None:
    folders = [module]
    if (module.parent / "player-view").is_dir():
        folders.append(module.parent)
    for folder in folders:
        for path in sorted(folder.glob("*.md")):
            if path.stem in NON_HERO:
                continue
            if re.search(r"^#\s+\S", _read(path), re.MULTILINE):
                return path
    return None


def _hero(module: Path) -> str:
    sheet = _find_sheet(module)
    if sheet:
        m = re.search(r"^#\s+(.+)$", _read(sheet), re.MULTILINE)
        if m:
            return m.group(1).strip()
    return ""


def _run(script: str, args: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run([sys.executable, str(SCRIPTS / script), *args],
                           capture_output=True, text=True, encoding="utf-8")
    except OSError as exc:
        return 2, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def _json(stdout: str) -> dict:
    text = stdout.strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _lint(module: Path) -> tuple[Item, Item]:
    hero = _hero(module)
    args = ["--module", str(module), "--json"]
    if hero:
        args += ["--hero", hero]
    rc, out, err = _run("lint_run.py", args)
    data = _json(out)
    if not data:
        return (Item("lint", "lint_run", "BLOCK", (err or out).strip()[:200]),
                Item("lint_warnings", "lint warnings", "OK"))
    errors = data.get("errors") or []
    warnings = data.get("warnings") or []
    err_item = Item("lint", "lint_run",
                    "BLOCK" if errors else "OK",
                    f"{len(errors)} errors" if errors else "")
    warn_item = Item("lint_warnings", "lint warnings",
                     "WARN" if warnings else "OK",
                     f"{len(warnings)} — " + " | ".join(warnings[:3])
                     if warnings else "")
    return err_item, warn_item


def _continuity(module: Path) -> Item:
    rc, out, err = _run("continuity.py", ["--module", str(module),
                                          "--json", "check"])
    data = _json(out)
    if not data:
        return Item("continuity", "continuity", "BLOCK",
                    (err or out).strip()[:200])
    blockers = int(data.get("blockers") or 0)
    warnings = int(data.get("warnings") or 0)
    if blockers:
        bad = [c for c in data.get("checks", [])
               if str(c.get("status", "")).upper() == "BLOCK"]
        return Item("continuity", "continuity", "BLOCK",
                    "; ".join(str(c.get("name")) for c in bad[:4]))
    return Item("continuity", "continuity", "WARN" if warnings else "OK",
                f"{warnings} warnings" if warnings else "")


def _items(module: Path, sheet: Path | None) -> Item:
    args = ["--module", str(module), "--json", "check"]
    if sheet:
        args += ["--sheet", str(sheet)]
    rc, out, err = _run("items.py", args)
    data = _json(out)
    if not data:
        return Item("items", "items check", "BLOCK",
                    (err or out).strip()[:200])
    ok = data.get("ok")
    errs = data.get("errors") or []
    return Item("items", "items check", "OK" if ok else "BLOCK",
                f"{len(errs)} errors" if errs else "")


def _slots(sheet: Path | None) -> Item:
    """The slot table is the only record of a limited resource; check it parses."""
    if not sheet:
        return Item("slots", "slots check", "OK", "no sheet")
    rc, out, err = _run("slots.py", ["--sheet", str(sheet), "--json", "check"])
    data = _json(out)
    if not data:
        if "нет блока SLOTS" in (err or ""):
            return Item("slots", "slots check", "OK", "no slot block")
        return Item("slots", "slots check", "BLOCK",
                    (err or out).strip()[:200])
    errs = data.get("errors") or []
    return Item("slots", "slots check", "OK" if data.get("ok") else "BLOCK",
                "; ".join(str(e) for e in errs[:3]))


def _sidekicks(module: Path) -> Item:
    """A card that links a sidekick sheet must agree with it."""
    folder = module / "registry" / "npcs"
    if not folder.is_dir():
        return Item("sidekick", "sidekick check", "OK", "")
    checked = 0
    bad: list[str] = []
    for card in sorted(folder.glob("*.md")):
        m = re.search(r"^sheet:\s*(.+?)\s*$", _read(card), re.MULTILINE)
        if not m:
            continue
        checked += 1
        sheet = (module.parent / m.group(1).strip()).resolve()
        rc, out, err = _run("sidekick.py", ["check", "--sheet", str(sheet),
                                            "--card", str(card)])
        if rc != 0:
            first = (out or err).strip().splitlines()
            bad.append(f"{card.stem}: {first[0][:160] if first else 'exit ' + str(rc)}")
    if bad:
        return Item("sidekick", "sidekick check", "BLOCK", "; ".join(bad[:3]))
    return Item("sidekick", "sidekick check", "OK",
                f"{checked} sheets" if checked else "")


def _registry(module: Path) -> list[Item]:
    out = []
    for code, args in (
        ("registry", ["validate"]),
        ("time", ["time", "verify"]),
        ("where", ["where", "verify"]),
    ):
        rc, raw, err = _run("registry.py",
                            ["--module", str(module), "--json", *args])
        data = _json(raw)
        ok = data.get("ok")
        detail = ""
        if not data:
            ok = rc == 0
            detail = (err or raw).strip()[:160]
        elif not ok:
            detail = "; ".join((data.get("errors") or [])[:3])
        out.append(Item(code, " ".join(args), "OK" if ok else "BLOCK", detail))
    return out


def _deviation_rows(module: Path) -> int:
    path = module / "DEVIATIONS.md"
    if not path.exists():
        return 0
    n = 0
    for line in _read(path).splitlines():
        if re.match(r"^\|\s*\d+\s*\|", line.strip()):
            n += 1
    return n


def _player_caught(module: Path) -> int:
    path = module / "DEVIATIONS.md"
    if not path.exists():
        return 0
    return len(re.findall(r"(?i)поймал:\s*player", _read(path)))


def _combat(module: Path) -> Item:
    path = module / "state" / "COMBAT.md"
    if not path.exists():
        return Item("combat", "combat state", "OK", "no fight")
    m = re.search(r"(?im)^\*\*Статус:\*\*\s*(.+)$", _read(path))
    status = (m.group(1).strip() if m else "").lower()
    if status and "окончен" not in status:
        return Item("combat", "combat state", "BLOCK", status)
    return Item("combat", "combat state", "OK", status or "—")


def _saga(module: Path) -> Item:
    for path in (module / "SAGA.md", module.parent / "SAGA.md"):
        if path.exists() and path.stat().st_size > 40:
            return Item("saga", "SAGA", "OK", str(path))
    return Item("saga", "SAGA", "BLOCK", "SAGA.md не найден")


def _epilogue(module: Path) -> Item:
    transcript = _read(module / "TRANSCRIPT.md")
    if re.search(r"(?im)^##\s+Эпилог\b", transcript):
        return Item("epilogue", "epilogue questions", "OK", "")
    for name in ("EPILOGUE.md", "state/EPILOGUE.md"):
        path = module / name
        if path.exists() and "?" in _read(path):
            return Item("epilogue", "epilogue questions", "OK", str(path))
    return Item("epilogue", "epilogue questions", "BLOCK",
                "нет блока «## Эпилог» с вопросами и ответом")


def _sheet_status(module: Path, sheet: Path | None) -> Item:
    if not sheet:
        return Item("sheet_status", "sheet status", "OK", "no sheet")
    text = _read(sheet)
    if CLOSE_RE.search(_read(module / "STATE.md")) and "идёт" in text:
        return Item("sheet_status", "sheet status", "WARN",
                    "STATE закрыт, а в листе «идёт»")
    return Item("sheet_status", "sheet status", "OK", "")


def _trace_mode(module: Path) -> str:
    m = re.search(r"(?im)^\*\*DM-TRACE:\*\*\s*(\w+)",
                  _read(module / "STATE.md"))
    return m.group(1).lower() if m else "off"


def _record_waivers(module: Path, waivers: list[str]) -> None:
    if not waivers:
        return
    path = module / "DM-TRACE.md"
    if not path.exists() or _trace_mode(module) == "off":
        return
    text = _read(path).rstrip()
    if "## Close waivers" not in text:
        text += "\n\n## Close waivers\n"
    for line in waivers:
        text += f"\n- {line}"
    path.write_text(text + "\n", encoding="utf-8", newline="")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="close.py",
                                description="Scene/module close checklist")
    p.add_argument("--module", required=True)
    p.add_argument("--stage", choices=["scene", "module"], default="module")
    p.add_argument("--waive", action="append", default=[],
                   metavar="CODE=REASON")
    p.add_argument("--strict", action="store_true",
                   help="warnings are failures too")
    p.add_argument("--json", dest="as_json", action="store_true")
    args = p.parse_args(argv)

    module = Path(args.module).expanduser()
    if not module.is_dir():
        print(f"close: module not found: {module}", file=sys.stderr)
        return 2
    module = module.resolve()
    sheet = _find_sheet(module)

    waivers: dict[str, str] = {}
    for raw in args.waive:
        if "=" not in raw:
            print(f"close: --waive must be CODE=REASON: {raw!r}", file=sys.stderr)
            return 2
        code, reason = raw.split("=", 1)
        waivers[code.strip()] = reason.strip()

    items: list[Item] = [_continuity(module)]
    lint_err, lint_warn = _lint(module)
    items += [lint_err, lint_warn]
    items.append(_items(module, sheet))
    items.append(_slots(sheet))
    items.append(_sidekicks(module))
    items += _registry(module)
    items.append(_combat(module))
    items.append(_sheet_status(module, sheet))

    rows = _deviation_rows(module)
    if args.stage == "module":
        items.append(Item("deviations", "DEVIATIONS",
                          "BLOCK" if rows else "OK",
                          f"{rows} rows — очисти журнал, итог в пост-мортем"
                          if rows else ""))
        items.append(_saga(module))
        items.append(_epilogue(module))
    else:
        items.append(Item("deviations", "DEVIATIONS",
                          "WARN" if rows > 3 else "OK",
                          f"{rows} rows (>3)" if rows > 3 else f"{rows} rows"))

    caught = _player_caught(module)
    items.append(Item("player_caught", "player-caught defects", "WARN" if caught else "OK",
                      f"{caught} — пост-мортем обязан назвать добавленную проверку"
                      if caught else ""))

    for item in items:
        if item.code in waivers:
            item.status = "WAIVED"
            item.detail = (item.detail + " | " if item.detail else "") + \
                f"waived: {waivers[item.code]}"
    _record_waivers(module, [f"{c}: {r}" for c, r in waivers.items()])

    blocks = [i for i in items if i.status == "BLOCK"]
    warns = [i for i in items if i.status == "WARN"]
    ok = not blocks and not (args.strict and warns)

    if args.as_json:
        print(json.dumps({"ok": ok, "stage": args.stage,
                          "checks": [i.as_dict() for i in items],
                          "blocks": [i.code for i in blocks],
                          "warnings": [i.code for i in warns]},
                         ensure_ascii=False, indent=2))
    else:
        print(f"CLOSE — {module.name} ({args.stage})")
        for item in items:
            mark = {"OK": "OK  ", "WARN": "WARN", "BLOCK": "BLOCK",
                    "WAIVED": "WAIV"}.get(item.status, item.status)
            line = f"[{mark}] {item.name}"
            if item.detail:
                line += f" — {item.detail}"
            print(line)
        manual = ["три вопроса эпилога и ответ — в TRANSCRIPT/EPILOGUE",
                  "пост-мортем: что сработало, что менять, player-caught",
                  "SAGA и CHRONICLE обновлены"]
        print("\nMANUAL:")
        for line in manual:
            print(f"  - {line}")
        if blocks:
            print(f"\n{len(blocks)} блокер(а) — модуль не закрыт.")
        elif warns:
            print(f"\n{len(warns)} предупреждени(е); --strict сделает их ошибками.")
        else:
            print("\nOK: можно закрывать.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
