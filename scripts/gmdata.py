#!/usr/bin/env python3
"""
gmdata.py — entity registries, time and "who is where", all in Markdown.

Storage:
  registry/npcs/<id>.md      one NPC per file: front matter + prose
  registry/places/<id>.md    one place per file: front matter + prose
  registry/scenes/<id>.md    one scene per file: front matter + scene card
  registry/clocks/<id>.md    one clock per file: value/max and step table
  STATE.md                   ## Время and ## Где кто tables (canonical)
  TIME-LOG.md                append-only list of time changes
  MOVES.md                   append-only list of NPC movements

No JSON state, no undo history: `put` replaces one file atomically, and the
module backup is the recovery path.
"""
from __future__ import annotations

import heapq
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

KINDS = {"npc": "npcs", "place": "places", "scene": "scenes", "clock": "clocks"}
ID_PREFIX = {"npc": "npc-", "place": "loc-", "scene": "scene-", "clock": "clock-"}
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
TS_RE = re.compile(r"^d(\d{1,5})\s+(\d{1,2}):(\d{2})$")
TIME_RE = re.compile(r"^\*\*(?:Time|Время):\*\*\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
DAY_MIN = 24 * 60


class GmError(Exception):
    """A data problem the caller must not ignore."""


# ── text / files ────────────────────────────────────────────────────────────

def read_text(path: Path) -> str:
    if not path.exists():
        raise GmError(f"not found: {path}")
    try:
        from utf8io import read_text as _read
        return _read(path)
    except Exception:
        return path.read_text(encoding="utf-8")


def read_or_empty(path: Path) -> str:
    return read_text(path) if path.exists() else ""


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def append_line(path: Path, line: str, title: str) -> None:
    if not path.exists():
        atomic_write(path, f"# {title}\n\n")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line.rstrip() + "\n")


# ── front matter ────────────────────────────────────────────────────────────

def _parse_scalar(raw: str):
    raw = raw.strip()
    if not raw:
        return ""
    if raw[0] in '[{"' or raw in ("true", "false", "null"):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [x.strip().strip("\"'") for x in inner.split(",") if x.strip()]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return raw


def _dump_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    text = str(value)
    if "\n" in text:
        raise GmError("front matter value must be single-line; put prose in the body")
    return text


def parse_front_matter(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise GmError("missing '---' front matter")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise GmError("front matter is not closed with '---'")
    meta: dict = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise GmError(f"bad front matter line: {line!r}")
        key, raw = line.split(":", 1)
        key = key.strip()
        if not key:
            raise GmError(f"empty key in front matter: {line!r}")
        meta[key] = _parse_scalar(raw)
    body = "\n".join(lines[end + 1:]).lstrip("\n")
    return meta, body


def dump_front_matter(meta: dict, body: str) -> str:
    order = ["id", "kind", "name", "aliases", "status", "type", "parent",
             "role", "faction", "home", "region", "tags", "updated"]
    keys = [k for k in order if k in meta] + [k for k in meta if k not in order]
    out = ["---"]
    for k in keys:
        out.append(f"{k}: {_dump_scalar(meta[k])}")
    out.append("---")
    return "\n".join(out) + "\n\n" + body.strip() + "\n"


# ── Markdown tables and sections ────────────────────────────────────────────

def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def is_sep(line: str) -> bool:
    if "|" not in line:
        return False
    cells = split_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in cells if c.strip())


