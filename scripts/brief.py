#!/usr/bin/env python3
"""
brief.py — task-level context briefs for a campaign module.

The GM agent should ask for what it needs, not read whole files. This script
reads the existing Markdown tables and returns a compact answer:

    python scripts/brief.py --module <path> where --loc "Скит"
    python scripts/brief.py --module <path> npc "Дагна"
    python scripts/brief.py --module <path> know "Дагна"
    python scripts/brief.py --module <path> scene --loc "Скит"
    python scripts/brief.py --module <path> clue --loc "штрек"
    python scripts/brief.py --module <path> transcript tail 50
    python scripts/brief.py --module <path> transcript grep "обещал"
    python scripts/brief.py --module <path> validate

Design rules:
  * Markdown stays canonical. The script is read-only.
  * Unknown shape is an error, not a silent empty answer.
  * Output is compact by default; --json gives the full structure.
  * No third-party dependencies.

Exit codes: 0 ok, 1 hard error, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

# `gmdata.py` lives next to this file; keep imports working when brief.py is
# loaded by path (tests) as well as when it is run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent))

# ── module resolution ───────────────────────────────────────────────────────

STATE_NAMES = ("STATE.md", "state.md")
PLAN_NAMES = ("PLAN.md", "SESSION-PLAN.md")
CHRONICLE_NAMES = ("CHRONICLE.md", "SESSION-LOG.md")


def _roots() -> list[Path]:
    roots: list[Path] = []
    env = os.environ.get("GM_CAMPAIGN_ROOT", "").strip()
    if env:
        roots.append(Path(env).expanduser() / "campaigns")
    roots.extend([Path.cwd(), Path.cwd() / "campaigns"])
    return roots


def _is_module(p: Path) -> bool:
    return any((p / n).exists() for n in STATE_NAMES) or (p / "TRANSCRIPT.md").exists()


def resolve_module(module_arg: str | None, campaign_arg: str | None) -> Path:
    if module_arg:
        p = Path(module_arg).expanduser()
        if p.is_dir() and _is_module(p):
            return p.resolve()
        if campaign_arg:
            for root in _roots():
                q = root / campaign_arg / module_arg
                if q.is_dir():
                    return q.resolve()
        if p.is_dir():
            return p.resolve()
        raise SystemExit(f"brief: module not found: {module_arg}")

    if campaign_arg:
        for root in _roots():
            c = root / campaign_arg
            if not c.is_dir():
                continue
            mods = [d for d in c.iterdir() if d.is_dir() and _is_module(d)]
            if mods:
                return max(mods, key=lambda d: d.stat().st_mtime).resolve()
            return c.resolve()

    if _is_module(Path.cwd()):
        return Path.cwd().resolve()
    mods = [d for d in Path.cwd().iterdir() if d.is_dir() and _is_module(d)]
    if len(mods) == 1:
        return mods[0].resolve()
    raise SystemExit("brief: cannot locate module; pass --module PATH or --campaign NAME")


def find_file(mod: Path, names: tuple[str, ...]) -> Path | None:
    for n in names:
        p = mod / n
        if p.exists():
            return p
    return None


def read(path: Path | None) -> str:
    if path is None or not path.exists():
        return ""
    try:
        from utf8io import read_text  # same directory when run as a script
        return read_text(path)
    except Exception:
        return path.read_text(encoding="utf-8", errors="replace")


# ── Markdown helpers ───────────────────────────────────────────────────────

def norm(s: str) -> str:
    s = s.replace("**", "").replace("__", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def is_sep(line: str) -> bool:
    if "|" not in line:
        return False
    cells = split_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in cells if c.strip())


def parse_tables(text: str) -> list[dict]:
    """Return tables with their nearest preceding heading."""
    lines = text.splitlines()
    tables: list[dict] = []
    section = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^#{1,6}\s+", line):
            section = re.sub(r"^#{1,6}\s+", "", line).strip()
        if line.strip().startswith("|") and i + 1 < len(lines) and is_sep(lines[i + 1]):
            header = split_row(line)
            rows: list[list[str]] = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                if not is_sep(lines[j]):
                    rows.append(split_row(lines[j]))
                j += 1
            tables.append({"section": section, "header": header, "rows": rows, "line": i + 1})
            i = j
            continue
        i += 1
    return tables


def col(header: list[str], include: str, exclude: tuple[str, ...] = ()) -> int | None:
    inc = norm(include)
    for idx, h in enumerate(header):
        nh = norm(h)
        if inc in nh and not any(norm(x) in nh for x in exclude):
            return idx
    return None


def cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def has_name(value: str, name: str) -> bool:
    return norm(name) in norm(value)


def fm_value(text: str, key: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            k, v = line.split(":", 1)
            if k.strip() == key:
                return v.strip().strip('"')
    return ""


def place_names(mod: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    d = mod / "registry" / "places"
    if d.exists():
        for p in d.glob("*.md"):
            text = read(p)
            pid = fm_value(text, "id")
            name = fm_value(text, "name")
            if pid and name:
                out[pid] = name
    return out


def fm_aliases(text: str) -> list[str]:
    raw = fm_value(text, "aliases")
    if raw.startswith("["):
        try:
            return [str(x) for x in json.loads(raw)]
        except json.JSONDecodeError:
            return []
    return [x.strip() for x in raw.split(",") if x.strip()]


def place_index(mod: Path) -> dict[str, str]:
    """Normalized id/name/alias -> place id."""
    out: dict[str, str] = {}
    d = mod / "registry" / "places"
    if d.exists():
        for p in d.glob("*.md"):
            text = read(p)
            pid = fm_value(text, "id")
            if not pid:
                continue
            for key in [pid, fm_value(text, "name")] + fm_aliases(text):
                if key:
                    out[norm(key)] = pid
    return out


def place_parents(mod: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    d = mod / "registry" / "places"
    if d.exists():
        for p in d.glob("*.md"):
            text = read(p)
            pid = fm_value(text, "id")
            if pid:
                out[pid] = fm_value(text, "parent")
    return out


def resolve_place(mod: Path, query: str) -> str | None:
    idx = place_index(mod)
    q = norm(query)
    if q in idx:
        return idx[q]
    hits = {pid for key, pid in idx.items() if q and q in key}
    return next(iter(hits)) if len(hits) == 1 else None


def place_subtree(mod: Path, root: str) -> set[str]:
    parents = place_parents(mod)
    children: dict[str, list[str]] = {}
    for pid, parent in parents.items():
        if parent:
            children.setdefault(parent, []).append(pid)
    out: set[str] = set()
    stack = [root]
    while stack:
        pid = stack.pop()
        if pid in out:
            continue
        out.add(pid)
        stack.extend(children.get(pid, []))
    return out


def npc_registry(mod: Path) -> dict[str, dict]:
    """id -> {name, aliases} from registry/npcs; empty for legacy modules."""
    out: dict[str, dict] = {}
    d = mod / "registry" / "npcs"
    if d.exists():
        for p in d.glob("*.md"):
            text = read(p)
            eid = fm_value(text, "id")
            if not eid:
                continue
            raw = fm_value(text, "aliases")
            aliases = []
            if raw.startswith("["):
                try:
                    aliases = [str(x) for x in json.loads(raw)]
                except json.JSONDecodeError:
                    aliases = []
            out[eid] = {"name": fm_value(text, "name"), "aliases": aliases}
    return out


def npc_targets(mod: Path, query: str) -> set[str]:
    """Names, aliases and IDs that should match an NPC query."""
    q = norm(query)
    registry = npc_registry(mod)
    exact = []
    for eid, rec in registry.items():
        keys = [eid, rec["name"]] + rec["aliases"]
        if any(norm(k) == q for k in keys):
            exact.append((eid, rec))
    if exact:
        targets = set()
        for eid, rec in exact:
            targets.update([eid, rec["name"]] + rec["aliases"])
        return {norm(t) for t in targets if t}
    targets = {q}
    for eid, rec in registry.items():
        blob = norm(" ".join([eid, rec["name"]] + rec["aliases"]))
        if q and q in blob:
            targets.add(norm(eid))
            targets.add(norm(rec["name"]))
            targets.update(norm(x) for x in rec["aliases"])
    return {t for t in targets if t}


def marker_tokens(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


def who_matches(mod: Path, value: str, query: str) -> bool:
    """Match a marker participant list by name, alias or registry id."""
    if has_name(value, query):
        return True
    tokens = {norm(t) for t in marker_tokens(value)}
    return bool(tokens & npc_targets(mod, query))


def marker_who_check(mod: Path, value: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (unknown npc-ids, plain NPC names that should be ids)."""
    reg = npc_registry(mod)
    if not reg:
        return [], []
    known = set(reg)
    by_name: dict[str, str] = {}
    for eid, rec in reg.items():
        for label in [rec["name"]] + rec["aliases"]:
            if label:
                by_name.setdefault(norm(label), eid)
    unknown: list[str] = []
    plain: list[tuple[str, str]] = []
    for token in marker_tokens(value):
        if token.startswith("npc-"):
            if token not in known:
                unknown.append(token)
            continue
        eid = by_name.get(norm(token))
        if eid:
            plain.append((token, eid))
    return unknown, plain


