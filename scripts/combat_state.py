#!/usr/bin/env python3
"""combat_state.py — runtime HP/status/conditions for the active fight.

The NPC card is the immutable statblock. This script owns only the live state
of the encounter in `state/COMBAT.md`:

    python3 combat_state.py --module <module> init --scene "2" --input fight.json
    python3 combat_state.py --module <module> damage --name "Волк 2" --amount 6
    python3 combat_state.py --module <module> heal --name "Дарн" --amount 3
    python3 combat_state.py --module <module> status --name "Волк 2" --text dead
    python3 combat_state.py --module <module> condition add --name "Мунзир" --text prone
    python3 combat_state.py --module <module> next
    python3 combat_state.py --module <module> show
    python3 combat_state.py --module <module> end

Input for `init` is a JSON object:
    {"scene": "2", "combatants": [
      {"id": "npc-wolf-2", "name": "Волк 2", "side": "monster",
       "initiative": 19, "hp": 11, "max_hp": 11, "ac": 13,
       "conditions": [], "status": "active"}
    ]}

`damage` clamps at 0 and marks the row `0 HP`; it does not decide whether the
creature is unconscious, captured or dead. Apply the system's `defeat` hook and
set the final status with `status`. `heal` clamps at `max_hp`.

The table is the only writer target; do not edit `COMBAT.md` by hand while a
fight is live.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from gmdata import (GmError, atomic_write, parse_tables, read_text,  # noqa: E402
                    render_table)

HEADERS = ["ID", "Имя", "Сторона", "Инициатива", "HP", "MaxHP", "AC",
           "Условия", "Статус"]


class StateError(Exception):
    pass


def state_path(module: pathlib.Path) -> pathlib.Path:
    return module / "state" / "COMBAT.md"


def _col(header: list[str], *names: str):
    for i, h in enumerate(header):
        h = h.strip().lower()
        if any(h == n or h.startswith(n) for n in names):
            return i
    return None


def _cell(row: list[str], i) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def _table(text: str):
    for t in parse_tables(text):
        if t["section"].strip().lower() != "бойцы":
            continue
        heads = [h.strip().lower() for h in t["header"]]
        if "id" in heads and "имя" in heads:
            return t
    return None


def read_state(module: pathlib.Path) -> dict:
    p = state_path(module)
    if not p.exists():
        raise StateError(f"{p} not found; run `init` first")
    text = read_text(p)
    t = _table(text)
    if not t:
        raise StateError(f"{p}: no `## Бойцы` table")
    h = t["header"]
    idx = {name: _col(h, name) for name in
           ("id", "имя", "сторона", "инициатива", "hp", "maxhp", "ac",
            "условия", "статус")}
    rows = []
    for r in t["rows"]:
        iid = _cell(r, idx["id"])
        if not iid:
            continue
        def num(name, default=0):
            raw = _cell(r, idx[name])
            try:
                return int(raw)
            except ValueError:
                return default
        rows.append({
            "id": iid,
            "name": _cell(r, idx["имя"]),
            "side": _cell(r, idx["сторона"]) or "npc",
            "initiative": num("инициатива"),
            "hp": num("hp"),
            "max_hp": num("maxhp"),
            "ac": num("ac"),
            "conditions": [c.strip() for c in _cell(r, idx["условия"]).split(",")
                           if c.strip() and c.strip() != "—"],
            "status": _cell(r, idx["статус"]) or "active",
        })
    meta = {}
    for line in text.splitlines():
        m = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", line.strip())
        if m:
            meta[m.group(1).strip().lower()] = m.group(2).strip()
    return {"scene": meta.get("сцена", ""), "round": int(meta.get("раунд", "1") or 1),
            "turn": meta.get("ход", ""), "status": meta.get("статус", "active"),
            "combatants": rows}


def write_state(module: pathlib.Path, state: dict) -> None:
    rows = []
    for c in state["combatants"]:
        rows.append([
            c["id"], c["name"], c["side"], str(c["initiative"]),
            str(c["hp"]), str(c["max_hp"]), str(c["ac"]),
            ", ".join(c["conditions"]) or "—", c["status"],
        ])
    text = (
        f"# COMBAT — {state.get('scene', '')}\n\n"
        "> Runtime state. Пишет только `combat_state.py`; карточки НПЦ — шаблон.\n"
        "> После боя — `combat_state.py end`.\n\n"
        f"**Сцена:** {state.get('scene', '')}\n"
        f"**Раунд:** {state.get('round', 1)}\n"
        f"**Ход:** {state.get('turn', '')}\n"
        f"**Статус:** {state.get('status', 'active')}\n\n"
        "## Бойцы\n\n" + "\n".join(render_table(HEADERS, rows))
    )
    atomic_write(state_path(module), text)


def find(state: dict, needle: str) -> dict:
    needle = needle.strip().lower()
    matches = [c for c in state["combatants"]
               if c["id"].lower() == needle or c["name"].lower() == needle]
    if not matches:
        matches = [c for c in state["combatants"]
                   if needle in c["id"].lower() or needle in c["name"].lower()]
    if not matches:
        raise StateError(f"combatant not found: {needle!r}")
    if len(matches) > 1:
        raise StateError(
            f"ambiguous combatant {needle!r}: " +
            ", ".join(f"{c['id']} ({c['name']})" for c in matches))
    return matches[0]


def _int(value, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise StateError(f"{field} must be an integer")


def cmd_init(args) -> None:
    module = pathlib.Path(args.module).resolve()
    if args.input:
        data = json.loads(pathlib.Path(args.input).read_text(encoding="utf-8"))
    else:
        data = json.loads(args.combatants or "[]")
    if isinstance(data, list):
        data = {"combatants": data}
    combatants = data.get("combatants")
    if not isinstance(combatants, list) or not combatants:
        raise StateError("init needs a non-empty `combatants` array")
    rows = []
    for i, c in enumerate(combatants, 1):
        name = str(c.get("name") or c.get("id") or f"#{i}")
        max_hp = _int(c.get("max_hp", c.get("hp", 1)), "max_hp")
        hp = _int(c.get("hp", max_hp), "hp")
        rows.append({
            "id": str(c.get("id") or name.lower().replace(" ", "-")),
            "name": name,
            "side": str(c.get("side") or c.get("type") or "npc"),
            "initiative": _int(c.get("initiative", 0), "initiative"),
            "hp": hp, "max_hp": max_hp,
            "ac": _int(c.get("ac", 10), "ac"),
            "conditions": list(c.get("conditions") or []),
            "status": str(c.get("status") or "active"),
        })
    rows.sort(key=lambda r: r["initiative"], reverse=True)
    state = {
        "scene": str(data.get("scene") or args.scene or ""),
        "round": 1, "turn": rows[0]["name"], "status": "active",
        "combatants": rows,
    }
    write_state(module, state)
    print(f"COMBAT: {len(rows)} combatants; turn 1 — {state['turn']}")


def cmd_damage(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    c = find(state, args.name)
    amount = _int(args.amount, "amount")
    if amount < 0:
        raise StateError("amount must be >= 0; use `heal` to restore HP")
    c["hp"] = max(0, c["hp"] - amount)
    if c["hp"] == 0 and not args.status:
        c["status"] = "0 HP"
        print(f"WARN: {c['name']} at 0 HP; apply the system defeat hook, "
              f"then `status --text ...`", file=sys.stderr)
    if args.status:
        c["status"] = args.status
    write_state(module, state)
    print(f"{c['name']}: HP {c['hp']}/{c['max_hp']} [{c['status']}]")


def cmd_heal(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    c = find(state, args.name)
    amount = _int(args.amount, "amount")
    if amount < 0:
        raise StateError("amount must be >= 0; use `damage` to reduce HP")
    c["hp"] = min(c["max_hp"], c["hp"] + amount)
    if args.status:
        c["status"] = args.status
    write_state(module, state)
    print(f"{c['name']}: HP {c['hp']}/{c['max_hp']} [{c['status']}]")


def cmd_status(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    c = find(state, args.name)
    c["status"] = args.text
    write_state(module, state)
    print(f"{c['name']}: статус — {c['status']}")


def cmd_condition(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    c = find(state, args.name)
    text = args.text.strip()
    if args.action == "add":
        if text not in c["conditions"]:
            c["conditions"].append(text)
    else:
        c["conditions"] = [x for x in c["conditions"] if x.lower() != text.lower()]
    write_state(module, state)
    print(f"{c['name']}: {', '.join(c['conditions']) or '—'}")


def cmd_next(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    names = [c["name"] for c in state["combatants"]]
    if not names:
        raise StateError("no combatants")
    if state["turn"] in names:
        i = names.index(state["turn"])
    else:
        i = 0
    i += 1
    if i >= len(names):
        i = 0
        state["round"] += 1
    state["turn"] = names[i]
    write_state(module, state)
    print(f"Раунд {state['round']}, ход — {state['turn']}")


def cmd_show(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    print(f"Сцена: {state['scene']} | Раунд {state['round']} | Ход: {state['turn']}")
    print("\n".join(render_table(HEADERS, [[
        c["id"], c["name"], c["side"], str(c["initiative"]),
        str(c["hp"]), str(c["max_hp"]), str(c["ac"]),
        ", ".join(c["conditions"]) or "—", c["status"],
    ] for c in state["combatants"]])))


def cmd_end(args) -> None:
    module = pathlib.Path(args.module).resolve()
    state = read_state(module)
    state["status"] = "окончен"
    write_state(module, state)
    print("COMBAT: окончен; файл оставлен для аудита.")


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description="Runtime HP/status for state/COMBAT.md")
    p.add_argument("--module", default=".", help="module directory")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init")
    s.add_argument("--scene", default="")
    s.add_argument("--input", help="JSON file")
    s.add_argument("--combatants", help="JSON array/object")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("damage")
    s.add_argument("--name", required=True)
    s.add_argument("--amount", required=True)
    s.add_argument("--status", default="")
    s.set_defaults(func=cmd_damage)

    s = sub.add_parser("heal")
    s.add_argument("--name", required=True)
    s.add_argument("--amount", required=True)
    s.add_argument("--status", default="")
    s.set_defaults(func=cmd_heal)

    s = sub.add_parser("status")
    s.add_argument("--name", required=True)
    s.add_argument("--text", required=True)
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("condition")
    s.add_argument("action", choices=["add", "remove"])
    s.add_argument("--name", required=True)
    s.add_argument("--text", required=True)
    s.set_defaults(func=cmd_condition)

    s = sub.add_parser("next")
    s.set_defaults(func=cmd_next)

    s = sub.add_parser("show")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("end")
    s.set_defaults(func=cmd_end)

    args = p.parse_args(argv)
    try:
        args.func(args)
    except (StateError, GmError, json.JSONDecodeError) as exc:
        print(f"combat_state.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
