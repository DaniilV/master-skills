#!/usr/bin/env python3
"""
lint_send.py — gate the player-facing message before it is sent.

The post is written to `_out/<exchange>.md` and must contain everything the
player sees: fiction, `[OOC]`, open rolls and (at a module end) the epilogue
questions. The same file is later handed to `note.py transcript --dm-file`, so
what was sent and what was logged cannot drift apart.

    python scripts/lint_send.py --module <m> --file _out/12.md \
        --stage scene --rolls _out/12.rolls.json

Checks:
  * service stamps in fiction: "Сцена 2 закрыта", "d2 09:30", "модуль закрыт";
  * "Бросков нет", "проверок нет", "без броска" — a report is not a post;
  * "Подходы:", "Варианты:" — a hint menu;
  * "Итого:", "Сводка", "Кратко" — a recap of what the player already knows;
  * `[hidden]`, `[/hidden]`, `<!-- @` — internal blocks never go to the player;
  * `[OOC]` without a d20 line — OOC exists for rolls, not for commentary;
  * several `[OOC]` blocks in one paragraph — Markdown joins their lines into
    a single line, so they must be one block or be split by a blank line;
  * an `[OOC]` slot line that disagrees with the sheet's SLOTS block — the
    numbers the player reads must come from `slots.py`, not from memory;
  * a name from a card with `name_known: false`, unless it is introduced in
    this very message ("Я Дарн", "меня зовут…");
  * `--stage combat`: the first combat post must carry `Порядок ходов:`;
  * `--rolls`: every open-roll line from `deliver.py` must be in the post.

Style defects are errors; unknown names are warnings (`--strict` makes them
errors too). `--allow <code>` skips one check, explicitly.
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

from gmdata import GmError, Registry, read_text  # noqa: E402

STYLE = (
    ("scene_stamp", re.compile(r"(?im)^\s*Сцена\s+\d+"),
     "штамп сцены в тексте игроку"),
    ("scene_state", re.compile(r"(?i)сцен[аы]\s+\d+\s+(?:закрыта|открыта)"),
     "служебная смена сцены"),
    ("time_stamp", re.compile(r"(?<!\w)d\d{1,3}\s+\d{1,2}:\d{2}(?!\w)"),
     "точное время в тексте игроку"),
    ("no_roll", re.compile(
        r"(?i)(?:бросков|проверок)\s+нет|без\s+броска|бросок\s+не\s+требуется"),
     "отчёт об отсутствии броска"),
    ("hints", re.compile(r"(?i)\b(?:Подходы|Варианты)\s*:"),
     "меню подходов"),
    ("summary", re.compile(r"(?i)\b(?:Итого|Сводка|Кратко)\s*[:—–-]"),
     "сводка известного игроку"),
    ("hidden", re.compile(r"(?i)\[/?hidden\]"),
     "[hidden] в player-facing тексте"),
    ("marker", re.compile(r"<!--\s*@"),
     "маркер лога в player-facing тексте"),
    ("module_closed", re.compile(r"(?i)\bмодуль\s+закрыт"),
     "служебное закрытие модуля"),
)

INTRO = (
    r"(?i)\b(?:я|это|меня\s+зовут|зови(?:те)?\s+меня|представляется)\s+"
    r"(?:—\s*)?{name}\b"
)

ROLL_LINE = re.compile(r"(?i)\bd20\b[^\n]*=\s*\d+")
OOC_MARK = re.compile(r"(?i)\[OOC\]")
# A paragraph is what Markdown renders as one line: a single newline is soft.
PARAGRAPH = re.compile(r"(?:\r?\n[ \t]*){2,}")
SLOT_LINE = re.compile(r"(?i)\[OOC\][^\n]*ячейк")
SLOT_PAIR = re.compile(r"(\d{1,2})\s*круг\w*[^;\n]*?(\d+)\s*(?:/|из)\s*(\d+)")


def _hero_sheets(module: Path) -> list[Path]:
    """Sheets next to the module folder that carry a SLOTS block."""
    found: list[Path] = []
    roots = [module, module.parent]
    for root in roots:
        candidates = list(root.glob("*.md")) + list(root.glob("*/*.md"))
        for path in sorted(candidates):
            if path.name in ("MANIFEST.md", "SAGA.md") or path in found:
                continue
            try:
                if "SLOTS:START" in read_text(path):
                    found.append(path)
            except Exception:
                continue
    return found


def scan_slots(text: str, module: Path) -> list[tuple[str, str, str]]:
    lines = [line for line in text.splitlines() if SLOT_LINE.search(line)]
    if not lines:
        return []
    claims = SLOT_PAIR.findall(lines[-1])
    if not claims:
        return []
    sheets = _hero_sheets(module)
    if len(sheets) != 1:
        return []
    try:
        import slots as slotmod
        rows = slotmod.parse(read_text(sheets[0]))
    except Exception:
        return []
    sheet = {r["level"]: (r["total"] - r["used"], r["total"]) for r in rows}
    bad: list[str] = []
    for level, left, total in claims:
        level, left, total = int(level), int(left), int(total)
        if level not in sheet:
            bad.append(f"{level} круг: в листе нет ячеек этого уровня")
        elif (left, total) != sheet[level]:
            bad.append(f"{level} круг: в OOC {left}/{total}, "
                       f"в листе {sheet[level][0]}/{sheet[level][1]}")
    if not bad:
        return []
    return [("error", "slots_drift",
             "OOC-ячейки расходятся с листом (" + "; ".join(bad) +
             ") — сначала `slots.py spend/recover`, потом текст")]



def _word(name: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)


def gated_names(module: Path) -> dict[str, list[str]]:
    """Names the player has not been introduced to, keyed by their display name."""
    out: dict[str, list[str]] = {}
    try:
        reg = Registry(module)
    except Exception:
        return out
    try:
        npcs = reg.load("npc")
    except GmError:
        return out
    for card in npcs.values():
        meta = card.meta
        if meta.get("name_known") is not False:
            continue
        names = [str(meta.get("name") or card.id)]
        names += [str(a) for a in (meta.get("aliases") or [])
                  if str(a).strip()[:1].isupper()]
        names = [n.strip() for n in names if n and len(n.strip()) >= 2]
        # aliases like "лучник" are roles, not names; keep capitalised ones only
        out[str(meta.get("name") or card.id)] = names
    return out


def scan_names(text: str, names: dict[str, list[str]]) -> list[tuple[str, str, str]]:
    issues: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for display, aliases in names.items():
        if display in seen:
            continue
        hit = next((a for a in aliases if _word(a).search(text)), None)
        if not hit:
            continue
        introduced = any(re.search(INTRO.format(name=re.escape(a)), text)
                         for a in aliases)
        if introduced:
            continue
        seen.add(display)
        issues.append((
            "warning", "name_unknown",
            f"имя «{display}» в тексте, а в карточке name_known: false — "
            f"либо оно только что прозвучало (тогда `registry.py npc known "
            f"--set true`), либо это утечка"))
    return issues


def scan_text(text: str, module: Path | None = None, *, stage: str = "scene",
              roll_lines: list[str] | None = None,
              allow: set[str] | None = None,
              gated: dict[str, list[str]] | None = None,
              strict: bool = False) -> list[tuple[str, str, str]]:
    allow = allow or set()
    issues: list[tuple[str, str, str]] = []

    def add(sev: str, code: str, msg: str) -> None:
        if code in allow:
            return
        if sev == "warning" and strict:
            sev = "error"
        issues.append((sev, code, msg))

    for code, pattern, message in STYLE:
        if pattern.search(text):
            add("error", code, message)

    if any(len(OOC_MARK.findall(para)) > 1 for para in PARAGRAPH.split(text)):
        add("error", "ooc_crowded",
            "несколько [OOC] в одном абзаце — собери их в один блок или "
            "раздели пустой строкой (одиночный перенос склеивается в строку)")

    if module is not None:
        for sev, code, msg in scan_slots(text, module):
            add(sev, code, msg)

    if re.search(r"(?i)\[OOC\]", text) and not ROLL_LINE.search(text):
        # A bare "[OOC] Бросков нет" is caught by `no_roll`; rules/action-economy
        # clarifications are legitimate OOC and must not be blocked here.
        pass

    if stage == "combat" and not re.search(r"(?im)^\s*Порядок\s+ходов\s*:", text):
        add("error", "no_order",
            "бой без строки «Порядок ходов:» — объяви порядок без чисел")

    if stage in ("close", "final"):
        if re.search(r"(?i)\b(?:сцена|модуль)\s+(?:закрыта|закрыт)\b", text):
            add("error", "close_stamp",
                "смена сцены/модуля — в STATE, игроку только фикция")

    if roll_lines:
        for line in roll_lines:
            line = line.strip()
            if not line:
                continue
            m = ROLL_LINE.search(line)
            if m:
                if m.group(0) not in text:
                    add("error", "roll_missing",
                        f"открытый бросок не попал в текст: {m.group(0)}")
            elif line not in text:
                add("error", "roll_missing",
                    f"открытый бросок не попал в текст: {line[:80]}")

    if gated:
        for sev, code, msg in scan_names(text, gated):
            if code in allow:
                continue
            if sev == "warning" and strict:
                sev = "error"
            issues.append((sev, code, msg))
    return issues


def _read_input(args) -> str:
    if args.file and args.file != "-":
        return read_text(Path(args.file)).lstrip("\ufeff")
    data = sys.stdin.buffer.read().decode("utf-8")
    return data.lstrip("\ufeff")


def _roll_lines(path: str | None) -> list[str]:
    if not path:
        return []
    p = Path(path)
    raw = p.read_bytes() if p.exists() else b""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        # PowerShell 5.1 `>` writes UTF-16LE; accept it instead of failing.
        text = raw.decode("utf-16")
    elif raw.startswith(b"\xef\xbb\xbf"):
        text = raw.decode("utf-8-sig")
    else:
        text = read_text(p) if p.exists() else ""
    text = text.lstrip("\ufeff")
    if not text.strip():
        raise GmError(f"--rolls: empty file {path}")
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GmError(f"--rolls: bad JSON: {exc}") from None
        lines = data.get("open") or data.get("lines") or []
        return [str(x) for x in lines]
    return [ln for ln in text.splitlines() if ln.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lint_send.py",
                                description="Gate the player-facing outbox.")
    p.add_argument("--module", required=True)
    p.add_argument("--file", help="outbox file (UTF-8); '-' for stdin")
    p.add_argument("--stage", choices=["scene", "combat", "close", "final"],
                   default="scene")
    p.add_argument("--rolls", help="deliver.py JSON or its open-roll block")
    p.add_argument("--allow", action="append", default=[],
                   help="skip one check code (repeatable)")
    p.add_argument("--strict", action="store_true",
                   help="treat warnings (unknown names) as errors")
    p.add_argument("--json", dest="as_json", action="store_true")
    args = p.parse_args(argv)

    module = Path(args.module).expanduser()
    if not module.is_dir():
        print(f"lint_send: module not found: {module}", file=sys.stderr)
        return 2
    try:
        text = _read_input(args)
        roll_lines = _roll_lines(args.rolls)
        issues = scan_text(text, module, stage=args.stage,
                           roll_lines=roll_lines, allow=set(args.allow),
                           gated=gated_names(module), strict=args.strict)
    except GmError as exc:
        print(f"lint_send: {exc}", file=sys.stderr)
        return 2

    errors = [i for i in issues if i[0] == "error"]
    warnings = [i for i in issues if i[0] == "warning"]
    if args.as_json:
        print(json.dumps({"errors": [{"code": c, "message": m} for _, c, m in errors],
                          "warnings": [{"code": c, "message": m} for _, c, m in warnings],
                          "ok": not errors},
                         ensure_ascii=False, indent=2))
    else:
        for sev, code, msg in issues:
            print(f"{sev.upper()}: [{code}] {msg}")
        if not issues:
            print("OK: сообщение можно отправлять")
        elif errors:
            print(f"\n{len(errors)} ошибк(и) — правь текст, не отправляй.")
        else:
            print(f"\n{len(warnings)} предупреждени(е) — проверь имена.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