def header_time(text: str) -> str:
    m = re.search(r"^\*\*(?:Time|Время):\*\*\s*(.+?)\s*$", text,
                  re.IGNORECASE | re.MULTILINE)
    return m.group(1).strip() if m else ""


MARKER_RE = re.compile(r"^<!--\s*@\s*(.*?)\s*-->\s*$")
TS_FULL_RE = re.compile(r"^d(\d{1,5})\s+(\d{1,2}):(\d{2})$")


def parse_marker(line: str):
    m = MARKER_RE.match(line.strip())
    if not m:
        return None
    parts = [p.strip() for p in m.group(1).split("|")]
    if len(parts) < 2 or not TS_FULL_RE.match(parts[0]):
        return None
    return {
        "time": parts[0],
        "place": parts[1],
        "scene": parts[2] if len(parts) > 2 else "",
        "who": parts[3] if len(parts) > 3 else "",
    }


PLAYER_RE = re.compile(
    r"^\s*(?:\*\*)?(?:игрок|pc|player)\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*",
    re.IGNORECASE)
DM_RE = re.compile(
    r"^\s*(?:\*\*)?(?:дм|dm|мастер|gm)\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*",
    re.IGNORECASE)


def ts_minutes(value: str) -> int:
    m = TS_FULL_RE.match(value.strip())
    if not m:
        raise SystemExit(f"brief: bad timestamp {value!r}; expected 'd12 18:00'")
    return int(m.group(1)) * 1440 + int(m.group(2)) * 60 + int(m.group(3))


def meta_ok(mod: Path, meta, args) -> bool:
    if args.place or args.scene or args.who or args.since or args.until:
        if not meta:
            return False
    if args.place and not has_name(meta["place"], args.place):
        return False
    if args.scene and not has_name(meta["scene"], args.scene):
        return False
    if args.who and not who_matches(mod, meta["who"], args.who):
        return False
    if args.since and ts_minutes(meta["time"]) < ts_minutes(args.since):
        return False
    if args.until and ts_minutes(meta["time"]) > ts_minutes(args.until):
        return False
    return True


def sections(text: str) -> list[dict]:
    """Split into headings with their body lines."""
    lines = text.splitlines()
    out: list[dict] = []
    cur: dict | None = None
    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            if cur:
                out.append(cur)
            cur = {"level": len(m.group(1)), "title": m.group(2).strip(), "body": []}
        elif cur:
            cur["body"].append(line)
    if cur:
        out.append(cur)
    return out


def find_section(text: str, name: str) -> dict | None:
    cands = [s for s in sections(text) if has_name(s["title"], name)]
    if not cands:
        return None
    # prefer the shortest matching title (e.g. "Дагна" over "Клан Дагны")
    return min(cands, key=lambda s: (len(s["title"]), s["level"]))


def first_bold(body: list[str], key: str) -> str:
    pat = re.compile(r"^\s*\*\*" + re.escape(key) + r":?\*\*\s*(.+)$", re.IGNORECASE)
    for line in body:
        m = pat.match(line)
        if m:
            return m.group(1).strip()
    return ""


def compact(s: str, limit: int = 240) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def clean(s: str) -> str:
    return s.replace("**", "").replace("__", "").replace("`", "").strip()


# ── commands ───────────────────────────────────────────────────────────────

def state_rows(mod: Path) -> list[dict]:
    where_file = mod / "state" / "WHERE.md"
    text = read(where_file if where_file.exists() else find_file(mod, STATE_NAMES))
    for t in parse_tables(text):
        i_who = col(t["header"], "нпц") or col(t["header"], "кто", ("знает",))
        i_where = col(t["header"], "место") or col(t["header"], "где")
        if i_who is None or i_where is None:
            continue
        i_id = col(t["header"], "id")
        i_since = col(t["header"], "с какого") or col(t["header"], "с момента")
        i_status = col(t["header"], "статус")
        i_knows = col(t["header"], "кто знает")
        rows = []
        names = place_names(mod)
        for r in t["rows"]:
            who = cell(r, i_who)
            if not who:
                continue
            where = cell(r, i_where)
            rows.append({
                "id": cell(r, i_id),
                "who": who,
                "where": where,
                "where_name": names.get(where, where),
                "since": cell(r, i_since),
                "status": cell(r, i_status),
                "knows": cell(r, i_knows),
            })
        if rows:
            return rows
    return []


def _npc_name_flags(mod: Path) -> dict:
    d = mod / "registry" / "npcs"
    if not d.exists():
        return {}
    try:
        from gmdata import Registry
        return {e.id: e.meta.get("name_known") for e in Registry(mod).list("npc")}
    except Exception:
        return {}


def cmd_where(args, mod: Path) -> dict:
    rows = state_rows(mod)
    if args.npc:
        rows = [r for r in rows if has_name(r["who"], args.npc)]
    if args.loc:
        pid = resolve_place(mod, args.loc)
        ids = place_subtree(mod, pid) if pid and getattr(args, "with_children", False) else ({pid} if pid else None)
        if ids:
            rows = [r for r in rows if r["where"] in ids]
        else:
            rows = [r for r in rows if has_name(r["where"], args.loc)
                    or has_name(r.get("where_name", ""), args.loc)]
    return {"command": "where", "module": str(mod), "rows": rows}


def knowledge_hits(mod: Path, name: str) -> dict:
    text = read(find_file(mod, ("KNOWLEDGE.md",)))
    hits: list[dict] = []
    shapes: list[str] = []
    warnings: list[str] = []
    targets = npc_targets(mod, name)

    def matches(value: str) -> bool:
        return any(t in norm(value) for t in targets)

    for t in parse_tables(text):
        h = [norm(x) for x in t["header"]]
        sec = t["section"]
        # PC-facing legacy block: rules say PC knowledge is not logged.
        if re.match(r"^знание\s+.+\s+на\s+старте", norm(sec)):
            warnings.append(f"PC-facing knowledge section skipped: {sec}")
            continue
        i_who = col(t["header"], "кто", ("знает", "знает,"))
        i_knows_exact = next((i for i, x in enumerate(h) if x == "знает"), None)
        i_fact = col(t["header"], "факт")
        is_history = ("изменени" in norm(sec) or "истори" in norm(sec)
                      or "журнал" in norm(sec))
        # shape A: one row per NPC, facts in a "Знает" column
        if i_who is not None and i_knows_exact is not None:
            shapes.append("npc-centric")
            for r in t["rows"]:
                if not matches(cell(r, i_who)):
                    continue
                facts = [f.strip() for f in re.split(r";", cell(r, i_knows_exact)) if f.strip()]
                hits.append({
                    "shape": "npc-centric", "section": sec, "npc": cell(r, i_who),
                    "facts": facts,
                    "source": cell(r, col(t["header"], "источник")),
                    "can_say": cell(r, col(t["header"], "может сказать")),
                    "trigger": cell(r, col(t["header"], "триггер")),
                    "history": is_history,
                })
            continue
        # shape B: one row per fact, a "кто ... знает" column
        i_knows = col(t["header"], "кто")
        if i_fact is not None and i_knows is not None:
            shapes.append("fact-centric")
            for r in t["rows"]:
                if not matches(cell(r, i_knows)):
                    continue
                hits.append({
                    "shape": "fact-centric", "section": sec,
                    "fact": cell(r, i_fact),
                    "knows": cell(r, i_knows),
                    "type": cell(r, col(t["header"], "тип")),
                    "source": cell(r, col(t["header"], "источник")) or cell(r, col(t["header"], "канал")),
                    "since": cell(r, col(t["header"], "с какого")),
                    "can_say": cell(r, col(t["header"], "можно говорить")),
                    "trigger": cell(r, col(t["header"], "триггер")),
                    "history": is_history,
                })
    current = [h for h in hits if not h.get("history")]
    history = [h for h in hits if h.get("history")]
    history.reverse()  # append-only log: newest is at the end
    return {"command": "know", "module": str(mod), "name": name,
            "shapes": sorted(set(shapes)), "warnings": warnings,
            "hits": current + history,
            "current_count": len(current), "history_count": len(history)}


