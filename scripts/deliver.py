#!/usr/bin/env python3
"""deliver.py — roll a batch, log every row, and split the output.

One exchange often needs several rolls: a PC attack, the enemy's response, a
save, a damage roll. Written by hand, the player-facing message and ROLLS.md
drift: an open PC attack is logged but never delivered, or a hidden monster
roll leaks into the fiction. This script is the single path for a batch:

    python3 deliver.py --log <module>/ROLLS.md --input rolls.json
    python3 deliver.py --log <module>/ROLLS.md --scene "2" <<'JSON'
    {"rolls": [
      {"who": "Мунзир", "side": "pc", "kind": "attack",
       "check": "Атака топором", "notation": "d20+5",
       "dc": 13, "dmg": "1d12+3"},
      {"who": "Волк 2", "side": "monster", "kind": "attack",
       "check": "Укус", "notation": "d20+4",
       "dc": 14, "dmg": "2d4+2"}
    ]}
    JSON

Input (JSON object):
    scene       required if --scene is not given
    system      optional, default dnd5e
    rolls[]     one object per roll:
        who         actor name (required)
        side        pc | npc | monster | ally (default pc)
        kind        attack | save | check | damage | social | morale
                    (default check)
        check       what is rolled (required)
        notation    dice expression, default d20
        vs          check | save | attack; default by kind
        dc          DC/AC/save DC
        dmg         damage notation for a hit (attack only)
        note        reason for advantage/disadvantage/condition
        crit        auto | dice | total | none
        visibility  open | hidden (explicit override)

Visibility follows the table contract:
    * PC attack / save / check / damage -> open
    * NPC, monster and ally rolls       -> hidden
    * social (including Intimidation) and morale -> hidden
    * explicit `visibility` wins; a hidden PC attack prints a warning.

Output:
    === PLAYER-FACING (open) ===
    Открытый бросок — Атака топором: d20 18 + 5 = 23  vs AC 13 — HIT; урон 1d12+3 = 9
    === DM-ONLY ([hidden]) ===
    [hidden]
    Волк 2 — Укус: d20 17 + 4 = 21  vs AC 14 — HIT; урон 2d4+2 = 6
    [/hidden]

Paste the open block into the player-facing message; paste the hidden block
into TRANSCRIPT.md. Every row is already in ROLLS.md; the blocks are the
delivery proof.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import roll  # noqa: E402

SIDES_HIDDEN = {"npc", "monster", "enemy", "ally"}
KINDS_HIDDEN = {"social", "morale"}
KIND_VS = {
    "attack": "attack",
    "save": "save",
    "check": "check",
    "damage": "",
    "social": "check",
    "morale": "check",
}
KIND_LABEL = {"damage": "урон", "morale": "мораль"}


class DeliverError(Exception):
    pass


def decide_visibility(spec: dict) -> str:
    explicit = str(spec.get("visibility") or "").strip().lower()
    if explicit in ("open", "hidden"):
        return explicit
    if "secret" in spec:
        return "hidden" if spec["secret"] else "open"
    side = str(spec.get("side") or "pc").strip().lower()
    kind = str(spec.get("kind") or "check").strip().lower()
    if kind in KINDS_HIDDEN:
        return "hidden"
    if side in SIDES_HIDDEN:
        return "hidden"
    return "open"


def _require(spec: dict, field: str, index: int) -> str:
    value = spec.get(field)
    if value is None or str(value).strip() == "":
        raise DeliverError(f"roll #{index}: missing '{field}'")
    return str(value)


def run_batch(log: pathlib.Path, scene: str, system: str,
              rolls: list[dict]) -> dict:
    if not rolls:
        raise DeliverError("no rolls in batch")
    open_lines: list[str] = []
    hidden_lines: list[str] = []
    written: list[dict] = []
    warnings: list[str] = []

    for i, spec in enumerate(rolls, 1):
        if not isinstance(spec, dict):
            raise DeliverError(f"roll #{i}: expected an object")
        who = _require(spec, "who", i)
        check = _require(spec, "check", i)
        kind = str(spec.get("kind") or "check").strip().lower()
        if kind not in KIND_VS:
            raise DeliverError(
                f"roll #{i}: unknown kind '{kind}' "
                f"(known: {', '.join(sorted(KIND_VS))})")
        visibility = decide_visibility(spec)
        secret = visibility == "hidden"
        if secret and str(spec.get("side") or "pc").lower() == "pc" \
                and kind in ("attack", "save", "check", "damage"):
            warnings.append(
                f"roll #{i}: PC {kind} forced hidden; the table contract "
                f"treats PC attack/save/check as open")

        vs = str(spec.get("vs") or KIND_VS[kind])
        notation = str(spec.get("notation") or "d20")
        dc = spec.get("dc")
        if dc is not None:
            try:
                dc = int(dc)
            except (TypeError, ValueError):
                raise DeliverError(f"roll #{i}: dc must be an integer")
        note = str(spec.get("note") or "")
        dmg = str(spec.get("dmg") or "") if kind == "attack" else ""
        crit = spec.get("crit")
        result_label = KIND_LABEL.get(kind)

        result = roll.perform_roll(
            log, scene, who, check, notation=notation, vs=vs, dc=dc,
            dmg=dmg, note=note, crit=crit, secret=secret, system=system,
            result_label=result_label,
        )
        detail = f"{result['check']}: {result['line']}"
        if secret:
            hidden_lines.append(f"{who} — {detail}")
        else:
            open_lines.append(f"Открытый бросок — {detail}")
        written.append({
            "who": who, "visibility": visibility, "rows": result["rows"],
            "line": detail,
        })

    return {
        "scene": scene, "open": open_lines, "hidden": hidden_lines,
        "rolls": written, "warnings": warnings,
    }


def _read_input(path: str | None) -> dict:
    if path and path != "-":
        text = pathlib.Path(path).read_text(encoding="utf-8-sig")
    else:
        text = sys.stdin.read()
    if not text.strip():
        raise DeliverError("no JSON input (use --input or stdin)")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DeliverError(f"bad JSON: {exc}")
    if not isinstance(data, dict):
        raise DeliverError("input must be a JSON object")
    return data


def _print_blocks(result: dict) -> None:
    if result["open"]:
        print("=== PLAYER-FACING (open) ===")
        for line in result["open"]:
            print(line)
    if result["hidden"]:
        print("=== DM-ONLY ([hidden]) ===")
        print("[hidden]")
        for line in result["hidden"]:
            print(line)
        print("[/hidden]")


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description="Roll a batch, log it, split open/hidden.")
    p.add_argument("--log", type=pathlib.Path, help="ROLLS.md (or `log` in JSON)")
    p.add_argument("--scene", help="scene label (or `scene` in JSON)")
    p.add_argument("--system", default="dnd5e")
    p.add_argument("--input", help="JSON file, or - for stdin")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--split-dir",
                   help="write open.md, hidden.md and rolls.json into this directory")
    args = p.parse_args(argv)

    try:
        data = _read_input(args.input)
        log = args.log or data.get("log")
        scene = args.scene or data.get("scene")
        if not log:
            raise DeliverError("missing --log (or `log` in JSON)")
        if not scene:
            raise DeliverError("missing --scene (or `scene` in JSON)")
        rolls = data.get("rolls")
        if not isinstance(rolls, list):
            raise DeliverError("`rolls` must be an array")
        system = args.system or data.get("system") or "dnd5e"
        result = run_batch(pathlib.Path(log), str(scene), str(system), rolls)
    except DeliverError as exc:
        print(f"deliver.py: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"deliver.py: {exc}", file=sys.stderr)
        return 2

    for warning in result["warnings"]:
        print(f"WARN: {warning}", file=sys.stderr)
    if args.split_dir:
        out = pathlib.Path(args.split_dir)
        out.mkdir(parents=True, exist_ok=True)
        open_text = "\n".join(result["open"])
        hidden_text = "\n".join(result["hidden"])
        (out / "open.md").write_text(open_text + ("\n" if open_text else ""),
                                     encoding="utf-8", newline="")
        (out / "hidden.md").write_text(hidden_text + ("\n" if hidden_text else ""),
                                       encoding="utf-8", newline="")
        (out / "rolls.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8", newline="")
        print(f"deliver: {out}/open.md, hidden.md, rolls.json", file=sys.stderr)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_blocks(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
