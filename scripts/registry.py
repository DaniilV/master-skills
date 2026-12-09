#!/usr/bin/env python3
"""
registry.py — get/put for NPC and place registries, plus time and "who is where".

Examples:
    python scripts/registry.py --module <module> index --paths
    python scripts/registry.py --module <module> npc get npc-dagna
    python scripts/registry.py --module <module> npc get "Дагна"
    python scripts/registry.py --module <module> npc put new-npc.md
    python scripts/registry.py --module <module> place tree
    python scripts/registry.py --module <module> time init --day 1 --hour 8
    python scripts/registry.py --module <module> time advance --hours 3
    python scripts/registry.py --module <module> where move --npc npc-dagna --to loc-skit-yard
    python scripts/registry.py --module <module> where get --place loc-skit
    python scripts/registry.py --module <module> validate

Storage contract: ref/data-model.md. All writes are atomic; entity overwrites keep
a copy under registry/.history/ unless --no-history is given.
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

from gmdata import (Entity, GmError, MapStore, Registry, TimeStore, WhereStore,
                    append_line, dump_front_matter, find_table, format_duration,
                    format_ts, parse_duration, parse_front_matter, parse_ts,
                    read_text, replace_section, validate)


def _root(args) -> Path:
    p = Path(args.module).expanduser()
    if not p.is_dir():
        raise GmError(f"module not found: {p}")
    return p.resolve()


def _norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _parse_statblock(body: str) -> dict | None:
    """Read the fenced ```yaml statblock block from an NPC card."""
    m = re.search(r"```yaml\s+statblock\s*\n(.*?)```", body, re.S)
    if not m:
        return None
    data: dict = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line[0] in " -":
            continue
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        raw = re.sub(r"\s+#.*$", "", raw.strip())
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
            raw = raw[1:-1]
        if re.fullmatch(r"-?\d+", raw):
            value: object = int(raw)
        elif raw.lower() in ("true", "false"):
            value = raw.lower() == "true"
        elif raw in ("{}",):
            value = {}
        elif raw in ("[]",):
            value = []
        else:
            value = raw
        data[key.strip()] = value
    return data



def _select(body: str, names: list[str], full: bool) -> str:
    if full or not names:
        return body.strip()
    lines = body.splitlines()
    chunks: list[tuple[str, list[str]]] = []
    cur_title = ""
    cur: list[str] = []
    for line in lines:
        m = re.match(r"^##\s+(.*)$", line)
        if m:
            if cur_title or cur:
                chunks.append((cur_title, cur))
            cur_title, cur = m.group(1).strip(), []
        else:
            cur.append(line)
    if cur_title or cur:
        chunks.append((cur_title, cur))
    out = []
    for title, chunk in chunks:
        if any(n.lower() in title.lower() for n in names):
            text = "\n".join(chunk).strip()
            if text:
                out.append(f"## {title}\n{text}")
    if out:
        return "\n\n".join(out)
    headings = [t for t, _ in chunks if t]
    return "(no matching sections; available: " + ", ".join(headings) + ")"


def _print_entity(e, full: bool, sections: list[str]) -> str:
    out = [f"# {e.name} ({e.id})"]
    for key, value in e.meta.items():
        if key in ("id", "kind", "name"):
            continue
        if isinstance(value, list):
            value = ", ".join(str(x) for x in value)
        if str(value).strip():
            out.append(f"{key}: {value}")
    body = _select(e.body, sections, full)
    if body:
        out.append("")
        out.append(body)
    return "\n".join(out)


def _resolve_scene_ent(reg: Registry, query: str) -> Entity:
    """Scene lookups accept id, name/alias, or the board number."""
    q = query.strip()
    if q.isdigit():
        for e in reg.list("scene"):
            if str(e.meta.get("number") or "") == q:
                return e
        for cand in (f"scene-{int(q):03d}", f"scene-{int(q)}"):
            if cand in reg.load("scene"):
                return reg.get("scene", cand)
    return reg.resolve("scene", q)


def cmd_entity(args, kind: str) -> dict:
    reg = Registry(_root(args))
    if args.action == "get":
        e = _resolve_scene_ent(reg, args.id) if kind == "scene" else reg.resolve(kind, args.id)
        defaults = {
            "npc": ["Хочет", "Тайна", "Цена", "При отказе", "Статблок", "Речь"],
            "place": ["Описание", "Входы", "Опасности", "Что здесь"],
            "scene": ["Вопрос", "Место", "Кто здесь", "Видно сразу", "Ставки",
                      "Улика", "Триггер", "Исходы", "Личный крючок"],
            "clock": ["Шаги", "Когда заполнен", "Эффект"],
        }[kind]
        sections = [s.strip() for s in args.sections.split(",")] if args.sections else (
            [] if kind == "scene" else defaults)
        text = _print_entity(e, args.full, sections)
        if kind == "place":
            store = MapStore(_root(args))
            links = [x for x in store.list() if x["from"] == e.id or x["to"] == e.id]
            if links:
                lines = ["", "", "## Переходы"]
                for x in links:
                    if x["from"] == e.id:
                        arrow = "↔" if x["bidi"] else "→"
                        target = x["to"]
                    else:
                        arrow = "↔" if x["bidi"] else "←"
                        target = x["from"]
                    try:
                        tname = reg.get("place", target).name
                    except GmError:
                        tname = target
                    extra = " / ".join(y for y in (x["type"], x["danger"], x["condition"]) if y)
                    lines.append(f"- {arrow} {tname} ({target}) — "
                                 f"{format_duration(x['minutes'])}"
                                 + (f" — {extra}" if extra else ""))
                text += "\n".join(lines)
        return {"command": f"{kind} get", "entity": e, "text": text}
    if kind == "npc" and args.action == "patch":
        e = reg.resolve("npc", args.id)
        body = e.body
        meta = dict(e.meta)
        changed: list[str] = []
        for pair in args.field or []:
            if "=" not in pair:
                raise GmError(f"--field must be KEY=VALUE: {pair!r}")
            key, value = pair.split("=", 1)
            key = key.strip()
            body = replace_section(body, key, value.splitlines() or [""],
                                   base_title=key)
            changed.append(key)
        for pair in args.meta or []:
            if "=" not in pair:
                raise GmError(f"--meta must be KEY=VALUE: {pair!r}")
            key, value = pair.split("=", 1)
            meta[key.strip()] = value.strip()
            changed.append(f"meta:{key.strip()}")
        if not changed:
            raise GmError("patch needs --field and/or --meta")
        meta["updated"] = _now(_root(args))
        e = reg.put("npc", meta, body)
        return {"command": "npc patch", "id": e.id, "fields": changed,
                "path": str(e.path)}
    if kind == "npc" and args.action == "statblock":
        e = reg.resolve("npc", args.id)
        data = _parse_statblock(e.body)
        if data is None:
            raise GmError(f"{e.id}: no fenced '```yaml statblock' block; "
                          f"fill the structured statblock first")
        return {"command": "npc statblock", "id": e.id, "name": e.name,
                "system": data.get("system", ""), "data": data}
    if kind == "npc" and args.action == "known":
        e = reg.resolve("npc", args.id)
        known = str(args.known).lower() in ("true", "yes", "да", "1")
        meta = dict(e.meta)
        meta["name_known"] = known
        meta["updated"] = _now(_root(args))
        e = reg.put("npc", meta, e.body)
        return {"command": "npc known", "id": e.id, "known": known}
    if kind == "npc" and args.action == "sync-names":
        src = Path(args.file).expanduser() if args.file else _root(args) / "PLAYER-BRIEF.md"
        if not src.is_absolute() and not src.exists():
            src = _root(args) / src
        brief = read_text(src)
        brief_norm = _norm(brief)
        true_ids, false_ids, unchanged = [], [], []
        for e in reg.list("npc"):
            # Only the full name counts: aliases mix names with roles
            # ("трактирщица", "кузнец"), and a known role is not a known name.
            known = len(e.name) >= 3 and _norm(e.name) in brief_norm
            if e.meta.get("name_known") is known:
                unchanged.append(e.id)
                continue
            meta = dict(e.meta)
            meta["name_known"] = known
            meta["updated"] = args.at or _now(_root(args))
            reg.put("npc", meta, e.body)
            (true_ids if known else false_ids).append(e.id)
        return {"command": "npc sync-names", "file": str(src),
                "known": true_ids, "hidden": false_ids, "unchanged": unchanged}
    if args.action == "put":
        text = sys.stdin.read() if args.file == "-" else read_text(Path(args.file))
        meta, body = parse_front_matter(text)
        e = reg.put(kind, meta, body)
        return {"command": f"{kind} put", "id": e.id, "path": str(e.path)}
    if args.action == "find":
        hits = reg.find(kind, args.query)
        return {"command": f"{kind} find", "hits": hits}
    if args.action == "list":
        items = reg.list(kind, status=args.status, tag=args.tag,
                         parent=getattr(args, "parent", None))
        if kind == "scene":
            if getattr(args, "loc", None):
                loc = reg.resolve("place", args.loc).id
                items = [e for e in items if str(e.meta.get("loc") or "") == loc]
            items.sort(key=lambda e: (str(e.meta.get("number") or "").zfill(6),
                                      e.name.lower()))
        return {"command": f"{kind} list", "items": items}
    if args.action == "tree":
        return {"command": "place tree", "text": reg.tree()}
    raise GmError(f"unknown action {args.action}")