def cmd_know(args, mod: Path) -> dict:
    out = knowledge_hits(mod, args.npc)
    hits = out["hits"]
    if args.fact:
        needle = norm(args.fact)
        hits = [h for h in hits
                if needle in norm(" ".join(str(v) for v in h.values() if not isinstance(v, list)))]
    if args.all:
        sel, truncated = hits, 0
    else:
        limit = args.history if args.history is not None else 0
        current = [h for h in hits if not h.get("history")]
        history = [h for h in hits if h.get("history")]
        sel = current + history[:limit]
        truncated = max(0, len(history) - limit)
    out["hits"] = sel
    out["total"] = len(hits)
    out["truncated"] = truncated
    return out


def registry_npc_card(mod: Path, name: str) -> dict | None:
    d = mod / "registry" / "npcs"
    if not d.exists():
        return None
    q = norm(name)
    places = place_names(mod)
    rows = []
    for p in sorted(d.glob("*.md")):
        text = read(p)
        eid = fm_value(text, "id")
        nm = fm_value(text, "name")
        raw = fm_value(text, "aliases")
        aliases = []
        if raw.startswith("["):
            try:
                aliases = [str(x) for x in json.loads(raw)]
            except json.JSONDecodeError:
                aliases = []
        exact = any(norm(k) == q for k in [eid, nm] + aliases)
        rows.append((exact, text, eid, nm, aliases))
    for want_exact in (True, False):
        for exact, text, eid, nm, aliases in rows:
            if exact is not want_exact:
                continue
            if not exact and q not in norm(" ".join([eid, nm] + aliases)):
                continue
            fields = {}
            for key, label in (("role", "Роль"), ("status", "Статус"),
                               ("faction", "Фракция"), ("home", "Дом")):
                val = fm_value(text, key)
                if val:
                    fields[label] = places.get(val, val) if key == "home" else val
            for s in sections(text):
                if s["level"] != 2:
                    continue
                body = [x.strip() for x in s["body"] if x.strip()]
                if body:
                    fields[s["title"]] = body[0]
            return {"title": nm or eid, "fields": fields}
    return None


def npc_card(mod: Path, name: str) -> dict | None:
    text = read(find_file(mod, ("NPC-CAST.md", "npcs-full.md")))
    if text:
        sec = find_section(text, name)
        if sec:
            fields = {}
            for key in ("Роль", "Внешность", "Голос", "Манера", "Хочет", "Слабость",
                        "Не отдаст", "Тайна", "Цена", "При отказе", "Статблок", "Речь"):
                v = first_bold(sec["body"], key)
                if v:
                    fields[key] = v
            return {"title": sec["title"], "fields": fields}
    return registry_npc_card(mod, name)


def cmd_npc(args, mod: Path) -> dict:
    name_known = None
    ent = None
    try:
        from gmdata import Registry
        ent = Registry(mod).resolve("npc", args.npc)
        name_known = ent.meta.get("name_known")
    except Exception:
        pass
    query = ent.name if ent else args.npc
    card = npc_card(mod, query)
    if ent:
        loc = [r for r in state_rows(mod) if r.get("id") == ent.id]
    else:
        loc = [r for r in state_rows(mod) if has_name(r["who"], query)]
    know = knowledge_hits(mod, args.npc)
    current = [h for h in know["hits"] if not h.get("history")]
    history = [h for h in know["hits"] if h.get("history")]
    selected = current + history[:3]
    return {"command": "npc", "module": str(mod), "name": query,
            "card": card, "where": loc, "knowledge": selected,
            "name_known": name_known,
            "current_count": len(current), "history_count": len(history),
            "warnings": know["warnings"]}


SCENE_FIELDS = ("Вопрос", "Место", "До сцены", "Кто здесь", "Видно сразу",
                "Препятствие", "Цена", "Ставки", "Подходы", "Улика",
                "Хендаут", "Триггер", "Подсказки", "Исходы", "Личный крючок")


def _scene_fields(body: str) -> dict:
    """Bullet fields of a scene card: '- **Поле:** значение'."""
    fields: dict[str, str] = {}
    for line in body.splitlines():
        m = re.match(r"^\s*[-*]\s*\*\*(.+?):\*\*\s*(.*)$", line)
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()
        m = re.match(r"^##\s+(.+)$", line)
        if m and m.group(1).strip() in SCENE_FIELDS:
            fields.setdefault(m.group(1).strip(), "")
    return fields


def _resolve_scene(mod: Path, query: str):
    from gmdata import GmError, Registry
    reg = Registry(mod)
    q = query.strip()
    if q.isdigit():
        for e in reg.list("scene"):
            if str(e.meta.get("number") or "") == q:
                return e
        for cand in (f"scene-{int(q):03d}", f"scene-{int(q)}"):
            if cand in reg.load("scene"):
                return reg.get("scene", cand)
    try:
        return reg.resolve("scene", q)
    except GmError:
        raise GmError(f"scene not found: {q!r}; create it with "
                      f"'registry.py scene new' (see build/scene.md)") from None


def place_brief(mod: Path, loc_id: str) -> dict:
    """Place card + incoming/outgoing transitions, in one read."""
    from gmdata import GmError, MapStore, Registry, format_duration
    reg = Registry(mod)
    data: dict = {"id": loc_id, "name": loc_id, "meta": {}, "body": "", "links": []}
    try:
        e = reg.get("place", loc_id)
        data.update({"name": e.name, "meta": dict(e.meta), "body": e.body})
    except GmError:
        pass
    try:
        edges = MapStore(mod).list()
    except GmError:
        edges = []
    for x in edges:
        if x["from"] != loc_id and x["to"] != loc_id:
            continue
        outbound = x["from"] == loc_id
        other = x["to"] if outbound else x["from"]
        try:
            oname = reg.get("place", other).name
        except GmError:
            oname = other
        data["links"].append({
            "to": other, "to_name": oname, "minutes": x["minutes"],
            "duration": format_duration(x["minutes"]), "type": x["type"],
            "danger": x["danger"], "condition": x["condition"], "bidi": x["bidi"],
            "dir": "out" if outbound else "in",
        })
    return data


def items_at(mod: Path, loc_id: str) -> list[dict]:
    """Loose items registered at this place (owner=none)."""
    path = mod / "state" / "ITEMS.md"
    if not loc_id or not path.exists():
        return []
    try:
        import items as itemsmod
    except ImportError:
        return []
    try:
        rows = list(itemsmod.read_items(mod).values())
    except Exception:
        return []
    return sorted([r for r in rows
                   if r.get("place") == loc_id and r.get("owner") == "none"],
                  key=lambda r: r.get("name", "").lower())


def _carrier_matches(carrier: str, present: list[dict]) -> bool:
    c = norm(carrier)
    if not c:
        return False
    for r in present:
        for key in ("id", "who"):
            value = norm(str(r.get(key) or ""))
            if value and (value in c or c in value):
                return True
    return False


def _clues_for_room(mod: Path, loc_ids: set[str] | None,
                    present: list[dict]) -> list[dict]:
    """Clues in the room: lying here plus carried by NPCs who are here."""
    rows: list[dict] = []
    if loc_ids:
        try:
            rows = clue_sections(mod, loc=None, loc_ids=loc_ids)
        except Exception:
            rows = []
    for c in rows:
        c["matched_by"] = "loc"
    seen = {norm(c.get("title", "")) for c in rows}
    try:
        everything = clue_sections(mod)
    except Exception:
        everything = []
    for c in everything:
        if not c.get("carrier") or norm(c.get("title", "")) in seen:
            continue
        if _carrier_matches(str(c["carrier"]), present):
            c["matched_by"] = "npc"
            rows.append(c)
    return rows


def _scene_clues(mod: Path, fields: dict, loc_ids: set[str] | None,
                 who: list[dict]) -> list[dict]:
    rows = _clues_for_room(mod, loc_ids, who)
    blob = norm(" ".join(str(v) for v in fields.values()))
    for c in rows:
        title = norm(c.get("title", ""))
        c["in_scene"] = bool(blob and title and (title in blob or has_name(blob, c.get("title", ""))))
    return sorted(rows, key=lambda c: (not c.get("in_scene"), norm(c.get("title", ""))))


def _clock_next_step(body: str, value: int) -> str:
    target = str(int(value) + 1)
    for line in body.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = split_row(line)
        if cells and cells[0].strip() == target:
            event = cells[1].strip() if len(cells) > 1 else ""
            trigger = cells[2].strip() if len(cells) > 2 else ""
            if event and event not in ("—", "-"):
                return event + (f" ({trigger})" if trigger and trigger not in ("—", "-") else "")
    return "—"