def _esc(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_table(headers: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(_esc(h) for h in headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        cells = [_esc(row[i]) if i < len(row) else "" for i in range(len(headers))]
        out.append("| " + " | ".join(cells) + " |")
    return out


def parse_tables(text: str) -> list[dict]:
    lines = text.splitlines()
    tables: list[dict] = []
    section = ""
    i = 0
    while i < len(lines):
        m = HEADING_RE.match(lines[i])
        if m:
            section = m.group(2).strip()
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and is_sep(lines[i + 1]):
            header = split_row(lines[i])
            rows: list[list[str]] = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                if not is_sep(lines[j]):
                    rows.append(split_row(lines[j]))
                j += 1
            tables.append({"section": section, "header": header, "rows": rows})
            i = j
            continue
        i += 1
    return tables


def find_table(text: str, section: str, required: tuple[str, ...]) -> dict | None:
    for t in parse_tables(text):
        if section and t["section"].strip().lower() != section.strip().lower():
            continue
        heads = [h.strip().lower() for h in t["header"]]
        if all(any(req in h for h in heads) for req in required):
            return t
    return None


def _section_span(lines: list[str], title: str) -> tuple[int, int] | None:
    target = title.strip().lower()
    start = None
    level = 0
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if not m:
            continue
        if start is None:
            if m.group(2).strip().lower() == target:
                start = i
                level = len(m.group(1))
        elif len(m.group(1)) <= level:
            return start, i
    if start is not None:
        return start, len(lines)
    return None


def replace_section(text: str, title: str, body: list[str],
                    base_title: str = "STATE") -> str:
    lines = text.splitlines()
    span = _section_span(lines, title)
    if span:
        start, end = span
        new = lines[:start + 1] + [""] + body + [""] + lines[end:]
    else:
        base = lines if lines else [f"# {base_title}"]
        new = base + ["", f"## {title}", ""] + body
    return "\n".join(new).strip("\n") + "\n"


# ── time ────────────────────────────────────────────────────────────────────

def parse_ts(value: str) -> int:
    m = TS_RE.match(str(value).strip())
    if not m:
        raise GmError(f"bad timestamp {value!r}; expected 'd12 18:00'")
    day, hour, minute = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (0 <= hour <= 23) or not (0 <= minute <= 59):
        raise GmError(f"bad time {value!r}: hour 0-23, minute 0-59")
    return day * DAY_MIN + hour * 60 + minute


def format_ts(minutes: int) -> str:
    day, rest = divmod(int(minutes), DAY_MIN)
    hour, minute = divmod(rest, 60)
    return f"d{day} {hour:02d}:{minute:02d}"


def period(hour: int) -> str:
    if 5 <= hour < 12:
        return "утро"
    if 12 <= hour < 17:
        return "день"
    if 17 <= hour < 22:
        return "вечер"
    return "ночь"


def parse_duration(value) -> int:
    """Parse '5м', '2ч 30м', '3д' or a bare number of minutes."""
    s = str(value).strip().lower().replace(" ", "")
    if not s:
        raise GmError("empty duration")
    if s.isdigit():
        return int(s)
    m = re.fullmatch(r"(?:(\d+)(?:д|d))?(?:(\d+)(?:ч|h))?(?:(\d+)(?:м|мин|m))?", s)
    if not m or not any(m.groups()):
        raise GmError(f"bad duration {value!r}; use '5м', '2ч 30м' or '3д'")
    days, hours, minutes = (int(x) if x else 0 for x in m.groups())
    return days * 1440 + hours * 60 + minutes


def format_duration(minutes: int) -> str:
    minutes = int(minutes)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    parts = []
    if days:
        parts.append(f"{days}д")
    if hours:
        parts.append(f"{hours}ч")
    if mins or not parts:
        parts.append(f"{mins}м")
    return " ".join(parts)


def header_time(text: str) -> str:
    m = TIME_RE.search(text)
    return m.group(1).strip() if m else ""


def set_header_time(text: str, value: str) -> str:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if TIME_RE.match(line):
            lines[i] = f"**Time:** {value}"
            return "\n".join(lines).strip("\n") + "\n"
    if not lines:
        lines = ["# STATE", ""]
    idx = 0
    while idx < len(lines):
        s = lines[idx].strip()
        if not s or s.startswith("#") or s.startswith("**"):
            idx += 1
            continue
        break
    lines.insert(idx, f"**Time:** {value}")
    return "\n".join(lines).strip("\n") + "\n"


class TimeStore:
    def __init__(self, module: Path):
        self.module = module
        self.path = module / "STATE.md"
        self.state = module / "state"
        self.split = self.state.is_dir()
        self.log = self.state / "TIME-LOG.md" if self.split else module / "TIME-LOG.md"

    def load(self) -> dict:
        text = read_or_empty(self.path)
        raw = header_time(text)
        if not raw:
            raise GmError(f"{self.path}: no '**Time:** dN HH:MM' header (run 'time init')")
        try:
            total = parse_ts(raw)
        except GmError:
            raise GmError(f"{self.path}: bad **Time:** value {raw!r}") from None
        day, rest = divmod(total, DAY_MIN)
        hour, minute = divmod(rest, 60)
        return {"day": day, "hour": hour, "minute": minute, "note": period(hour)}

    def now(self) -> int:
        d = self.load()
        return d["day"] * DAY_MIN + d["hour"] * 60 + d["minute"]

    def _write(self, total: int) -> None:
        text = read_or_empty(self.path)
        atomic_write(self.path, set_header_time(text, format_ts(total)))

    def init(self, day: int, hour: int, minute: int = 0, note: str = "") -> dict:
        text = read_or_empty(self.path)
        existing = header_time(text)
        if existing:
            if self.log.exists():
                raise GmError(f"{self.path}: **Time:** already exists and TIME-LOG is present; "
                              f"use 'time set'")
            total = parse_ts(existing)
            append_line(self.log, f"- {format_ts(total)} — init ({note or 'start'})",
                        "TIME-LOG")
            return self.load()
        if find_table(text, "Время", ("день", "час")):
            raise GmError(f"{self.path}: legacy '## Время' table; "
                          f"replace it with '**Time:** dN HH:MM' first")
        total = day * DAY_MIN + hour * 60 + minute
        self._write(total)
        append_line(self.log, f"- {format_ts(total)} — init ({note or period(hour)})",
                    "TIME-LOG")
        return self.load()

    def set(self, day: int, hour: int, minute: int = 0, force: bool = False,
            reason: str = "") -> dict:
        old_min = self.now()
        new_min = day * DAY_MIN + hour * 60 + minute
        if new_min < old_min and not force:
            raise GmError(f"time cannot go backwards: {format_ts(old_min)} → {format_ts(new_min)}; use --force")
        self._write(new_min)
        if new_min >= old_min:
            delta = new_min - old_min
            append_line(
                self.log,
                f"- {format_ts(old_min)} → {format_ts(new_min)} "
                f"(+{format_duration(delta)}) — set: {reason or 'set'}",
                "TIME-LOG",
            )
        else:
            # A backward correction is not an in-fiction segment; keep it
            # visible but out of the segment chain (`--force` only).
            append_line(
                self.log,
                f"- {format_ts(new_min)} — set (назад): {format_ts(old_min)} → "
                f"{format_ts(new_min)}" + (f" ({reason})" if reason else ""),
                "TIME-LOG",
            )
        return self.load()

    def advance(self, hours: int = 0, minutes: int = 0, reason: str = "",
                event: str = "advance") -> dict:
        delta = hours * 60 + minutes
        if delta <= 0:
            raise GmError("advance needs a positive --hours/--minutes")
        old_min = self.now()
        new_min = old_min + delta
        self._write(new_min)
        label = event.strip() or "advance"
        append_line(self.log,
                    f"- {format_ts(old_min)} → {format_ts(new_min)} "
                    f"(+{format_duration(delta)}) — {label}: {reason or label}",
                    "TIME-LOG")
        return self.load()

    def history(self, limit: int = 20) -> list[str]:
        if not self.log.exists():
            return []
        lines = [ln for ln in read_text(self.log).splitlines()
                 if ln.strip().startswith("-")]
        return lines[-limit:]

    def verify(self) -> dict:
        errors: list[str] = []
        warnings: list[str] = []
        if not self.log.exists():
            return {"ok": False, "errors": ["TIME-LOG.md not found"],
                    "warnings": [], "segments": 0}
        lines = [ln.strip() for ln in read_text(self.log).splitlines()
                 if ln.strip().startswith("-")]
        if not lines:
            return {"ok": False, "errors": ["TIME-LOG.md has no records"],
                    "warnings": [], "segments": 0}
        segments: list[tuple[str, str, str]] = []
        init = None
        for line in lines:
            m = re.match(r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+—\s+init\b", line)
            if m:
                init = format_ts(parse_ts(m.group(1)))
                continue
            m = re.match(r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+→\s+"
                         r"(d\d+\s+\d{1,2}:\d{2})\s+\(\+[^)]+\)\s+—\s+"
                         r"([^:]+):\s*(.*)$", line)
            if m:
                segments.append((format_ts(parse_ts(m.group(1))),
                                 format_ts(parse_ts(m.group(2))), m.group(3).strip()))
                continue
            m = re.match(r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+—\s+advance\s+"
                         r"\+[^:]+:\s+(d\d+\s+\d{1,2}:\d{2})\s+→\s+"
                         r"(d\d+\s+\d{1,2}:\d{2})", line)
            if m:
                segments.append((format_ts(parse_ts(m.group(2))),
                                 format_ts(parse_ts(m.group(3))), "advance"))
                warnings.append("TIME-LOG uses the legacy 'advance' format; "
                                "new entries should be 'start → end (+duration) — event: reason'")
        if init is None:
            errors.append("TIME-LOG has no init record")
        if not segments:
            try:
                if init != format_ts(self.now()):
                    errors.append("TIME-LOG has no time segments")
            except GmError as e:
                errors.append(str(e))
        for i, (start, end, event) in enumerate(segments):
            if parse_ts(end) < parse_ts(start):
                errors.append(f"segment {i + 1}: end before start ({start} → {end})")
            if i and segments[i - 1][1] != start:
                errors.append(f"segment {i + 1}: gap/overlap {segments[i - 1][1]} → {start}")
            if not event:
                errors.append(f"segment {i + 1}: missing event")
        if init is not None and segments and init != segments[0][0]:
            errors.append(f"first segment starts at {segments[0][0]}, init is {init}")
        try:
            now = format_ts(self.now())
            if segments and segments[-1][1] != now:
                errors.append(f"last segment ends at {segments[-1][1]}, STATE is {now}")
        except GmError as e:
            errors.append(str(e))
        return {"ok": not errors, "errors": errors, "warnings": warnings,
                "segments": len(segments)}


# ── entities ────────────────────────────────────────────────────────────────

@dataclass
class Entity:
    id: str
    kind: str
    meta: dict
    body: str
    path: Path

    @property
    def name(self) -> str:
        return str(self.meta.get("name") or self.id)

    @property
    def aliases(self) -> list[str]:
        a = self.meta.get("aliases") or []
        return [str(x) for x in a] if isinstance(a, list) else [str(a)]


class Registry:
    def __init__(self, module: Path):
        self.module = module
        self.root = module / "registry"
        self.cache: dict[str, dict[str, Entity]] = {}

    def dir(self, kind: str) -> Path:
        if kind not in KINDS:
            raise GmError(f"unknown kind {kind!r}; expected npc, place, scene or clock")
        return self.root / KINDS[kind]

    def load(self, kind: str) -> dict[str, Entity]:
        if kind in self.cache:
            return self.cache[kind]
        out: dict[str, Entity] = {}
        d = self.dir(kind)
        if d.exists():
            for path in sorted(d.glob("*.md")):
                if path.name.startswith("."):
                    continue
                meta, body = parse_front_matter(read_text(path))
                eid = str(meta.get("id") or "").strip()
                if not eid:
                    raise GmError(f"{path}: missing 'id' in front matter")
                if not ID_RE.match(eid):
                    raise GmError(f"{path}: bad id {eid!r}")
                if meta.get("kind") not in (None, kind):
                    raise GmError(f"{path}: kind {meta.get('kind')!r} in a {kind} directory")
                if path.stem != eid:
                    raise GmError(f"{path}: filename must equal id ({eid}.md)")
                out[eid] = Entity(eid, kind, meta, body, path)
        self.cache[kind] = out
        return out

    def get(self, kind: str, eid: str) -> Entity:
        entities = self.load(kind)
        if eid not in entities:
            raise GmError(f"{kind} not found: {eid}")
        return entities[eid]

    def find(self, kind: str, query: str) -> list[Entity]:
        q = query.strip().lower()
        hits = []
        for e in self.load(kind).values():
            blob = " ".join([e.id, e.name] + e.aliases).lower()
            if q in blob:
                hits.append(e)
        return sorted(hits, key=lambda e: (e.name.lower(), e.id))

    def resolve(self, kind: str, query: str) -> Entity:
        """Exact ID, then exact name/alias, then a unique substring match."""
        entities = self.load(kind)
        q = query.strip()
        if q in entities:
            return entities[q]
        exact = [e for e in entities.values()
                 if e.name.casefold() == q.casefold()
                 or q.casefold() in [a.casefold() for a in e.aliases]]
        if len(exact) == 1:
            return exact[0]
        hits = self.find(kind, q)
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise GmError(f"{kind} not found: {query!r}; try '{kind} list'")
        shown = ", ".join(f"{e.id} ({e.name})" for e in hits[:8])
        more = f" (+{len(hits) - 8} more)" if len(hits) > 8 else ""
        raise GmError(f"ambiguous {kind} {query!r}: {shown}{more}")

    def list(self, kind: str, status: str | None = None, tag: str | None = None,
             parent: str | None = None) -> list[Entity]:
        out = []
        for e in self.load(kind).values():
            if status and str(e.meta.get("status", "")) != status:
                continue
            if tag and tag not in (e.meta.get("tags") or []):
                continue
            if parent and str(e.meta.get("parent", "")) != parent:
                continue
            out.append(e)
        return sorted(out, key=lambda e: (e.name.lower(), e.id))

    def put(self, kind: str, meta: dict, body: str) -> Entity:
        eid = str(meta.get("id") or "").strip()
        if not eid:
            raise GmError("front matter must contain 'id'")
        if not ID_RE.match(eid):
            raise GmError(f"bad id {eid!r}: lowercase letters, digits, hyphen")
        prefix = ID_PREFIX.get(kind)
        if prefix and not eid.startswith(prefix):
            raise GmError(f"id {eid!r} must start with '{prefix}'")
        meta = dict(meta)
        meta["kind"] = kind
        if not meta.get("name"):
            raise GmError("front matter must contain 'name'")
        path = self.dir(kind) / f"{eid}.md"
        atomic_write(path, dump_front_matter(meta, body))
        self.cache.pop(kind, None)
        return self.get(kind, eid)

    def tree(self) -> str:
        places = self.load("place")
        children: dict[str | None, list[Entity]] = {}
        for e in places.values():
            parent = str(e.meta.get("parent") or "") or None
            children.setdefault(parent, []).append(e)
        for kids in children.values():
            kids.sort(key=lambda e: (str(e.meta.get("type", "")), e.name.lower()))
        lines: list[str] = []
        seen: set[str] = set()

        def walk(parent: str | None, depth: int) -> None:
            for e in children.get(parent, []):
                if e.id in seen:
                    lines.append("  " * depth + f"{e.name} ({e.id}) [cycle]")
                    continue
                seen.add(e.id)
                lines.append("  " * depth + f"{e.name} ({e.id}, {e.meta.get('type', '?')})")
                walk(e.id, depth + 1)

        walk(None, 0)
        for e in sorted(places.values(), key=lambda x: x.name.lower()):
            if e.id not in seen:
                lines.append(f"{e.name} ({e.id}) [orphan]")
        return "\n".join(lines)


# ── map / transitions ───────────────────────────────────────────────────────

MAP_HEADERS = ["От", "До", "Время", "Тип", "Опасность", "Условие", "Обратно"]


class MapStore:
    def __init__(self, module: Path):
        self.module = module
        self.path = module / "MAP.md"

    def load(self) -> list[dict]:
        text = read_or_empty(self.path)
        t = find_table(text, "Переходы", ("от", "до"))
        if not t:
            return []
        headers = [h.strip().lower() for h in t["header"]]

        def idx(*names):
            for name in names:
                for i, h in enumerate(headers):
                    if h == name or h.startswith(name):
                        return i
            return None

        i_from = idx("от")
        i_to = idx("до")
        i_time = idx("время") or idx("минут")
        i_type = idx("тип")
        i_danger = idx("опасность")
        i_cond = idx("условие")
        i_back = idx("обратно")
        out = []
        for row in t["rows"]:
            def c(i):
                return row[i].strip() if i is not None and i < len(row) else ""

            def val(i):
                s = c(i)
                return "" if s in ("—", "-") else s

            try:
                minutes = parse_duration(c(i_time))
            except GmError:
                minutes = 0
            back = c(i_back).lower()
            out.append({
                "from": c(i_from), "to": c(i_to), "minutes": minutes,
                "type": val(i_type), "danger": val(i_danger), "condition": val(i_cond),
                "bidi": back not in ("нет", "no", "false", "0", "-", "—"),
            })
        return out

    def _write(self, edges: list[dict]) -> None:
        body = render_table(MAP_HEADERS, [
            [e["from"], e["to"], format_duration(e["minutes"]), e["type"], e["danger"],
             e["condition"], "да" if e["bidi"] else "нет"]
            for e in edges
        ])
        text = read_or_empty(self.path)
        atomic_write(self.path, replace_section(text, "Переходы", body, base_title="MAP"))

    def add(self, from_: str, to: str, minutes: int, type_: str = "",
            danger: str = "", condition: str = "", bidi: bool = True) -> list[dict]:
        if minutes <= 0:
            raise GmError("minutes must be positive")
        if from_ == to:
            raise GmError("self-transition is not allowed; use a separate node")
        edges = self.load()
        key = (from_, to, type_)
        edges = [e for e in edges if (e["from"], e["to"], e["type"]) != key]
        edges.append({"from": from_, "to": to, "minutes": minutes, "type": type_,
                      "danger": danger, "condition": condition, "bidi": bidi})
        self._write(edges)
        return edges

    def remove(self, from_: str, to: str, type_: str | None = None) -> int:
        edges = self.load()
        before = len(edges)
        edges = [e for e in edges if not (
            e["from"] == from_ and e["to"] == to and
            (type_ is None or e["type"] == type_))]
        self._write(edges)
        return before - len(edges)

    def list(self, from_: str | None = None, to: str | None = None) -> list[dict]:
        edges = self.load()
        if from_:
            edges = [e for e in edges if e["from"] == from_]
        if to:
            edges = [e for e in edges if e["to"] == to]
        return edges

    def _adj(self) -> dict[str, list[tuple[str, int, dict]]]:
        adj: dict[str, list[tuple[str, int, dict]]] = {}
        for e in self.load():
            adj.setdefault(e["from"], []).append((e["to"], e["minutes"], e))
            if e["bidi"]:
                adj.setdefault(e["to"], []).append((e["from"], e["minutes"], e))
        for v in adj.values():
            v.sort(key=lambda x: (x[1], x[0]))
        return adj

    def route(self, start: str, goal: str) -> dict | None:
        if start == goal:
            return {"path": [start], "minutes": 0, "edges": [], "danger": []}
        adj = self._adj()
        if start not in adj:
            return None
        dist = {start: 0}
        hops = {start: 0}
        prev: dict[str, tuple[str, dict]] = {}
        pq = [(0, 0, start)]
        while pq:
            d, h, u = heapq.heappop(pq)
            if u == goal:
                break
            if d != dist.get(u) or h != hops.get(u):
                continue
            for v, w, e in adj.get(u, []):
                nd, nh = d + w, h + 1
                if (nd, nh) < (dist.get(v, 10**18), hops.get(v, 10**18)):
                    dist[v], hops[v] = nd, nh
                    prev[v] = (u, e)
                    heapq.heappush(pq, (nd, nh, v))
        if goal not in dist:
            return None
        path = [goal]
        edges = []
        cur = goal
        while cur != start:
            u, e = prev[cur]
            edges.append(e)
            path.append(u)
            cur = u
        path.reverse()
        edges.reverse()
        dangers: list[str] = []
        for e in edges:
            if e.get("danger") and e["danger"] not in dangers:
                dangers.append(e["danger"])
        return {"path": path, "minutes": dist[goal], "edges": edges, "danger": dangers}


# ── where ───────────────────────────────────────────────────────────────────

WHERE_HEADERS = ["ID", "НПЦ", "Место", "С момента", "Статус", "Источник"]


class WhereStore:
    def __init__(self, module: Path):
        self.module = module
        self.state = module / "state"
        self.split = self.state.is_dir()
        self.path = self.state / "WHERE.md" if self.split else module / "STATE.md"
        self.log = self.state / "MOVES.md" if self.split else module / "MOVES.md"
        self.time = TimeStore(module)
        self.registry = Registry(module)

    def load(self) -> dict[str, dict]:
        text = read_or_empty(self.path)
        t = find_table(text, "Где кто", ("нпц", "место"))
        if t is None:
            t = find_table(text, "Где кто", ("кто", "где"))
        if not t:
            return {}
        headers = [h.strip().lower() for h in t["header"]]

        def idx(*names):
            for name in names:
                for i, h in enumerate(headers):
                    if h == name or h.startswith(name):
                        return i
            return None

        i_id = idx("id")
        i_name = idx("нпц", "кто")
        i_place = idx("место", "где")
        i_since = idx("с момента", "с какого")
        i_status = idx("статус")
        i_source = idx("источник")
        out: dict[str, dict] = {}
        for row in t["rows"]:
            def c(i):
                return row[i].strip() if i is not None and i < len(row) else ""
            eid = c(i_id)
            name = c(i_name)
            if not eid and not name:
                continue
            key = eid or name
            out[key] = {"id": eid, "name": name, "place": c(i_place),
                        "since": c(i_since), "status": c(i_status), "source": c(i_source)}
        return out

    def _write(self, rows: dict[str, dict]) -> None:
        ordered = sorted(rows.values(), key=lambda r: (r.get("name", "").lower(), r.get("id", "")))
        body = "\n".join(render_table(WHERE_HEADERS, [
            [r.get("id", ""), r.get("name", ""), r.get("place", ""),
             r.get("since", ""), r.get("status", ""), r.get("source", "")]
            for r in ordered
        ]))
        if self.split:
            text = (
                "# WHERE — текущие позиции\n\n"
                "> Единственный текущий источник. Пишет только `registry.py where`.\n"
                "> История — `MOVES.md`; стартовые позиции — `where seed`.\n\n"
                "## Где кто\n\n" + body
            )
            atomic_write(self.path, text)
            return
        text = read_or_empty(self.path)
        atomic_write(self.path, replace_section(text, "Где кто", body.splitlines()))

    def seed(self, rows: list[dict], at: str | None = None,
             reason: str = "start") -> dict[str, dict]:
        """Create state/WHERE.md and seed MOVES with the starting positions."""
        self.state.mkdir(parents=True, exist_ok=True)
        self.split = True
        self.path = self.state / "WHERE.md"
        self.log = self.state / "MOVES.md"
        now = self.time.now()
        at_min = parse_ts(at) if at else now
        out: dict[str, dict] = {}
        for item in rows:
            eid = str(item.get("id") or "")
            place = str(item.get("place") or "")
            self.registry.get("npc", eid)
            self.registry.get("place", place)
            out[eid] = {
                "id": eid,
                "name": str(item.get("name") or self.registry.get("npc", eid).name),
                "place": place,
                "since": format_ts(at_min),
                "status": str(item.get("status") or ""),
                "source": str(item.get("source") or reason),
            }
        self._write(out)
        self.log.unlink(missing_ok=True)
        for eid, rec in out.items():
            self._append(at_min, eid, "?", rec["place"], reason, "seed")
        return out

    def get(self, npc: str | None = None, place: str | None = None,
            with_children: bool = False) -> list[dict]:
        allowed: set[str] | None = None
        if place:
            allowed = {place}
            if with_children:
                try:
                    places = self.registry.load("place")
                    changed = True
                    while changed:
                        changed = False
                        for pid, e in places.items():
                            parent = str(e.meta.get("parent") or "")
                            if parent in allowed and pid not in allowed:
                                allowed.add(pid)
                                changed = True
                except GmError:
                    pass
        rows = self.load()
        out = []
        for eid, rec in rows.items():
            if npc and eid != npc and rec.get("name") != npc:
                continue
            if allowed is not None and rec.get("place") not in allowed:
                continue
            out.append({"npc": eid, **rec})
        return sorted(out, key=lambda r: (r.get("place", ""), r.get("npc", "")))

    def move(self, npc: str, place: str, at: str | None = None,
             reason: str = "", force: bool = False,
             status: str | None = None) -> dict:
        npc_e = self.registry.get("npc", npc)
        place_e = self.registry.get("place", place)
        now = self.time.now()
        at_min = parse_ts(at) if at else now
        if at_min > now:
            raise GmError(f"move is in the future: {format_ts(at_min)} > now {format_ts(now)}")
        rows = self.load()
        if any(not r.get("id") for r in rows.values()):
            raise GmError("legacy '## Где кто' table without ID; "
                          "migrate to 'ID | НПЦ | Место | ...' before move")
        old = rows.get(npc)
        old_since = parse_ts(old["since"]) if old and old.get("since") else None
        if old and old_since is not None and at_min < old_since and not force:
            raise GmError(f"{npc} already moved at {format_ts(old_since)}; "
                          f"cannot backdate to {format_ts(at_min)}; use --force")
        old_place = old.get("place") if old else None
        if old_place and old_place == place and not force:
            raise GmError(f"{npc} is already in {place}; use 'where status' for status only "
                          f"or 'where fix' for a correction")
        travel = None
        warnings: list[str] = []
        if old_place and old_place != place:
            edges = MapStore(self.module).load()
            if edges:
                route = MapStore(self.module).route(old_place, place)
                if route is None:
                    raise GmError(f"no route from {old_place} to {place}; "
                                  f"add it with 'link add'")
                travel = route["minutes"]
                if old_since is not None and at_min - old_since < travel:
                    warnings.append(f"route takes {travel} min, but only "
                                    f"{max(0, at_min - old_since)} min passed since last move; "
                                    f"advance time first")
        if old is not None and old.get("name"):
            rows.pop(old.get("id") or old.get("name"), None)
        rows[npc] = {"id": npc, "name": npc_e.name, "place": place,
                     "since": format_ts(at_min),
                     "status": status if status is not None else (old or {}).get("status", ""),
                     "source": reason,
                     "travel_minutes": travel,
                     "travel_checked": bool(at) and travel is not None,
                     "warnings": warnings}
        self._write(rows)
        self._append(at_min, npc, old_place or "?", place, reason, "move")
        return rows[npc]

    def _append(self, at_min: int, npc: str, old_place: str, place: str,
                reason: str, kind: str = "") -> None:
        tag = f"[{kind}] " if kind else ""
        append_line(self.log, f"- {format_ts(at_min)} — {npc}: {tag}{old_place} → {place}"
                              + (f" ({reason})" if reason else ""), "MOVES")

    def set_status(self, npc: str, status: str) -> dict:
        """Change only the status column; location and since stay put."""
        rows = self.load()
        old = rows.get(npc)
        if old is None or not old.get("id"):
            raise GmError(f"no where row for {npc!r}; use 'where move' first")
        old["status"] = status
        self._write(rows)
        return old

    def fix(self, npc: str, place: str, at: str | None = None,
            reason: str = "", status: str | None = None) -> dict:
        """Correct the current row without pretending a physical move happened."""
        self.registry.get("npc", npc)
        self.registry.get("place", place)
        now = self.time.now()
        at_min = parse_ts(at) if at else now
        if at_min > now:
            raise GmError(f"fix is in the future: {format_ts(at_min)} > now {format_ts(now)}")
        rows = self.load()
        old = rows.get(npc)
        old_place = old.get("place") if old else "?"
        rows[npc] = {"id": npc, "name": self.registry.get("npc", npc).name,
                     "place": place, "since": format_ts(at_min),
                     "status": status if status is not None else (old or {}).get("status", ""),
                     "source": reason, "travel_minutes": None,
                     "travel_checked": False, "warnings": []}
        self._write(rows)
        self._append(at_min, npc, old_place, place, reason, "fix")
        return rows[npc]

    def void(self, npc: str, at: str, reason: str = "") -> None:
        """Append a void marker; the table is not changed."""
        at_min = parse_ts(at)
        rows = self.load()
        old = rows.get(npc)
        self._append(at_min, npc, old.get("place", "?") if old else "?",
                     old.get("place", "?") if old else "?", reason, "void")

    def verify(self) -> dict:
        errors: list[str] = []
        warnings: list[str] = []
        rows = self.load()
        if not rows:
            return {"ok": True, "errors": [], "warnings": [], "moves": 0}
        if not self.log.exists():
            return {"ok": False, "errors": ["MOVES.md not found; every WHERE row needs a record"],
                    "warnings": [], "moves": 0}
        entries: dict[str, list[dict]] = {}
        for line in read_text(self.log).splitlines():
            m = re.match(
                r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+—\s+([a-z][a-z0-9-]*):\s+"
                r"(?:\[(seed|move|fix|void)\]\s+)?(\S+)\s+→\s+(\S+)(?:\s+\((.*)\))?",
                line.strip())
            if not m:
                continue
            kind = m.group(3) or "move"
            try:
                at = format_ts(parse_ts(m.group(1)))
            except GmError:
                continue
            entries.setdefault(m.group(2), []).append({
                "at": at, "kind": kind, "from": m.group(4), "to": m.group(5),
                "reason": m.group(6) or "",
            })
        for npc, evs in entries.items():
            prev = None
            for ev in evs:
                if ev["kind"] == "void":
                    continue
                if prev and ev["at"] < prev:
                    errors.append(f"where drift: {npc}: MOVES goes backwards {prev} → {ev['at']}")
                prev = ev["at"]
                if ev["kind"] == "move" and ev["from"] == ev["to"]:
                    errors.append(f"where drift: {npc}: no-op move at {ev['at']} ({ev['from']})")
        for eid, rec in rows.items():
            if not rec.get("id"):
                continue
            effective = [e for e in entries.get(eid, []) if e["kind"] != "void"]
            if not effective:
                errors.append(f"where drift: {eid}: no MOVES record")
                continue
            last = effective[-1]
            if last["to"] != rec.get("place") or last["at"] != rec.get("since"):
                errors.append(
                    f"where drift: {eid}: WHERE says {rec.get('place')}@{rec.get('since')}, "
                    f"MOVES ends {last['to']}@{last['at']}")
        # A status may describe a departure, but then the place must move too.
        # The escape hatch is an explicit off-screen marker in the status.
        left_re = re.compile(
            r"уш[её]л|ушл[иа]|уехал|ускакал|убежал|сбежал|скрылс"
            r"|вернул(?:ся|ась|ись|ось)|уходит|покинул|отступил|бежал",
            re.IGNORECASE)
        offscreen_re = re.compile(r"^(вне сцены|нет в сцене|за сценой|не в сцене)",
                                  re.IGNORECASE)
        for eid, rec in rows.items():
            status = (rec.get("status") or "").strip()
            place = rec.get("place") or ""
            if not status or not place.startswith("loc-"):
                continue
            if offscreen_re.match(status):
                continue
            if left_re.search(status):
                warnings.append(
                    f"where: {eid} still at {place} but its status says it left "
                    f"('{status[:50]}'); run 'where move' to the new place, or "
                    f"start the status with 'вне сцены' if the place is unknown")
            for loc_id in re.findall(r"loc-[a-z0-9-]+", status):
                if loc_id != place:
                    warnings.append(
                        f"where: {eid} status mentions {loc_id} but the row says "
                        f"{place}; align them")
        try:
            npc_ids = set(self.registry.load("npc"))
        except GmError:
            npc_ids = set()
        missing = sorted(npc_ids - {r.get("id") for r in rows.values() if r.get("id")})
        if missing:
            errors.append("where: no row for " + ", ".join(missing[:8]))
        return {"ok": not errors, "errors": errors, "warnings": warnings,
                "moves": sum(len(v) for v in entries.values())}

    def history(self, npc: str, limit: int = 10) -> list[str]:
        if not self.log.exists():
            return []
        lines = [ln for ln in read_text(self.log).splitlines()
                 if ln.strip().startswith("-") and npc in ln]
        return lines[-limit:]


# ── validation ──────────────────────────────────────────────────────────────

MOVE_LOG_RE = re.compile(r"^-\s+(d\d+\s+\d{1,2}:\d{2})\s+—\s+([a-z][a-z0-9-]*):", re.MULTILINE)


def move_log_keys(path: Path) -> set[tuple[str, str]] | None:
    """Return {(npc-id, canonical-ts)} from MOVES.md, or None when it is absent."""
    if not path.exists():
        return None
    keys: set[tuple[str, str]] = set()
    for m in MOVE_LOG_RE.finditer(read_text(path)):
        try:
            keys.add((m.group(2), format_ts(parse_ts(m.group(1)))))
        except GmError:
            continue
    return keys


def validate(module: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    info: dict = {}
    reg = Registry(module)
    try:
        npcs = reg.load("npc")
        places = reg.load("place")
    except GmError as e:
        return {"command": "validate", "ok": False, "errors": [str(e)],
                "warnings": [], "info": {}}
    info["npcs"] = len(npcs)
    info["places"] = len(places)

    for e in npcs.values():
        if not e.meta.get("name"):
            errors.append(f"{e.id}: missing name")
        home = e.meta.get("home")
        if home and str(home) not in places:
            warnings.append(f"{e.id}: home {home!r} does not exist in places")
        if "name_known" in e.meta and not isinstance(e.meta["name_known"], bool):
            warnings.append(f"{e.id}: name_known must be true/false")
    for e in places.values():
        parent = e.meta.get("parent")
        if parent and str(parent) not in places:
            errors.append(f"{e.id}: parent {parent!r} does not exist")
        if parent and str(parent) == e.id:
            errors.append(f"{e.id}: parent points to itself")
    for e in places.values():
        seen = {e.id}
        cur = e
        while cur.meta.get("parent"):
            pid = str(cur.meta["parent"])
            if pid in seen:
                errors.append(f"{e.id}: parent cycle via {pid}")
                break
            seen.add(pid)
            cur = places.get(pid)
            if not cur:
                break

    try:
        scenes = reg.load("scene")
    except GmError as e:
        errors.append(f"scene registry: {e}")
        scenes = {}
    info["scenes"] = len(scenes)
    numbers: dict[str, str] = {}
    for e in scenes.values():
        loc = str(e.meta.get("loc") or "")
        if not loc:
            warnings.append(f"{e.id}: no loc; scene has no room")
        elif loc not in places:
            errors.append(f"{e.id}: loc {loc!r} does not exist")
        status = str(e.meta.get("status") or "")
        if status and status not in ("planned", "active", "closed"):
            warnings.append(f"{e.id}: unknown status {status!r}")
        num = str(e.meta.get("number") or "").strip()
        if num:
            if num in numbers:
                warnings.append(f"{e.id}: scene number {num} already used by {numbers[num]}")
            else:
                numbers[num] = e.id
        clocks = e.meta.get("clocks") or []
        if not isinstance(clocks, list):
            clocks = [clocks]
        for cid in clocks:
            if not str(cid).startswith("clock-"):
                warnings.append(f"{e.id}: clock {cid!r} should use a clock-<name> id")

    try:
        clock_entities = reg.load("clock")
    except GmError as e:
        errors.append(f"clock registry: {e}")
        clock_entities = {}
    info["clocks"] = len(clock_entities)
    for e in clock_entities.values():
        try:
            value = int(e.meta.get("value", 0))
            maximum = int(e.meta.get("max"))
        except (TypeError, ValueError):
            errors.append(f"{e.id}: 'value' and 'max' must be integers")
            continue
        if maximum <= 0:
            errors.append(f"{e.id}: 'max' must be positive")
        elif value < 0 or value > maximum:
            errors.append(f"{e.id}: value {value} outside 0..{maximum}")
        table = find_table(e.body, "Шаги", ("шаг",))
        if table:
            steps = len([r for r in table["rows"] if any(c.strip() for c in r)])
            if steps != maximum:
                warnings.append(f"{e.id}: {steps} step rows for max {maximum}")
        elif maximum:
            warnings.append(f"{e.id}: no '## Шаги' table")
        status = str(e.meta.get("status") or "")
        if status and status not in ("active", "done", "paused"):
            warnings.append(f"{e.id}: unknown status {status!r}")
    for s in scenes.values():
        refs = s.meta.get("clocks") or []
        if not isinstance(refs, list):
            refs = [refs]
        for cid in refs:
            if clock_entities and str(cid) not in clock_entities:
                warnings.append(f"{s.id}: clock {cid!r} not found in registry/clocks")

    try:
        edges = MapStore(module).load()
        info["edges"] = len(edges)
        keys: set[tuple[str, str, str]] = set()
        incident: set[str] = set()
        for e in edges:
            if e["from"] not in places:
                errors.append(f"MAP: edge from unknown place {e['from']!r}")
            if e["to"] not in places:
                errors.append(f"MAP: edge to unknown place {e['to']!r}")
            if e["minutes"] <= 0:
                errors.append(f"MAP: {e['from']} → {e['to']} has non-positive minutes")
            key = (e["from"], e["to"], e["type"])
            if key in keys:
                warnings.append(f"MAP: duplicate edge {e['from']} → {e['to']} "
                                f"({e['type'] or 'no type'})")
            keys.add(key)
            incident.add(e["from"])
            incident.add(e["to"])
        for pid, p in places.items():
            if edges and pid not in incident and str(p.meta.get("type", "")) != "region":
                warnings.append(f"MAP: place {pid} has no transitions")
    except GmError as e:
        errors.append(f"MAP: {e}")

    try:
        tstore = TimeStore(module)
        now = tstore.now()
        info["now"] = format_ts(now)
        if tstore.split:
            tcheck = tstore.verify()
            errors.extend(tcheck["errors"])
            warnings.extend(tcheck["warnings"])
    except GmError as e:
        errors.append(str(e))
        now = None

    try:
        where = WhereStore(module).load()
        info["where"] = len(where)
        for key, rec in where.items():
            if not rec.get("id"):
                warnings.append(f"where: legacy row without ID ({rec.get('name', key)}); "
                                f"migrate to 'ID | НПЦ | Место | ...'")
                continue
            if rec["id"] not in npcs:
                errors.append(f"where: unknown npc {rec['id']!r}")
            if rec.get("place") not in places:
                errors.append(f"where: {rec['id']} is in unknown place {rec.get('place')!r}")
            try:
                since = parse_ts(rec.get("since", ""))
                if now is not None and since > now:
                    warnings.append(f"where: {rec['id']} has a future 'since' {rec.get('since')}")
            except GmError:
                errors.append(f"where: {rec['id']} has bad 'since' {rec.get('since')!r}")

        if where:
            check = WhereStore(module).verify()
            info["moves"] = check["moves"]
            errors.extend(check["errors"])
            warnings.extend(check["warnings"])
    except GmError as e:
        errors.append(str(e))

    return {"command": "validate", "ok": not errors, "errors": errors,
            "warnings": warnings, "info": info}
