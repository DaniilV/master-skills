#!/usr/bin/env python3
"""lint_build.py — cross-file checks for a freshly generated module.

`lint_run.py` audits a played module. This script audits the *draft*: the
places where a module can be internally consistent file-by-file yet still
contradict itself across files.

Usage:
    python scripts/lint_build.py --module <module> [--json] [--strict]

Exit code 1 on errors (and on warnings with --strict). Some checks are
deliberately review prompts: they cannot prove a contradiction, only point at
two texts that must agree.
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

from gmdata import parse_tables, read_or_empty  # noqa: E402


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.manual: list[str] = []

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)

    def review(self, msg: str):
        self.manual.append(msg)


# ── text helpers ────────────────────────────────────────────────────────────

STOP = {
    "этот", "эта", "эти", "того", "тому", "котор", "котора", "которые",
    "только", "очень", "через", "после", "перед", "между", "также",
    "может", "можно", "нужно", "надо", "если", "когда", "чтобы", "будет",
    "есть", "было", "были", "быть", "него", "нему", "них", "ими", "его",
    "она", "они", "оно", "для", "при", "без", "про", "над", "под",
}

# Generic nouns are not unique enough to prove an item conflict.
GENERIC_ITEM_WORDS = {"деньг", "оруж", "еда", "кров", "мест", "работ", "товар",
                      "паром", "стража", "страж"}


def _norm(text: str) -> str:
    text = text.lower().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", " ", text)


def _stems(text: str, min_len: int = 4) -> set[str]:
    out = set()
    for word in _norm(text).split():
        if len(word) < min_len or word in STOP:
            continue
        # A crude but stable Russian stem: the first 5 letters are enough to
        # match "верёвка"/"верёвку"/"верёвки" without a morphology library.
        out.add(word[:5])
    return out


def _section(text: str, *needles: str) -> str:
    lines = text.splitlines()
    active = False
    out: list[str] = []
    for line in lines:
        if line.startswith("## "):
            title = line[3:].strip().lower()
            active = any(n.lower() in title for n in needles)
            if active:
                continue
        if active:
            out.append(line)
    return "\n".join(out).strip()


def _front_matter(text: str) -> dict:
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        out[key.strip()] = value.strip().strip('"')
    return out


def _table(text: str, *required: str, section: str | None = None):
    for t in parse_tables(text):
        if section and section.lower() not in t["section"].lower():
            continue
        heads = [h.strip().lower() for h in t["header"]]
        if all(any(r in h for h in heads) for r in required):
            return t
    return None


def _cell(row, i) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def _col(header, *names):
    for i, h in enumerate(header):
        h = h.strip().lower()
        if any(n in h for n in names):
            return i
    return None


def _module_files(module: pathlib.Path, sub: str, pattern: str = "*.md"):
    path = module / sub
    if not path.is_dir():
        return []
    return sorted(path.glob(pattern))


def _npc_cards(module: pathlib.Path) -> list[dict]:
    out = []
    for path in _module_files(module, "registry/npcs"):
        text = read_or_empty(path)
        fm = _front_matter(text)
        if not fm.get("id"):
            continue
        out.append({
            "path": path,
            "id": fm["id"],
            "name": fm.get("name", ""),
            "aliases": [a.strip() for a in fm.get("aliases", "").strip("[]").split(",") if a.strip()],
            "tags": [t.strip().strip('"') for t in fm.get("tags", "").strip("[]").split(",") if t.strip()],
            "status": fm.get("status", ""),
            "text": text,
            "не отдаст": _section(text, "Не отдаст"),
            "цена": _section(text, "Цена"),
            "выдаёт": _section(text, "Что выдаёт"),
        })
    return out


def _items(module: pathlib.Path) -> list[dict]:
    text = read_or_empty(module / "state" / "ITEMS.md")
    t = _table(text, "id", "имя", section="Вещи")
    if t is None:
        return []
    h = t["header"]
    i_id = _col(h, "id")
    i_name = _col(h, "имя")
    i_owner = _col(h, "владелец")
    i_place = _col(h, "место")
    out = []
    for row in t["rows"]:
        if not any(c.strip() for c in row):
            continue
        out.append({"id": _cell(row, i_id), "name": _cell(row, i_name),
                    "owner": _cell(row, i_owner), "place": _cell(row, i_place)})
    return out


def _clues(module: pathlib.Path) -> list[dict]:
    text = read_or_empty(module / "CLUE-MAP.md")
    t = _table(text, "факт", section="")
    if t is None:
        return []
    h = t["header"]
    i_fact = _col(h, "факт")
    i_carrier = _col(h, "носитель")
    i_how = _col(h, "как найти")
    i_opens = _col(h, "что открывает")
    out = []
    for row in t["rows"]:
        if not any(c.strip() for c in row):
            continue
        out.append({"fact": _cell(row, i_fact), "carrier": _cell(row, i_carrier),
                    "how": _cell(row, i_how), "opens": _cell(row, i_opens)})
    return out


def _knowledge(module: pathlib.Path) -> list[dict]:
    text = read_or_empty(module / "KNOWLEDGE.md")
    t = _table(text, "факт", "кто", section="")
    if t is None:
        return []
    h = t["header"]
    i_fact = _col(h, "факт")
    i_who = _col(h, "кто")
    i_trigger = _col(h, "триггер")
    i_since = _col(h, "с какого", "с момента")
    out = []
    for row in t["rows"]:
        if not any(c.strip() for c in row):
            continue
        out.append({"fact": _cell(row, i_fact), "who": _cell(row, i_who),
                    "trigger": _cell(row, i_trigger),
                    "since": _cell(row, i_since)})
    return out


def _scenes(module: pathlib.Path) -> dict[str, dict]:
    out = {}
    for path in _module_files(module, "registry/scenes"):
        text = read_or_empty(path)
        fm = _front_matter(text)
        if fm.get("number"):
            out[str(fm["number"])] = {"id": fm.get("id", ""), "loc": fm.get("loc", ""),
                                      "text": text}
    return out


def _places(module: pathlib.Path) -> dict[str, dict]:
    out = {}
    for path in _module_files(module, "registry/places"):
        text = read_or_empty(path)
        fm = _front_matter(text)
        if fm.get("id"):
            out[fm["id"]] = {"name": fm.get("name", ""), "parent": fm.get("parent", "")}
    return out


# ── P0 ──────────────────────────────────────────────────────────────────────

def check_item_ids(module: pathlib.Path, rep: Report) -> None:
    bad = [item["id"] for item in _items(module)
           if re.fullmatch(r"(?:item-)?\d{2,}", item["id"])]
    if bad:
        rep.error(
            f"ITEMS.md: {len(bad)} bare numeric id(s) (e.g. {', '.join(bad[:5])}). "
            "Use a readable <english>-NNN id (sword-001, rusty-sword-002, "
            "wallet-004) so LEDGER rows are readable.")


def check_final_doors(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "DM-BIBLE.md")
    t = _table(text, "двер", "условие", "цена")
    if t is None:
        # The final scene may still carry the doors, but a table is the only
        # form the linter can compare across files.
        if "финал" in text.lower() or "двер" in text.lower():
            rep.error("DM-BIBLE: no final-doors table with 'Дверь | Кто | Условие | Цена | Последствие'")
        return
    h = t["header"]
    i_cond = _col(h, "условие")
    i_price = _col(h, "цена")
    i_after = _col(h, "последств")
    i_who = _col(h, "кто")
    for n, row in enumerate(t["rows"], 1):
        if not any(c.strip() for c in row):
            continue
        if not _cell(row, i_who):
            rep.error(f"DM-BIBLE final doors: row {n}: empty 'Кто'")
        if not _cell(row, i_cond):
            rep.error(f"DM-BIBLE final doors: row {n}: empty 'Условие' — a door that is always open ignores the NPC's boundary")
        if not _cell(row, i_price):
            rep.error(f"DM-BIBLE final doors: row {n}: empty 'Цена'")
        if not _cell(row, i_after):
            rep.error(f"DM-BIBLE final doors: row {n}: empty 'Последствие'")


def check_item_status_conflicts(module: pathlib.Path, rep: Report) -> None:
    items = _items(module)
    item_tokens = set()
    for item in items:
        item_tokens |= _stems(item["name"])
    if not item_tokens:
        return
    conditional = ("только", "без ", "если", "пока", "после", "при ", "когда")
    for npc in _npc_cards(module):
        no = npc["не отдаст"]
        if not no:
            continue
        gives = " ".join(x for x in (npc["цена"], npc["выдаёт"]) if x)
        loot = " ".join(m.group(1) for m in re.finditer(r"loot:\s*\[(.*?)\]", npc["text"], re.S))
        give_tokens = _stems(gives + " " + loot)
        conflict = set()
        for sentence in re.split(r"(?<=[.!?;])\s+", no):
            low = sentence.lower()
            if any(c in low for c in conditional):
                continue
            # "Верёвку и коз — отдаст за еду" is a transfer, not a refusal.
            if re.search(r"\b(?:отдаст|даст|верн[её]т|поделится)\b", low):
                continue
            words = (_stems(sentence) & item_tokens) & give_tokens
            conflict |= {w for w in words if w not in GENERIC_ITEM_WORDS}
        if conflict:
            rep.warn(
                f"{npc['id']}: item word(s) {sorted(conflict)} appear in both "
                "'Не отдаст' and 'Цена/Что выдаёт' — decide whether the item is "
                "withheld or given (and under what condition).")


def check_clue_sources(module: pathlib.Path, rep: Report) -> None:
    clues = _clues(module)
    knowledge = _knowledge(module)
    if not clues or not knowledge:
        return
    npcs = _npc_cards(module)
    names = {}
    for npc in npcs:
        # Only proper names here: aliases like "два волка" or "сын Хельги"
        # describe a role, not a person the clue can ask. Groups ("Козы (4)")
        # are not conversation partners either.
        if not npc["name"] or "(" in npc["name"]:
            continue
        if any(t in ("group", "beast", "livestock") for t in npc["tags"]):
            continue
        names[npc["name"].lower()] = npc["id"]
    for clue in clues:
        how = clue["how"]
        if not how:
            continue
        how_stems = _stems(how)
        sources = []
        for name, npc_id in names.items():
            name_stems = _stems(name)
            if len(name) >= 4 and (name in how.lower() or name_stems & how_stems):
                sources.append((name, npc_id))
        if not sources:
            continue
        fact_stems = _stems(clue["fact"] + " " + clue["opens"])
        relevant = []
        for row in knowledge:
            who = row["who"].lower()
            if clue["carrier"] and clue["carrier"].lower() in who:
                relevant.append(row)
                continue
            if fact_stems & _stems(row["fact"]):
                relevant.append(row)
        if not relevant:
            continue
        for name, npc_id in sources:
            ok = any(npc_id.lower() in row["who"].lower()
                     and row["trigger"].strip()
                     for row in relevant)
            if not ok:
                rep.warn(
                    f"CLUE '{clue['fact']}': second path says to ask/help "
                    f"'{name}', but the matching KNOWLEDGE row(s) do not list "
                    f"{npc_id} with a trigger.")


# ── P1 ──────────────────────────────────────────────────────────────────────

def check_morale(module: pathlib.Path, rep: Report) -> None:
    sz = read_or_empty(module / "SESSION-ZERO.md")
    t = _table(sz, "правило", "у нас")
    if t is None:
        return
    h = t["header"]
    i_rule = _col(h, "правило")
    i_sys = _col(h, "систем")
    i_us = _col(h, "у нас")
    d20_morale = False
    for row in t["rows"]:
        rule = _cell(row, i_rule).lower()
        body = (_cell(row, i_sys) + " " + _cell(row, i_us)).lower()
        if "морал" in rule and ("d20" in body or "проверк" in body):
            d20_morale = True
    if not d20_morale:
        return
    threshold = False
    for npc in _npc_cards(module):
        m = re.search(r"morale:\s*\n\s*type:\s*(\w+)", npc["text"])
        if m and m.group(1).lower() == "threshold":
            threshold = True
            break
    if threshold:
        rep.warn(
            "SESSION-ZERO describes a d20 morale check, but NPC statblocks use "
            "morale.type: threshold. Keep one morale mechanic.")


def check_hp_formula(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "DM-BIBLE.md")
    for n, line in enumerate(text.splitlines(), 1):
        if not re.search(r"\bHP\b", line, re.I):
            continue
        if re.search(r"1d\d+|2d\d+", line, re.I) or re.search(r"\(или\s*\d+\)", line):
            rep.warn(
                f"DM-BIBLE.md:{n}: level-up HP is hardcoded. Reference "
                "systems/<system>/advancement.md and let character.py calculate "
                "the number; do not freeze a formula in the module.")


def check_calendar_triggers(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "PLAN.md")
    t = _table(text, "фракция", "триггер", section="Ходы фракций")
    if t:
        i_trigger = _col(t["header"], "триггер")
        for row in t["rows"]:
            trigger = _cell(row, i_trigger)
            if re.search(r"\b(?:день|ночь|дня|ночи)\s*\d", trigger, re.I):
                rep.warn(
                    f"PLAN.md: calendar trigger '{trigger}' — use an event "
                    "(night in the open, failed Survival, a bargain), not a day number.")
    for path in _module_files(module, "registry/clocks"):
        text = read_or_empty(path)
        t = _table(text, "шаг", "триггер")
        if not t:
            continue
        i_trigger = _col(t["header"], "триггер")
        for row in t["rows"]:
            trigger = _cell(row, i_trigger)
            if re.search(r"\b(?:день|ночь|дня|ночи)\s*\d", trigger, re.I):
                rep.warn(
                    f"{path.name}: calendar trigger '{trigger}' — prefer a "
                    "visible event.")


def check_clock_sources(module: pathlib.Path, rep: Report) -> None:
    scenes = _scenes(module)
    places = _places(module)

    def place_in_event(pid: str, event: str) -> bool:
        name = _norm(places[pid]["name"])
        event_norm = " " + _norm(event) + " "
        if not name:
            return False
        if " " in name:
            return f" {name} " in event_norm
        # Allow Russian case endings: "брод" matches "у брода".
        return re.search(rf"\b{re.escape(name)}\w*", event_norm) is not None

    def is_under(loc: str, ancestor: str) -> bool:
        seen = set()
        cur = loc
        while cur and cur not in seen:
            seen.add(cur)
            if cur == ancestor:
                return True
            cur = places.get(cur, {}).get("parent", "")
        return False

    for path in _module_files(module, "registry/clocks"):
        text = read_or_empty(path)
        t = _table(text, "шаг", "триггер")
        if not t:
            continue
        h = t["header"]
        i_event = _col(h, "событие")
        i_source = _col(h, "источник")
        for row in t["rows"]:
            source = _cell(row, i_source)
            event = _cell(row, i_event)
            m = re.search(r"(?:сцена|scene)\s*(\d+)", source, re.I)
            if not m:
                continue
            scene = scenes.get(m.group(1))
            if scene is None:
                rep.warn(f"{path.name}: source '{source}' points at a missing scene")
                continue
            # A world-state line ("Перевал закрыт") can be observed from
            # another scene; only an action at a place pins the source.
            if re.search(r"\b(?:закрыт|пал|наступил|начался|ид[её]т|идут)\b", event, re.I):
                continue
            for pid in places:
                if not place_in_event(pid, event):
                    continue
                if not is_under(scene["loc"], pid):
                    rep.warn(
                        f"{path.name}: step event '{event}' names {pid}, but "
                        f"source scene {m.group(1)} is at {scene['loc']} — "
                        "the event cannot happen there.")


# ── P2 ──────────────────────────────────────────────────────────────────────

DOC_WORDS = r"записк|письм|контракт|документ|грамот|свиток|расписк|счет|счёт|приказ|указ|манифест"


def check_document_items(module: pathlib.Path, rep: Report) -> None:
    items = _items(module)
    item_names = [_norm(item["name"]) for item in items if item["name"]]
    names = []
    # Handout headings: "## 2. Записка Хельги Корену"
    for line in read_or_empty(module / "HANDOUTS.md").splitlines():
        m = re.match(r"^##\s+(?:\d+[.)]\s*)?(.+)$", line)
        if m:
            names.append(m.group(1).strip())
    # Clue facts and NPC loot that look like documents.
    for clue in _clues(module):
        names.append(clue["fact"])
    for npc in _npc_cards(module):
        for m in re.finditer(r"loot:\s*\[(.*?)\]", npc["text"], re.S):
            names += [x.strip().strip('"') for x in m.group(1).split(",") if x.strip()]
    seen = set()
    for name in names:
        if not re.search(DOC_WORDS, name.lower()):
            continue
        doc_name = _norm(re.sub(r"\([^)]*\)", "", name))
        if doc_name in seen:
            continue
        seen.add(doc_name)
        if any(doc_name in item or item in doc_name for item in item_names):
            continue
        rep.warn(
            f"document '{name}' can change hands or be lost, but no ITEMS row "
            "matches its name. Seed it with items.py so LEDGER can track it.")


def check_offstage(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "state" / "WHERE.md")
    t = _table(text, "id", "место", section="Где кто")
    if t is None:
        return
    h = t["header"]
    i_id = _col(h, "id")
    i_place = _col(h, "место")
    where = {_cell(r, i_id): _cell(r, i_place) for r in t["rows"] if _cell(r, i_id)}
    for npc in _npc_cards(module):
        if npc["status"].lower() != "missing":
            continue
        loc = where.get(npc["id"], "")
        if loc and loc.lower() not in ("unknown", "—", "-"):
            rep.warn(
                f"{npc['id']} is status: missing but WHERE places it at {loc}. "
                "Use a status like 'место неизвестно' or keep it out of the "
                "meetable positions.")


def check_knowledge_since(module: pathlib.Path, rep: Report) -> None:
    bad = [row["since"] for row in _knowledge(module)
           if re.match(r"^до\s*d\d", row["since"].strip(), re.I)]
    if bad:
        rep.warn(
            f"KNOWLEDGE: {len(bad)} row(s) use 'до dN' in 'С какого момента' "
            f"(e.g. {', '.join(sorted(set(bad))[:3])}). Use 'с dN' or "
            "'до старта'; 'до dN' reads as an expiry.")


def check_saga_stubs(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "SAGA.md")
    if not text:
        return
    for pat in (r"Пока нет", r"Пока пусто", r"Пока ничего", r"прогон не начат"):
        if re.search(pat, text, re.I):
            rep.error(f"SAGA.md contains a start placeholder '{pat}'; use an empty list, not a stub.")


def check_id_table(module: pathlib.Path, rep: Report) -> None:
    text = read_or_empty(module / "DM-BIBLE.md")
    block = _section(text, "0.1", "ID реестра", "ID реестр")
    if not block:
        return
    if "ключев" in block.lower():
        return
    listed = set(re.findall(r"\b(?:npc|loc|scene|clock)-[a-z0-9-]+", block))
    actual = set()
    # The 0.1 table is a key-entity index; scenes and clocks live in their
    # registries and are not expected here. NPCs and places are.
    for sub in ("registry/npcs", "registry/places"):
        for path in _module_files(module, sub):
            fm = _front_matter(read_or_empty(path))
            if fm.get("id"):
                actual.add(fm["id"])
    missing = sorted(actual - listed)
    if missing:
        rep.warn("DM-BIBLE 0.1 ID table omits: " + ", ".join(missing[:12]) +
                 (" ..." if len(missing) > 12 else ""))


def check_visible_item_trigger(module: pathlib.Path, rep: Report) -> None:
    sheet = read_or_empty(module / "Munzir.md")
    if not sheet:
        # The hero sheet can have any name; use the module's only root .md
        # with an INVENTORY block.
        for path in module.glob("*.md"):
            if "INVENTORY:START" in read_or_empty(path):
                sheet = read_or_empty(path)
                break
    if not sheet:
        return
    worn = []
    t = _table(sheet, "предмет", "где")
    if t:
        h = t["header"]
        i_name = _col(h, "предмет")
        i_where = _col(h, "где")
        i_note = _col(h, "примеч")
        visible = ("надет", "в руке", "на запяст", "на шее", "на поясе")
        for row in t["rows"]:
            where = (_cell(row, i_where) + " " + _cell(row, i_note)).lower()
            if any(v in where for v in visible):
                worn.append(_cell(row, i_name))
    if not worn:
        return
    triggers = [row["trigger"] for row in _knowledge(module)]
    for npc in _npc_cards(module):
        triggers.append(npc["выдаёт"])
    for name in worn:
        stems = _stems(name)
        if not stems:
            continue
        for trigger in triggers:
            if "покаж" in trigger.lower() and stems & _stems(trigger):
                rep.warn(
                    f"item '{name}' is worn/visible, but a trigger says "
                    f"'показать' ('{trigger[:60]}'). If it is visible, the "
                    "trigger is 'заметил/спросил', not 'показал'.")
                break


def manual_checks(rep: Report) -> None:
    rep.review(
        "Сложи время переходов из MAP.md и сверь с датами/дедлайном в "
        "DM-BIBLE (пример: 1д + 1д + 12ч не даёт закат, если старт вечером).")
    rep.review(
        "Проверь, что «второй путь» улики не обходит цену/условие карточки "
        "НПЦ (заплатить ≠ получить то, что дают только за помощь).")
    rep.review(
        "Проверь, что каждая финальная дверь действительно открыта при "
        "текущем состоянии НПЦ; «Не отдаст» важнее удобного финала.")


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description="Build-time cross-file module linter")
    p.add_argument("--module", required=True)
    p.add_argument("--strict", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    module = pathlib.Path(args.module).expanduser()
    if not module.is_dir():
        print(f"lint_build: module not found: {module}", file=sys.stderr)
        return 2
    rep = Report()
    check_item_ids(module, rep)
    check_final_doors(module, rep)
    check_item_status_conflicts(module, rep)
    check_clue_sources(module, rep)
    check_morale(module, rep)
    check_hp_formula(module, rep)
    check_calendar_triggers(module, rep)
    check_clock_sources(module, rep)
    check_document_items(module, rep)
    check_offstage(module, rep)
    check_knowledge_since(module, rep)
    check_saga_stubs(module, rep)
    check_id_table(module, rep)
    check_visible_item_trigger(module, rep)
    manual_checks(rep)

    if args.json:
        print(json.dumps({"errors": rep.errors, "warnings": rep.warnings,
                          "manual": rep.manual,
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
        if rep.manual:
            print("REVIEW:")
            for m in rep.manual:
                print(f"  - {m}")
        if not rep.errors and not rep.warnings:
            print("OK: no cross-file defects found")
    return 1 if rep.errors or (args.strict and rep.warnings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