def _clock_rows_from_registry(mod: Path, declared: list[str] | None) -> list[dict] | None:
    d = mod / "registry" / "clocks"
    if not d.exists():
        return None
    try:
        from gmdata import Registry
        entities = Registry(mod).list("clock")
    except Exception:
        return None
    if not entities:
        return None
    rows, matched = [], []
    for e in sorted(entities, key=lambda x: x.name.lower()):
        mark = False
        if declared:
            for cid in declared:
                key = norm(str(cid))
                if key == norm(e.id) or key == norm(e.name) or \
                        key.replace("clock-", "") in norm(e.name):
                    mark = True
                    break
            if not mark:
                continue
        matched.append(e)
        value = e.meta.get("value", 0)
        maximum = e.meta.get("max", "?")
        rows.append({"cells": [e.name, f"{value} / {maximum}",
                               _clock_next_step(e.body, value),
                               str(e.meta.get("last_tick") or "—")],
                     "declared": mark, "id": e.id})
    if declared and not matched:
        return None
    return rows


def _clocks(mod: Path, declared: list[str] | None) -> list[dict]:
    rows = _clock_rows_from_registry(mod, declared)
    if rows is not None:
        return rows
    text = read(find_file(mod, STATE_NAMES))
    for s in sections(text):
        if norm("часы") not in norm(s["title"]):
            continue
        rows = [split_row(l) for l in s["body"] if l.strip().startswith("|") and not is_sep(l)]
        if len(rows) < 2:
            return []
        all_rows = [{"cells": [clean(x) for x in r], "declared": False} for r in rows[1:]]
        if not declared:
            return all_rows
        out = []
        for r in rows[1:]:
            blob = norm(" ".join(r))
            mark = any(norm(c) in blob or norm(c).replace("clock-", "") in blob
                       for c in declared)
            if mark:
                out.append({"cells": [clean(x) for x in r], "declared": True})
        # Ids may not appear in STATE (e.g. the row says "Корона"). Never hide
        # the clock table just because the declared id could not be matched.
        return out or all_rows
    return []


def _scene_brief(mod: Path, args) -> dict:
    from gmdata import GmError
    e = _resolve_scene(mod, args.scene)
    fields = _scene_fields(e.body)
    loc = str(e.meta.get("loc") or "")
    place = place_brief(mod, loc) if loc else None
    ids = None
    if loc:
        ids = place_subtree(mod, loc) if getattr(args, "with_children", False) else {loc}
    who = [r for r in state_rows(mod) if ids and r["where"] in ids]
    flags = _npc_name_flags(mod)
    for r in who:
        r["name_known"] = flags.get(r.get("id"))
    items = items_at(mod, loc) if loc else []
    clues = _scene_clues(mod, fields, ids, who)
    declared = e.meta.get("clocks") or []
    if not isinstance(declared, list):
        declared = [declared]
    return {
        "command": "scene", "module": str(mod), "scene": {
            "id": e.id, "name": e.name, "meta": dict(e.meta), "fields": fields,
            "body": e.body,
        },
        "place": place,
        "who_here": who,
        "items_here": items,
        "clues_here": clues,
        "clocks": _clocks(mod, [str(x) for x in declared]),
        "missing": [f for f in SCENE_FIELDS
                    if f not in ("Хендаут", "Подсказки")
                    and (not fields.get(f) or fields.get(f) in ("—", "-"))],
    }


def cmd_scene(args, mod: Path) -> dict:
    if getattr(args, "scene", None):
        from gmdata import GmError
        try:
            return _scene_brief(mod, args)
        except GmError as e:
            raise SystemExit(f"brief: {e}") from None

    text = read(find_file(mod, STATE_NAMES))
    header = []
    for line in text.splitlines():
        if line.strip() == "---":
            break
        if re.match(r"^\*\*(?:Time|Время):", line, re.IGNORECASE):
            continue
        if line.strip().startswith("**") and ":" in line:
            header.append(compact(line.strip(), 300))
    def section(title: str, limit: int = 8) -> list[str]:
        for s in sections(text):
            if norm(title) in norm(s["title"]):
                body = [x for x in s["body"] if x.strip() and not x.strip().startswith(">")]
                return body[:limit]
        return []
    time_text = header_time(text)
    if not time_text:
        legacy = section("Время", 4)
        time_text = fmt_time(legacy).lstrip("- ") if legacy else ""
    who = []
    clues = []
    if args.loc:
        pid = resolve_place(mod, args.loc)
        ids = place_subtree(mod, pid) if pid and getattr(args, "with_children", False) else ({pid} if pid else None)
        if ids:
            who = [r for r in state_rows(mod) if r["where"] in ids]
        else:
            who = [r for r in state_rows(mod) if has_name(r["where"], args.loc)
                   or has_name(r.get("where_name", ""), args.loc)]
        flags = _npc_name_flags(mod)
        for r in who:
            r["name_known"] = flags.get(r.get("id"))
        clues = clue_sections(mod, loc=args.loc, loc_ids=ids)
    return {
        "command": "scene", "module": str(mod), "loc": args.loc,
        "header": header,
        "time": time_text,
        "situation": section("Текущая ситуация", 3),
        "clocks": section("Часы", 8),
        "tasks": section("Задачи за кадром", 8),
        "recent": section("Недавние события", 8),
        "who_here": who,
        "clues_here": clues,
    }


def _clue_table_rows(text: str, names: dict, out: list[dict],
                     loc: str | None, query: str | None,
                     loc_ids: set[str] | None) -> list[dict]:
    """Canonical CLUE-MAP: one table whose first column is the clue."""
    for t in parse_tables(text):
        heads = [norm(h) for h in t["header"]]
        if not heads or "факт" not in heads[0]:
            continue
        i_loc = next((i for i, h in enumerate(heads) if h.startswith("локац")), None)
        if i_loc is None:
            continue
        i_carrier = next((i for i, h in enumerate(heads)
                          if h.startswith(("носител", "нпц"))), None)
        for row in t["rows"]:
            if not row or not row[0].strip():
                continue
            fields = {t["header"][i]: row[i] if i < len(row) else ""
                      for i in range(len(t["header"]))}
            carrier = row[i_carrier].strip() if i_carrier is not None and i_carrier < len(row) else ""
            blob = norm(" ".join([row[0]] + row[1:]))
            for loc_id in re.findall(r"loc-[a-z0-9-]+", " ".join(row[1:])):
                blob += " " + norm(names.get(loc_id, ""))
            if loc_ids is not None:
                found = set(re.findall(r"loc-[a-z0-9-]+", " ".join(row[1:])))
                if not (found & loc_ids):
                    continue
            elif loc and not has_name(blob, loc):
                continue
            if query and not has_name(blob, query):
                continue
            out.append({"title": row[0].replace("*", "").strip(), "fields": fields,
                        "carrier": carrier, "line": t["line"]})
    return out


def clue_sections(mod: Path, loc: str | None = None, query: str | None = None,
                  loc_ids: set[str] | None = None) -> list[dict]:
    text = read(find_file(mod, ("CLUE-MAP.md",)))
    out: list[dict] = []
    names = place_names(mod)
    # Canonical CLUE-MAP is one table (`Факт | Локация | Где лежит | ...`).
    # The per-clue `##` section form is kept for older modules.
    out = _clue_table_rows(text, names, out, loc, query, loc_ids)
    if out:
        return out
    for s in sections(text):
        if s["level"] != 2:
            continue
        kv: dict[str, str] = {}
        for line in s["body"]:
            if line.strip().startswith("|"):
                cells = split_row(line)
                if len(cells) >= 2:
                    key = norm(cells[0])
                    if key and not key.startswith("-"):
                        kv[key] = cells[1]
        if not kv:
            continue
        blob = norm(" ".join([s["title"]] + list(kv.values())))
        for loc_id in re.findall(r"loc-[a-z0-9-]+", " ".join(kv.values())):
            blob += " " + norm(names.get(loc_id, ""))
        if loc_ids is not None:
            found = set(re.findall(r"loc-[a-z0-9-]+", " ".join(kv.values())))
            if not (found & loc_ids):
                continue
        elif loc and not has_name(blob, loc):
            continue
        if query and not has_name(blob, query):
            continue
        out.append({"title": s["title"], "fields": kv,
                    "carrier": kv.get("носитель", "")})
    return out


