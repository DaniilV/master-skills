#!/usr/bin/env python3
"""
roster.py — build the JSON combat roster from registries and the hero sheet.

    python scripts/roster.py --module <module> --loc loc-ford
    python scripts/roster.py --module <module> --npc npc-wolf:2 --npc npc-rolf
    python scripts/roster.py --module <module> --loc loc-ford --pc-sheet Munzir.md

Output is a JSON array for `combat.py init`:
    [{"name": "...", "type": "pc|npc", "hp": 16, "max_hp": 16,
      "ac": 14, "dex_mod": 2}, ...]

NPC numbers come from `registry.py npc statblock` (fenced yaml); the PC sheet
is parsed for name, HP, AC and initiative. No second statblock file is created.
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

from gmdata import GmError, Registry, WhereStore, read_text  # noqa: E402
from registry import _parse_statblock  # noqa: E402


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _find_sheet(module: Path) -> Path:
    candidates = list(module.glob("*.md")) + sorted(module.parent.glob("*.md"))
    for p in candidates:
        if p.name in ("MANIFEST.md", "SAGA.md", "README.md"):
            continue
        try:
            text = read_text(p)
        except GmError:
            continue
        if "## Здоровье" in text and "## Характеристики" in text:
            return p
    raise GmError("hero sheet not found; pass --pc-sheet")


def _pc_from_sheet(path: Path) -> dict:
    text = read_text(path)
    name = next((l.lstrip("# ").strip() for l in text.splitlines()
                 if l.startswith("# ")), path.stem)
    hp = re.search(r"\*\*Здоровье:\*\*\s*(\d+)\s*/\s*(\d+)", text)
    ac = re.search(r"\*\*Защита \(AC\):\*\*\s*(\d+)", text)
    init = re.search(r"\*\*Инициатива:\*\*\s*([+-]?\d+)", text)
    if not ac:
        raise GmError(f"{path}: no '**Защита (AC):**'")
    cur = int(hp.group(1)) if hp else 0
    mx = int(hp.group(2)) if hp else cur
    return {"name": name, "type": "pc", "hp": cur, "max_hp": mx,
            "ac": int(ac.group(1)),
            "dex_mod": int(init.group(1)) if init else 0}


def _npc_entry(reg: Registry, npc_id: str, index: int | None = None) -> dict:
    e = reg.get("npc", npc_id)
    data = _parse_statblock(e.body)
    if not data:
        raise GmError(f"{npc_id}: no fenced yaml statblock")
    if "hp_max" not in data or "ac" not in data:
        raise GmError(f"{npc_id}: statblock needs hp_max and ac")
    name = e.name + (f" {index}" if index is not None else "")
    return {"name": name, "type": "npc", "hp": int(data["hp_max"]),
            "max_hp": int(data["hp_max"]), "ac": int(data["ac"]),
            "dex_mod": int(data.get("dex_mod", 0))}


def cmd_build(args, module: Path) -> dict:
    reg = Registry(module)
    roster: list[dict] = []
    if args.pc_sheet or not args.no_pc:
        sheet = Path(args.pc_sheet).expanduser() if args.pc_sheet else _find_sheet(module)
        if not sheet.is_absolute():
            sheet = module / sheet if not sheet.exists() else sheet
        roster.append(_pc_from_sheet(sheet))

    npc_args = args.npc or []
    if not npc_args and args.loc:
        rows = WhereStore(module).get(place=args.loc,
                                      with_children=bool(args.with_children))
        for r in rows:
            status = str(r.get("status") or "").lower()
            if any(x in status for x in ("dead", "мёртв", "убит", "вне сцены")):
                continue
            npc_args.append(r["npc"])

    for spec in npc_args:
        if ":" in spec:
            npc_id, raw = spec.rsplit(":", 1)
            try:
                count = int(raw)
            except ValueError:
                raise GmError(f"bad --npc count: {spec!r}") from None
        else:
            npc_id, count = spec, 1
        if count < 1:
            raise GmError(f"bad --npc count: {spec!r}")
        if count == 1:
            roster.append(_npc_entry(reg, npc_id))
        else:
            for i in range(1, count + 1):
                roster.append(_npc_entry(reg, npc_id, i))
    if not roster:
        raise GmError("empty roster: give --loc or --npc")
    return {"command": "roster", "combatants": roster}


def render(obj: dict) -> str:
    return json.dumps(obj["combatants"], ensure_ascii=False)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="roster.py",
                                description="Build combat.py init JSON from registries.")
    p.add_argument("--module", required=True)
    p.add_argument("--json", dest="as_json", action="store_true",
                   help="wrap into {command, combatants}")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--loc", help="all active NPCs at this place")
    g.add_argument("--npc", action="append", metavar="ID[:COUNT]",
                   help="NPC id, optional count; repeatable")
    p.add_argument("--with-children", action="store_true")
    p.add_argument("--pc-sheet", help="hero sheet path; default: auto-find")
    p.add_argument("--no-pc", action="store_true", help="NPCs only")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        obj = cmd_build(args, module)
    except GmError as e:
        print(f"roster: {e}", file=sys.stderr)
        return 1
    print(render(obj))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