SCENE_FIELDS = [
    ("Вопрос", ""), ("Место", ""), ("До сцены", ""), ("Кто здесь", ""),
    ("Видно сразу", ""), ("Препятствие", ""), ("Цена", ""), ("Ставки", ""),
    ("Подходы", ""), ("Улика", ""), ("Хендаут", "—"), ("Триггер", ""),
    ("Подсказки", "—"), ("Исходы", ""), ("Личный крючок", ""),
]


def _scene_body(fields: dict) -> str:
    lines = [f"- **{label}:** {fields.get(label) or default or '—'}"
             for label, default in SCENE_FIELDS]
    return "\n".join(lines) + "\n"


def _now(module: Path) -> str:
    try:
        return format_ts(TimeStore(module).now())
    except GmError:
        return ""


PLAN_STATUS = {
    "не начата": "planned", "не начато": "planned", "planned": "planned",
    "в игре": "active", "активна": "active", "active": "active",
    "завершена": "closed", "сыграна": "closed", "закрыта": "closed",
    "closed": "closed",
}


def _parse_plan_scenes(text: str) -> list[dict]:
    """Scene blocks written by templates/plan.md: '### Сцена N — name' + bullets."""
    out: list[dict] = []
    statuses: dict[int, str] = {}
    in_scenes = False
    header: list[str] | None = None
    cur: dict | None = None
    for line in text.splitlines():
        top = re.match(r"^##\s+(.+?)\s*$", line)
        if top:
            in_scenes = top.group(1).strip().lower() == "сцены"
            cur = None
            header = None
            continue
        if not in_scenes:
            continue
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if header is None:
                header = [c.strip().lower() for c in cells]
            elif all(set(c) <= set("-: ") for c in cells):
                continue
            else:
                i_num = 0 if header and header[0] in ("#", "№", "n") else None
                i_st = next((i for i, h in enumerate(header or [])
                             if h.startswith("статус")), None)
                if i_num is not None and i_st is not None and len(cells) > max(i_num, i_st):
                    try:
                        num = int(re.sub(r"\D", "", cells[i_num]))
                    except ValueError:
                        num = None
                    if num:
                        statuses[num] = cells[i_st].strip()
            continue
        m = re.match(r"^###\s+Сцена\s+(\d+)\s*(?:[—–\-:]\s*(.*))?$", line)
        if m:
            num = int(m.group(1))
            cur = {"number": num, "name": (m.group(2) or "").strip(),
                   "fields": {}}
            out.append(cur)
            continue
        if cur is not None:
            b = re.match(r"^\s*[-*]\s*\*\*(.+?):\*\*\s*(.*)$", line)
            if b:
                cur["fields"][b.group(1).strip()] = b.group(2).strip()
    for s in out:
        raw = statuses.get(s["number"], "")
        s["status"] = PLAN_STATUS.get(raw.strip().lower(), "planned")
    return out


def _guess_place(places: dict, text: str) -> str:
    """Primary place of a scene: the earliest mentioned name or alias wins.

    A scene's 'Место' usually starts with the room it happens in and mentions
    neighbours later; longest-name-only matching picked the inn over the ford,
    so position is the tie-break and length only resolves the same position.
    """
    t = text.lower()
    best: dict[int, tuple[int, str]] = {}
    for pid, e in places.items():
        for key in [e.name] + e.aliases:
            k = key.lower().strip()
            if len(k) < 3:
                continue
            idx = t.find(k)
            if idx < 0:
                continue
            current = best.get(idx)
            if current is None or len(k) > current[0]:
                best[idx] = (len(k), pid)
    if not best:
        return ""
    first = best[min(best)]
    return first[1]