def cmd_clue(args, mod: Path) -> dict:
    who: list[dict] = []
    place = None
    if args.loc:
        pid = resolve_place(mod, args.loc)
        if pid:
            ids = place_subtree(mod, pid) if getattr(args, "with_children", False) else {pid}
            who = [r for r in state_rows(mod) if r["where"] in ids]
            items = _clues_for_room(mod, ids, who)
            place = {"id": pid, "ids": sorted(ids),
                     "name": place_names(mod).get(pid, pid)}
        else:
            items = clue_sections(mod, loc=args.loc, query=args.query)
    else:
        items = clue_sections(mod, query=args.query)
    npc = getattr(args, "npc", None)
    if npc:
        present = [{"id": npc, "who": npc}]
        try:
            from gmdata import Registry
            e = Registry(mod).resolve("npc", npc)
            present.append({"id": e.id, "who": e.name})
        except Exception:
            pass
        items = [c for c in items
                 if _carrier_matches(str(c.get("carrier", "")), present)]
    loc_count = sum(1 for c in items if c.get("matched_by") != "npc")
    npc_count = sum(1 for c in items if c.get("matched_by") == "npc")
    return {"command": "clue", "module": str(mod), "items": items,
            "place": place, "who_here": who,
            "loc_count": loc_count, "npc_count": npc_count}


def cmd_place(args, mod: Path) -> dict:
    from gmdata import GmError, Registry
    try:
        pid = Registry(mod).resolve("place", args.place).id
    except GmError:
        pid = resolve_place(mod, args.place) or args.place
    data = place_brief(mod, pid)
    ids = place_subtree(mod, pid) if args.with_children else {pid}
    who = [r for r in state_rows(mod) if r["where"] in ids]
    flags = _npc_name_flags(mod)
    for r in who:
        r["name_known"] = flags.get(r.get("id"))
    items = [r for room in sorted(ids) for r in items_at(mod, room)]
    clues = _clues_for_room(mod, ids, who)
    return {"command": "place", "id": pid, "place": data, "who_here": who,
            "items_here": items, "clues_here": clues}


def cmd_brief_facts(args, mod: Path) -> dict:
    text = read(find_file(mod, ("PLAYER-BRIEF.md",)))
    if not text:
        raise SystemExit("brief: PLAYER-BRIEF.md not found")
    queries = [norm(q) for q in (args.loc, args.npc, args.query) if q]
    items = []
    for s in sections(text):
        if s["level"] != 2:
            continue
        blob = norm(s["title"] + " " + " ".join(s["body"]))
        if queries and not any(q in blob for q in queries):
            continue
        body = [clean(l) for l in s["body"] if l.strip()]
        items.append({"title": s["title"], "body": body[:8]})
        if len(items) >= 12:
            break
    query = " | ".join(x for x in (args.loc, args.npc, args.query) if x)
    return {"command": "brief-facts", "module": str(mod),
            "query": query, "items": items}


def cmd_transcript(args, mod: Path) -> dict:
    p = find_file(mod, ("TRANSCRIPT.md",))
    if not p:
        raise SystemExit("brief: TRANSCRIPT.md not found")
    text = read(p)
    lines = text.splitlines()

    if args.mode == "last":
        last_player = None
        for i, line in enumerate(lines):
            if PLAYER_RE.match(line):
                last_player = i
        if last_player is None:
            return {"command": "transcript", "mode": "last", "marker": None,
                    "player": [], "reply": [], "open": False,
                    "total_lines": len(lines)}
        marker = None
        for i in range(last_player, -1, -1):
            m = parse_marker(lines[i])
            if m:
                marker = {"line": i + 1, **m}
                break
        player = [lines[i].strip() for i in range(last_player, len(lines))
                  if PLAYER_RE.match(lines[i])]
        reply = [lines[i].strip() for i in range(last_player + 1, len(lines))
                 if DM_RE.match(lines[i])]
        hidden_after = any("[hidden]" in lines[i]
                           for i in range(last_player + 1, len(lines)))
        return {"command": "transcript", "mode": "last", "marker": marker,
                "player": player, "reply": reply,
                "open": not reply and not hidden_after,
                "line": last_player + 1, "total_lines": len(lines)}

    if args.mode == "tail":
        n = args.n or 40
        start = max(0, len(lines) - n)
        # include the nearest marker above the tail, so the excerpt has context
        for i in range(start, -1, -1):
            if parse_marker(lines[i]):
                start = i
                break
        return {"command": "transcript", "mode": "tail", "n": n,
                "total_lines": len(lines), "lines": lines[start:]}

    if args.mode == "check":
        markers = []
        malformed = []
        unknown_who = []
        who_warnings = []
        for i, line in enumerate(lines, 1):
            if line.strip().startswith("<!-- @"):
                m = parse_marker(line)
                if m:
                    markers.append({"line": i, **m})
                    unknown, plain = marker_who_check(mod, m["who"])
                    for token in unknown:
                        unknown_who.append({"line": i, "token": token})
                    for token, eid in plain:
                        who_warnings.append({"line": i, "token": token, "id": eid})
                else:
                    malformed.append({"line": i, "text": line.strip()})
        places = sorted({m["place"] for m in markers})
        ok = not malformed and bool(markers) and not unknown_who
        return {"command": "transcript", "mode": "check", "total_lines": len(lines),
                "markers": len(markers), "malformed": malformed,
                "unknown_who": unknown_who, "who_warnings": who_warnings,
                "places": places, "ok": ok,
                "first": markers[0] if markers else None,
                "last": markers[-1] if markers else None}

    pat = re.compile(args.pattern or ".", re.IGNORECASE)
    meta = None
    hits = []
    limit = args.limit or 20
    for i, line in enumerate(lines, 1):
        m = parse_marker(line)
        if m:
            meta = m
            continue
        if not pat.search(line):
            continue
        if not meta_ok(mod, meta, args):
            continue
        hits.append({"line": i, "text": line, "meta": meta})
        if len(hits) >= limit:
            break
    return {"command": "transcript", "mode": "grep", "pattern": args.pattern,
            "total_lines": len(lines), "hits": hits}


def _find_hero_sheet(mod: Path, needle: str) -> Path | None:
    """Hero sheets live at the campaign root, not inside module/."""
    for p in list(mod.glob("*.md")) + sorted(mod.parent.glob("*.md")):
        if p.name in ("MANIFEST.md", "SAGA.md"):
            continue
        if needle in read(p):
            return p
    return None


