#!/usr/bin/env python3
"""
continuity.py — one mechanical Scene close audit.

    python scripts/continuity.py --module <module> check [--json]
    python scripts/continuity.py --module <module> check --scene 3

Runs the checks that have script owners (transcript markers, where/time,
items, social, intents, clocks, registry validation) and prints one block.
It does not judge fiction: names, handouts and the final choice stay manual.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gmdata import (GmError, Registry, TimeStore, WhereStore, validate)  # noqa: E402
import brief  # noqa: E402
import deviation  # noqa: E402
import intent  # noqa: E402
import items  # noqa: E402
import lint_run  # noqa: E402
import social  # noqa: E402
import trace  # noqa: E402


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _check(status: str, name: str, detail: str = "") -> dict:
    return {"status": status, "name": name, "detail": detail}


def cmd_check(args, module: Path) -> dict:
    checks: list[dict] = []

    try:
        tr = brief.cmd_transcript(SimpleNamespace(mode="check", strict=False,
                                                  n=None, pattern=None),
                                  module)
        if tr["malformed"]:
            checks.append(_check("BLOCK", "transcript",
                                 f"malformed markers: {len(tr['malformed'])}"))
        elif tr["unknown_who"]:
            checks.append(_check("BLOCK", "transcript",
                                 f"unknown npc ids: {tr['unknown_who'][:3]}"))
        elif not tr["markers"]:
            checks.append(_check("WARN", "transcript", "no exchange markers"))
        else:
            checks.append(_check("OK", "transcript",
                                 f"markers {tr['markers']}"))
    except (Exception, SystemExit) as e:
        checks.append(_check("WARN", "transcript", str(e)))

    hidden_rep = lint_run.Report()
    lint_run.check_hidden_rolls_logged(module, hidden_rep)
    checks.append(_check("BLOCK" if hidden_rep.errors else "OK", "hidden rolls",
                         "; ".join(hidden_rep.errors[:3])))

    if (module / "state" / "WHERE.md").exists() or (module / "registry").exists():
        try:
            w = WhereStore(module).verify()
            checks.append(_check("OK" if w["ok"] else "BLOCK", "where verify",
                                 "" if w["ok"] else "; ".join(w["errors"][:3])))
        except Exception as e:
            checks.append(_check("WARN", "where verify", str(e)))
    try:
        t = TimeStore(module)
        if t.split:
            tv = t.verify()
            checks.append(_check("OK" if tv["ok"] else "BLOCK", "time verify",
                                 "" if tv["ok"] else "; ".join(tv["errors"][:3])))
    except Exception as e:
        checks.append(_check("WARN", "time verify", str(e)))

    if (module / "state" / "ITEMS.md").exists() or (module / "ITEMS.md").exists():
        try:
            ic = items.cmd_check(SimpleNamespace(sheet=None), module)
            checks.append(_check("OK" if ic["ok"] else "BLOCK", "items check",
                                 "" if ic["ok"] else "; ".join(ic["errors"][:3])))
        except Exception as e:
            checks.append(_check("BLOCK", "items check", str(e)))

    try:
        sc = social.cmd_show(SimpleNamespace(scene=args.scene, npc=None), module)
        if sc["big"] > 1:
            checks.append(_check("WARN", "social",
                                 f"{sc['big']} big concessions in scene {sc['scene']}"))
        else:
            checks.append(_check("OK", "social",
                                 f"concessions {sc['concessions']}"))
    except Exception as e:
        checks.append(_check("WARN", "social", str(e)))

    try:
        it = intent.cmd_show(SimpleNamespace(), module)
        if it["waiting"]:
            checks.append(_check("WARN", "intents",
                                 f"{it['waiting']} waiting"))
        else:
            checks.append(_check("OK", "intents", "all resolved"))
    except Exception:
        checks.append(_check("INFO", "intents", "no current block"))

    try:
        clocks = Registry(module).list("clock")
        if clocks:
            bad = [e.id for e in clocks
                   if not (0 <= int(e.meta.get("value", 0))
                           <= int(e.meta.get("max", 0)))]
            checks.append(_check("BLOCK" if bad else "OK", "clocks",
                                 ", ".join(bad) if bad else f"{len(clocks)} clocks"))
    except Exception as e:
        checks.append(_check("WARN", "clocks", str(e)))

    try:
        reg = validate(module)
        if not reg["ok"]:
            checks.append(_check("BLOCK", "registry validate",
                                 "; ".join(reg["errors"][:3])))
        else:
            checks.append(_check("OK", "registry validate", ""))
    except Exception as e:
        checks.append(_check("WARN", "registry validate", str(e)))

    try:
        tm = trace.cmd_show(SimpleNamespace(lines=0), module)
        checks.append(_check("INFO", "dm-trace",
                             f"{tm['mode']}, file {'yes' if tm['exists'] else 'no'}"))
    except Exception:
        pass

    try:
        dv = deviation.cmd_list(SimpleNamespace(), module)
        checks.append(_check("INFO", "deviations",
                             f"{max(0, len(dv['lines']) - 2)} rows"))
    except Exception:
        pass

    blockers = [c for c in checks if c["status"] == "BLOCK"]
    warnings = [c for c in checks if c["status"] == "WARN"]
    return {"command": "continuity check", "ok": not blockers,
            "checks": checks, "blockers": len(blockers),
            "warnings": len(warnings)}


def render(obj: dict) -> str:
    out = ["Scene close audit: " + ("OK" if obj["ok"] else "BLOCK")]
    for c in obj["checks"]:
        if c["status"] == "INFO":
            continue
        line = f"[{c['status']:>4}] {c['name']}"
        if c["detail"]:
            line += f" — {c['detail']}"
        out.append(line)
    if obj["ok"]:
        out.append("Механические проверки пройдены; остались ручные пункты "
                   "(имена, хендауты, финальный выбор).")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="continuity.py",
                                description="Mechanical Scene close audit.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("check")
    s.add_argument("--scene", help="scene number; default from STATE")
    s.set_defaults(func=cmd_check)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = args.func(args, module)
    except GmError as e:
        print(f"continuity: {e}", file=sys.stderr)
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2)
          if getattr(args, "as_json", False) else render(obj))
    return 0 if obj["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
