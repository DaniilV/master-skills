#!/usr/bin/env python3
"""
roll.py — roll and log in one call

The guaranteed path for every roll: the result is printed AND appended to
ROLLS.md, so a roll cannot happen without a log row.

Usage:
    python3 roll.py roll --log <ROLLS.md> --scene "<сцена>" --who "<кто>"
                         --check "<что>" [--notation d20+8] [--vs check|save|attack]
                         [--dc N] [--dmg 1d8+8] [--note "причина"]
                         [--crit auto|dice|total|none] [--secret] [--system dnd5e]

    python3 roll.py init --log <ROLLS.md> --scene "<сцена>"
                         --combatants "Геук:1,Тобин:1,Гальт:3"
                         [--system dnd5e]

    JSON also works: --combatants '[{"name":"Геук","dex_mod":1},{"name":"Гуль","dex_mod":2}]'

Examples:
    python3 roll.py roll --log ".../ROLLS.md" --scene "5 — Архив" --who "Геук" \
        --check "Атака мечом" --notation "d20+8" --vs attack --dc 18 --dmg "1d8+8"

    python3 roll.py init --log ".../ROLLS.md" --scene "5 — Архив" \
        --combatants "Геук:1,Тобин:1,Гальт:3"

Output:
    roll:  d20 14 +8 = 22 vs AC 18 — HIT; урон 1d8+8 = 12
    init:  1. Гальт 22; 2. Геук 15; 3. Тобин 9
"""

import argparse
import contextlib
import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from dice import (  # noqa: E402
    CRIT_MODES,
    parse_notation,
    roll_dice,
    d20_verdict,
    _dc_verdict,
    format_modifier,
)
from utf8io import read_text  # noqa: E402

HEADER = "| # | Сцена | Кто | Проверка | Сложность | Бросок | Мод | Итог | Результат | Скрытый |\n"
DASH = "—"


def _next_index(text: str) -> int:
    nums = [int(m.group(1)) for m in re.finditer(r"^\|\s*(\d+)\s*\|", text, re.MULTILINE)]
    return (max(nums) if nums else 0) + 1


