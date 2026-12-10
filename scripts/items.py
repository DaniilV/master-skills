#!/usr/bin/env python3
"""items.py — module-level item registry and movement ledger.

Current state:  state/ITEMS.md
History:        state/LEDGER.md
Startup seed:   items.py seed --file items.seed

The item registry is the single current source for all tracked items: PC,
NPCs, loot on locations, money. The character sheet only receives a generated
view of `owner=pc` items. The ledger is append-only. Seed only trackable
items (quest/unique, changing hands, takeable loot, evidence, destructible);
ordinary personal gear is created on touch.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

import inventory as invmod  # noqa: E402
from slugify import english_item_base, slugify  # noqa: E402
from gmdata import (GmError, Registry, TimeStore, atomic_write, format_ts,
                    parse_ts, parse_tables, read_text, render_table)  # noqa: E402

ITEMS_HEADERS = ["ID", "Имя", "Тип", "Владелец", "Место", "Кол-во",
                 "Заряды", "Состояние", "Заметки"]
LEDGER_HEADERS = ["#", "Когда", "Сцена", "Что", "Кол-во", "Откуда", "Куда",
                  "Остаток", "Причина"]
ITEM_ID_RE = re.compile(r"^[a-z][a-z0-9:-]*$")


def items_path(module: Path) -> Path:
    return module / "state" / "ITEMS.md"


def ledger_path(module: Path) -> Path:
    return module / "state" / "LEDGER.md"


def _cell(row, i):
    return row[i].strip() if i is not None and i < len(row) else ""


def _col(header, *names):
    for i, h in enumerate(header):
        h = h.strip().lower()
        if any(h == n or h.startswith(n) for n in names):
            return i
    return None


def _table(text: str, section: str, required: tuple[str, ...]):
    for t in parse_tables(text):
        if t["section"].strip().lower() != section.lower():
            continue
        heads = [h.strip().lower() for h in t["header"]]
        if all(any(req in h for h in heads) for req in required):
            return t
    return None


def read_items(module: Path) -> dict[str, dict]:
    p = items_path(module)
    if not p.exists():
        return {}
    t = _table(read_text(p), "Вещи", ("id", "имя"))
    if not t:
        return {}
    h = t["header"]
    i_id, i_name = _col(h, "id"), _col(h, "имя")
    i_type, i_owner = _col(h, "тип"), _col(h, "владелец")
    i_place, i_qty = _col(h, "место"), _col(h, "кол-во")
    i_charges, i_state = _col(h, "заряды"), _col(h, "состояние")
    i_note = _col(h, "заметки")
    out = {}
    for r in t["rows"]:
        iid = _cell(r, i_id)
        if not iid:
            continue
        qty = _cell(r, i_qty) or "1"
        try:
            qn = int(qty)
        except ValueError:
            qn = 1
        charges = _cell(r, i_charges)
        out[iid] = {
            "id": iid, "name": _cell(r, i_name), "type": _cell(r, i_type),
            "owner": _cell(r, i_owner), "place": _cell(r, i_place),
            "qty": qn, "charges": charges,
            "state": _cell(r, i_state), "note": _cell(r, i_note),
        }
    return out


def write_items(module: Path, rows: dict[str, dict]) -> None:
    ordered = sorted(rows.values(), key=lambda r: (r.get("name", "").lower(), r.get("id", "")))
    body = "\n".join(render_table(ITEMS_HEADERS, [
        [r.get("id", ""), r.get("name", ""), r.get("type", ""),
         r.get("owner", ""), r.get("place", ""), str(r.get("qty", 1)),
         r.get("charges", ""), r.get("state", ""), r.get("note", "")]
        for r in ordered
    ]))
    text = (
        "# ITEMS — вещи модуля\n\n"
        "> Текущее состояние. Пишет только `items.py`.\n"
        "> История движения — `LEDGER.md`.\n\n"
        "## Вещи\n\n" + body
    )
    atomic_write(items_path(module), text)


def read_ledger(module: Path) -> list[dict]:
    p = ledger_path(module)
    if not p.exists():
        return []
    t = _table(read_text(p), "Движение", ("когда", "что"))
    if not t:
        return []
    h = t["header"]
    cols = {
        "n": _col(h, "#"), "at": _col(h, "когда"), "scene": _col(h, "сцена"),
        "what": _col(h, "что"), "qty": _col(h, "кол-во"),
        "from": _col(h, "откуда"), "to": _col(h, "куда"),
        "left": _col(h, "остаток"), "reason": _col(h, "причина"),
    }
    out = []
    for r in t["rows"]:
        out.append({k: _cell(r, i) for k, i in cols.items()})
    return out


def write_ledger(module: Path, rows: list[dict]) -> None:
    body = "\n".join(render_table(LEDGER_HEADERS, [
        [str(i + 1), r.get("at", ""), r.get("scene", ""), r.get("what", ""),
         r.get("qty", ""), r.get("from", ""), r.get("to", ""),
         r.get("left", ""), r.get("reason", "")]
        for i, r in enumerate(rows)
    ]))
    text = (
        "# LEDGER — движение вещей\n\n"
        "> Append-only. Пишет только `items.py`.\n"
        "> Текущее состояние — `ITEMS.md`.\n\n"
        "## Движение\n\n" + body
    )
    atomic_write(ledger_path(module), text)


def _at(module: Path, value: str | None) -> tuple[str, str]:
    ts = parse_ts(value) if value else TimeStore(module).now()
    return format_ts(ts), format_ts(ts)


def _check_target(module: Path, owner: str, place: str) -> None:
    reg = Registry(module)
    if owner not in ("pc", "none", "unknown"):
        reg.get("npc", owner)
    if place in ("carried", "unknown"):
        return
    if place.startswith("loc-"):
        reg.get("place", place)
    elif place.startswith("npc-"):
        reg.get("npc", place)
    elif place != "none":
        raise GmError(f"bad place {place!r}; expected carried, loc-..., npc-..., unknown")


def _append(module: Path, rows: list[dict], *, at: str, scene: str, what: str,
            qty: str, src: str, dst: str, left: str, reason: str) -> None:
    rows.append({"at": at, "scene": scene, "what": what, "qty": qty,
                 "from": src, "to": dst, "left": left, "reason": reason})
    write_ledger(module, rows)


def _target(owner: str, place: str) -> str:
    return f"{owner}@{place}"


def _default_place(owner: str) -> str:
    """Held items are carried; owner already says who holds them.

    A location is written only when nobody owns the item (`owner=none,
    place=loc-...`). This keeps the NPC's `where` record the single source of
    the item's position: when the NPC moves, the item moves with them.
    """
    return "carried" if owner == "pc" or owner.startswith("npc-") else "unknown"


def cmd_add(args, module: Path) -> dict:
    rows = read_items(module)
    iid = args.id
    if not ITEM_ID_RE.match(iid):
        raise GmError("item id must be lowercase letters, digits, '-', ':'")
    if iid in rows:
        raise GmError(f"item already exists: {iid}")
    place = args.place or _default_place(args.owner)
    _check_target(module, args.owner, place)
    at, _ = _at(module, args.at)
    rows[iid] = {"id": iid, "name": args.name, "type": args.type,
                 "owner": args.owner, "place": place, "qty": args.qty,
                 "charges": args.charges or "", "state": args.state,
                 "note": args.note or ""}
    write_items(module, rows)
    led = read_ledger(module)
    _append(module, led, at=at, scene=args.scene, what=iid, qty=f"+{args.qty}",
            src="none@none", dst=_target(args.owner, place),
            left=str(args.qty), reason=args.reason or "add")
    return {"command": "items add", "item": iid, "record": rows[iid]}


def cmd_seed(args, module: Path) -> dict:
    """Bulk-add starting items from a pipe-separated seed file.

    Line format:
        id|name|type|owner|place|qty|charges|state|note
    Only `id` and `name` are required; the rest default to
    `misc|pc|carried|1||good|`.
    """
    path = Path(args.file)
    if not path.is_file():
        raise GmError(f"seed file not found: {path}")
    rows = read_items(module)
    at, _ = _at(module, args.at)
    led = read_ledger(module)
    added = []
    for lineno, raw in enumerate(read_text(path).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        while len(parts) < 9:
            parts.append("")
        iid, name, typ, owner, place, qty, charges, state, note = parts[:9]
        if not iid or not name:
            raise GmError(f"seed line {lineno}: id and name are required")
        if not ITEM_ID_RE.match(iid):
            raise GmError(f"seed line {lineno}: bad item id {iid!r}")
        if iid in rows:
            raise GmError(f"seed line {lineno}: item already exists: {iid}")
        try:
            qn = int(qty or "1")
        except ValueError:
            raise GmError(f"seed line {lineno}: qty must be an integer")
        owner = owner or "pc"
        place = place or _default_place(owner)
        _check_target(module, owner, place)
        rows[iid] = {"id": iid, "name": name, "type": typ or "misc",
                     "owner": owner, "place": place, "qty": qn,
                     "charges": charges, "state": state or "good",
                     "note": note}
        led.append({"at": at, "scene": args.scene, "what": iid,
                    "qty": f"+{qn}", "from": "none@none",
                    "to": _target(owner, place), "left": str(qn),
                    "reason": args.reason or "seed"})
        added.append(iid)
    write_items(module, rows)
    write_ledger(module, led)
    return {"command": "items seed", "added": added}


def cmd_move(args, module: Path) -> dict:
    rows = read_items(module)
    rec = rows.get(args.id)
    if rec is None:
        raise GmError(f"item not found: {args.id}")
    place = args.place or _default_place(args.owner)
    if args.owner == "none" and not args.place:
        raise GmError("--place is required when owner=none: loc-... or unknown")
    _check_target(module, args.owner, place)
    at, _ = _at(module, args.at)
    src = _target(rec["owner"], rec["place"])
    qty = args.qty

    if qty is not None and qty != rec["qty"]:
        if qty < 1:
            raise GmError("--qty must be positive")
        if qty > rec["qty"]:
            raise GmError(f"cannot move {qty}; only {rec['qty']} in the stack")
        # Partial stack: one row cannot live in two places. Split off a new
        # row (same name, same id family) and leave the remainder where it was.
        new_id = _split_id(rows, rec["id"])
        part = dict(rec)
        part.update({"id": new_id, "qty": qty,
                     "owner": args.owner, "place": place})
        rec["qty"] -= qty
        rows[new_id] = part
        write_items(module, rows)
        led = read_ledger(module)
        _append(module, led, at=at, scene=args.scene, what=rec["id"],
                qty=f"-{qty}", src=src, dst=src, left=str(rec["qty"]),
                reason=f"{args.reason or 'move'} (часть → {new_id})")
        _append(module, led, at=at, scene=args.scene, what=new_id,
                qty=f"+{qty}", src=src, dst=_target(args.owner, place),
                left=str(qty),
                reason=f"split from {rec['id']}: {args.reason or 'move'}")
        return {"command": "items move", "item": rec["id"],
                "split": new_id, "left": rec["qty"],
                "record": part, "source": rec}

    rec["owner"], rec["place"] = args.owner, place
    write_items(module, rows)
    led = read_ledger(module)
    _append(module, led, at=at, scene=args.scene, what=args.id,
            qty=str(rec["qty"]), src=src, dst=_target(args.owner, place),
            left=str(rec["qty"]), reason=args.reason or "move")
    return {"command": "items move", "item": args.id, "record": rec}


def _split_id(rows: dict, base: str) -> str:
    n = 1
    while f"{base}-{n}" in rows:
        n += 1
    return f"{base}-{n}"


def cmd_remove(args, module: Path) -> dict:
    rows = read_items(module)
    rec = rows.get(args.id)
    if rec is None:
        raise GmError(f"item not found: {args.id}")
    if args.qty > rec["qty"]:
        raise GmError(f"cannot remove {args.qty}; only {rec['qty']} left")
    at, _ = _at(module, args.at)
    src = _target(rec["owner"], rec["place"])
    rec["qty"] -= args.qty
    left = rec["qty"]
    if left == 0:
        rows.pop(args.id)
    write_items(module, rows)
    led = read_ledger(module)
    _append(module, led, at=at, scene=args.scene, what=args.id,
            qty=f"-{args.qty}", src=src, dst="none@none",
            left=str(left), reason=args.reason or "remove")
    return {"command": "items remove", "item": args.id, "left": left}


def cmd_charge(args, module: Path) -> dict:
    rows = read_items(module)
    rec = rows.get(args.id)
    if rec is None:
        raise GmError(f"item not found: {args.id}")
    raw = str(rec.get("charges") or "").strip()
    if raw in ("", "—", "-"):
        raise GmError(f"{args.id}: no charges")
    try:
        old = int(raw)
    except ValueError:
        raise GmError(f"{args.id}: bad charges {raw!r}") from None
    by = args.by
    if by <= 0:
        raise GmError("--by must be positive")
    if by > old:
        raise GmError(f"cannot spend {by} charges; only {old} left")
    at, _ = _at(module, args.at)
    new = old - by
    rec["charges"] = str(new)
    write_items(module, rows)
    led = read_ledger(module)
    target = _target(rec["owner"], rec["place"])
    _append(module, led, at=at, scene=args.scene, what=args.id,
            qty=f"charge -{by}", src=target, dst=target,
            left=str(rec["qty"]), reason=args.reason or "charge")
    return {"command": "items charge", "item": args.id,
            "old": old, "left": new, "qty": rec["qty"]}


def cmd_money(args, module: Path) -> dict:
    rows = read_items(module)
    rec = rows.get("money-pc")
    if rec is None:
        rec = {"id": "money-pc", "name": "Деньги", "type": "money",
               "owner": "pc", "place": "carried", "qty": 0,
               "charges": "", "state": "good", "note": "в меди (мм)"}
        rows["money-pc"] = rec
    old = rec["qty"]
    new = old + args.amount
    if new < 0:
        raise GmError(f"money cannot go below zero: {old} + {args.amount}")
    at, _ = _at(module, args.at)
    rec["qty"] = new
    write_items(module, rows)
    led = read_ledger(module)
    _append(module, led, at=at, scene=args.scene, what="money-pc",
            qty=f"{args.amount:+d}", src="pc@carried", dst="pc@carried",
            left=str(new), reason=args.reason or "money")
    return {"command": "items money", "amount": args.amount, "left": new}


def _read_id_map(path: str | None) -> dict[str, str]:
    """Read `Name|english-base` lines (UTF-8). Blank/comment lines are skipped."""
    if not path:
        return {}
    text = read_text(Path(path))
    out = {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            name, base = line.split("|", 1)
        elif "=" in line:
            name, base = line.split("=", 1)
        else:
            raise GmError(f"id-map line {lineno}: expected 'Имя|english-base'")
        name, base = name.strip(), base.strip().lower()
        if not name or not base:
            raise GmError(f"id-map line {lineno}: both name and base are required")
        base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-")
        if not base:
            raise GmError(f"id-map line {lineno}: base has no [a-z0-9-]")
        out[name.casefold()] = base
    return out


def _next_item_number(rows: dict[str, dict], width: int) -> int:
    """Global counter, so the suffix is unique even if two bases are the same."""
    top = 0
    for iid in rows:
        m = re.search(r"-(\d+)$", iid)
        if m:
            top = max(top, int(m.group(1)))
    return top + 1


def _make_item_id(base: str, number: int, prefix: str, width: int) -> str:
    base = slugify(base, fallback="item")
    if prefix and base.startswith(prefix):
        base = base[len(prefix):]
    iid = f"{prefix}{base}-{number:0{width}d}"
    return re.sub(r"-+", "-", iid).strip("-")


def cmd_import_sheet(args, module: Path) -> dict:
    """Seed ITEMS from the existing INVENTORY block of a character sheet."""
    sheet = Path(args.sheet).expanduser()
    text = read_text(sheet)
    span = invmod.find_block(text, "")
    if span is None:
        raise GmError(f"no INVENTORY block in {sheet}")
    inv = invmod.parse_block(text[span.body_start:span.body_end])
    if getattr(args, "draft_id_map", None):
        path = Path(args.draft_id_map)
        lines = [f"{item.name}|" for item in inv.items]
        atomic_write(path, "\n".join(lines) + ("\n" if lines else ""))
        return {"command": "items import-sheet", "draft_id_map": str(path),
                "items": len(lines)}
    id_map = _read_id_map(getattr(args, "id_map", None))
    prefix = getattr(args, "id_prefix", "")
    if prefix is None:
        prefix = ""
    width = int(getattr(args, "id_width", 3) or 3)
    rows = read_items(module)
    at, _ = _at(module, args.at)
    added = 0
    next_number = _next_item_number(rows, width)
    # Keep existing items; match by name+owner to avoid duplicates.
    by_name = {(r["name"].casefold(), r["owner"]): r for r in rows.values()}
    for item in inv.items:
        key = (item.name.casefold(), args.owner)
        if key in by_name:
            continue
        base = (id_map.get(item.name.casefold())
                or english_item_base(item.name)
                or slugify(item.name))
        iid = _make_item_id(base, next_number, prefix, width)
        while iid in rows:
            next_number += 1
            iid = _make_item_id(base, next_number, prefix, width)
        next_number += 1
        if not ITEM_ID_RE.match(iid):
            raise GmError(f"generated bad item id {iid!r} for {item.name!r}")
        rec = {"id": iid, "name": item.name, "type": "misc",
               "owner": args.owner, "place": args.place, "qty": item.qty,
               "charges": str(item.charges) if item.charges is not None else "",
               "state": "good", "note": item.note}
        rows[iid] = rec
        by_name[key] = rec
        added += 1
        led = read_ledger(module)
        _append(module, led, at=at, scene=args.scene, what=iid,
                qty=f"+{item.qty}", src="none@none",
                dst=_target(args.owner, args.place), left=str(item.qty),
                reason=args.reason or "import from sheet")
    money = inv.money_cp
    if money:
        rec = rows.get("money-pc")
        if rec is None:
            rows["money-pc"] = {"id": "money-pc", "name": "Деньги", "type": "money",
                                "owner": "pc", "place": "carried", "qty": money,
                                "charges": "", "state": "good", "note": "в меди (мм)"}
        else:
            rec["qty"] += money
        led = read_ledger(module)
        _append(module, led, at=at, scene=args.scene, what="money-pc",
                qty=f"+{money}", src="none@none", dst="pc@carried",
                left=str(rows["money-pc"]["qty"]),
                reason=args.reason or "import from sheet")
        added += 1
    write_items(module, rows)
    return {"command": "items import-sheet", "added": added, "sheet": str(sheet)}


def cmd_list(args, module: Path) -> dict:
    rows = list(read_items(module).values())
    if args.owner:
        rows = [r for r in rows if r["owner"] == args.owner]
    if args.place:
        rows = [r for r in rows if r["place"] == args.place]
    if args.type:
        rows = [r for r in rows if r["type"] == args.type]
    return {"command": "items list", "items": sorted(rows, key=lambda r: r["id"])}


def cmd_history(args, module: Path) -> dict:
    rows = [r for r in read_ledger(module) if r["what"] == args.id]
    return {"command": "items history", "rows": rows[-args.limit:]}


def _pc_inventory(module: Path):
    rows = read_items(module)
    money = rows.get("money-pc", {}).get("qty", 0)
    inv = invmod.Inventory(money_cp=money)
    for r in sorted(rows.values(), key=lambda r: (r["name"].lower(), r["id"])):
        if r["owner"] != "pc" or r["id"] == "money-pc":
            continue
        charges = None
        try:
            if r["charges"] not in ("", "—", "-"):
                charges = int(r["charges"])
        except ValueError:
            charges = None
        inv.items.append(invmod.Item(
            name=r["name"], qty=r["qty"], charges=charges,
            where=_place_label(module, r["place"]), note=r["note"]))
    return inv


def _default_sheet(module: Path) -> Path | None:
    """Find the hero sheet next to the module folder (campaign root layout)."""
    marker = "<!-- INVENTORY:START -->"
    candidates: list[Path] = []
    root = module.parent
    looks_like_campaign = ((root / "player-view").is_dir()
                           or (root / "MANIFEST.md").exists())
    dirs = [module] + ([root] if looks_like_campaign else [])
    for folder in dirs:
        for p in sorted(folder.glob("*.md")):
            if p.name in ("MANIFEST.md", "SAGA.md"):
                continue
            try:
                if marker in read_text(p):
                    candidates.append(p)
            except GmError:
                continue
    return candidates[0] if len(candidates) == 1 else None


def cmd_check(args, module: Path) -> dict:
    rows = read_items(module)
    errors = []
    warnings = []
    reg = Registry(module)
    for r in rows.values():
        try:
            _check_target(module, r["owner"], r["place"])
        except GmError as e:
            errors.append(f"{r['id']}: {e}")
        if r["qty"] < 0:
            errors.append(f"{r['id']}: negative qty")
        if r["owner"].startswith("npc-") and r["place"].startswith("loc-"):
            warnings.append(
                f"{r['id']}: owner {r['owner']} + place {r['place']} duplicates "
                f"position; use place=carried and read the NPC's `where`")
        if r["owner"] == "pc" and r["place"].startswith("loc-"):
            warnings.append(
                f"{r['id']}: PC item at {r['place']}; use carried, or owner=none "
                f"when the PC leaves it behind")
        if r["owner"] == "none" and r["place"] == "carried":
            warnings.append(f"{r['id']}: owner=none but place=carried")
        if r["place"].startswith("npc-"):
            warnings.append(
                f"{r['id']}: place {r['place']} is legacy; use owner={r['place']} "
                f"+ place=carried, or owner=none + place=loc-...")
    led = read_ledger(module)
    last = {}
    for r in led:
        if r["what"]:
            try:
                last[r["what"]] = int(r["left"])
            except ValueError:
                errors.append(f"ledger {r['n']}: bad remainder {r['left']!r}")
    for iid, rec in rows.items():
        if iid not in last:
            errors.append(f"{iid}: no ledger opening/record")
        elif last[iid] != rec["qty"]:
            errors.append(f"{iid}: ITEMS {rec['qty']} != LEDGER {last[iid]}")
    for iid in last:
        if iid not in rows and last[iid] != 0:
            errors.append(f"{iid}: ledger has {last[iid]}, ITEMS has no row")
    # The current row must agree with the last position the ledger recorded.
    last_pos = {}
    for r in led:
        if r["what"] and r.get("to") and r["to"] != "none@none":
            last_pos[r["what"]] = r["to"]
    for iid, rec in rows.items():
        want = _target(rec["owner"], rec["place"])
        got = last_pos.get(iid)
        if got and got != want:
            errors.append(f"{iid}: ITEMS says {want}, LEDGER ends at {got}")
    sheet = Path(args.sheet).expanduser() if args.sheet else _default_sheet(module)
    if sheet is None:
        warnings.append("hero sheet not found; run with --sheet to reconcile INVENTORY")
    elif not sheet.exists():
        errors.append(f"sheet not found: {sheet}")
    else:
        text = read_text(sheet)
        span = invmod.find_block(text, "")
        if span is None:
            errors.append(f"{sheet}: no INVENTORY block")
        else:
            got = invmod.parse_block(text[span.body_start:span.body_end])
            want = _pc_inventory(module)
            if got.money_cp != want.money_cp:
                errors.append(f"sheet money {got.money_cp} != ITEMS {want.money_cp}")
            got_items = {(i.name.casefold(), i.qty): i.charges for i in got.items}
            want_items = {(i.name.casefold(), i.qty): i.charges for i in want.items}
            if got_items != want_items:
                errors.append("sheet INVENTORY differs from ITEMS (pc view)")
    return {"command": "items check", "ok": not errors, "errors": errors,
            "warnings": warnings, "items": len(rows), "ledger": len(led)}


def _place_label(module: Path, place: str) -> str:
    if place == "carried":
        return "с собой"
    if place == "unknown":
        return "неизвестно"
    if place.startswith("loc-"):
        try:
            return f"в {Registry(module).get('place', place).name}"
        except GmError:
            return place
    if place.startswith("npc-"):
        try:
            return f"у {Registry(module).get('npc', place).name}"
        except GmError:
            return place
    return place


def cmd_sheet(args, module: Path) -> dict:
    inv = _pc_inventory(module)
    money = inv.money_cp
    sheet = Path(args.sheet).expanduser()
    text = read_text(sheet)
    block = invmod.render_block(inv, "")
    span = invmod.find_block(text, "")
    if span is not None:
        text = invmod.replace_block(text, span, inv, "")
    else:
        text = invmod.insert_block(text, block, "Снаряжение")
    rel = os.path.relpath(ledger_path(module), sheet.parent).replace("\\", "/")
    line = f"**Журнал операций:** [{rel}]({rel}) — история вещей и денег."
    if "**Журнал операций:**" in text:
        text = re.sub(r"\*\*Журнал операций:\*\*[^\n]*", line, text, count=1)
    else:
        text = text.replace("<!-- INVENTORY:END -->",
                            "<!-- INVENTORY:END -->\n\n" + line, 1)
    atomic_write(sheet, text)
    return {"command": "items sheet", "sheet": str(sheet), "items": len(inv.items),
            "money_cp": money}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="items.py", description="module item registry")
    p.add_argument("--module", required=True)
    p.add_argument("--json", action="store_true")
    sub = p.add_subparsers(dest="action", required=True)

    def common(s):
        s.add_argument("--at", help="timestamp 'd2 18:00'; default module time")
        s.add_argument("--scene", default="")
        s.add_argument("--reason", default="")

    s = sub.add_parser("add")
    common(s)
    s.add_argument("--id", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--type", default="misc")
    s.add_argument("--owner", default="pc")
    s.add_argument("--place", default="",
                   help="omit for carried; use loc-... only when owner=none")
    s.add_argument("--qty", type=int, default=1)
    s.add_argument("--charges", default="")
    s.add_argument("--state", default="good")
    s.add_argument("--note", default="")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("seed")
    common(s)
    s.add_argument("--file", required=True)
    s.set_defaults(func=cmd_seed)

    s = sub.add_parser("move")
    common(s)
    s.add_argument("--id", required=True)
    s.add_argument("--owner", required=True)
    s.add_argument("--place", default="",
                   help="omit for carried; required for owner=none (loc-...)")
    s.add_argument("--qty", type=int)
    s.set_defaults(func=cmd_move)

    s = sub.add_parser("remove")
    common(s)
    s.add_argument("--id", required=True)
    s.add_argument("--qty", type=int, default=1)
    s.set_defaults(func=cmd_remove)

    s = sub.add_parser("charge")
    common(s)
    s.add_argument("--id", required=True)
    s.add_argument("--by", type=int, default=1)
    s.set_defaults(func=cmd_charge)

    s = sub.add_parser("money")
    common(s)
    s.add_argument("--amount", type=int, required=True, help="copper; negative = spend")
    s.set_defaults(func=cmd_money)

    s = sub.add_parser("import-sheet")
    common(s)
    s.add_argument("--sheet", required=True)
    s.add_argument("--owner", default="pc")
    s.add_argument("--place", default="carried")
    s.add_argument("--id-map", help="UTF-8 file: 'Имя|english-base' per line")
    s.add_argument("--id-prefix", default="",
                   help="id prefix; default '' gives sword-001, 'item-' gives item-sword-001")
    s.add_argument("--id-width", type=int, default=3,
                   help="numeric suffix width (default 3: sword-001)")
    s.add_argument("--draft-id-map", help="write 'Имя|' lines and exit")
    s.set_defaults(func=cmd_import_sheet)

    s = sub.add_parser("list")
    s.add_argument("--owner")
    s.add_argument("--place")
    s.add_argument("--type")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("history")
    s.add_argument("--id", required=True)
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_history)

    s = sub.add_parser("check")
    s.add_argument("--sheet")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("sheet")
    s.add_argument("--sheet", required=True)
    s.set_defaults(func=cmd_sheet)
    return p


def render(obj: dict) -> str:
    cmd = obj["command"]
    if cmd == "items add":
        r = obj["record"]
        return f"added: {r['id']} — {r['name']} ×{r['qty']} ({r['owner']}@{r['place']})"
    if cmd == "items seed":
        return f"seeded: {len(obj['added'])} items — " + ", ".join(obj["added"])
    if cmd == "items move":
        r = obj["record"]
        return f"moved: {r['id']} → {r['owner']}@{r['place']}"
    if cmd == "items remove":
        return f"removed: {obj['item']} - left {obj['left']}"
    if cmd == "items charge":
        return f"charge: {obj['item']} - {obj['old']} -> {obj['left']}"
    if cmd == "items money":
        return f"money: {obj['amount']:+d} мм; left {obj['left']} мм"
    if cmd == "items import-sheet":
        if "draft_id_map" in obj:
            return f"draft id map: {obj['items']} names -> {obj['draft_id_map']}"
        return f"imported: {obj['added']} records from {obj['sheet']}"
    if cmd == "items list":
        if not obj["items"]:
            return "no items"
        return "\n".join(f"- {r['name']} ({r['id']}) ×{r['qty']} — "
                         f"{r['owner']}@{r['place']}" for r in obj["items"])
    if cmd == "items history":
        return "\n".join(f"- {r['at']} — {r['what']}: {r['qty']} "
                         f"{r['from']} → {r['to']} ({r['reason']})"
                         for r in obj["rows"]) or "no records"
    if cmd == "items check":
        lines = ([f"OK: items {obj['items']}, ledger {obj['ledger']}"]
                 if obj["ok"] else
                 ["FAIL:"] + [f"- {e}" for e in obj["errors"]])
        if obj.get("warnings"):
            lines += ["WARN:"] + [f"- {w}" for w in obj["warnings"]]
        return "\n".join(lines)
    if cmd == "items sheet":
        return f"sheet: {obj['sheet']} — items {obj['items']}, money {obj['money_cp']} мм"
    return str(obj)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = Path(args.module).expanduser()
    if not module.is_dir():
        print(f"items: module not found: {module}", file=sys.stderr)
        return 1
    try:
        obj = args.func(args, module.resolve())
    except GmError as e:
        print(f"items: {e}", file=sys.stderr)
        return 1
    print(__import__("json").dumps(obj, ensure_ascii=False, indent=2, default=str)
          if args.json else render(obj))
    if args.action == "check" and not obj["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
