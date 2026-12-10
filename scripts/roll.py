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


def _append_rows(path: pathlib.Path, rows) -> list[str]:
    """Append rows under a lock and return the appended rows.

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
        return rows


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


def _notation_label(notation: str) -> str:
    """The die label printed before the kept rolls.

    d20 keeps the historical `d20` label; other notations print the actual
    expression so a `1d4` cold-damage roll is not mislabelled as d20.
    """
    core = re.split(r"[+\-\s]", notation.strip().lower(), maxsplit=1)[0]
    return core or "d20"


def perform_roll(log: pathlib.Path, scene: str, who: str, check: str,
                 notation: str = "d20", vs: str = "", dc: int | None = None,
                 dmg: str = "", note: str = "", crit: str | None = None,
                 secret: bool = False, system: str = "dnd5e",
                 result_label: str | None = None) -> dict:
    """Roll, log, and return the structured result.

    This is the single path shared by `roll` / `init` and by `deliver.py`.
    Callers get the exact rows written to ROLLS.md, so the player-facing text
    and the log cannot drift apart.
    """
    log = pathlib.Path(log)
    r = _roll(notation, vs, dc, system)
    label = result_label if result_label is not None else _result_label(r["verdict"])
    d20_cell = _roll_cell(r)
    mod_cell = f"{r['mod']:+d}" if r["mod"] else "0"
    check_full = check + _note_suffix(note)
    verdict = r["verdict"] or ""
    for en, ru in (("CRITICAL HIT", "крит"), ("AUTOMATIC MISS", "промах (нат. 1)"),
                   ("CRITICAL SUCCESS", "крит. успех"),
                   ("CRITICAL FAILURE", "крит. провал"),
                   ("HIT", "попадание"), ("MISS", "промах"),
                   ("SUCCESS", "успех"), ("FAILURE", "провал")):
        verdict = verdict.replace(en, ru)
    line = (f"{_notation_label(notation)} {d20_cell}{format_modifier(r['mod'])} "
            f"= {r['total']}{verdict}")

    crit_mode = _crit_mode(argparse.Namespace(crit=crit, system=system, vs=vs), label)
    dmg_row = None
    if dmg and label in ("попадание", "крит"):
        dmg_check = f"Урон: {check}" + _note_suffix(note)
        if crit_mode == "dice":
            dmg_notation = _double_dice(dmg)
            dmg_res = _roll(dmg_notation, "", None, system)
            dmg_total = dmg_res["total"]
            dmg_formula = dmg_notation
            dmg_check += " [крит]"
        elif crit_mode == "total":
            dmg_res = _roll(dmg, "", None, system)
            dmg_total = dmg_res["total"] * 2
            dmg_formula = f"{dmg} ×2"
            dmg_check += " [крит]"
        else:
            dmg_res = _roll(dmg, "", None, system)
            dmg_total = dmg_res["total"]
            dmg_formula = dmg
        dmg_row = (dmg_check, dmg_total, dmg_formula)
        line += f"; урон {dmg_formula} = {dmg_total}"

    def build_rows(idx: int) -> list[str]:
        rows = [_row(idx, scene, who, check_full, dc if dc is not None else DASH,
                     d20_cell, mod_cell, r["total"], label or r["verdict"].strip(), secret)]
        if dmg_row is not None:
            dmg_check, dmg_total, dmg_formula = dmg_row
            rows.append(_row(idx + 1, scene, who, dmg_check, DASH,
                             DASH, DASH, dmg_total, dmg_formula, secret))
        return rows

    rows = _append_rows(log, build_rows)
    return {
        "who": who, "check": check_full, "line": line, "rows": rows,
        "label": label, "secret": secret, "notation": notation, "result": r,
        "damage": dmg_row,
    }


def append_initiative(log: pathlib.Path, scene: str, entries: list[dict],
                      system: str = "dnd5e", visibility: str = "order") -> list[str]:
    """Write initiative rows and return them.

    `entries` is an ordered list of dicts with at least `name` and
    `initiative`; `initiative_roll` is optional (None for systems that rank
    instead of rolling). Policy B (the table default) logs the numbers as
    hidden and lets the caller print only the order.
    """
    log = pathlib.Path(log)
    secret = visibility != "open"

    def build_rows(idx: int) -> list[str]:
        rows = []
        for e in entries:
            name = str(e.get("name", "?"))
            total = int(e.get("initiative", e.get("total", 0)))
            raw = e.get("initiative_roll")
            if raw is None:
                roll_cell = DASH
                mod_cell = DASH
            else:
                roll_cell = str(raw)
                mod = total - int(raw)
                mod_cell = f"{mod:+d}" if mod else "0"
            rows.append(_row(idx, scene, name, "Инициатива", DASH, roll_cell,
                             mod_cell, total, "инициатива", secret))
            idx += 1
        return rows

    return _append_rows(log, build_rows)


def cmd_roll(args) -> int:
    res = perform_roll(
        args.log, args.scene, args.who, args.check,
        notation=args.notation, vs=args.vs, dc=args.dc, dmg=args.dmg,
        note=args.note, crit=args.crit, secret=args.secret, system=args.system,
    )
    prefix = "[secret] " if args.secret else ""
    print(f"{prefix}{args.who} — {res['check']}: {res['line']}")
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
        entries.append({
            "name": name, "initiative": r["total"],
            "initiative_roll": r["natural"], "dex_mod": dex,
        })

    ordered = sorted(entries, key=lambda e: e["initiative"], reverse=True)
    visibility = getattr(args, "visibility", "order")
    append_initiative(args.log, args.scene, ordered, args.system, visibility)

    if visibility == "open":
        order = "; ".join(f"{i}. {e['name']} {e['initiative']}"
                          for i, e in enumerate(ordered, 1))
        print(f"[init] {order}")
    elif visibility == "order":
        order = "; ".join(f"{i}. {e['name']}" for i, e in enumerate(ordered, 1))
        print(f"Порядок ходов: {order}")
    else:
        print("Инициатива скрыта; порядок — в ROLLS.md.")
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
    i.add_argument("--visibility", choices=["open", "order", "hidden"], default="order",
                   help="player-facing initiative: open = order+numbers, "
                        "order = order only (default, policy B), hidden = DM only")
    i.add_argument("--system", default="dnd5e")
    i.set_defaults(func=cmd_init)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