def cmd_validate(args, mod: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    info: dict = {}

    state = find_file(mod, STATE_NAMES)
    if not state:
        errors.append("STATE.md not found")
    else:
        rows = state_rows(mod)
        info["state_rows"] = len(rows)
        if not rows:
            errors.append("STATE.md: no table with headers 'Кто' and 'Где'")
        names = [norm(r["who"]) for r in rows]
        dups = sorted({n for n in names if names.count(n) > 1})
        if dups:
            warnings.append(f"STATE: duplicate names in 'Где кто': {', '.join(dups)}")
        if (mod / "registry").exists() and rows:
            moves = (mod / "state" / "MOVES.md") if (mod / "state" / "WHERE.md").exists() else (mod / "MOVES.md")
            if not moves.exists():
                errors.append("MOVES.md not found; registry mode requires a movement log "
                              "(every 'where' row needs a record from 'where move')")
            else:
                info["moves_kb"] = round(moves.stat().st_size / 1024, 1)
            items = mod / "state" / "ITEMS.md"
            ledger = (mod / "state" / "LEDGER.md") if items.exists() else (mod / "LEDGER.md")
            if (mod / "state").is_dir() and not items.exists():
                errors.append("state/ITEMS.md not found; registry mode requires an item registry")
            if items.exists() and not ledger.exists():
                errors.append("state/LEDGER.md not found; registry mode requires an item log")
            elif ledger.exists():
                info["ledger_kb"] = round(ledger.stat().st_size / 1024, 1)
            if not _find_hero_sheet(mod, "<!-- INVENTORY:START -->"):
                errors.append("no INVENTORY block in the hero sheet; run "
                              "'items.py import-sheet' (looked in module/*.md and "
                              "the campaign folder next to it)")

    know = read(find_file(mod, ("KNOWLEDGE.md",)))
    if know:
        tables = parse_tables(know)
        shapes = []
        for t in tables:
            h = [norm(x) for x in t["header"]]
            if re.match(r"^знание\s+.+\s+на\s+старте", norm(t["section"])):
                warnings.append(f"KNOWLEDGE: PC-facing section (rules say PC knowledge is not logged): {t['section']}")
            if "знает" in h and "кто" in h:
                shapes.append("npc-centric")
            if "факт" in h and any("кто" in x for x in h):
                shapes.append("fact-centric")
        info["knowledge_tables"] = len(tables)
        info["knowledge_shapes"] = sorted(set(shapes))
        if len(set(shapes)) > 1:
            warnings.append("KNOWLEDGE: mixed table shapes (npc-centric and fact-centric); queries may be partial")
    else:
        warnings.append("KNOWLEDGE.md not found")

    clue = read(find_file(mod, ("CLUE-MAP.md",)))
    if clue:
        found = clue_sections(mod)
        info["clue_sections"] = len(found)
        known_places = place_names(mod)
        for row in found:
            fields = row.get("fields") or {}
            loc_cell = next((str(v).strip() for k, v in fields.items()
                             if norm(k).startswith(("локац", "где"))), "")
            carrier = str(row.get("carrier") or "").strip()
            if not loc_cell and not carrier:
                warnings.append(
                    f"CLUE-MAP: {row['title']}: set either 'Локация: loc-...' "
                    f"or 'Носитель: npc-...'")
            elif loc_cell and carrier:
                warnings.append(
                    f"CLUE-MAP: {row['title']}: 'Локация' and 'Носитель' are "
                    f"mutually exclusive; a carried clue follows its NPC")
            if known_places and loc_cell:
                loc_ids = re.findall(r"loc-[a-z0-9-]+", loc_cell)
                unknown = [x for x in loc_ids if x not in known_places]
                if unknown:
                    warnings.append(f"CLUE-MAP: {row['title']}: unknown loc-id "
                                    f"{', '.join(unknown)}")
                elif not loc_ids:
                    if not any(has_name(loc_cell, n) for n in known_places.values()):
                        warnings.append(
                            f"CLUE-MAP: {row['title']}: 'Локация' should be a loc-id "
                            f"(e.g. {next(iter(known_places))}), not {loc_cell!r}")
            if carrier and not carrier.startswith("npc-") and (mod / "registry" / "npcs").exists():
                warnings.append(f"CLUE-MAP: {row['title']}: 'Носитель' should be npc-<id>, "
                                f"not {carrier!r}")
    else:
        warnings.append("CLUE-MAP.md not found")

    cast = read(find_file(mod, ("NPC-CAST.md", "npcs-full.md")))
    if cast:
        titles = [s["title"] for s in sections(cast) if s["level"] in (2, 3)]
        info["npc_sections"] = len(titles)
    elif not (mod / "registry").exists():
        warnings.append("NPC-CAST.md not found")

    tr = find_file(mod, ("TRANSCRIPT.md",))
    if tr:
        tr_text = read(tr)
        info["transcript_lines"] = len(tr_text.splitlines())
        info["transcript_kb"] = round(tr.stat().st_size / 1024, 1)
        markers = []
        malformed = []
        unknown_who = []
        plain_who = []
        for i, line in enumerate(tr_text.splitlines(), 1):
            if line.strip().startswith("<!-- @"):
                m = parse_marker(line)
                if m:
                    markers.append(i)
                    unknown, plain = marker_who_check(mod, m["who"])
                    unknown_who.extend((i, token) for token in unknown)
                    plain_who.extend((i, token, eid) for token, eid in plain)
                else:
                    malformed.append(i)
        info["transcript_markers"] = len(markers)
        if (mod / "registry").exists():
            content = [l for l in tr_text.splitlines()
                       if l.strip() and not l.strip().startswith("#")
                       and not l.strip().startswith(">")]
            if not markers and content:
                warnings.append("TRANSCRIPT: no exchange markers; add '<!-- @ dN HH:MM | loc-id | scene N | pc, npc-id -->'")
            if malformed:
                warnings.append(f"TRANSCRIPT: malformed markers at lines {malformed[:5]}")
            if unknown_who:
                warnings.append(
                    "TRANSCRIPT: unknown npc-id in markers: "
                    + ", ".join(f"line {i} {t}" for i, t in unknown_who[:5]))
            if plain_who:
                warnings.append(
                    "TRANSCRIPT: use npc-<id> instead of NPC names in markers: "
                    + ", ".join(f"line {i} {t} -> {eid}" for i, t, eid in plain_who[:5]))
        if info["transcript_lines"] > 2000:
            warnings.append("TRANSCRIPT: >2000 lines; never read it whole, use 'transcript tail/grep'")
    else:
        errors.append("TRANSCRIPT.md not found")

    try:
        from gmdata import TimeStore, WhereStore
        if (mod / "registry").exists():
            saga = mod.parent / "SAGA.md"
            if not saga.exists():
                warnings.append(f"SAGA.md not found next to the module: {saga}")
        if (mod / "registry").exists() or (mod / "state" / "WHERE.md").exists():
            wcheck = WhereStore(mod).verify()
            errors.extend(wcheck["errors"])
            warnings.extend(wcheck["warnings"])
        tstore = TimeStore(mod)
        if tstore.split:
            tcheck = tstore.verify()
            errors.extend(tcheck["errors"])
            warnings.extend(tcheck["warnings"])
    except Exception as e:
        warnings.append(f"where/time verify skipped: {e}")

    return {"command": "validate", "module": str(mod),
            "ok": not errors, "errors": errors, "warnings": warnings, "info": info}


# ── text rendering ─────────────────────────────────────────────────────────

def fmt_time(lines: list[str]) -> str:
    rows = [split_row(l) for l in lines if l.strip().startswith("|") and not is_sep(l)]
    if len(rows) < 2:
        return ""
    headers = [norm(x) for x in rows[0]]
    row = rows[1]

    def get(part: str) -> str:
        for i, h in enumerate(headers):
            if part in h and i < len(row):
                return row[i].strip()
        return ""

    try:
        day, hour, minute = int(get("день")), int(get("час")), int(get("минута") or 0)
    except ValueError:
        return ""
    note = get("заметка")
    return f"- d{day} {hour:02d}:{minute:02d}" + (f" ({clean(note)})" if note else "")


def fmt_section(lines: list[str], max_rows: int = 6, max_cell: int = 150) -> list[str]:
    """Render a section body as compact bullets, including Markdown tables."""
    table = [l for l in lines if l.strip().startswith("|")]
    if table:
        rows = [split_row(l) for l in table if not is_sep(l)]
        if not rows:
            return []
        data = rows[1:]
        out = []
        for r in data[:max_rows]:
            cells = [clean(c) for c in r]
            if all(not c or c in ("—", "-") for c in cells):
                continue
            if any("пока поручений нет" in c for c in cells):
                continue
            rest = " — ".join(c for c in cells[1:] if c)
            out.append(f"- {cells[0]}: {compact(rest, max_cell)}" if rest else f"- {cells[0]}")
        if len(data) > max_rows:
            out.append(f"- … +{len(data) - max_rows} ещё")
        return out
    out = []
    for line in lines:
        s = clean(line.lstrip("- ").strip())
        if s:
            out.append(compact(s, max_cell))
        if len(out) >= max_rows:
            break
    return out


def _render_scene_brief(obj: dict) -> str:
    sc = obj["scene"]
    meta = sc["meta"]
    out = [f"# {sc['name']} ({sc['id']})"]
    head = []
    if meta.get("number"):
        head.append(f"#{meta['number']}")
    if meta.get("status"):
        head.append(str(meta["status"]))
    place = obj.get("place")
    loc_label = ""
    if place:
        loc_label = f"{place['name']} ({place['id']})"
        head.append(loc_label)
    if head:
        out.append(" — ".join(head))
    for f in SCENE_FIELDS:
        value = sc["fields"].get(f)
        if f == "Место" and place and not value:
            value = loc_label
        out.append(f"{f}: {compact(clean(value), 240) if value else '—'}")
    if obj["missing"]:
        out.append("Тонкая сцена, пусто: " + ", ".join(obj["missing"]))
    if place:
        desc = [s for s in sections(place["body"])
                if norm(s["title"]) in ("описание", "входы", "опасности", "что здесь")]
        for s in desc:
            body = [l for l in s["body"] if l.strip() and not l.strip().startswith(">")]
            if body:
                out.append(f"{s['title']}: {compact(clean(' '.join(body)), 240)}")
        if place["links"]:
            out.append("Переходы:")
            for l in place["links"]:
                arrow = "↔" if l["dir"] == "out" and l["bidi"] else ("→" if l["dir"] == "out" else "←")
                extra = " / ".join(x for x in (l["type"], l["danger"], l["condition"]) if x)
                out.append(f"  {arrow} {l['to_name']} ({l['to']}) — {l['duration']}"
                           + (f" — {extra}" if extra else ""))
    out.append(f"Здесь ({len(obj['who_here'])}):")
    for r in obj["who_here"]:
        who = clean(r["who"]) + (f" ({r['id']})" if r.get("id") else "")
        hidden = " [имя скрыто]" if r.get("name_known") is False else ""
        out.append(f"  - {who}" + (f" — {clean(r['status'])}" if r["status"] else "") + hidden)
    if obj["items_here"]:
        out.append(f"Вещи на месте ({len(obj['items_here'])}):")
        for r in obj["items_here"]:
            bits = [x for x in (r.get("type"), r.get("note")) if x]
            qty = f" ×{r['qty']}" if str(r.get("qty") or "1") not in ("", "1") else ""
            out.append(f"  - {clean(r.get('name', ''))}{qty} ({r.get('id', '')})"
                       + (f" — {'; '.join(bits)}" if bits else ""))
    if obj["clues_here"]:
        out.append(f"Улики ({len(obj['clues_here'])}):")
        for c in obj["clues_here"]:
            mark = "★ " if c.get("in_scene") else "  "
            tail = f" — носитель: {clean(c['carrier'])}" if c.get("carrier") else ""
            out.append(f"  {mark}{c['title']}{tail}")
    if obj["clocks"]:
        out.append("Часы:")
        for c in obj["clocks"]:
            out.append("  - " + " | ".join(x for x in c["cells"] if x))
    return "\n".join(out)


def _render_place_brief(obj: dict) -> str:
    p = obj["place"]
    meta = p.get("meta") or {}
    bits = [x for x in (meta.get("type"), (f"parent {meta['parent']}" if meta.get("parent") else "")) if x]
    out = [f"# {p['name']} ({p['id']})" + (f" — {'; '.join(bits)}" if bits else "")]
    for s in sections(p["body"]):
        if norm(s["title"]) not in ("описание", "входы", "опасности", "что здесь"):
            continue
        body = [l for l in s["body"] if l.strip() and not l.strip().startswith(">")]
        if body:
            out.append(f"{s['title']}: {compact(clean(' '.join(body)), 260)}")
    if p["links"]:
        out.append("Переходы:")
        for l in p["links"]:
            arrow = "↔" if l["dir"] == "out" and l["bidi"] else ("→" if l["dir"] == "out" else "←")
            extra = " / ".join(x for x in (l["type"], l["danger"], l["condition"]) if x)
            out.append(f"  {arrow} {l['to_name']} ({l['to']}) — {l['duration']}"
                       + (f" — {extra}" if extra else ""))
    out.append(f"Здесь ({len(obj['who_here'])}):")
    for r in obj["who_here"]:
        who = clean(r["who"]) + (f" ({r['id']})" if r.get("id") else "")
        hidden = " [имя скрыто]" if r.get("name_known") is False else ""
        out.append(f"  - {who}" + (f" — {clean(r['status'])}" if r["status"] else "") + hidden)
    if obj["items_here"]:
        out.append(f"Вещи на месте ({len(obj['items_here'])}):")
        for r in obj["items_here"]:
            out.append(f"  - {clean(r.get('name', ''))} ({r.get('id', '')})")
    if obj["clues_here"]:
        out.append(f"Улики ({len(obj['clues_here'])}):")
        for c in obj["clues_here"]:
            tail = f" — носитель: {clean(c['carrier'])}" if c.get("carrier") else ""
            out.append(f"  - {c['title']}{tail}")
    return "\n".join(out)


def render(obj: dict) -> str:
    cmd = obj["command"]
    out: list[str] = []
    if cmd == "where":
        rows = obj["rows"]
        if not rows:
            return "no rows"
        for r in rows:
            tail = " | ".join(clean(x) for x in (r["since"], r["status"]) if x)
            idpart = f" ({clean(r['id'])})" if r.get("id") else ""
            place = r.get("where_name") or r["where"]
            out.append(f"- {clean(r['who'])}{idpart} — {clean(place)}" + (f" — {tail}" if tail else ""))
            if r["knows"]:
                out.append(f"    знают, где он: {compact(clean(r['knows']), 160)}")
        return "\n".join(out)

    if cmd == "know":
        if not obj["hits"]:
            return f"no knowledge rows for {obj['name']}"
        cur = sum(1 for h in obj["hits"] if not h.get("history"))
        hist = len(obj["hits"]) - cur
        out.append(f"{obj['name']}: {cur} current, {hist} recent")
        for h in obj["hits"]:
            if h["shape"] == "npc-centric":
                out.append(f"\n[{h['section']}] {clean(h['npc'])}")
                for f in h["facts"]:
                    out.append(f"  • {compact(clean(f), 200)}")
                meta = []
                if h.get("source"): meta.append(f"источник: {compact(clean(h['source']), 120)}")
                if h.get("can_say"): meta.append(f"может: {compact(clean(h['can_say']), 120)}")
                if h.get("trigger"): meta.append(f"триггер: {compact(clean(h['trigger']), 160)}")
                if meta:
                    out.append("    " + "; ".join(meta))
            else:
                out.append(f"\n[{h['section']}] {compact(clean(h['fact']), 220)}")
                meta = []
                for k, label in (("knows", "кто"), ("type", "тип"), ("source", "источник"),
                                 ("since", "с"), ("can_say", "можно"), ("trigger", "триггер")):
                    if h.get(k):
                        meta.append(f"{label}: {compact(clean(h[k]), 120)}")
                if meta:
                    out.append("    " + "; ".join(meta))
        if obj.get("truncated"):
            out.append(f"\n… {obj['truncated']} history rows hidden; use --history N or --all")
        if obj.get("warnings"):
            out.append("\n! " + "; ".join(obj["warnings"]))
        return "\n".join(out)

    if cmd == "npc":
        out.append(f"# {obj['name']}")
        if obj["where"]:
            r = obj["where"][0]
            place = r.get("where_name") or r["where"]
            out.append(f"Где: {clean(place)} ({clean(r['since'])}); статус: {clean(r['status'])}")
        elif obj.get("card") and obj["card"]["fields"].get("Дом"):
            out.append(f"Где: не в текущей сцене; home: {clean(obj['card']['fields']['Дом'])}")
        else:
            out.append("Где: нет строки в STATE → Где кто")
        nk = obj.get("name_known")
        if nk is True:
            out.append("Имя в прозе: можно")
        elif nk is False:
            out.append("Имя в прозе: нельзя — роль/описание")
        else:
            out.append("Имя в прозе: флаг не задан — сверь PLAYER-BRIEF")
        card = obj["card"]
        if not card:
            out.append("Карточка: не найдена в NPC-CAST")
        else:
            out.append(f"Карточка: {card['title']}")
            for k in ("Роль", "Хочет", "Тайна", "Цена", "При отказе", "Статблок", "Речь"):
                if k in card["fields"]:
                    out.append(f"  {k}: {compact(clean(card['fields'][k]), 260)}")
        if obj["knowledge"]:
            out.append(f"Знает: current {obj.get('current_count', 0)}, history {obj.get('history_count', 0)}; показаны последние")
            for h in obj["knowledge"]:
                mark = " [hist]" if h.get("history") else ""
                if h["shape"] == "npc-centric":
                    for f in h["facts"][:5]:
                        out.append(f"  • {compact(clean(f), 160)}{mark}")
                    if h.get("trigger"):
                        out.append(f"    триггер: {compact(clean(h['trigger']), 160)}")
                else:
                    out.append(f"  • {compact(clean(h['fact']), 180)}{mark}")
        else:
            out.append("Знает: нет строк в KNOWLEDGE")
        return "\n".join(out)

    if cmd == "place":
        return _render_place_brief(obj)

    if cmd == "scene":
        if obj.get("scene"):
            return _render_scene_brief(obj)
        out.append("## " + (f"Сцена / {obj['loc']}" if obj["loc"] else "Сцена"))
        for h in obj["header"]:
            out.append(compact(clean(h), 240))
        for label, key, rows in (("Время", "time", 4), ("Сейчас", "situation", 3),
                                 ("Часы", "clocks", 6),
                                 ("Задачи", "tasks", 5), ("Недавно", "recent", 6)):
            if not obj[key]:
                continue
            if key == "time":
                if obj[key]:
                    out.append(f"\n{label}:")
                    out.append("  - " + obj[key])
                continue
            rendered = fmt_section(obj[key], rows, 140)
            if not rendered:
                continue
            out.append(f"\n{label}:")
            for line in rendered:
                out.append("  " + line)
        if obj["loc"]:
            out.append(f"\nЗдесь ({len(obj['who_here'])}):")
            for r in obj["who_here"]:
                hidden = " [имя скрыто]" if r.get("name_known") is False else ""
                out.append(f"  - {clean(r['who'])} — {clean(r['status'])}{hidden}")
            if obj["clues_here"]:
                out.append(f"Улики здесь ({len(obj['clues_here'])}):")
                for c in obj["clues_here"]:
                    out.append(f"  - {c['title']}")
        return "\n".join(out)

    if cmd == "brief-facts":
        if not obj["items"]:
            return "no facts matched"
        out = [f"PLAYER-BRIEF: {obj['query'] or 'все разделы'}"]
        for item in obj["items"]:
            out.append(f"\n## {item['title']}")
            for line in item["body"]:
                out.append("  " + compact(line, 260))
        return "\n".join(out)

    if cmd == "clue":
        items = obj["items"]
        if obj.get("place"):
            out.append(f"# {obj['place']['name']} ({', '.join(obj['place']['ids'])})")
        if obj.get("who_here"):
            who = "; ".join(f"{clean(r['who'])} ({r['id']})" +
                            (f" — {clean(r['status'])}" if r["status"] else "")
                            for r in obj["who_here"])
            out.append(f"Здесь: {who}")
        elif obj.get("place"):
            out.append("Здесь: именованных НПЦ нет")
        if not items:
            out.append("Улик: 0")
            return "\n".join(out)
        extra = ""
        if obj.get("place"):
            extra = (f" — в комнате {obj.get('loc_count', 0)}, "
                     f"при НПЦ {obj.get('npc_count', 0)}")
        out.append(f"Улик: {len(items)}{extra}")
        for c in items:
            out.append(f"\n## {c['title']}")
            if c.get("carrier"):
                out.append(f"  Носитель: {compact(clean(c['carrier']), 160)}")
            fields = c.get("fields") or {}
            shown: set[str] = set()
            for prefixes, label in ((("локац",), "Локация"),
                                    (("где",), "Где"),
                                    (("как",), "Как"),
                                    (("цена", "что стоит"), "Цена"),
                                    (("что открывает", "открывает"), "Открывает"),
                                    (("если не",), "Если не найден")):
                for key, value in fields.items():
                    nk = norm(key)
                    if key in shown or not clean(value):
                        continue
                    if any(nk.startswith(p) for p in prefixes):
                        out.append(f"  {label}: {compact(clean(value), 240)}")
                        shown.add(key)
                        break
        return "\n".join(out)

    if cmd == "transcript":
        if obj["mode"] == "last":
            m = obj.get("marker")
            tag = ""
            if m:
                tag = f" [{m['time']} | {m['place']}"
                if m.get("scene"):
                    tag += f" | {m['scene']}"
                tag += "]"
            out.append("Последняя заявка" + tag)
            for p in obj["player"]:
                out.append("  " + compact(p, 400))
            if obj["reply"]:
                out.append("Ответ DM:")
                for r in obj["reply"][:6]:
                    out.append("  " + compact(r, 300))
            else:
                out.append("Ответ DM: нет — обмен не закрыт")
            return "\n".join(out)
        if obj["mode"] == "tail":
            return "\n".join(obj["lines"])
        if obj["mode"] == "check":
            head = "OK" if obj["ok"] else "WARN"
            out.append(f"{head}: markers {obj['markers']}, malformed {len(obj['malformed'])}")
            if obj["places"]:
                out.append("places: " + ", ".join(obj["places"]))
            if obj["first"]:
                out.append(f"first: {obj['first']['time']} | {obj['first']['place']}")
            if obj["last"]:
                out.append(f"last: {obj['last']['time']} | {obj['last']['place']}")
            for m in obj["malformed"][:5]:
                out.append(f"  line {m['line']}: {compact(m['text'], 160)}")
            return "\n".join(out)
        if not obj["hits"]:
            return "no matches"
        out.append(f"matches: {len(obj['hits'])} / lines {obj['total_lines']}")
        for h in obj["hits"]:
            m = h.get("meta")
            tag = ""
            if m:
                tag = f"[{m['time']} | {m['place']}"
                if m.get("scene"):
                    tag += f" | {m['scene']}"
                tag += "] "
            out.append(f"{h['line']}: {tag}{compact(h['text'], 300)}")
        return "\n".join(out)

    if cmd == "validate":
        head = "OK" if obj["ok"] else "FAILED"
        out.append(f"{head}: {obj['module']}")
        for k, v in obj["info"].items():
            out.append(f"  {k}: {v}")
        for e in obj["errors"]:
            out.append(f"ERROR: {e}")
        for w in obj["warnings"]:
            out.append(f"WARN: {w}")
        return "\n".join(out)

    return json.dumps(obj, ensure_ascii=False, indent=2)


# ── CLI ────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="brief.py",
        description="Read a campaign module through compact, task-level queries.",
        epilog="Examples:\n"
               "  brief.py --module Geuk/4-iron-tooth_v2 npc \"Дагна\"\n"
               "  brief.py --module Geuk/4-iron-tooth_v2 where --loc \"Скит\"\n"
               "  brief.py --module Geuk/4-iron-tooth_v2 transcript tail 50",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--module", help="path to the module directory")
    p.add_argument("--campaign", help="campaign name (uses GM_CAMPAIGN_ROOT or cwd)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("where", help="rows from STATE → Где кто")
    s.add_argument("--npc", help="filter by name")
    s.add_argument("--loc", help="filter by location id/name")
    s.add_argument("--with-children", action="store_true", help="include sub-places")
    s.set_defaults(func=cmd_where)

    s = sub.add_parser("know", help="what an NPC knows")
    s.add_argument("npc")
    s.add_argument("--fact", help="filter by fact substring")
    s.add_argument("--history", type=int, default=None,
                   help="how many recent history rows to include (default 0)")
    s.add_argument("--all", action="store_true", help="include the whole history log")
    s.set_defaults(func=cmd_know)

    s = sub.add_parser("npc", help="one compact NPC brief")
    s.add_argument("npc")
    s.set_defaults(func=cmd_npc)

    s = sub.add_parser("scene", help="compact scene brief")
    s.add_argument("scene", nargs="?",
                   help="scene id/name/number; omit to read STATE + --loc")
    s.add_argument("--loc", help="also list who and what clues are here")
    s.add_argument("--with-children", action="store_true", help="include sub-places")
    s.set_defaults(func=cmd_scene)

    s = sub.add_parser("place", help="place card + transitions + who/items/clues")
    s.add_argument("place")
    s.add_argument("--with-children", action="store_true")
    s.set_defaults(func=cmd_place)

    s = sub.add_parser("brief-facts", help="sections of PLAYER-BRIEF")
    s.add_argument("--loc", help="place substring")
    s.add_argument("--npc", help="NPC substring")
    s.add_argument("--query", help="any substring")
    s.set_defaults(func=cmd_brief_facts)

    s = sub.add_parser("clue", help="clue map entries")
    s.add_argument("--loc", help="filter by location; includes clues carried by NPCs here")
    s.add_argument("--npc", help="filter by carrier (npc id or name)")
    s.add_argument("--query", help="filter by any substring")
    s.add_argument("--with-children", action="store_true",
                   help="clue --loc also covers sub-places")
    s.set_defaults(func=cmd_clue)

    s = sub.add_parser("transcript", help="tail, last, grep or check TRANSCRIPT")
    s.add_argument("mode", choices=("tail", "last", "grep", "check"))
    s.add_argument("value", nargs="?", help="line count for tail, pattern for grep")
    s.add_argument("--place", help="filter by place id/name")
    s.add_argument("--scene", help="filter by scene")
    s.add_argument("--who", help="filter by participant")
    s.add_argument("--since", help="timestamp 'd10 20:00'")
    s.add_argument("--until", help="timestamp 'd10 23:00'")
    s.add_argument("--limit", type=int, default=20, help="max grep hits (default 20)")
    s.add_argument("--strict", action="store_true", help="check: fail without markers")
    s.set_defaults(func=cmd_transcript)

    s = sub.add_parser("validate", help="check table shapes and sizes")
    s.set_defaults(func=cmd_validate)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    mod = resolve_module(args.module, args.campaign)
    if args.cmd == "transcript":
        if args.mode == "tail":
            args.n = int(args.value) if args.value else 40
        elif args.mode == "grep":
            args.pattern = args.value or "."
    obj = args.func(args, mod)
    if args.json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        print(render(obj))
    if args.cmd == "validate" and not obj["ok"]:
        return 1
    if args.cmd == "transcript" and args.mode == "check" and args.strict and not obj["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