@contextlib.contextmanager
def _log_lock(path: pathlib.Path, timeout: float = 10.0, stale_after: float = 60.0):
    """Serialize ROLLS.md writes across processes.

    read-modify-write without a lock loses rows when two roll.py calls overlap.
    A sidecar lock file is portable on Windows and POSIX. A stale lock older
    than stale_after seconds is removed so a crashed process cannot block play.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout
    fd = None
    while True:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii", "replace"))
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > stale_after:
                    lock_path.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Не удалось получить блокировку лога {lock_path}; "
                    "удали .lock, если процесс упал"
                )
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def _append_rows(path: pathlib.Path, rows) -> None:
    """Append rows under a lock.

    `rows` may be a list or a callable receiving the next row number. The
    callable is evaluated inside the lock so parallel calls get distinct #.
    """
    with _log_lock(path):
        text = read_text(path) if path.exists() else ""
        if not text.strip():
            text = "# ROLLS — модуль\n\n> Все броски. Скрытые и открытые.\n\n" + HEADER + "|---|---|---|---|---|---|---|---|---|---|\n"
        if not text.endswith("\n"):
            text += "\n"
        if callable(rows):
            rows = rows(_next_index(text))
        text += "\n".join(rows) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")


def _kept(rolls: list[int], keep_mode: str | None, keep_count: int | None) -> int:
    if keep_mode == "kh":
        return sum(sorted(rolls, reverse=True)[: keep_count or len(rolls)])
    if keep_mode == "kl":
        return sum(sorted(rolls)[: keep_count or len(rolls)])
    return sum(rolls)


def _result_label(verdict: str) -> str:
    if "CRITICAL" in verdict:
        return "крит"
    if "AUTOMATIC MISS" in verdict:
        return "промах (нат. 1)"
    if "HIT" in verdict:
        return "попадание"
    if "MISS" in verdict:
        return "промах"
    if "SUCCESS" in verdict:
        return "успех"
    if "FAILURE" in verdict:
        return "провал"
    return ""


def _roll(notation: str, vs: str, dc, system: str):
    num, size, mod, keep_mode, keep_count, adv, dis = parse_notation(notation)

    mode = "normal"
    b = None
    if adv and dis:
        # D&D-style d20 systems cancel advantage and disadvantage: roll once.
        mode = "cancel"
        a = roll_dice(num, size)
        total = _kept(a, keep_mode, keep_count)
        kept_rolls = a
    elif adv or dis:
        mode = "advantage" if adv else "disadvantage"
        a = roll_dice(num, size)
        b = roll_dice(num, size)
        total_a = _kept(a, keep_mode, keep_count)
        total_b = _kept(b, keep_mode, keep_count)
        if adv:
            total = max(total_a, total_b)
        else:
            total = min(total_a, total_b)
        kept_rolls = a if total == total_a else b
    else:
        a = roll_dice(num, size)
        total = _kept(a, keep_mode, keep_count)
        kept_rolls = a

    natural = None
    if num == 1 and size == 20:
        if b is not None:
            natural = max(a[0], b[0]) if adv else min(a[0], b[0])
        else:
            natural = a[0]
    total += mod
    verdict = d20_verdict(natural, total, vs, dc, system) if natural is not None else _dc_verdict(total, dc)
    return {
        "a": a, "b": b, "kept": kept_rolls, "natural": natural,
        "mod": mod, "total": total, "verdict": verdict, "mode": mode,
    }


def _roll_cell(r: dict) -> str:
    if r["mode"] == "advantage":
        return f"{r['a'][0]}/{r['b'][0]} (преим.)"
    if r["mode"] == "disadvantage":
        return f"{r['a'][0]}/{r['b'][0]} (помеха)"
    if r["mode"] == "cancel":
        return f"{r['a'][0]} (взаимно)"
    if not r["kept"]:
        return DASH
    return ",".join(str(x) for x in r["kept"])


def _sanitize_note(note: str) -> str:
    return " ".join(note.replace("|", "/").split())


def _note_suffix(note: str) -> str:
    note = _sanitize_note(note)
    return f" [{note}]" if note else ""


def _double_dice(notation: str) -> str:
    num, size, mod, keep_mode, keep_count, adv, dis = parse_notation(notation)
    out = f"{num * 2}d{size}"
    if keep_mode:
        out += f"{keep_mode}{keep_count}"
    if mod:
        out += f"{mod:+d}"
    return out


def _crit_mode(args, label: str) -> str | None:
    if args.crit == "none":
        return None
    if args.crit in ("dice", "total"):
        return args.crit
    # auto / None: only on a critical attack, and only if the system has one.
    if label != "крит" or getattr(args, "vs", "") != "attack":
        return None
    mode = CRIT_MODES.get(args.system, "none")
    return None if mode == "none" else mode


def _row(idx: int, scene: str, who: str, check: str, dc, d20: str, mod: str, total, result: str, secret: bool) -> str:
    return (f"| {idx} | {scene} | {who} | {check} | {dc} | {d20} | {mod} | {total} | {result} | "
            f"{'скрытый' if secret else 'открытый'} |")


def _parse_combatants(raw: str) -> list[dict]:
    raw = raw.strip()
    if raw.startswith("["):
        return json.loads(raw)
    out = []
    for part in raw.split(","):
        if not part.strip():
            continue
        name, sep, dex = part.rpartition(":")
        if not sep:
            raise ValueError(f"bad combatant '{part}': use name:dex")
        out.append({"name": name.strip(), "dex_mod": int(dex)})
    return out


def cmd_roll(args) -> int:
    r = _roll(args.notation, args.vs, args.dc, args.system)
    label = _result_label(r["verdict"])
    d20_cell = _roll_cell(r)
    mod_cell = f"{r['mod']:+d}" if r["mod"] else "0"
    check = args.check + _note_suffix(args.note)
    line = (f"d20 {d20_cell}{format_modifier(r['mod'])} = {r['total']}"
            f"{r['verdict'] or ''}")

    crit = _crit_mode(args, label)
    dmg_row = None
    if args.dmg and label in ("попадание", "крит"):
        dmg_check = f"Урон: {args.check}" + _note_suffix(args.note)
        if crit == "dice":
            dmg_notation = _double_dice(args.dmg)
            dmg = _roll(dmg_notation, "", None, args.system)
            dmg_total = dmg["total"]
            dmg_formula = dmg_notation
            dmg_check += " [крит]"
        elif crit == "total":
            dmg = _roll(args.dmg, "", None, args.system)
            dmg_total = dmg["total"] * 2
            dmg_formula = f"{args.dmg} ×2"
            dmg_check += " [крит]"
        else:
            dmg = _roll(args.dmg, "", None, args.system)
            dmg_total = dmg["total"]
            dmg_formula = args.dmg
        dmg_row = (dmg_check, dmg_total, dmg_formula)
        line += f"; урон {dmg_formula} = {dmg_total}"

    def build_rows(idx: int) -> list[str]:
        rows = [_row(idx, args.scene, args.who, check, args.dc if args.dc is not None else DASH,
                     d20_cell, mod_cell, r["total"], label or r["verdict"].strip(), args.secret)]
        if dmg_row is not None:
            dmg_check, dmg_total, dmg_formula = dmg_row
            rows.append(_row(idx + 1, args.scene, args.who, dmg_check, DASH,
                             DASH, DASH, dmg_total, dmg_formula, args.secret))
        return rows

    _append_rows(args.log, build_rows)
    prefix = "[secret] " if args.secret else ""
    print(f"{prefix}{args.who} — {check}: {line}")
    return 0


def cmd_init(args) -> int:
    try:
        combatants = _parse_combatants(args.combatants)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"error: bad --combatants: {exc}", file=sys.stderr)
        return 2
    if not isinstance(combatants, list) or not combatants:
        print("error: --combatants must be a non-empty JSON array", file=sys.stderr)
        return 2
    entries = []
    for c in combatants:
        name = str(c.get("name", "?"))
        dex = int(c.get("dex_mod", 0))
        r = _roll(f"d20{dex:+d}", "", None, args.system)
        entries.append((name, dex, r))

    def build_rows(idx: int) -> list[str]:
        rows = []
        for name, dex, r in entries:
            rows.append(_row(idx, args.scene, name, "Инициатива", DASH, str(r["natural"]),
                             format_modifier(dex).strip() or "0", r["total"], "инициатива", False))
            idx += 1
        return rows

    _append_rows(args.log, build_rows)
    rolled = [(name, r["total"]) for name, _dex, r in entries]
    rolled.sort(key=lambda x: x[1], reverse=True)
    order = "; ".join(f"{i}. {name} {total}" for i, (name, total) in enumerate(rolled, 1))
    print(f"[init] {order}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Roll and log to ROLLS.md in one call.")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("roll", help="single roll")
    r.add_argument("--log", type=pathlib.Path, required=True)
    r.add_argument("--scene", required=True)
    r.add_argument("--who", required=True)
    r.add_argument("--check", required=True)
    r.add_argument("--notation", default="d20")
    r.add_argument("--vs", choices=["check", "save", "attack"], default="")
    r.add_argument("--dc", type=int, default=None)
    r.add_argument("--dmg", default="")
    r.add_argument("--note", default="", help="reason for adv/dis or condition, e.g. 'истощение 1'")
    r.add_argument("--crit", nargs="?", const="auto", choices=["auto", "dice", "total", "none"],
                   default=None, help="critical damage mode; default: auto by system")
    r.add_argument("--secret", action="store_true")
    r.add_argument("--system", default="dnd5e")
    r.set_defaults(func=cmd_roll)

    i = sub.add_parser("init", help="initiative for all combatants")
    i.add_argument("--log", type=pathlib.Path, required=True)
    i.add_argument("--scene", required=True)
    i.add_argument("--combatants", required=True)
    i.add_argument("--system", default="dnd5e")
    i.set_defaults(func=cmd_init)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
