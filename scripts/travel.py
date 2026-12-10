#!/usr/bin/env python3
"""
travel.py — advance time by the route in MAP.md, not by feel.

`registry.py time advance --hours 9 --minutes 40` lets the DM stretch a road to
fit the scene; `MAP.md` already says how long it takes. This command is the one
path for "we go from A to B":

    python scripts/travel.py --module <m> --from loc-ford --to loc-city-gates \
        --with npc-darn,npc-grosh
    python scripts/travel.py --module <m> --from loc-pass --to loc-ford --reason "спуск"

It advances the clock by the route's minutes and (optionally) moves the named
NPCs with the party. It prints the path, the duration, the dangers/conditions
and the arrival; it does not narrate and does not move the PC (the PC is not in
`WHERE.md`).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gmdata import (GmError, MapStore, Registry, TimeStore, WhereStore,  # noqa: E402
                    format_duration, format_ts)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="travel.py",
                                description="Advance time by the MAP.md route")
    p.add_argument("--module", required=True)
    p.add_argument("--from", dest="from_", required=True, help="loc-id")
    p.add_argument("--to", required=True, help="loc-id")
    p.add_argument("--with", dest="with_", default="",
                   help="npc-id[,...] that travel with the party")
    p.add_argument("--reason", default="")
    p.add_argument("--json", dest="as_json", action="store_true")
    args = p.parse_args(argv)

    module = Path(args.module).expanduser()
    if not module.is_dir():
        print(f"travel: module not found: {module}", file=sys.stderr)
        return 2
    module = module.resolve()

    try:
        reg = Registry(module)
        reg.get("place", args.from_)
        reg.get("place", args.to)
        route = MapStore(module).route(args.from_, args.to)
        if route is None:
            raise GmError(f"no route {args.from_} → {args.to}; add it with "
                          f"`registry.py link add`")
        minutes = int(route["minutes"])
        if minutes <= 0:
            raise GmError("route has no duration; fix MAP.md first")
        hours, mins = divmod(minutes, 60)
        store = TimeStore(module)
        before = format_ts(store.now())
        store.advance(hours, mins,
                      reason=args.reason or f"{args.from_} → {args.to}",
                      event="travel")
        after = format_ts(store.now())

        moved, skipped = [], []
        party = [x.strip() for x in args.with_.split(",") if x.strip()]
        if party:
            where = WhereStore(module)
            for npc in party:
                rows = where.get(npc=npc)
                if not rows:
                    skipped.append(f"{npc}: нет в WHERE")
                    continue
                if rows[0]["place"] != args.from_:
                    skipped.append(f"{npc}: сейчас в {rows[0]['place']}, "
                                   f"не в {args.from_}")
                    continue
                try:
                    where.move(npc, args.to, at=after,
                               reason=args.reason or
                               f"travel: {args.from_} → {args.to}")
                except GmError as exc:
                    skipped.append(f"{npc}: {exc}")
                    continue
                moved.append(npc)
    except GmError as exc:
        print(f"travel: {exc}", file=sys.stderr)
        return 2

    names = {}
    for pid in route["path"]:
        try:
            names[pid] = reg.get("place", pid).name
        except GmError:
            names[pid] = pid
    path = " → ".join(names[p] for p in route["path"])
    out = {"command": "travel", "path": route["path"], "names": names,
           "minutes": minutes, "before": before, "after": after,
           "moved": moved, "skipped": skipped,
           "danger": route.get("danger") or []}
    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"{path} — {format_duration(minutes)}")
        if route.get("danger"):
            print("опасность: " + ", ".join(route["danger"]))
        conditions = [e.get("condition") for e in route.get("edges", [])
                      if e.get("condition")]
        if conditions:
            print("условие: " + "; ".join(conditions))
        print(f"время: {before} → {after}")
        if moved:
            print("с тобой: " + ", ".join(moved))
        for line in skipped:
            print(f"warning: {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