def cmd_scene_import(args, module: Path, reg: Registry) -> dict:
    src = Path(args.file).expanduser() if args.file else module / "PLAN.md"
    if not src.is_absolute() and not src.exists():
        src = module / src
    text = read_text(src)
    scenes = _parse_plan_scenes(text)
    if not scenes:
        raise GmError(f"no '### Сцена N — ...' blocks in {src}")
    places = reg.load("place")
    existing = reg.load("scene")
    created, skipped, warnings = [], [], []
    for s in scenes:
        sid = f"scene-{s['number']:03d}"
        if sid in existing and not args.force:
            skipped.append(sid)
            continue
        loc = _guess_place(places, s["fields"].get("Место", ""))
        if not loc:
            warnings.append(f"{sid}: place not matched from 'Место'; set it with "
                            f"'scene put' or --loc id")
        meta = {
            "id": sid, "kind": "scene",
            "name": s["name"] or f"Сцена {s['number']}",
            "number": s["number"], "status": s["status"], "loc": loc,
            "tags": ["scene"], "updated": args.at or _now(module),
        }
        body = _scene_body(s["fields"])
        if not args.dry_run:
            reg.put("scene", meta, body)
        created.append({"id": sid, "loc": loc, "status": s["status"]})
    return {"command": "scene import", "file": str(src), "created": created,
            "skipped": skipped, "warnings": warnings,
            "dry_run": bool(args.dry_run)}



def _scene_number(reg: Registry, wanted: int | None) -> int:
    used: set[int] = set()
    for e in reg.list("scene"):
        raw = e.meta.get("number")
        try:
            used.add(int(raw))
        except (TypeError, ValueError):
            m = re.search(r"(\d+)$", e.id)
            if m:
                used.add(int(m.group(1)))
    if wanted:
        return wanted
    n = max(used) + 1 if used else 1
    return n


def cmd_scene(args, module: Path) -> dict:
    reg = Registry(module)
    if args.action == "import":
        return cmd_scene_import(args, module, reg)
    if args.action == "new":
        num = _scene_number(reg, args.number)
        existing = reg.load("scene")
        while f"scene-{num:03d}" in existing:
            num += 1
        sid = f"scene-{num:03d}"
        loc = ""
        loc_name = ""
        if args.loc:
            place = reg.resolve("place", args.loc)
            loc, loc_name = place.id, place.name
        clocks = [c.strip() for c in (args.clocks or "").split(",") if c.strip()]
        meta = {
            "id": sid,
            "kind": "scene",
            "name": args.name or f"Сцена {num}",
            "number": num,
            "status": args.status,
            "loc": loc,
            "tags": ["scene"],
            "updated": args.at or _now(module),
        }
        if clocks:
            meta["clocks"] = clocks
        fields = {"Вопрос": args.question or "",
                  "Место": f"{loc_name} ({loc})" if loc else ""}
        for pair in args.field or []:
            if "=" not in pair:
                raise GmError(f"--field must be KEY=VALUE: {pair!r}")
            key, value = pair.split("=", 1)
            fields[key.strip()] = value.strip()
        body = _scene_body(fields)
        known = {k for k, _ in SCENE_FIELDS}
        extra = [(k, v) for k, v in fields.items() if k not in known and v]
        if extra:
            body += "\n".join(f"- **{k}:** {v}" for k, v in extra) + "\n"
        if args.body:
            raw = sys.stdin.read() if args.body == "-" else read_text(Path(args.body))
            bmeta, body = parse_front_matter(raw)
            meta.update({k: v for k, v in bmeta.items()
                         if k not in ("id", "kind", "number")})
        e = reg.put("scene", meta, body)
        return {"command": "scene new", "id": e.id, "path": str(e.path),
                "number": num, "loc": loc, "body": body}
    if args.action in ("close", "open"):
        e = _resolve_scene_ent(reg, args.id)
        meta = dict(e.meta)
        meta["status"] = "closed" if args.action == "close" else "active"
        meta["updated"] = args.at or _now(module)
        e = reg.put("scene", meta, e.body)
        return {"command": f"scene {args.action}", "id": e.id,
                "status": str(e.meta.get("status")), "path": str(e.path)}
    raise GmError(f"unknown scene action {args.action}")


CLOCK_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _slug(text: str) -> str:
    out = []
    for ch in text.lower():
        if ch in CLOCK_TRANSLIT:
            out.append(CLOCK_TRANSLIT[ch])
        elif ch.isalnum() and ch.isascii():
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    return slug or "clock"


def _clock_body(max_n: int, steps: list[list[str]] | None = None) -> str:
    lines = ["## Когда заполнен", "—", "", "## Шаги", "",
             "| Шаг | Событие шага | Триггер | Источник |", "|---|---|---|---|"]
    by_num = {str(r[0]).strip(): r for r in steps or []}
    for i in range(1, max_n + 1):
        row = by_num.get(str(i), [])
        cells = [(row[j] if j < len(row) else "") or "—" for j in range(4)]
        cells[0] = str(i)
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _clock_log_path(module: Path) -> Path:
    return module / "state" / "CLOCK-LOG.md" if (module / "state").is_dir() \
        else module / "CLOCK-LOG.md"


def _clock_log(module: Path, at: str, cid: str, old: int, new: int,
               reason: str) -> None:
    tail = f" ({reason})" if reason else ""
    append_line(_clock_log_path(module), f"- {at} — {cid}: {old} → {new}{tail}",
                "CLOCK-LOG")


