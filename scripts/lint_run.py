#!/usr/bin/env python3
"""lint_run.py — post-run content checks that the structural integrity script misses.

The integrity script proves the harness is frozen and the registries agree with
their journals. This linter looks for the defects that still slip through:

  * an open PC roll in ROLLS.md that never reached the player-facing text;
  * an unanswered final player line;
  * leftover start placeholders ("Пока пусто", "Пока ничего", "пока поручений нет");
  * LEDGER.md / MOVES.md entries that are not globally chronological;
  * STATE.md "recent events" over the 5-7 limit;
  * STATE.md clocks that lag behind the faction moves PLAN.md marks "сработало";
  * PLAN.md faction moves still marked "не сработало" (review prompt);
  * KNOWLEDGE.md rows with empty trigger/speak columns;
  * a hidden roll in ROLLS.md that never reached a `[hidden]` block in TRANSCRIPT.md;
  * an unclosed `[hidden]` block in TRANSCRIPT.md;
  * scene numbers that go backwards and marker-to-marker time jumps;
  * `ROLLS #N` cross-references that point at a different check;
  * lone-CR line endings in a Markdown file (line-based tools read them wrong).

Usage:
    python3 lint_run.py --module <module> --hero Munzir
    python3 lint_run.py --module <module> --hero Munzir --strict --json

Exit code 1 on errors (or on warnings with --strict). Warnings are review
prompts, not automatic failures: a PLAN row may legitimately remain untouched.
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

from gmdata import parse_tables, parse_ts, read_text  # noqa: E402


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)


def _col(header: list[str], *names: str):
    for i, h in enumerate(header):
        h = h.strip().lower()
        if any(h == n or h.startswith(n) for n in names):
            return i
    return None


def _cell(row: list[str], i) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def _table(text: str, section: str, required: tuple[str, ...]):
    for t in parse_tables(text):
        if t["section"].strip().lower() != section.lower():
            continue
        heads = [h.strip().lower() for h in t["header"]]
        if all(any(req in h for h in heads) for req in required):
            return t
    return None


def _section_lines(text: str, title: str) -> list[str]:
    out, active = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            active = line[3:].strip().lower() == title.lower()
            continue
        if active:
            out.append(line)
    return out


def _visible_transcript(text: str) -> str:
    # Only line-delimited block markers count; the header mentions `[hidden]`
    # inline as an instruction and must not swallow the opening scenes.
    return re.sub(r"(?ms)^\s*\[hidden\]\s*$.*?^\s*\[/hidden\]\s*$", "",
                  text, flags=re.I)


def _roll_pattern(roll_cell: str, mod_cell: str, total: str) -> re.Pattern | None:
    nums = re.findall(r"\d+", roll_cell)
    if not nums or not total or total == "—":
        return None
    alts = {re.escape(x) for x in nums}
    clean = roll_cell.split("(")[0].strip()
    if clean:
        # "6,12" in ROLLS may appear as "6, 12" in prose; "20/7" as "20 / 7".
        alts.add(re.escape(clean).replace(",", r",\s*").replace("/", r"\s*/\s*"))
    alt = "|".join(sorted(alts, key=len, reverse=True))
    mod = mod_cell.strip()
    if mod in ("", "—", "0", "+0"):
        mod_part = r"(?:\s*\+\s*0)?"
    else:
        m = re.match(r"^([+-]?)(\d+)$", mod)
        if not m:
            return None
        sign = m.group(1) or "+"
        mod_part = rf"\s*\{sign}\s*{m.group(2)}"
    # ROLLS.md documents advantage as `20/7 (помеха)`; the transcript repeats
    # the mode, and sometimes the reason: `d20 10/20 (преим., Pack Tactics) + 4`.
    mode_part = r"(?:\s*\([^)]*\))*"
    return re.compile(
        rf"\bd20\s+(?:{alt}){mode_part}\s*{mod_part}\s*=\s*{re.escape(total)}\b",
        re.IGNORECASE)


def _rolls_table(module: pathlib.Path):
    rolls_path = module / "ROLLS.md"
    if not rolls_path.exists():
        return None, None
    text = read_text(rolls_path)
    t = _table(text, "", ("id", "проверка")) or _table(text, "ROLLS", ("id", "проверка"))
    if t is None:
        for cand in parse_tables(text):
            heads = [h.strip().lower() for h in cand["header"]]
            if "#" in heads and any("проверка" in h for h in heads):
                t = cand
                break
    return t, text


def check_rolls_delivered(module: pathlib.Path, hero: str, rep: Report) -> None:
    transcript_path = module / "TRANSCRIPT.md"
    t, _ = _rolls_table(module)
    if t is None or not transcript_path.exists():
        rep.warn("ROLLS.md or TRANSCRIPT.md missing; delivery check skipped")
        return
    if not hero:
        hero = _hero_from_sheet(module) or _hero_from_manifest(module)
    if not hero:
        rep.warn("hero not provided; delivery check skipped")
        return
    h = t["header"]
    i_id = _col(h, "#")
    i_who = _col(h, "кто")
    i_check = _col(h, "проверка")
    i_roll = _col(h, "бросок")
    i_mod = _col(h, "мод")
    i_total = _col(h, "итог")
    i_secret = _col(h, "скрытый")
    i_result = _col(h, "результат")
    visible = _visible_transcript(read_text(transcript_path))
    d20_results = {"попадание", "промах", "успех", "провал", "крит"}
    matched = 0
    for r in t["rows"]:
        who = _cell(r, i_who)
        secret = _cell(r, i_secret).lower()
        if who.lower() != hero.lower():
            continue
        matched += 1
        if secret != "открытый":
            continue
        if _cell(r, i_result).lower() not in d20_results:
            continue  # damage/summary row; the attack/check row carries the roll
        roll_cell = _cell(r, i_roll)
        if roll_cell in ("", "—"):
            continue  # damage/summary row; the attack/check row carries the roll
        total = _cell(r, i_total)
        pat = _roll_pattern(roll_cell, _cell(r, i_mod), total)
        if pat is None:
            continue
        if not pat.search(visible):
            rep.error(
                f"ROLLS #{_cell(r, i_id)}: open PC roll not delivered — "
                f"{_cell(r, i_check)} ({roll_cell} {_cell(r, i_mod)} = {total})")
    if matched == 0:
        # `--hero Munzir` (the folder name) is a common slip; the sheet heading
        # and MANIFEST carry the in-fiction name. Retry instead of guessing wrong.
        detected = _hero_from_sheet(module) or _hero_from_manifest(module)
        if detected and detected.lower() != hero.lower():
            check_rolls_delivered(module, detected, rep)
            return
        rep.warn(f"no ROLLS rows for hero {hero!r}; check --hero / sheet heading")


def check_intents(module: pathlib.Path, rep: Report) -> None:
    path = module / "state" / "INTENTS.md"
    if not path.exists():
        path = module / "INTENTS.md"
    if not path.exists():
        return
    text = read_text(path)
    tables = [t for t in parse_tables(text)
              if _col(t["header"], "действие") is not None
              and _col(t["header"], "статус") is not None]
    if not tables:
        rep.error("INTENTS: no action table")
        return
    t = tables[0]
    i_text = _col(t["header"], "действие")
    i_kind = _col(t["header"], "тип")
    i_status = _col(t["header"], "статус")
    kinds = {"описание", "важное", "проверка", "мета"}
    statuses = {"ждёт", "разрешено", "пропущено", "не действие"}
    rows = [r for r in t["rows"] if any(c.strip() for c in r)]
    if not rows:
        rep.error("INTENTS: no actions")
        return
    waiting = 0
    for r in rows:
        kind = _cell(r, i_kind).strip().lower()
        status = _cell(r, i_status).strip().lower()
        if kind and kind not in kinds:
            rep.warn(f"INTENTS: unknown action type {kind!r}")
        if status and status not in statuses:
            rep.warn(f"INTENTS: unknown action status {status!r}")
        if status == "ждёт":
            waiting += 1
    if waiting and waiting == len(rows):
        tr = module / "TRANSCRIPT.md"
        if tr.exists():
            lines = read_text(tr).splitlines()
            last_player = max((i for i, l in enumerate(lines)
                               if re.match(r"^\s*(?:\*\*)?(?:игрок|pc|player)"
                                           r"\s*(?:\*\*)?\s*:",
                                           l, re.IGNORECASE)), default=None)
            if last_player is not None and any(
                    re.match(r"^\s*(?:\*\*)?(?:дм|dm|мастер|gm)"
                             r"\s*(?:\*\*)?\s*:",
                             l, re.IGNORECASE)
                    for l in lines[last_player + 1:]):
                rep.warn("INTENTS: DM already replied, but no action is marked "
                         "разрешено/пропущено")


def check_last_line(module: pathlib.Path, rep: Report) -> None:
    path = module / "TRANSCRIPT.md"
    if not path.exists():
        return
    text = read_text(path)
    players = [m.start() for m in re.finditer(r"\*\*Игрок[^*]*?:\*\*", text)]
    dms = [m.start() for m in re.finditer(r"\*\*ДМ[^*]*?:\*\*", text)]
    if players and (not dms or max(players) > max(dms)):
        rep.error("TRANSCRIPT.md: last player line has no DM answer")


def _scan_placeholders(module: pathlib.Path, name: str, patterns: tuple[str, ...],
                       rep: Report) -> None:
    path = module / name
    if not path.exists():
        return
    for n, line in enumerate(read_text(path).splitlines(), 1):
        for pat in patterns:
            m = re.search(pat, line, re.IGNORECASE)
            if m:
                rep.error(f"{name}: line {n}: stale start placeholder '{m.group(0)}'")
                break


def check_chronicle(module: pathlib.Path, rep: Report) -> None:
    _scan_placeholders(module, "CHRONICLE.md",
                       (r"Пока пусто", r"прогон не начат"), rep)


def check_start_placeholders(module: pathlib.Path, rep: Report) -> None:
    """Start lines are written before play and must be gone when the run ends."""
    check_chronicle(module, rep)
    _scan_placeholders(module, "CLUE-MAP.md", (r"Пока ничего",), rep)
    _scan_placeholders(module, "STATE.md", (r"пока поручений нет",), rep)


def check_hidden_blocks(module: pathlib.Path, rep: Report) -> None:
    path = module / "TRANSCRIPT.md"
    if not path.exists():
        return
    opened: list[int] = []
    for n, line in enumerate(read_text(path).splitlines(), 1):
        if line.strip().lower() == "[hidden]":
            opened.append(n)
        elif line.strip().lower() == "[/hidden]" and opened:
            opened.pop()
    for n in opened:
        rep.error(
            f"TRANSCRIPT.md: line {n}: '[hidden]' block never closed; "
            f"everything after it reads as hidden. Add '[/hidden]' right after "
            f"the roll, or use 'deliver.py' to emit balanced blocks")


def _hidden_blocks(text: str) -> str:
    """Only line-delimited blocks; the header mentions `[hidden]` inline."""
    return "\n".join(re.findall(r"(?ms)^\s*\[hidden\]\s*$(.*?)^\s*\[/hidden\]\s*$",
                                text, flags=re.I))


def check_hidden_rolls_logged(module: pathlib.Path, rep: Report) -> None:
    """Every hidden ROLLS row must be replayed in a TRANSCRIPT [hidden] block."""
    t, _ = _rolls_table(module)
    path = module / "TRANSCRIPT.md"
    if t is None or not path.exists():
        return
    h = t["header"]
    i_id = _col(h, "#")
    i_who = _col(h, "кто")
    i_check = _col(h, "проверка")
    i_roll = _col(h, "бросок")
    i_mod = _col(h, "мод")
    i_total = _col(h, "итог")
    i_secret = _col(h, "скрытый")
    i_result = _col(h, "результат")
    hidden_rows = []
    for r in t["rows"]:
        if not any(c.strip() for c in r):
            continue
        if _cell(r, i_secret).strip().lower() in ("", "открытый", "open"):
            continue
        # Damage rows have no d20; the attack/check row carries the roll.
        if not _cell(r, i_roll).strip() or _cell(r, i_roll).strip() == "—":
            continue
        if not _cell(r, i_result).strip():
            continue
        hidden_rows.append(r)
    if not hidden_rows:
        return
    hidden_text = _hidden_blocks(read_text(path))
    if not hidden_text.strip():
        rep.error(
            f"ROLLS.md: {len(hidden_rows)} hidden roll(s), but TRANSCRIPT.md has "
            "no '[hidden] … [/hidden]' block. Duplicate them with "
            "`note.py hidden --text-file <file>` (or paste deliver.py's block).")
        return
    for r in hidden_rows:
        roll_cell = _cell(r, i_roll)
        total = _cell(r, i_total)
        pat = _roll_pattern(roll_cell, _cell(r, i_mod), total)
        if pat is None:
            continue
        if not pat.search(hidden_text):
            rep.error(
                f"ROLLS #{_cell(r, i_id)}: hidden roll not duplicated in "
                f"TRANSCRIPT [hidden] block — {_cell(r, i_check)} "
                f"({roll_cell} {_cell(r, i_mod)} = {total})")


def _markers(module: pathlib.Path) -> list[dict]:
    path = module / "TRANSCRIPT.md"
    if not path.exists():
        return []
    out = []
    for n, line in enumerate(read_text(path).splitlines(), 1):
        m = re.match(r"^<!--\s*@\s*(d\d+\s+\d{1,2}:\d{2})\s*\|\s*([^|]+?)\s*\|"
                     r"\s*scene\s+(\d+[^\s|]*)\s*\|\s*(.*?)\s*-->", line.strip())
        if m:
            out.append({"line": n, "time": m.group(1), "place": m.group(2).strip(),
                        "scene": m.group(3), "who": m.group(4)})
    return out


def check_scene_order(module: pathlib.Path, rep: Report) -> None:
    prev, prev_line = None, 0
    for m in _markers(module):
        m_scene = re.match(r"\d+", m["scene"])
        if not m_scene:
            continue
        num = int(m_scene.group(0))
        if prev is not None and num < prev:
            rep.error(
                f"TRANSCRIPT.md: line {m['line']}: scene {m['scene']} comes after "
                f"scene {prev} (line {prev_line}); scene numbers must not go backwards")
        prev, prev_line = num, m["line"]


def check_marker_gaps(module: pathlib.Path, rep: Report, max_hours: int = 12) -> None:
    """One exchange may not silently jump over a night or a travel day."""
    prev = None
    for m in _markers(module):
        at = _ts(m["time"])
        if at is None:
            continue
        if prev is not None:
            gap = at - prev[0]
            if gap > max_hours * 60:
                rep.warn(
                    f"TRANSCRIPT.md: lines {prev[1]}→{m['line']}: one exchange "
                    f"covers {gap // 60} h {gap % 60:02d} m; time in fiction changed "
                    f"without markers — add an exchange marker where the time moves")
        prev = (at, m["line"])


def check_roll_refs(module: pathlib.Path, rep: Report) -> None:
    t, _ = _rolls_table(module)
    path = module / "TRANSCRIPT.md"
    if t is None or not path.exists():
        return
    h = t["header"]
    i_id = _col(h, "#")
    i_check = _col(h, "проверка")
    checks = {}
    for r in t["rows"]:
        rid = _cell(r, i_id)
        if rid.isdigit():
            checks[rid] = _cell(r, i_check)
    lines = read_text(path).splitlines()
    for n, line in enumerate(lines, 1):
        for m in re.finditer(r"ROLLS\s*#\s*(\d+)(?:\s*[–—-]\s*(\d+))?",
                             line, re.IGNORECASE):
            first, last = m.group(1), m.group(2)
            ids = [str(i) for i in range(int(first), int(last or first) + 1)]
            missing = [i for i in ids if i not in checks]
            if missing:
                rep.error(f"TRANSCRIPT.md: line {n}: references ROLLS "
                          f"#{', #'.join(missing)}, which does not exist")
                continue
            if last is not None:
                continue  # a range cites several checks; no single keyword to match
            kw = re.split(r"[:\s—-]+", checks[first].strip(), maxsplit=1)[0]
            if kw and kw.lower() not in line.lower():
                rep.warn(
                    f"TRANSCRIPT.md: line {n}: references ROLLS #{first} "
                    f"({checks[first][:40]}), but the line mentions no such check; "
                    f"verify the number")


def _plan_moves(module: pathlib.Path):
    path = module / "PLAN.md"
    if not path.exists():
        return None
    for cand in parse_tables(read_text(path)):
        heads = [h.strip().lower() for h in cand["header"]]
        if any("фракц" in h for h in heads) and any("статус" in h for h in heads):
            return cand
    return None


def _fired(status: str) -> bool:
    # "не сработало" contains "сработало"; match the word, not the substring.
    return bool(re.match(r"^\s*сработало\b", status.strip().lower()))


def check_state_clocks(module: pathlib.Path, rep: Report) -> None:
    state = module / "STATE.md"
    if not state.exists():
        return
    # Registry mode owns clock values in registry/clocks; the STATE table is a
    # pointer or a legacy leftover there.
    if (module / "registry" / "clocks").exists():
        return
    clocks = _table(read_text(state), "Часы", ("часы", "значение"))
    moves = _plan_moves(module)
    if clocks is None or moves is None:
        return
    ch = clocks["header"]
    i_name = _col(ch, "часы")
    i_val = _col(ch, "значение")
    mh = moves["header"]
    i_fac = _col(mh, "фракция")
    i_stat = _col(mh, "статус")
    fired: dict[str, int] = {}
    for r in moves["rows"]:
        if not _fired(_cell(r, i_stat)):
            continue
        name = _cell(r, i_fac).replace("*", "").casefold()
        if name:
            fired[name] = fired.get(name, 0) + 1
    for r in clocks["rows"]:
        name = _cell(r, i_name).replace("*", "").strip()
        raw = _cell(r, i_val)
        m = re.match(r"(\d+)\s*/\s*(\d+)", raw)
        if not name or not m:
            continue
        value, maximum = int(m.group(1)), int(m.group(2))
        count = fired.get(name.casefold(), 0)
        if count > value:
            rep.error(
                f"STATE.md: clock '{name}' at {value}/{maximum}, but PLAN.md marks "
                f"{count} of its moves 'сработало'; advance the clock and its "
                f"'Следующий шаг'")
        elif value > count and not (count == 0 and value <= 1):
            rep.warn(
                f"STATE.md: clock '{name}' at {value}/{maximum} with {count} fired "
                f"PLAN moves; record the source of the extra ticks in 'Последний тик'")


def check_state_scene(module: pathlib.Path, rep: Report) -> None:
    state = module / "STATE.md"
    if not state.exists():
        return
    markers = _markers(module)
    if not markers:
        return
    m = re.search(r"^\*\*Сцена/обмен:\*\*\s*Сцена\s+(\d+)", read_text(state),
                  re.MULTILINE)
    if not m:
        return
    last = re.match(r"\d+", markers[-1]["scene"])
    if last and int(m.group(1)) != int(last.group(0)):
        rep.warn(
            f"STATE.md: 'Сцена/обмен' says scene {m.group(1)}, the last marker is "
            f"scene {last.group(0)} (line {markers[-1]['line']})")


def check_state_daypart(module: pathlib.Path, rep: Report) -> None:
    path = module / "STATE.md"
    if not path.exists():
        return
    text = read_text(path)
    t = re.search(r"^\*\*Time:\*\*\s*d\d+\s+(\d{1,2}):(\d{2})", text, re.MULTILINE)
    d = re.search(r"^\*\*Date:\*\*\s*(.+)$", text, re.MULTILINE)
    if not t or not d:
        return
    hour = int(t.group(1))
    part = d.group(1).lower()
    bad = None
    if ("ночь" in part or "ночью" in part) and 6 <= hour < 21:
        bad = "ночь"
    elif ("утро" in part or "утром" in part) and hour >= 13:
        bad = "утро"
    elif ("вечер" in part) and not (15 <= hour <= 23):
        bad = "вечер"
    if bad:
        rep.warn(
            f"STATE.md: 'Date' says '{bad}' but Time is {hour:02d}:{t.group(2)}; "
            f"align the time of day with the clock (вечер 17–22, ночь 22–06)")


def check_newlines(module: pathlib.Path, rep: Report) -> None:
    """A file with lone CR splits into different line counts across tools."""
    targets = list(module.rglob("*.md")) + list(module.parent.glob("*.md"))
    seen = set()
    for path in targets:
        if path in seen:
            continue
        seen.add(path)
        raw = path.read_bytes()
        lone = raw.count(b"\r") - raw.count(b"\r\n")
        if lone:
            rep.error(
                f"{path.name}: {lone} lone CR line ending(s); line-based tools "
                f"see a different file. Normalize the file to LF or CRLF")



def check_recent_events(module: pathlib.Path, rep: Report) -> None:
    path = module / "STATE.md"
    if not path.exists():
        return
    lines = _section_lines(read_text(path), "Недавние события")
    count = sum(1 for line in lines if line.strip().startswith("-"))
    if count > 7:
        rep.warn(f"STATE.md: 'Недавние события' has {count} entries (norm 5–7)")


def _ts(line: str) -> int | None:
    m = re.search(r"\bd(\d+)\s+(\d{1,2}):(\d{2})\b", line)
    if not m:
        return None
    return ((int(m.group(1)) * 24 + int(m.group(2))) * 60 + int(m.group(3)))


def check_chronology(path: pathlib.Path, label: str, rep: Report,
                     line_filter=None) -> None:
    if not path.exists():
        return
    prev, prev_line = None, 0
    for n, line in enumerate(read_text(path).splitlines(), 1):
        if line_filter and not line_filter(line):
            continue
        at = _ts(line)
        if at is None:
            continue
        if prev is not None and at < prev:
            rep.error(
                f"{label}: line {n} goes backwards "
                f"({prev_line} → {n}); append-only log is out of order")
        prev, prev_line = at, n


def check_ledger(module: pathlib.Path, rep: Report) -> None:
    check_chronology(module / "state" / "LEDGER.md", "LEDGER.md", rep)


def check_moves(module: pathlib.Path, rep: Report) -> None:
    check_chronology(
        module / "state" / "MOVES.md", "MOVES.md", rep,
        line_filter=lambda line: line.strip().startswith("-"))


def check_plan(module: pathlib.Path, rep: Report) -> None:
    path = module / "PLAN.md"
    if not path.exists():
        return
    t = _table(read_text(path), "Ходы фракций", ("фракция", "ход", "статус"))
    if t is None:
        return
    h = t["header"]
    i_faction = _col(h, "фракция")
    i_move = _col(h, "ход")
    i_status = _col(h, "статус")
    stale = []
    for r in t["rows"]:
        status = _cell(r, i_status).lower()
        if status == "не сработало":
            stale.append(f"{_cell(r, i_faction)} — {_cell(r, i_move)}")
    if stale:
        rep.warn(
            "PLAN.md: faction moves still 'не сработало'; review that the "
            "trigger really did not fire:\n  - " + "\n  - ".join(stale))


def check_knowledge(module: pathlib.Path, rep: Report) -> None:
    path = module / "KNOWLEDGE.md"
    if not path.exists():
        return
    t = _table(read_text(path), "", ("факт", "кто из нпц знает")) or None
    if t is None:
        for cand in parse_tables(read_text(path)):
            heads = [h.strip().lower() for h in cand["header"]]
            if any("факт" in h for h in heads) and any("кто" in h for h in heads):
                t = cand
                break
    if t is None:
        return
    h = t["header"]
    i_fact = _col(h, "факт")
    i_trigger = _col(h, "триггер")
    for r in t["rows"]:
        if not _cell(r, i_fact):
            continue
        if not _cell(r, i_trigger).strip():
            rep.warn(f"KNOWLEDGE.md: row '{_cell(r, i_fact)[:60]}' has no trigger")


def check_combat(module: pathlib.Path, rep: Report) -> None:
    path = module / "state" / "COMBAT.md"
    if not path.exists():
        return
    text = read_text(path)
    t = _table(text, "Бойцы", ("id", "имя"))
    if t is None:
        return
    h = t["header"]
    i_name = _col(h, "имя")
    i_hp = _col(h, "hp")
    i_max = _col(h, "maxhp")
    for r in t["rows"]:
        try:
            hp = int(_cell(r, i_hp))
            mx = int(_cell(r, i_max))
        except ValueError:
            continue
        if hp > mx:
            rep.error(f"COMBAT.md: {_cell(r, i_name)} has HP {hp} > max {mx}")


_NON_HERO = {
    "MANIFEST.md", "SAGA.md", "README.md", "PROCEDURE.md", "PLAYER-INSTRUCTIONS.md",
    "CHRONICLE.md", "CLUE-MAP.md", "DEVIATIONS.md", "DM-BIBLE.md", "HANDOUTS.md",
    "KNOWLEDGE.md", "MAP.md", "PLAN.md", "PLAYER-BRIEF.md", "ROLLS.md",
    "SESSION-ZERO.md", "STATE.md", "TRANSCRIPT.md", "NPC-CAST.md", "npcs.md",
    "npcs-full.md", "world.md", "session-log.md", "SESSION-PLAN.md",
    "SESSION-LOG.md", "EPILOGUE.md", "DM-TRACE.md",
}


def _hero_from_sheet(module: pathlib.Path) -> str:
    """The in-fiction name from the sheet heading (`# МУНЗИР`), not the filename.

    Legacy modules keep the sheet inside the module folder; registry modules
    keep it one level up, next to `player-view/`.
    """
    folders = [module]
    root = module.parent
    if (root / "player-view").is_dir() or (root / "MANIFEST.md").exists():
        folders.append(root)
    for folder in folders:
        for path in sorted(folder.glob("*.md")):
            if path.name in _NON_HERO:
                continue
            m = re.search(r"^#\s+(.+)$", read_text(path), re.MULTILINE)
            if m:
                name = m.group(1).strip()
                if name and not name.startswith("<"):
                    return name
    return ""


def _hero_from_manifest(module: pathlib.Path) -> str:
    path = module.parent / "MANIFEST.md"
    if path.exists():
        m = re.search(r"^- \*\*Герой:\*\*\s*(.+)$", read_text(path), re.MULTILINE)
        if m:
            return m.group(1).strip()
    return ""


def _sheet_path(module: pathlib.Path) -> pathlib.Path | None:
    folders = [module]
    if (module.parent / "player-view").is_dir():
        folders.append(module.parent)
    for folder in folders:
        for path in sorted(folder.glob("*.md")):
            if path.name in _NON_HERO:
                continue
            if re.search(r"^#\s+\S", read_text(path), re.MULTILINE):
                return path
    return None


MARKER_RE = re.compile(
    r"^<!--\s*@\s*(d\d+\s+\d{1,2}:\d{2})\s*\|\s*(\S+)\s*\|\s*scene\s*(\S+)\s*"
    r"\|\s*(.*?)\s*-->$")


def _dm_blocks(text: str) -> list[dict]:
    """DM blocks only (fiction + OOC), markers kept for the report."""
    visible = _visible_transcript(text)
    blocks: list[dict] = []
    cur: dict | None = None
    for line in visible.splitlines():
        m = MARKER_RE.match(line.strip())
        if m:
            if cur and cur["lines"]:
                blocks.append(cur)
            cur = {"at": m.group(1), "place": m.group(2),
                   "scene": m.group(3), "who": m.group(4), "lines": []}
            continue
        if cur is None:
            continue
        if line.startswith("**Игрок:**"):
            # The player line comes before the DM reply inside the same marker;
            # keep `cur` so the DM text that follows is still collected.
            continue
        if line.startswith("**ДМ:**"):
            cur["lines"].append(line[len("**ДМ:**"):].strip())
        elif cur["lines"]:
            cur["lines"].append(line)
    if cur and cur["lines"]:
        blocks.append(cur)
    for b in blocks:
        b["text"] = "\n".join(b.pop("lines"))
    return blocks


def check_player_facing(module: pathlib.Path, rep: Report) -> None:
    """Style and unknown-name leaks in the DM blocks (the outbox gate)."""
    transcript = module / "TRANSCRIPT.md"
    if not transcript.exists():
        return
    try:
        from lint_send import gated_names, scan_text
    except Exception as exc:  # pragma: no cover - import guard
        rep.warn(f"player-facing check skipped: {exc}")
        return
    gated = gated_names(module)
    seen: set[str] = set()
    for block in _dm_blocks(read_text(transcript)):
        for sev, code, msg in scan_text(block["text"], module, gated=gated):
            if code == "name_unknown":
                m = re.search(r"«(.+?)»", msg)
                key = f"name:{m.group(1) if m else msg}"
            else:
                key = f"{code}:{msg}"
            if key in seen:
                continue
            seen.add(key)
            rep.warn(f"TRANSCRIPT {block['at']} scene {block['scene']}: "
                     f"[{code}] {msg}")


def check_level_flag(module: pathlib.Path, rep: Report) -> None:
    state = module / "STATE.md"
    sheet = _sheet_path(module)
    if not state.exists() or not sheet:
        return
    m1 = re.search(r"(?m)^\s*-?\s*`?rd_level`?\s*:\s*(\d+)", read_text(state))
    m2 = re.search(r"\*\*Класс:\*\*\s*\S+\s+(\d+)", read_text(sheet))
    if m1 and m2 and int(m1.group(1)) != int(m2.group(1)):
        rep.warn(f"STATE rd_level={m1.group(1)}, sheet says level "
                 f"{m2.group(1)} — patch the flag")


def check_moves_after_scene(module: pathlib.Path, rep: Report) -> None:
    transcript = module / "TRANSCRIPT.md"
    moves = module / "state" / "MOVES.md"
    if not moves.exists():
        moves = module / "MOVES.md"
    if not transcript.exists() or not moves.exists():
        return
    last: dict[str, tuple[int, str]] = {}
    for block in _dm_blocks(read_text(transcript)):
        at = parse_ts(block["at"])
        for who in block["who"].split(","):
            who = who.strip()
            if who.startswith("npc-"):
                if who not in last or at > last[who][0]:
                    last[who] = (at, block["at"])
    for line in read_text(moves).splitlines():
        m = re.match(r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+—\s+(npc-\S+):\s*"
                     r"\[(move|fix|void)\]", line)
        if not m:
            continue
        npc, at_s, kind = m.group(2), m.group(1), m.group(3)
        if npc not in last:
            continue
        at = parse_ts(at_s)
        if at > last[npc][0]:
            rep.warn(f"{npc}: {kind} at {at_s}, but its last scene marker is "
                     f"{last[npc][1]} — pass `where {kind} --at` with the "
                     f"event time")


def check_clue_found(module: pathlib.Path, rep: Report) -> None:
    """Scene clues that appear in the fiction but never reached 'Найдено'."""
    clue_map = module / "CLUE-MAP.md"
    transcript = module / "TRANSCRIPT.md"
    scenes_dir = module / "registry" / "scenes"
    if not clue_map.exists() or not transcript.exists() or not scenes_dir.exists():
        return
    text = read_text(clue_map)
    found_text = ""
    m = re.search(r"(?ms)^##\s+Найдено\s*(.*)$", text)
    if m:
        found_text = m.group(1).lower()
    facts: list[str] = []
    for table in parse_tables(text):
        heads = [h.strip().lower() for h in table["header"]]
        if not any(h.startswith("факт") for h in heads):
            continue
        i = next(i for i, h in enumerate(heads) if h.startswith("факт"))
        for row in table["rows"]:
            if i < len(row) and row[i].strip() and row[i].strip() not in ("—", "-"):
                facts.append(row[i].strip())
    scene_text: dict[str, str] = {}
    for block in _dm_blocks(read_text(transcript)):
        scene_text[block["scene"]] = (scene_text.get(block["scene"], "")
                                       + "\n" + block["text"])
    for path in sorted(scenes_dir.glob("*.md")):
        body = read_text(path)
        num = re.search(r"(?m)^number:\s*(\d+)", body)
        clue = re.search(r"\*\*Улика:\*\*\s*(.+)", body)
        if not num or not clue:
            continue
        scene = num.group(1)
        for raw in re.split(r"[;；]", clue.group(1)):
            title = raw.strip(" .—–-")
            if not title or title in ("—", "-"):
                continue
            norm = title.lower()
            matched = None
            for fact in facts:
                fl = fact.lower()
                if (norm == fl or (len(norm) >= 8 and fl.startswith(norm))
                        or (len(fl) >= 8 and norm.startswith(fl))):
                    matched = fact
                    break
            if not matched:
                # The scene card often summarises the clue in different words;
                # only exact/prefix matches against CLUE-MAP are auditable.
                continue
            if matched.lower() in found_text:
                continue
            words = re.findall(r"[\wА-Яа-яЁё-]+", matched)
            key = words[-1].lower() if words else ""
            if len(key) < 4 or key not in scene_text.get(scene, "").lower():
                continue
            rep.warn(f"scene {scene}: clue «{matched}» appears in the log but "
                     f"is not in CLUE-MAP → Найдено")


def check_epilogue(module: pathlib.Path, rep: Report) -> None:
    state = module / "STATE.md"
    if not state.exists():
        return
    if "модуль закрыт" not in read_text(state).lower():
        return
    transcript = module / "TRANSCRIPT.md"
    if transcript.exists() and re.search(r"(?m)^##\s+Эпилог\b",
                                         read_text(transcript)):
        return
    for name in ("EPILOGUE.md", "state/EPILOGUE.md"):
        path = module / name
        if path.exists():
            return
    rep.warn("модуль закрыт, но в TRANSCRIPT нет блока «## Эпилог» — "
             "вопросы и ответ игрока не записаны")


def check_sheet_status(module: pathlib.Path, rep: Report) -> None:
    state = module / "STATE.md"
    sheet = _sheet_path(module)
    if not state.exists() or not sheet:
        return
    if "модуль закрыт" in read_text(state).lower() and "идёт" in read_text(sheet):
        rep.warn(f"{sheet.name}: кампания «идёт», а модуль закрыт — обнови лист")


def check_deviations_journal(module: pathlib.Path, rep: Report) -> None:
    path = module / "DEVIATIONS.md"
    if not path.exists():
        return
    n = len(re.findall(r"(?m)^\|\s*\d+\s*\|", read_text(path)))
    if n > 3:
        rep.warn(f"DEVIATIONS: {n} строк (лимит 0–3) — закрой или перенеси "
                 f"стиль/правила в SESSION-ZERO; close.py заблокирует модуль")


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description="Post-run content linter")
    p.add_argument("--module", required=True)
    p.add_argument("--hero", default="")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    module = pathlib.Path(args.module).expanduser()
    if not module.is_dir():
        print(f"lint_run: module not found: {module}", file=sys.stderr)
        return 2
    hero = args.hero or _hero_from_sheet(module) or _hero_from_manifest(module)
    rep = Report()
    check_rolls_delivered(module, hero, rep)
    check_last_line(module, rep)
    check_start_placeholders(module, rep)
    check_hidden_blocks(module, rep)
    check_hidden_rolls_logged(module, rep)
    check_scene_order(module, rep)
    check_marker_gaps(module, rep)
    check_roll_refs(module, rep)
    check_state_clocks(module, rep)
    check_intents(module, rep)
    check_state_scene(module, rep)
    check_state_daypart(module, rep)
    check_recent_events(module, rep)
    check_ledger(module, rep)
    check_moves(module, rep)
    check_plan(module, rep)
    check_knowledge(module, rep)
    check_combat(module, rep)
    check_newlines(module, rep)
    check_player_facing(module, rep)
    check_level_flag(module, rep)
    check_moves_after_scene(module, rep)
    check_clue_found(module, rep)
    check_epilogue(module, rep)
    check_sheet_status(module, rep)
    check_deviations_journal(module, rep)

    if args.json:
        print(json.dumps({"errors": rep.errors, "warnings": rep.warnings,
                          "ok": not rep.errors and not (args.strict and rep.warnings)},
                         ensure_ascii=False, indent=2))
    else:
        if rep.errors:
            print("ERRORS:")
            for e in rep.errors:
                print(f"  - {e}")
        if rep.warnings:
            print("WARNINGS:")
            for w in rep.warnings:
                print(f"  - {w}")
        if not rep.errors and not rep.warnings:
            print("OK: no content defects found")
    return 1 if rep.errors or (args.strict and rep.warnings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