def _clock_ratio(cell: str) -> tuple[int, int] | None:
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)", cell or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def cmd_clock(args, module: Path) -> dict:
    reg = Registry(module)
    if args.action == "new":
        max_n = args.max
        if max_n <= 0:
            raise GmError("--max must be positive")
        name = args.name
        cid = args.id or f"clock-{_slug(name)}"
        if args.id and not args.id.startswith("clock-"):
            raise GmError("clock id must start with 'clock-'")
        value = args.value
        if value < 0 or value > max_n:
            raise GmError(f"--value {value} outside 0..{max_n}")
        body = _clock_body(max_n)
        if args.body:
            raw = sys.stdin.read() if args.body == "-" else read_text(Path(args.body))
            bmeta, body = parse_front_matter(raw)
            bmeta.pop("id", None)
            bmeta.pop("kind", None)
        else:
            bmeta = {}
        meta = {
            "id": cid, "kind": "clock", "name": name,
            "value": value, "max": max_n,
            "status": "done" if value >= max_n else "active",
            "updated": args.at or _now(module),
            "last_tick": "—",
            **bmeta,
        }
        e = reg.put("clock", meta, body)
        return {"command": "clock new", "id": e.id, "path": str(e.path),
                "value": value, "max": max_n}
    if args.action in ("step", "set"):
        e = reg.resolve("clock", args.id)
        try:
            old = int(e.meta.get("value", 0))
            maximum = int(e.meta.get("max"))
        except (TypeError, ValueError):
            raise GmError(f"{e.id}: bad 'value'/'max' in front matter") from None
        if args.action == "step":
            new = old + (args.by or 1)
        else:
            new = args.value
        if new < 0 or new > maximum:
            raise GmError(f"{e.id}: {new} outside 0..{maximum}")
        at = args.at or _now(module)
        meta = dict(e.meta)
        meta["value"] = new
        meta["status"] = "done" if new >= maximum else "active"
        meta["updated"] = at
        meta["last_tick"] = f"{at}"
        if args.reason:
            meta["last_tick"] += f" — {args.reason}"
        e = reg.put("clock", meta, e.body)
        _clock_log(module, at, e.id, old, new, args.reason)
        return {"command": f"clock {args.action}", "id": e.id, "old": old,
                "value": new, "max": maximum, "at": at,
                "reason": args.reason or ""}
    if args.action == "import":
        state_path = Path(args.state).expanduser() if args.state else module / "STATE.md"
        plan_path = Path(args.plan).expanduser() if args.plan else module / "PLAN.md"
        if not state_path.is_absolute() and not state_path.exists():
            state_path = module / state_path
        if not plan_path.is_absolute() and not plan_path.exists():
            plan_path = module / plan_path
        state_text = read_text(state_path)
        plan_text = read_text(plan_path) if plan_path.exists() else ""
        table = find_table(state_text, "Часы", ("часы",))
        if not table:
            raise GmError(f"no '## Часы' table in {state_path}")
        heads = [h.strip().lower() for h in table["header"]]

        def idx(*names):
            for name in names:
                for i, h in enumerate(heads):
                    if h == name or h.startswith(name):
                        return i
            return None

        i_name = idx("часы", "название")
        i_val = idx("значение", "сейчас")
        i_max = idx("максимум")
        i_tick = idx("последний", "тик")
        plan_steps: list[dict] = []
        st = find_table(plan_text, "Триггеры часов", ("часы", "шаг"))
        if st:
            sh = [h.strip().lower() for h in st["header"]]

            def pcol(*names):
                for name in names:
                    for i, h in enumerate(sh):
                        if h == name or h.startswith(name):
                            return i
                return None

            s_name, s_step = pcol("часы"), pcol("шаг")
            s_event, s_trig = pcol("событие"), pcol("триггер")
            s_src = pcol("источник")

            def pcell(r, i):
                return r[i].strip() if i is not None and i < len(r) else ""

            for r in st["rows"]:
                cname = pcell(r, s_name)
                if not cname:
                    continue
                plan_steps.append({
                    "name": cname.strip("* ").lower(),
                    "step": pcell(r, s_step),
                    "event": pcell(r, s_event),
                    "trigger": pcell(r, s_trig),
                    "source": pcell(r, s_src),
                })
        created, skipped, warnings = [], [], []
        for row in table["rows"]:
            name = row[i_name].strip() if i_name is not None and i_name < len(row) else ""
            if not name:
                continue
            name = name.strip("* ")
            cid = f"clock-{_slug(name)}"
            if cid in reg.load("clock") and not args.force:
                skipped.append(cid)
                continue
            ratio = _clock_ratio(row[i_val]) if i_val is not None and i_val < len(row) else None
            if ratio:
                value, maximum = ratio
            else:
                try:
                    value = int(row[i_val])
                except (TypeError, ValueError, IndexError):
                    value = 0
                try:
                    maximum = int(row[i_max])
                except (TypeError, ValueError, IndexError):
                    maximum = 0
            mine = [[p["step"], p["event"], p["trigger"], p["source"]]
                    for p in plan_steps if p["name"] == name.lower()]
            try:
                maximum = max(maximum, max(int(p["step"]) for p in mine))
            except (ValueError, TypeError):
                pass
            if maximum <= 0:
                maximum = max(value, 1)
                warnings.append(f"{cid}: max not found; set to {maximum}")
            body = _clock_body(maximum, mine)
            tick = ""
            if i_tick is not None and i_tick < len(row):
                tick = row[i_tick].strip()
            meta = {
                "id": cid, "kind": "clock", "name": name,
                "value": min(max(value, 0), maximum), "max": maximum,
                "status": "done" if value >= maximum else "active",
                "updated": args.at or _now(module),
                "last_tick": tick or "—",
            }
            if not args.dry_run:
                reg.put("clock", meta, body)
            created.append({"id": cid, "name": name,
                            "value": meta["value"], "max": maximum})
        return {"command": "clock import", "created": created,
                "skipped": skipped, "warnings": warnings,
                "dry_run": bool(args.dry_run), "state": str(state_path)}
    raise GmError(f"unknown clock action {args.action}")


def cmd_index(args, module: Path) -> dict:
    reg = Registry(module)
    npcs = reg.list("npc")
    places = reg.list("place")
    title = module.name if module.name != "module" else module.parent.name
    lines = [f"# INDEX — {title}", "", f"## НПЦ ({len(npcs)})"]
    for e in npcs:
        bits = [str(e.meta.get("status") or "")] if e.meta.get("status") else []
        if e.meta.get("home"):
            bits.append(f"home {e.meta['home']}")
        if getattr(args, "paths", False):
            bits.append(str(e.path.relative_to(module)).replace("\\", "/"))
        lines.append(f"- {e.name} ({e.id})" + (f" — {'; '.join(bits)}" if bits else ""))
    lines += ["", f"## Места ({len(places)})"]
    for e in places:
        bits = [str(e.meta.get("type") or "?")]
        if e.meta.get("parent"):
            bits.append(f"parent {e.meta['parent']}")
        if getattr(args, "paths", False):
            bits.append(str(e.path.relative_to(module)).replace("\\", "/"))
        lines.append(f"- {e.name} ({e.id}) — {'; '.join(bits)}")
    scenes = reg.list("scene")
    if scenes:
        lines += ["", f"## Сцены ({len(scenes)})"]
        for e in scenes:
            bits = [str(e.meta.get("status") or "?")]
            if e.meta.get("number"):
                bits.insert(0, f"#{e.meta['number']}")
            if e.meta.get("loc"):
                bits.append(str(e.meta["loc"]))
            if getattr(args, "paths", False):
                bits.append(str(e.path.relative_to(module)).replace("\\", "/"))
            lines.append(f"- {e.name} ({e.id}) — {'; '.join(bits)}")
    clocks = reg.list("clock")
    if clocks:
        lines += ["", f"## Часы ({len(clocks)})"]
        for e in clocks:
            bits = [f"{e.meta.get('value', 0)}/{e.meta.get('max', '?')}"]
            if e.meta.get("status"):
                bits.append(str(e.meta["status"]))
            if getattr(args, "paths", False):
                bits.append(str(e.path.relative_to(module)).replace("\\", "/"))
            lines.append(f"- {e.name} ({e.id}) — {'; '.join(bits)}")
    return {"command": "index", "text": "\n".join(lines),
            "npcs": len(npcs), "places": len(places),
            "scenes": len(scenes), "clocks": len(clocks)}


def cmd_time(args, module: Path) -> dict:
    store = TimeStore(module)
    if args.action == "get":
        now = store.now()
        return {"command": "time get", "now": format_ts(now), "data": store.load()}
    if args.action == "init":
        data = store.init(args.day, args.hour, args.minute, args.reason)
        return {"command": "time init", "data": data}
    if args.action == "set":
        data = store.set(args.day, args.hour, args.minute, args.force, args.reason)
        return {"command": "time set", "data": data}
    if args.action == "advance":
        data = store.advance(args.hours, args.minutes, args.reason,
                             event=getattr(args, "event", "advance"))
        return {"command": "time advance", "data": data}
    if args.action == "history":
        return {"command": "time history", "rows": store.history(args.limit)}
    if args.action == "verify":
        return {"command": "time verify", **store.verify()}
    raise GmError(f"unknown action {args.action}")


def cmd_where(args, module: Path) -> dict:
    store = WhereStore(module)
    reg = store.registry
    if args.action == "get":
        rows = store.get(args.npc, args.place, getattr(args, "with_children", False))
        out = []
        for r in rows:
            try:
                npc_name = reg.get("npc", r["npc"]).name
            except GmError:
                npc_name = r["npc"]
            try:
                place_name = reg.get("place", r["place"]).name
            except GmError:
                place_name = r["place"]
            out.append({"npc": r["npc"], "npc_name": npc_name,
                        "place": r["place"], "place_name": place_name,
                        "since": r.get("since", ""), "status": r.get("status", "")})
        return {"command": "where get", "rows": out}
    if args.action == "move":
        rec = store.move(args.npc, args.to, at=args.at, reason=args.reason,
                         force=args.force, status=args.status)
        try:
            place_name = reg.get("place", args.to).name
        except GmError:
            place_name = args.to
        return {"command": "where move", "npc": args.npc, "record": rec,
                "place_name": place_name}
    if args.action == "status":
        rec = store.set_status(args.npc, args.text)
        return {"command": "where status", "npc": args.npc, "record": rec}
    if args.action == "seed":
        lines = [ln.strip().lstrip("\ufeff") for ln in read_text(Path(args.file)).splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        rows = []
        for line in lines:
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2:
                raise GmError(f"seed row must be 'npc-id|loc-id[|status]': {line!r}")
            rows.append({"id": parts[0], "place": parts[1],
                         "status": parts[2] if len(parts) > 2 else ""})
        data = store.seed(rows, at=args.at, reason=args.reason or "start")
        return {"command": "where seed", "count": len(data), "rows": list(data.values())}
    if args.action == "fix":
        rec = store.fix(args.npc, args.to, at=args.at, reason=args.reason,
                        status=args.status)
        return {"command": "where fix", "npc": args.npc, "record": rec}
    if args.action == "void":
        store.void(args.npc, args.at, args.reason)
        return {"command": "where void", "npc": args.npc, "at": args.at}
    if args.action == "verify":
        return {"command": "where verify", **store.verify()}
    if args.action == "history":
        return {"command": "where history", "npc": args.npc,
                "rows": store.history(args.npc, args.limit)}
    raise GmError(f"unknown action {args.action}")


def _place_names(reg: Registry, ids) -> dict[str, str]:
    out = {}
    for pid in ids:
        try:
            out[pid] = reg.get("place", pid).name
        except GmError:
            out[pid] = pid
    return out


def cmd_link(args, module: Path) -> dict:
    reg = Registry(module)
    store = MapStore(module)
    if args.action == "list":
        edges = store.list(args.from_, args.to)
        ids = {e["from"] for e in edges} | {e["to"] for e in edges}
        return {"command": "link list", "edges": edges, "names": _place_names(reg, ids)}
    if args.action == "add":
        reg.get("place", args.from_)
        reg.get("place", args.to)
        if args.time:
            minutes = parse_duration(args.time)
        elif args.minutes:
            minutes = args.minutes
        else:
            raise GmError("link add needs --time (e.g. '2ч 30м') or --minutes")
        edges = store.add(args.from_, args.to, minutes, args.type,
                          args.danger, args.condition, not args.one_way)
        return {"command": "link add", "from": args.from_, "to": args.to,
                "minutes": minutes, "count": len(edges),
                "names": _place_names(reg, {args.from_, args.to})}
    if args.action == "remove":
        n = store.remove(args.from_, args.to, args.type)
        return {"command": "link remove", "removed": n}
    raise GmError(f"unknown action {args.action}")


def cmd_route(args, module: Path) -> dict:
    reg = Registry(module)
    store = MapStore(module)
    if args.npc:
        rows = WhereStore(module).get(npc=args.npc)
        if not rows:
            raise GmError(f"no location for {args.npc}")
        start = rows[0]["place"]
    elif args.from_:
        start = args.from_
    else:
        raise GmError("route needs --from or --npc")
    reg.get("place", start)
    reg.get("place", args.to)
    route = store.route(start, args.to)
    if route is None:
        raise GmError(f"no route from {start} to {args.to}")
    names = {}
    for pid in route["path"]:
        try:
            names[pid] = reg.get("place", pid).name
        except GmError:
            names[pid] = pid
    out = {"command": "route", "route": route, "names": names}
    if args.at:
        out["arrival"] = format_ts(parse_ts(args.at) + route["minutes"])
    return out


def render(obj: dict, as_json: bool) -> str:
    if as_json:
        return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    cmd = obj["command"]
    if cmd == "npc patch":
        return f"npc patch: {obj['id']} — {', '.join(obj['fields'])} → {obj['path']}"
    if cmd == "npc statblock":
        out = [f"# {obj['name']} ({obj['id']}) — {obj.get('system') or 'system?'}"]
        for key, value in obj["data"].items():
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            out.append(f"{key}: {value}")
        return "\n".join(out)
    if cmd == "npc known":
        state = "можно" if obj["known"] else "нельзя (роль/описание)"
        return f"npc known: {obj['id']} → {state}"
    if cmd == "npc sync-names":
        out = [f"npc sync-names: {obj['file']}"]
        if obj["known"]:
            out.append("имена открыты: " + ", ".join(obj["known"]))
        if obj["hidden"]:
            out.append("имена скрыты: " + ", ".join(obj["hidden"]))
        if not obj["known"] and not obj["hidden"]:
            out.append("без изменений")
        return "\n".join(out)
    if cmd.endswith(" put"):
        return f"{cmd}: {obj['id']} → {obj['path']}"
    if "text" in obj:
        return obj["text"]
    if cmd.endswith(" find"):
        if not obj["hits"]:
            return "no matches"
        return "\n".join(f"- {e.name} ({e.id})" for e in obj["hits"])
    if cmd in ("npc list", "place list", "scene list", "clock list"):
        if not obj["items"]:
            return "no entries"
        out = []
        for e in obj["items"]:
            if cmd == "clock list":
                extra = f"{e.meta.get('value', 0)}/{e.meta.get('max', '?')}"
                if e.meta.get("status"):
                    extra += f"; {e.meta['status']}"
            elif cmd == "scene list":
                bits = []
                if e.meta.get("number"):
                    bits.append(f"#{e.meta['number']}")
                if e.meta.get("status"):
                    bits.append(str(e.meta["status"]))
                if e.meta.get("loc"):
                    bits.append(str(e.meta["loc"]))
                extra = "; ".join(bits)
            else:
                extra = e.meta.get("status") or e.meta.get("type") or ""
                parent = e.meta.get("parent")
                if parent:
                    extra = f"{extra}; parent {parent}"
            out.append(f"- {e.name} ({e.id}) — {extra}".rstrip(" —"))
        return "\n".join(out)
    if cmd == "scene new":
        loc = f" — {obj['loc']}" if obj.get("loc") else " — без места"
        return f"scene new: {obj['id']} (#{obj['number']}){loc} → {obj['path']}"
    if cmd in ("scene close", "scene open"):
        return f"{cmd}: {obj['id']} → {obj['status']}"
    if cmd == "scene import":
        head = "dry-run" if obj.get("dry_run") else "created"
        out = [f"scene import: {obj['file']} — {head} {len(obj['created'])}"]
        for s in obj["created"]:
            out.append(f"- {s['id']} ({s['status']})"
                       + (f" — {s['loc']}" if s.get("loc") else " — no loc"))
        if obj["skipped"]:
            out.append("skipped (exists): " + ", ".join(obj["skipped"]))
        for w in obj["warnings"]:
            out.append("! " + w)
        return "\n".join(out)
    if cmd == "place tree":
        return obj["text"] or "(no places)"
    if cmd.startswith("time "):
        if cmd == "time get":
            return obj["now"]
        if cmd == "time history":
            return "\n".join(obj["rows"]) if obj["rows"] else "no time records"
        if cmd == "time verify":
            if obj["ok"]:
                return f"OK: time, segments {obj.get('segments', 0)}"
            return "\n".join(["FAIL:"] + [f"- {e}" for e in obj["errors"]])
        d = obj["data"]
        return f"d{d['day']} {int(d['hour']):02d}:{int(d.get('minute', 0)):02d}"
    if cmd == "where get":
        if not obj["rows"]:
            return "nobody here"
        return "\n".join(
            f"- {r['npc_name']} ({r['npc']}) → {r['place_name']} ({r['place']})"
            f" — с {r['since']}" + (f" — {r['status']}" if r["status"] else "")
            for r in obj["rows"])
    if cmd == "where move":
        r = obj["record"]
        msg = f"{obj['npc']} → {obj.get('place_name', r['place'])} ({r['place']}) с {r['since']}"
        if r.get("travel_minutes"):
            msg += f" — маршрут {format_duration(r['travel_minutes'])}"
        if r.get("warnings"):
            msg += "\n! " + "; ".join(r["warnings"])
        return msg
    if cmd == "where status":
        r = obj["record"]
        return f"{obj['npc']}: {r.get('status', '')} (место не менялось)"
    if cmd == "where seed":
        return f"seeded: {obj['count']} rows"
    if cmd == "where fix":
        r = obj["record"]
        return f"fix: {obj['npc']} → {r['place']} с {r['since']} (без физического перемещения)"
    if cmd == "where void":
        return f"void: {obj['npc']} @ {obj['at']}"
    if cmd == "where verify":
        lines = []
        lines.append(f"OK: where, moves {obj.get('moves', 0)}" if obj["ok"]
                     else "FAIL:")
        if not obj["ok"]:
            lines += [f"- {e}" for e in obj["errors"]]
        lines += [f"WARN: {w}" for w in obj.get("warnings", [])]
        return "\n".join(lines)
    if cmd == "where history":
        if not obj["rows"]:
            return "no moves"
        return "\n".join(obj["rows"])
    if cmd == "link list":
        if not obj["edges"]:
            return "no transitions"
        out = []
        for e in obj["edges"]:
            a = obj["names"].get(e["from"], e["from"])
            b = obj["names"].get(e["to"], e["to"])
            extra = " / ".join(x for x in (e["type"], e["danger"], e["condition"]) if x)
            mode = "↔" if e["bidi"] else "→"
            out.append(f"- {a} {mode} {b} — {format_duration(e['minutes'])}"
                       + (f" — {extra}" if extra else ""))
        return "\n".join(out)
    if cmd == "link add":
        a = obj["names"].get(obj["from"], obj["from"])
        b = obj["names"].get(obj["to"], obj["to"])
        return f"link: {a} → {b} — {format_duration(obj['minutes'])}"
    if cmd == "link remove":
        return f"removed: {obj['removed']}"
    if cmd == "route":
        r = obj["route"]
        names = obj["names"]
        path = " → ".join(names.get(p, p) for p in r["path"])
        out = [f"{path}: {format_duration(r['minutes'])}"]
        for e in r["edges"]:
            a = names.get(e["from"], e["from"])
            b = names.get(e["to"], e["to"])
            extra = " / ".join(x for x in (e["type"], e["condition"]) if x)
            out.append(f"  {a} → {b} — {format_duration(e['minutes'])}"
                       + (f" — {extra}" if extra else ""))
        if r.get("danger"):
            out.append("опасность: " + ", ".join(r["danger"]))
        if obj.get("arrival"):
            out.append("прибытие: " + obj["arrival"])
        return "\n".join(out)
    if cmd == "clock new":
        return f"clock new: {obj['id']} — {obj['value']}/{obj['max']} → {obj['path']}"
    if cmd in ("clock step", "clock set"):
        return (f"{cmd}: {obj['id']} {obj['old']} → {obj['value']}/{obj['max']}"
                + (f" ({obj['reason']})" if obj.get("reason") else ""))
    if cmd == "clock import":
        head = "dry-run" if obj.get("dry_run") else "created"
        out = [f"clock import: {head} {len(obj['created'])}"]
        for c in obj["created"]:
            out.append(f"- {c['id']} ({c['name']}) — {c['value']}/{c['max']}")
        if obj["skipped"]:
            out.append("skipped (exists): " + ", ".join(obj["skipped"]))
        out += [f"! {w}" for w in obj["warnings"]]
        return "\n".join(out)
    if cmd == "validate":
        head = "OK" if obj["ok"] else "FAILED"
        out = [f"{head}: {obj.get('info', {})}"]
        out += [f"ERROR: {e}" for e in obj["errors"]]
        out += [f"WARN: {w}" for w in obj["warnings"]]
        return "\n".join(out)
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="registry.py",
                                description="NPC/place registries, time, and who-is-where.")
    p.add_argument("--module", required=True, help="path to the module directory")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="group", required=True)

    for kind in ("npc", "place"):
        g = sub.add_parser(kind, help=f"{kind} registry")
        a = g.add_subparsers(dest="action", required=True)
        g_get = a.add_parser("get", help="show one entity")
        g_get.add_argument("id")
        g_get.add_argument("--full", action="store_true", help="whole body")
        g_get.add_argument("--sections", help="comma-separated section substrings")
        g_put = a.add_parser("put", help="create or replace from a Markdown file")
        g_put.add_argument("file", help="path to .md, or - for stdin")
        g_find = a.add_parser("find", help="search id, name and aliases")
        g_find.add_argument("query")
        g_list = a.add_parser("list", help="list entries")
        g_list.add_argument("--status")
        g_list.add_argument("--tag")
        if kind == "place":
            g_list.add_argument("--parent")
            a.add_parser("tree", help="print the place hierarchy")
        else:
            g_patch = a.add_parser("patch", help="replace one body section or meta field")
            g_patch.add_argument("id")
            g_patch.add_argument("--field", action="append", metavar="SECTION=VALUE",
                                 help="replace a '## SECTION' body; missing section is appended")
            g_patch.add_argument("--meta", action="append", metavar="KEY=VALUE",
                                 help="set a front-matter field (status, role, home, ...)")
            g_known = a.add_parser("known", help="may the name be used in player-facing prose")
            g_known.add_argument("id")
            g_known.add_argument("--set", dest="known", required=True,
                                 choices=("true", "false"))
            g_sb = a.add_parser("statblock", help="print the structured statblock as JSON")
            g_sb.add_argument("id")
            g_sync = a.add_parser("sync-names",
                                  help="seed name_known from PLAYER-BRIEF.md")
            g_sync.add_argument("--from", dest="file",
                                help="PLAYER-BRIEF path (default: module/PLAYER-BRIEF.md)")
            g_sync.add_argument("--at", help="timestamp 'dN HH:MM'")

    g = sub.add_parser("scene", help="scene registry")
    a = g.add_subparsers(dest="action", required=True)
    g_get = a.add_parser("get", help="show one scene record")
    g_get.add_argument("id")
    g_get.add_argument("--full", action="store_true", help="whole body")
    g_get.add_argument("--sections", help="comma-separated section substrings")
    g_put = a.add_parser("put", help="create or replace from a Markdown file")
    g_put.add_argument("file", help="path to .md, or - for stdin")
    g_find = a.add_parser("find", help="search id, name and aliases")
    g_find.add_argument("query")
    g_list = a.add_parser("list", help="list scenes")
    g_list.add_argument("--status")
    g_list.add_argument("--tag")
    g_list.add_argument("--loc", help="filter by place id/name")
    g_new = a.add_parser("new", help="create a scene skeleton in the registry")
    g_new.add_argument("--name")
    g_new.add_argument("--loc", help="place id/name")
    g_new.add_argument("--number", type=int)
    g_new.add_argument("--question")
    g_new.add_argument("--field", action="append", metavar="KEY=VALUE",
                       help="fill one card field, e.g. --field 'Улика=письмо'")
    g_new.add_argument("--clocks", help="comma-separated clock-<id> list")
    g_new.add_argument("--status", default="planned",
                       choices=("planned", "active", "closed"))
    g_new.add_argument("--at", help="timestamp 'd12 18:00'; default module time")
    g_new.add_argument("--body", help="use this Markdown file as the body ('-' for stdin)")
    g_imp = a.add_parser("import", help="one-time import of scenes from PLAN.md")
    g_imp.add_argument("--from", dest="file",
                       help="PLAN.md path (default: module/PLAN.md)")
    g_imp.add_argument("--force", action="store_true",
                       help="overwrite scene ids that already exist")
    g_imp.add_argument("--dry-run", action="store_true",
                       help="report matches without writing")
    g_imp.add_argument("--at", help="timestamp 'd12 18:00'; default module time")
    for action in ("close", "open"):
        g_x = a.add_parser(action, help=f"mark a scene {action}d")
        g_x.add_argument("id")
        g_x.add_argument("--at", help="timestamp 'd12 18:00'; default module time")

    c = sub.add_parser("clock", help="clocks / pressure tracks")
    ca = c.add_subparsers(dest="action", required=True)
    g_get = ca.add_parser("get", help="show one clock")
    g_get.add_argument("id")
    g_get.add_argument("--full", action="store_true", help="whole body")
    g_get.add_argument("--sections", help="comma-separated section substrings")
    g_put = ca.add_parser("put", help="create or replace from a Markdown file")
    g_put.add_argument("file", help="path to .md, or - for stdin")
    g_find = ca.add_parser("find", help="search id, name and aliases")
    g_find.add_argument("query")
    g_list = ca.add_parser("list", help="list clocks")
    g_list.add_argument("--status")
    g_list.add_argument("--tag")
    g_new = ca.add_parser("new", help="create a clock")
    g_new.add_argument("--name", required=True)
    g_new.add_argument("--max", type=int, required=True)
    g_new.add_argument("--value", type=int, default=0)
    g_new.add_argument("--id", help="clock-<slug>; default from the name")
    g_new.add_argument("--body", help="use this Markdown file as the body ('-' for stdin)")
    g_new.add_argument("--at", help="timestamp 'd12 18:00'; default module time")
    for action in ("step", "set"):
        g_x = ca.add_parser(action, help=f"change the clock value ({action})")
        g_x.add_argument("id")
        g_x.add_argument("--by", type=int, default=1) if action == "step" else None
        if action == "set":
            g_x.add_argument("--value", type=int, required=True)
        g_x.add_argument("--reason", default="")
        g_x.add_argument("--at", help="timestamp 'd12 18:00'; default module time")
    g_imp = ca.add_parser("import", help="one-time import from STATE and PLAN")
    g_imp.add_argument("--state", help="STATE.md path (default: module/STATE.md)")
    g_imp.add_argument("--plan", help="PLAN.md path (default: module/PLAN.md)")
    g_imp.add_argument("--force", action="store_true")
    g_imp.add_argument("--dry-run", action="store_true")
    g_imp.add_argument("--at", help="timestamp 'd12 18:00'; default module time")

    t = sub.add_parser("time", help="day/hour state")
    ta = t.add_subparsers(dest="action", required=True)
    ta.add_parser("get")
    for name in ("init", "set"):
        s = ta.add_parser(name)
        s.add_argument("--day", type=int, required=True)
        s.add_argument("--hour", type=int, required=True)
        s.add_argument("--minute", type=int, default=0)
        s.add_argument("--reason", default="")
        if name == "set":
            s.add_argument("--force", action="store_true")
    s = ta.add_parser("advance")
    s.add_argument("--hours", type=int, default=0)
    s.add_argument("--minutes", type=int, default=0)
    s.add_argument("--reason", default="")
    s.add_argument("--event", default="advance",
                   help="rest/travel/combat/captivity/repair/social/wait/scene")
    s = ta.add_parser("history")
    s.add_argument("--limit", type=int, default=20)
    ta.add_parser("verify")

    w = sub.add_parser("where", help="current NPC locations")
    wa = w.add_subparsers(dest="action", required=True)
    g = wa.add_parser("get")
    g.add_argument("--npc")
    g.add_argument("--place")
    g.add_argument("--with-children", action="store_true")
    g = wa.add_parser("seed", help="seed WHERE and MOVES from 'npc|loc|status' rows")
    g.add_argument("--file", required=True)
    g.add_argument("--at", help="timestamp 'd1 08:00'; default module time")
    g.add_argument("--reason", default="start")
    g = wa.add_parser("move")
    g.add_argument("--npc", required=True)
    g.add_argument("--to", required=True)
    g.add_argument("--at", help="timestamp 'd12 18:00'; default now")
    g.add_argument("--reason", default="")
    g.add_argument("--status", help="new status text; omit to keep the old one")
    g.add_argument("--force", action="store_true")
    g = wa.add_parser("status", help="change only the status column")
    g.add_argument("--npc", required=True)
    g.add_argument("--text", required=True)
    g = wa.add_parser("fix", help="correct current row without a physical move")
    g.add_argument("--npc", required=True)
    g.add_argument("--to", required=True)
    g.add_argument("--at", help="timestamp 'd12 18:00'; default now")
    g.add_argument("--reason", default="")
    g.add_argument("--status")
    g = wa.add_parser("void", help="mark a MOVES entry as void")
    g.add_argument("--npc", required=True)
    g.add_argument("--at", required=True)
    g.add_argument("--reason", default="")
    wa.add_parser("verify", help="check WHERE against MOVES")
    g = wa.add_parser("history")
    g.add_argument("--npc", required=True)
    g.add_argument("--limit", type=int, default=10)

    l = sub.add_parser("link", help="transitions between places")
    la = l.add_subparsers(dest="action", required=True)
    g = la.add_parser("add")
    g.add_argument("--from", dest="from_", required=True)
    g.add_argument("--to", required=True)
    g.add_argument("--minutes", type=int)
    g.add_argument("--time", help="duration: 5м, 2ч 30м, 3д")
    g.add_argument("--type", default="")
    g.add_argument("--danger", default="")
    g.add_argument("--condition", default="")
    g.add_argument("--one-way", action="store_true")
    g = la.add_parser("list")
    g.add_argument("--from", dest="from_")
    g.add_argument("--to")
    g = la.add_parser("remove")
    g.add_argument("--from", dest="from_", required=True)
    g.add_argument("--to", required=True)
    g.add_argument("--type")

    idx = sub.add_parser("index", help="compact list of all NPCs and places")
    idx.add_argument("--paths", action="store_true", help="include file paths")

    r = sub.add_parser("route", help="shortest transition path")
    r.add_argument("--from", dest="from_")
    r.add_argument("--to", required=True)
    r.add_argument("--npc", help="start from this NPC's current place")
    r.add_argument("--at", help="departure timestamp 'd12 18:00'")

    sub.add_parser("validate", help="check registries, time, where and map")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    module = _root(args)
    try:
        if args.group in ("npc", "place", "scene"):
            if args.group == "scene" and args.action in ("new", "close", "open", "import"):
                obj = cmd_scene(args, module)
            else:
                obj = cmd_entity(args, args.group)
        elif args.group == "time":
            obj = cmd_time(args, module)
        elif args.group == "where":
            obj = cmd_where(args, module)
        elif args.group == "clock":
            if args.action in ("new", "step", "set", "import"):
                obj = cmd_clock(args, module)
            else:
                obj = cmd_entity(args, "clock")
        elif args.group == "link":
            obj = cmd_link(args, module)
        elif args.group == "index":
            obj = cmd_index(args, module)
        elif args.group == "route":
            obj = cmd_route(args, module)
        elif args.group == "validate":
            obj = validate(module)
        else:
            raise GmError(f"unknown group {args.group}")
    except GmError as e:
        print(f"registry: {e}", file=sys.stderr)
        return 1
    print(render(obj, args.json))
    if args.group == "validate" and not obj["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
