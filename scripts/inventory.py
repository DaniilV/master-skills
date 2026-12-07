#!/usr/bin/env python3
"""inventory.py — deterministic inventory and money ledger.

The current state lives in a structured INVENTORY block inside the owner's
sheet. This script is the only writer: add/remove/money updates that block and
appends a row to LEDGER.md in one call. The sheet is the current state; the
ledger is history.

Block format (inside any Markdown file):

    <!-- INVENTORY:START -->
    **Деньги:** 3 зм 0 см 0 мм (300 мм)

    | Предмет | Кол-во | Заряды | Где | Примечание |
    |---|---|---|---|---|
    | Кольчуга | 1 | — | надето | |
    <!-- INVENTORY:END -->

Named blocks (e.g. NPCs in NPC-CAST.md) use `INVENTORY:<id>:START`.

Usage:
    python inventory.py init --sheet Geuk/Geuk.md --money 3gp --item "Кольчуга|1|—|надето|"
    python inventory.py add --sheet Geuk/Geuk.md --item "Зелье лечения" --qty 2 --comment "лут"
    python inventory.py remove --sheet Geuk/Geuk.md --item "Зелье лечения" --qty 1 --comment "выпито"
    python inventory.py remove --sheet Geuk/Geuk.md --item "Wand of Secrets" --charges 1 --comment "заряд"
    python inventory.py money --sheet Geuk/Geuk.md --amount -5cp --comment "обед"
    python inventory.py list --sheet Geuk/Geuk.md
    python inventory.py check --sheet Geuk/Geuk.md

Bare amounts are copper: `--amount -5` is −5 мм. Units: мм, см, эм, зм, пм,
cp, sp, ep, gp, pp. The ledger stores money in copper (мм).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Iterable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from utf8io import read_text  # noqa: E402


def read_normalized(path: pathlib.Path) -> str:
    """Read UTF-8 and normalize line endings so table regexes are stable."""
    return read_text(path).replace("\r\n", "\n").replace("\r", "\n")

# Windows console safety: campaign text is UTF-8, not the ANSI code page.
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

DASH = "—"
MONEY_UNITS = {
    "мм": 1,
    "см": 10,
    "ср": 10,  # common Russian abbreviation for silver
    "эм": 50,
    "зм": 100,
    "пм": 1000,
    "cp": 1,
    "sp": 10,
    "ep": 50,
    "gp": 100,
    "pp": 1000,
}
MONEY_HEADER = "| # | Дата / сцена | Операция | Сумма | Остаток, мм | Причина / источник |"
MONEY_SEP = "|---|---|---|---|---|---|"
ITEM_HEADER = "| # | Дата / сцена | Операция | Предмет | Кол-во | Остаток | Где / у кого | Причина / источник |"
ITEM_SEP = "|---|---|---|---|---|---|---|---|"
CHECK_HEADER = "| Дата / сцена | Деньги: лист | Деньги: журнал | Расходники: лист | Расходники: журнал | Статус |"
CHECK_SEP = "|---|---|---|---|---|---|"


class InventoryError(ValueError):
    """A user-facing inventory error; printed without a traceback."""


@dataclass
class Item:
    name: str
    qty: int = 1
    charges: int | None = None
    where: str = ""
    note: str = ""

    def clone(self) -> "Item":
        return Item(self.name, self.qty, self.charges, self.where, self.note)


@dataclass
class Inventory:
    money_cp: int = 0
    items: list[Item] = field(default_factory=list)


@dataclass
class BlockSpan:
    start: int          # start of the START marker
    body_start: int     # just after the START marker
    body_end: int       # start of the END marker
    end: int            # just after the END marker


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _cell(value: str) -> str:
    return str(value).replace("|", "/").replace("\n", " ").strip()


def _parse_int(value: str, *, default: int | None = None) -> int | None:
    value = str(value).strip()
    if value in ("", DASH, "-", "—"):
        return default
    value = value.replace("−", "-")
    if not re.fullmatch(r"[+-]?\d+", value):
        raise InventoryError(f"Ожидалось целое число, получено: {value!r}")
    return int(value)


def _parse_int_signed(value: str) -> int:
    value = str(value).strip().replace("−", "-")
    if not re.fullmatch(r"[+-]?\d+", value):
        raise InventoryError(f"Ожидалось целое число со знаком, получено: {value!r}")
    return int(value)


def parse_money_text(text: str) -> int:
    """Parse `3 зм 0 см 0 мм (300 мм)` without double-counting the total."""
    text = str(text).strip()
    if not text:
        return 0
    head = text.split("(", 1)[0]
    total = 0
    found = False
    for m in re.finditer(r"(\d+)\s*(мм|см|ср|эм|зм|пм|cp|sp|ep|gp|pp)", head, re.IGNORECASE):
        total += int(m.group(1)) * MONEY_UNITS[m.group(2).lower()]
        found = True
    if found:
        return total
    if re.fullmatch(r"\d+", head):
        return int(head)
    raise InventoryError(f"Не понять сумму: {text!r}. Пример: `3 зм 0 см 0 мм` или `300 мм`.")


def format_money(cp: int) -> str:
    if cp < 0:
        raise InventoryError("Деньги не могут быть отрицательными")
    gp, rest = divmod(cp, 100)
    sp, mm = divmod(rest, 10)
    return f"{gp} зм {sp} см {mm} мм ({cp} мм)"


def format_delta(cp: int) -> str:
    if cp == 0:
        return "0"
    sign = "+" if cp > 0 else "−"
    return f"{sign}{abs(cp)}"


def parse_amount(text: str) -> int:
    """Parse `-5cp`, `+2gp`, `−5`, `300`. Bare numbers are copper."""
    text = str(text).strip().replace("−", "-")
    m = re.fullmatch(r"([+-])?\s*(\d+)\s*(мм|см|ср|эм|зм|пм|cp|sp|ep|gp|pp)?", text, re.IGNORECASE)
    if not m:
        raise InventoryError(
            f"Не понять сумму: {text!r}. Пример: `-5cp`, `+2gp`, `−5`."
        )
    sign = -1 if m.group(1) == "-" else 1
    unit = m.group(3)
    multiplier = MONEY_UNITS[unit.lower()] if unit else 1
    return sign * int(m.group(2)) * multiplier


def parse_item_state(value: str) -> tuple[int, int | None] | None:
    value = str(value).strip()
    m = re.fullmatch(r"(\d+)(?:\s*\(заряд\s+(\d+)\))?", value)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)) if m.group(2) is not None else None


def format_item_state(item: Item) -> str:
    if item.charges is None:
        return str(item.qty)
    return f"{item.qty} (заряд {item.charges})"


def safe_id(name: str) -> str:
    value = re.sub(r"[^\w\-]+", "-", name, flags=re.UNICODE).strip("-").lower()
    return value or "owner"


def today() -> str:
    return time.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# block parsing and rendering
# ---------------------------------------------------------------------------

def _start_re(block_id: str) -> re.Pattern[str]:
    if block_id:
        return re.compile(r"<!--\s*INVENTORY:" + re.escape(block_id) + r":START\s*-->")
    return re.compile(r"<!--\s*INVENTORY:START\s*-->")


def _end_re(block_id: str) -> re.Pattern[str]:
    if block_id:
        return re.compile(r"<!--\s*INVENTORY:" + re.escape(block_id) + r":END\s*-->")
    return re.compile(r"<!--\s*INVENTORY:END\s*-->")


def find_block(text: str, block_id: str = "") -> BlockSpan | None:
    start = _start_re(block_id).search(text)
    if not start:
        return None
    end = _end_re(block_id).search(text, start.end())
    if not end:
        raise InventoryError(
            f"Блок INVENTORY:{block_id or ''} открыт, но не закрыт. "
            "Добавь закрывающий маркер или исправь файл."
        )
    return BlockSpan(start.start(), start.end(), end.start(), end.end())


def parse_block(body: str) -> Inventory:
    money = 0
    m = re.search(r"^\*\*Деньги:\*\*\s*(.+)$", body, re.MULTILINE)
    if m:
        money = parse_money_text(m.group(1))

    lines = body.splitlines()
    header_index = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("|") and "Предмет" in stripped and "Кол-во" in stripped:
            header_index = i
            break
    if header_index is None:
        return Inventory(money_cp=money)

    headers = [h.strip().lower() for h in lines[header_index].strip().strip("|").split("|")]
    def column(name: str) -> int | None:
        return headers.index(name) if name in headers else None

    name_col = column("предмет")
    qty_col = column("кол-во")
    charges_col = column("заряды")
    where_col = column("где")
    note_col = column("примечание")
    if name_col is None or qty_col is None:
        raise InventoryError("В блоке INVENTORY нет колонок «Предмет» и «Кол-во».")

    items: list[Item] = []
    for line in lines[header_index + 2:]:
        if not line.strip().startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < len(headers):
            cells += [""] * (len(headers) - len(cells))
        name = cells[name_col]
        if not name or name == DASH:
            continue
        qty = _parse_int(cells[qty_col], default=1)
        charges = _parse_int(cells[charges_col], default=None) if charges_col is not None else None
        where = cells[where_col] if where_col is not None else ""
        note = cells[note_col] if note_col is not None else ""
        if qty is None or qty < 0:
            raise InventoryError(f"Плохое количество у предмета {name!r}: {cells[qty_col]!r}")
        if charges is not None and charges < 0:
            raise InventoryError(f"Плохое число зарядов у предмета {name!r}: {cells[charges_col]!r}")
        items.append(Item(name, qty, charges, where, note))
    return Inventory(money_cp=money, items=items)


def render_block(inv: Inventory, block_id: str = "") -> str:
    start = f"<!-- INVENTORY:{block_id}:START -->" if block_id else "<!-- INVENTORY:START -->"
    end = f"<!-- INVENTORY:{block_id}:END -->" if block_id else "<!-- INVENTORY:END -->"
    lines = [
        start,
        f"**Деньги:** {format_money(inv.money_cp)}",
        "",
        "| Предмет | Кол-во | Заряды | Где | Примечание |",
        "|---|---|---|---|---|",
    ]
    for item in inv.items:
        charges = DASH if item.charges is None else str(item.charges)
        where = item.where or DASH
        lines.append(
            f"| {_cell(item.name)} | {item.qty} | {charges} | {_cell(where)} | {_cell(item.note)} |"
        )
    lines.append(end)
    return "\n".join(lines)


def replace_block(text: str, span: BlockSpan, inv: Inventory, block_id: str = "") -> str:
    return text[:span.start] + render_block(inv, block_id) + text[span.end:]


# ---------------------------------------------------------------------------
# section helpers
# ---------------------------------------------------------------------------

def find_section(text: str, heading: str) -> tuple[int, int, int] | None:
    """Return (heading_start, content_start, content_end) for a Markdown heading."""
    pattern = re.compile(rf"^(#{{1,6}})\s+{re.escape(heading)}\s*$", re.MULTILINE)
    m = pattern.search(text)
    if not m:
        return None
    level = len(m.group(1))
    next_heading = re.compile(rf"^#{{1,{level}}}\s+", re.MULTILINE).search(text, m.end())
    end = next_heading.start() if next_heading else len(text)
    return m.start(), m.end(), end


def replace_section(text: str, heading: str, replacement: str) -> str:
    bounds = find_section(text, heading)
    if not bounds:
        raise InventoryError(f"Не найден раздел «{heading}». Добавь его или укажи другой.")
    _, start, end = bounds
    old = text[start:end]
    trailing = ""
    if old.rstrip().endswith("---"):
        trailing = "\n\n---\n"
    return text[:start] + "\n\n" + replacement + trailing + "\n\n" + text[end:]


def insert_block(text: str, block: str, section: str | None = None) -> str:
    if section:
        bounds = find_section(text, section)
        if not bounds:
            raise InventoryError(f"Не найден раздел «{section}» для блока INVENTORY.")
        _, _, end = bounds
        before = text[:end].rstrip("\n")
        after = text[end:].lstrip("\n")
        return before + "\n\n" + block + "\n\n" + after
    for heading in ("Снаряжение", "Equipment & Inventory", "Инвентарь"):
        bounds = find_section(text, heading)
        if bounds:
            _, _, end = bounds
            before = text[:end].rstrip("\n")
            after = text[end:].lstrip("\n")
            return before + "\n\n" + block + "\n\n" + after
    return text.rstrip("\n") + "\n\n" + block + "\n"


def _section_text(text: str, heading: str) -> str:
    bounds = find_section(text, heading)
    if not bounds:
        return ""
    _, start, end = bounds
    return text[start:end]


def _table_data_rows(section: str) -> list[list[str]]:
    lines = section.splitlines()
    header_index = None
    for i, line in enumerate(lines):
        if line.strip().startswith("|"):
            header_index = i
            break
    if header_index is None:
        return []
    rows: list[list[str]] = []
    for line in lines[header_index + 1:]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        inner = stripped.strip("|")
        if re.fullmatch(r"[\s|:\-]+", inner):
            continue
        rows.append([c.strip() for c in inner.split("|")])
    return rows


def append_row(text: str, heading: str, header: str, sep: str, row: str) -> str:
    bounds = find_section(text, heading)
    if not bounds:
        return text.rstrip("\n") + f"\n\n## {heading}\n\n{header}\n{sep}\n{row}\n"
    _, start, end = bounds
    section = text[start:end]
    table_lines = list(re.finditer(r"^\|.*\|[ \t]*\r?$", section, re.MULTILINE))
    if not table_lines:
        return text[:start] + f"\n{header}\n{sep}\n{row}\n" + text[start:]
    last = table_lines[-1]
    insert_at = start + last.end()
    return text[:insert_at] + "\n" + row + text[insert_at:]


def next_index(text: str, heading: str) -> int:
    section = _section_text(text, heading)
    nums = [int(m.group(1)) for m in re.finditer(r"^\|\s*(\d+)\s*\|", section, re.MULTILINE)]
    return (max(nums) if nums else 0) + 1


# ---------------------------------------------------------------------------
# ledger
# ---------------------------------------------------------------------------

def new_ledger(owner: str, date: str, inv: Inventory) -> str:
    opening_items = []
    for index, item in enumerate(inv.items):
        opening_items.append(
            f"| {index} | {date} | старт | {_cell(item.name)} | {DASH} | "
            f"{format_item_state(item)} | {_cell(item.where or DASH)} | блок INVENTORY |"
        )
    item_rows = "\n".join(opening_items)
    return f"""# ЖУРНАЛ СНАРЯЖЕНИЯ И ДЕНЕГ — {owner}

> **Это аудит, а не состояние.** Текущие деньги, снаряжение и заряды живут только в листе владельца. Здесь — история операций: получено, куплено, потрачено, потеряно, передано, сломано, съедено, выпито.
> **Одна операция — одна строка.** Мелкие траты записываются так же, как крупные. Нет строки — операции не было.
> **Деньги:** «Сумма» и «Остаток» — в меди (мм). 1 зм = 10 см = 100 мм; 1 см = 10 мм; 1 эм = 50 мм; 1 пм = 1 000 мм.
> **Сверка:** в конце сцены и модуля остаток журнала = деньги в листе; контрольные расходники = лист. Расхождение — дефект.

## Открытие

- **Дата:** {date}
- **Владелец:** {owner}
- **Деньги в листе:** {format_money(inv.money_cp)}
- **Контрольные расходники:** см. блок INVENTORY в листе

## Деньги

{MONEY_HEADER}
{MONEY_SEP}
| 0 | {date} | остаток на старт | +{inv.money_cp} | {inv.money_cp} | лист: {format_money(inv.money_cp)} |

## Снаряжение

{ITEM_HEADER}
{ITEM_SEP}
{item_rows}

## Сверка

{CHECK_HEADER}
{CHECK_SEP}
"""


def load_ledger(path: pathlib.Path, owner: str, date: str, inv: Inventory) -> str:
    if path.exists():
        text = read_normalized(path)
        if not text.strip():
            return new_ledger(owner, date, inv)
        return text
    return new_ledger(owner, date, inv)


def _ledger_date_scene(date: str, scene: str | None) -> str:
    return f"{date} — {scene}" if scene else date


def _require_column(text: str, heading: str, needle: str) -> None:
    section = _section_text(text, heading)
    if section and needle not in section:
        raise InventoryError(
            f"В журнале раздел «{heading}» старого формата: нет «{needle}». "
            "Обнови заголовок таблицы или создай журнал заново через init."
        )


def append_money_row(
    text: str,
    date: str,
    scene: str | None,
    op: str,
    delta: int,
    balance: int,
    reason: str,
) -> str:
    _require_column(text, "Деньги", "Остаток, мм")
    index = next_index(text, "Деньги")
    row = (
        f"| {index} | {_cell(_ledger_date_scene(date, scene))} | {op} | "
        f"{format_delta(delta)} | {balance} | {_cell(reason or DASH)} |"
    )
    return append_row(text, "Деньги", MONEY_HEADER, MONEY_SEP, row)


def append_item_row(
    text: str,
    date: str,
    scene: str | None,
    op: str,
    item_name: str,
    amount: str,
    state: str,
    where: str,
    reason: str,
) -> str:
    _require_column(text, "Снаряжение", "Остаток")
    index = next_index(text, "Снаряжение")
    row = (
        f"| {index} | {_cell(_ledger_date_scene(date, scene))} | {op} | {_cell(item_name)} | "
        f"{_cell(amount)} | {_cell(state)} | {_cell(where or DASH)} | {_cell(reason or DASH)} |"
    )
    return append_row(text, "Снаряжение", ITEM_HEADER, ITEM_SEP, row)


def append_check_row(
    text: str,
    date: str,
    scene: str | None,
    sheet_money: str,
    ledger_money: str,
    sheet_items: str,
    ledger_items: str,
    status: str,
) -> str:
    row = (
        f"| {_cell(_ledger_date_scene(date, scene))} | {_cell(sheet_money)} | "
        f"{_cell(ledger_money)} | {_cell(sheet_items)} | {_cell(ledger_items)} | {_cell(status)} |"
    )
    return append_row(text, "Сверка", CHECK_HEADER, CHECK_SEP, row)


# ---------------------------------------------------------------------------
# inventory operations
# ---------------------------------------------------------------------------

def find_items(inv: Inventory, name: str, where: str | None = None) -> list[Item]:
    matches = [i for i in inv.items if i.name.casefold() == name.casefold()]
    if where:
        matches = [i for i in matches if i.where.casefold() == where.casefold()]
    return matches


def one_item(inv: Inventory, name: str, where: str | None = None) -> Item:
    matches = find_items(inv, name, where)
    if not matches:
        raise InventoryError(f"Предмет не найден: {name!r}" + (f" (где: {where!r})" if where else ""))
    if len(matches) > 1:
        places = ", ".join(repr(i.where) for i in matches)
        raise InventoryError(
            f"Несколько предметов с именем {name!r}: {places}. Уточни --where."
        )
    return matches[0]


def add_item(
    inv: Inventory,
    name: str,
    qty: int = 1,
    charges: int | None = None,
    where: str | None = None,
    note: str | None = None,
    default_where: str = "при нём",
) -> Item:
    if qty < 1:
        raise InventoryError("Количество для добавления должно быть ≥ 1")
    if charges is not None and charges < 0:
        raise InventoryError("Заряды не могут быть отрицательными")
    if charges is not None and qty != 1:
        raise InventoryError(
            "Заряды отслеживаются у одного предмета. Добавь предметы по одному "
            "или не указывай --charges для стопки."
        )
    matches = find_items(inv, name, where)
    if len(matches) > 1:
        places = ", ".join(repr(i.where) for i in matches)
        raise InventoryError(f"Несколько предметов с именем {name!r}: {places}. Уточни --where.")
    item = matches[0] if matches else None

    if item is None:
        item = Item(name, qty, charges, where or default_where, note or "")
        inv.items.append(item)
        return item

    if charges is not None:
        raise InventoryError(
            f"У {name!r} уже есть строка в листе. Для зарядов используй recharge, "
            "а для количества — add."
        )
    item.qty += qty
    if note:
        item.note = note
    if where:
        item.where = where
    return item


def recharge_item(
    inv: Inventory,
    name: str,
    charges: int,
    where: str | None = None,
    note: str | None = None,
) -> Item:
    if charges < 1:
        raise InventoryError("Добавить можно ≥ 1 заряд.")
    item = one_item(inv, name, where)
    if item.qty != 1:
        raise InventoryError(
            f"У {name!r} количество {item.qty}; заряды отслеживаются только у одного предмета."
        )
    item.charges = charges if item.charges is None else item.charges + charges
    if note:
        item.note = note
    return item


def remove_item(
    inv: Inventory,
    name: str,
    qty: int | None = None,
    charges: int | None = None,
    where: str | None = None,
) -> Item:
    item = one_item(inv, name, where)
    if charges is not None:
        if qty is not None:
            raise InventoryError("Нельзя одновременно списывать количество и заряды.")
        if item.qty != 1:
            raise InventoryError(
                f"У {name!r} количество {item.qty}; заряды отслеживаются только у одного предмета."
            )
        if item.charges is None:
            raise InventoryError(f"У предмета {name!r} не отслеживаются заряды.")
        if charges < 1:
            raise InventoryError("Списать можно ≥ 1 заряд.")
        if charges > item.charges:
            raise InventoryError(
                f"У {name!r} только {item.charges} зарядов, нельзя списать {charges}."
            )
        item.charges -= charges
        return item

    amount = 1 if qty is None else qty
    if amount < 1:
        raise InventoryError("Списать можно ≥ 1 предмет.")
    if amount > item.qty:
        raise InventoryError(
            f"У {name!r} только {item.qty}, нельзя списать {amount}."
        )
    item.qty -= amount
    if item.qty == 0:
        inv.items.remove(item)
    return item


def change_money(inv: Inventory, delta: int, allow_negative: bool = False) -> None:
    new_value = inv.money_cp + delta
    if new_value < 0 and not allow_negative:
        raise InventoryError(
            f"Не хватает денег: в листе {format_money(inv.money_cp)}, "
            f"трата {format_delta(delta)} мм. Добавь --force, если это долг."
        )
    inv.money_cp = new_value


# ---------------------------------------------------------------------------
# ledger check
# ---------------------------------------------------------------------------

def _parse_ledger_money(text: str) -> tuple[int, int | None]:
    rows = _table_data_rows(_section_text(text, "Деньги"))
    total = 0
    last_balance = None
    for cells in rows:
        if len(cells) < 5:
            continue
        try:
            delta = _parse_int_signed(cells[3])
            balance = _parse_int(cells[4], default=None)
        except InventoryError:
            continue
        if balance is None:
            continue
        total += delta
        last_balance = balance
    return total, last_balance


def _parse_ledger_items(text: str) -> dict[tuple[str, str], tuple[int, int | None]]:
    section = _section_text(text, "Снаряжение")
    lines = section.splitlines()
    header_index = None
    for i, line in enumerate(lines):
        if line.strip().startswith("|") and "Предмет" in line:
            header_index = i
            break
    if header_index is None:
        return {}
    headers = [h.strip().lower() for h in lines[header_index].strip().strip("|").split("|")]
    if "остаток" not in headers or "предмет" not in headers:
        return {}
    name_col = headers.index("предмет")
    state_col = headers.index("остаток")
    where_col = headers.index("где / у кого") if "где / у кого" in headers else None
    result: dict[tuple[str, str], tuple[int, int | None]] = {}
    for line in lines[header_index + 1:]:
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < len(headers):
            cells += [""] * (len(headers) - len(cells))
        name = cells[name_col]
        if not name or name == DASH:
            continue
        where = cells[where_col] if where_col is not None else ""
        state = parse_item_state(cells[state_col])
        if state is not None:
            result[(name.casefold(), where.casefold())] = state
    return result


def check_inventory(inv: Inventory, ledger_text: str) -> dict:
    ledger_total, ledger_balance = _parse_ledger_money(ledger_text)
    money_ok = (
        ledger_balance is not None
        and ledger_balance == inv.money_cp
        and ledger_total == ledger_balance
    )
    ledger_items = _parse_ledger_items(ledger_text)
    sheet_items = {
        (item.name.casefold(), item.where.casefold()): item
        for item in inv.items
    }
    item_issues: list[str] = []
    for key, (qty, charges) in sorted(ledger_items.items()):
        sheet_item = sheet_items.get(key)
        label = f"{(sheet_item.name if sheet_item else key[0])} ({key[1] or DASH})"
        if sheet_item is None:
            if qty == 0 and (charges is None or charges == 0):
                continue
            item_issues.append(f"{label}: в журнале {qty}/{charges}, в листе нет")
            continue
        if (sheet_item.qty, sheet_item.charges) != (qty, charges):
            item_issues.append(
                f"{label}: в журнале {qty}/{charges}, в листе {sheet_item.qty}/{sheet_item.charges}"
            )
    return {
        "ok": money_ok and not item_issues,
        "money_ok": money_ok,
        "money_sheet": inv.money_cp,
        "money_ledger": ledger_balance,
        "money_total": ledger_total,
        "item_issues": item_issues,
    }


def _items_summary(inv: Inventory) -> str:
    parts = []
    for item in sorted(inv.items, key=lambda i: i.name.casefold()):
        if item.qty == 1 and item.charges is None:
            continue
        if item.charges is None:
            parts.append(f"{item.name} {item.qty}")
        else:
            parts.append(f"{item.name} {item.qty}/{item.charges}")
    return "; ".join(parts) if parts else DASH


def _ledger_items_summary(ledger_text: str) -> str:
    parts = []
    for (name, where), (qty, charges) in sorted(_parse_ledger_items(ledger_text).items()):
        if qty == 1 and charges is None:
            continue
        if charges is None:
            parts.append(f"{name} {qty}")
        else:
            parts.append(f"{name} {qty}/{charges}")
    return "; ".join(parts) if parts else DASH


# ---------------------------------------------------------------------------
# file plumbing
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def file_lock(path: pathlib.Path, timeout: float = 10.0, stale_after: float = 60.0):
    """Serialize read-modify-write of the sheet/ledger pair."""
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
                    f"Не удалось получить блокировку {lock_path}; удали .lock, если процесс упал"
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


def atomic_write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def write_pair(
    sheet_path: pathlib.Path,
    sheet_text: str,
    ledger_path: pathlib.Path,
    ledger_text: str,
    dry_run: bool = False,
) -> None:
    if dry_run:
        return
    old_ledger = read_normalized(ledger_path) if ledger_path.exists() else None
    atomic_write(ledger_path, ledger_text)
    try:
        atomic_write(sheet_path, sheet_text)
    except Exception:
        if old_ledger is not None:
            atomic_write(ledger_path, old_ledger)
        raise


def write_many(pairs: list[tuple[pathlib.Path, str]], dry_run: bool = False) -> None:
    """Write several files, restoring the ones already written on failure."""
    if dry_run:
        return
    olds = {
        path: (read_normalized(path) if path.exists() else None)
        for path, _ in pairs
    }
    written: list[pathlib.Path] = []
    try:
        for path, text in pairs:
            atomic_write(path, text)
            written.append(path)
    except Exception:
        for path in written:
            old = olds[path]
            if old is not None:
                atomic_write(path, old)
        raise


def _resolve_owner(
    sheet_value: str,
    ledger_value: str | None,
    name_value: str | None,
    block_value: str | None,
    npc_value: str | None,
    section_value: str | None,
) -> tuple[pathlib.Path, str, str, pathlib.Path | None, str | None]:
    sheet = pathlib.Path(sheet_value).expanduser().resolve()
    if not sheet.exists():
        raise InventoryError(f"Лист не найден: {sheet}")
    if npc_value:
        block_id = block_value or f"npc-{safe_id(npc_value)}"
        section = section_value or npc_value
        name = name_value or npc_value
        ledger = (
            pathlib.Path(ledger_value).expanduser().resolve()
            if ledger_value
            else sheet.parent / f"NPC-LEDGER-{safe_id(npc_value)}.md"
        )
    else:
        block_id = block_value or ""
        section = section_value
        name = name_value or sheet.stem
        ledger = (
            pathlib.Path(ledger_value).expanduser().resolve()
            if ledger_value
            else default_ledger(sheet)
        )
    return sheet, name, block_id, ledger, section


def default_ledger(sheet_path: pathlib.Path) -> pathlib.Path | None:
    if sheet_path.name in ("NPC-CAST.md", "npcs-full.md"):
        return None
    candidate = sheet_path.parent / "LEDGER.md"
    if sheet_path.parent.name.casefold() == sheet_path.stem.casefold():
        return candidate
    return candidate if candidate.exists() else None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _resolve(args: argparse.Namespace) -> tuple[pathlib.Path, str, str, pathlib.Path | None, str | None]:
    return _resolve_owner(args.sheet, args.ledger, args.name, args.block, args.npc, args.section)


def _load_sheet(sheet: pathlib.Path, block_id: str) -> tuple[str, Inventory]:
    text = read_normalized(sheet)
    span = find_block(text, block_id)
    if span is None:
        hint = " Сначала: inventory.py init." if not block_id else f" Блок INVENTORY:{block_id} не найден."
        raise InventoryError(f"В {sheet} нет блока INVENTORY.{hint}")
    return text, parse_block(text[span.body_start:span.body_end])


def cmd_init(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, section = _resolve(args)
    text = read_normalized(sheet)
    span = find_block(text, block_id)
    if span is not None and not args.force:
        raise InventoryError(
            f"Блок INVENTORY уже есть в {sheet}. Используй --force, чтобы заменить его."
        )

    inv = Inventory()
    if args.from_json:
        data = json.loads(read_normalized(pathlib.Path(args.from_json).expanduser()))
        inv.money_cp = parse_money_text(str(data.get("money", "0")))
        for entry in data.get("items", []):
            inv.items.append(
                Item(
                    name=str(entry["name"]),
                    qty=int(entry.get("qty", 1)),
                    charges=entry.get("charges"),
                    where=str(entry.get("where", "")),
                    note=str(entry.get("note", "")),
                )
            )
    else:
        if args.money:
            inv.money_cp = parse_money_text(args.money)
        for spec in args.item or []:
            parts = [p.strip() for p in spec.split("|")]
            parts += [""] * (5 - len(parts))
            item_name, qty_s, charges_s, where, note = parts[:5]
            if not item_name:
                raise InventoryError(f"Пустое имя предмета в --item {spec!r}")
            qty = _parse_int(qty_s, default=1) or 1
            charges = _parse_int(charges_s, default=None)
            inv.items.append(Item(item_name, qty, charges, where, note))

    block = render_block(inv, block_id)
    if span is not None:
        text = replace_block(text, span, inv, block_id)
    elif args.replace_section:
        text = replace_section(text, args.replace_section, block)
    else:
        text = insert_block(text, block, section)

    ledger_text = None
    if not args.no_ledger and ledger is not None:
        ledger_text = load_ledger(ledger, name, args.date, inv)

    if args.dry_run:
        print(f"--- {sheet} ---")
        print(block)
        if ledger_text is not None:
            print(f"--- {ledger} ---")
            print(ledger_text)
        return 0

    if ledger_text is not None:
        write_pair(sheet, text, ledger, ledger_text)
    else:
        atomic_write(sheet, text)
    print(f"Инициализирован блок INVENTORY: {sheet}" + (f" + {ledger}" if ledger_text is not None else ""))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger (например, NPC-LEDGER-имя.md).")
    with file_lock(ledger):
        text, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        item = add_item(
            inv,
            args.item,
            qty=args.qty,
            charges=args.charges,
            where=args.where,
            note=args.note,
            default_where=args.default_where,
        )
        span = find_block(text, block_id)
        assert span is not None
        text = replace_block(text, span, inv, block_id)
        ledger_text = append_item_row(
            ledger_text,
            args.date,
            args.scene,
            "+",
            item.name,
            str(args.qty),
            format_item_state(item),
            item.where,
            args.comment or "получено",
        )
        if not args.dry_run:
            write_pair(sheet, text, ledger, ledger_text)
    print(
        f"Добавлено: {item.name} +{args.qty} → "
        f"{format_item_state(item)} ({item.where or DASH})"
    )
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger (например, NPC-LEDGER-имя.md).")
    if args.qty is not None and args.charges is not None:
        raise InventoryError("Укажи что-то одно: --qty или --charges.")
    with file_lock(ledger):
        text, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        item = one_item(inv, args.item, args.where)
        was_where = item.where
        was_name = item.name
        if args.charges is not None:
            remove_item(inv, args.item, charges=args.charges, where=args.where)
            op = "заряд"
            amount = str(args.charges)
            state = format_item_state(item)
        else:
            remove_item(inv, args.item, qty=args.qty or 1, where=args.where)
            op = "−"
            amount = str(args.qty or 1)
            state = format_item_state(item) if item in inv.items else "0"
        span = find_block(text, block_id)
        assert span is not None
        text = replace_block(text, span, inv, block_id)
        ledger_text = append_item_row(
            ledger_text,
            args.date,
            args.scene,
            op,
            was_name,
            amount,
            state,
            was_where,
            args.comment or "потрачено",
        )
        if not args.dry_run:
            write_pair(sheet, text, ledger, ledger_text)
    print(f"Списано: {args.item} {amount} → {state}")
    return 0


def cmd_recharge(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger (например, NPC-LEDGER-имя.md).")
    with file_lock(ledger):
        text, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        if args.to is not None:
            if args.charges is not None:
                raise InventoryError("Выбери что-то одно: --charges (добавить) или --to (установить).")
            item = one_item(inv, args.item, args.where)
            item.charges = args.to
            if args.note:
                item.note = args.note
            amount = args.to
        else:
            if args.charges is None:
                raise InventoryError("Укажи --charges (добавить) или --to (установить).")
            item = recharge_item(
                inv,
                args.item,
                args.charges,
                where=args.where,
                note=args.note,
            )
            amount = args.charges
        span = find_block(text, block_id)
        assert span is not None
        text = replace_block(text, span, inv, block_id)
        ledger_text = append_item_row(
            ledger_text,
            args.date,
            args.scene,
            "перезаряд",
            item.name,
            str(amount),
            format_item_state(item),
            item.where,
            args.comment or "восстановление зарядов",
        )
        if not args.dry_run:
            write_pair(sheet, text, ledger, ledger_text)
    print(f"Перезаряд: {item.name} → {format_item_state(item)}")
    return 0


def cmd_money(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger.")
    if args.spend and args.receive:
        raise InventoryError("Выбери что-то одно: --spend или --receive.")
    if args.spend:
        value = parse_amount(args.spend)
        if value < 0:
            raise InventoryError("--spend — положительная сумма; знак ставится автоматически.")
        delta = -value
    elif args.receive:
        value = parse_amount(args.receive)
        if value < 0:
            raise InventoryError("--receive — положительная сумма; знак ставится автоматически.")
        delta = value
    elif args.amount:
        delta = parse_amount(args.amount)
    else:
        raise InventoryError("Укажи --spend, --receive или --amount.")
    with file_lock(ledger):
        text, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        before = inv.money_cp
        change_money(inv, delta, allow_negative=args.force)
        span = find_block(text, block_id)
        assert span is not None
        text = replace_block(text, span, inv, block_id)
        ledger_text = append_money_row(
            ledger_text,
            args.date,
            args.scene,
            "+" if delta >= 0 else "−",
            delta,
            inv.money_cp,
            args.comment or "изменение денег",
        )
        if not args.dry_run:
            write_pair(sheet, text, ledger, ledger_text)
    print(f"Деньги: {format_money(before)} → {format_money(inv.money_cp)}")
    return 0


def cmd_set_money(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger.")
    absolute = parse_amount(args.amount)
    if absolute < 0:
        raise InventoryError("Абсолютная сумма не может быть отрицательной.")
    with file_lock(ledger):
        text, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        delta = absolute - inv.money_cp
        inv.money_cp = absolute
        span = find_block(text, block_id)
        assert span is not None
        text = replace_block(text, span, inv, block_id)
        ledger_text = append_money_row(
            ledger_text,
            args.date,
            args.scene,
            "=",
            delta,
            inv.money_cp,
            args.comment or "сверка денег",
        )
        if not args.dry_run:
            write_pair(sheet, text, ledger, ledger_text)
    print(f"Деньги установлены: {format_money(inv.money_cp)}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    sheet, name, block_id, _, _ = _resolve(args)
    _, inv = _load_sheet(sheet, block_id)
    if args.json:
        print(json.dumps({
            "money_cp": inv.money_cp,
            "money": format_money(inv.money_cp),
            "items": [
                {
                    "name": i.name,
                    "qty": i.qty,
                    "charges": i.charges,
                    "where": i.where,
                    "note": i.note,
                }
                for i in inv.items
            ],
        }, ensure_ascii=False, indent=2))
        return 0
    print(f"**{name}** — {format_money(inv.money_cp)}")
    print()
    print("| Предмет | Кол-во | Заряды | Где | Примечание |")
    print("|---|---|---|---|---|")
    for item in inv.items:
        charges = DASH if item.charges is None else str(item.charges)
        print(f"| {item.name} | {item.qty} | {charges} | {item.where or DASH} | {item.note} |")
    return 0


def cmd_transfer(args: argparse.Namespace) -> int:
    src_sheet, src_name, src_block, src_ledger, _ = _resolve_owner(
        args.from_sheet, args.from_ledger, args.from_name,
        args.from_block, args.from_npc, None,
    )
    dst_sheet, dst_name, dst_block, dst_ledger, _ = _resolve_owner(
        args.to_sheet, args.to_ledger, args.to_name,
        args.to_block, args.to_npc, None,
    )
    if src_ledger is None or dst_ledger is None:
        raise InventoryError("Нужны журналы обеих сторон: укажи --from-ledger/--to-ledger.")
    if src_sheet == dst_sheet and src_block == dst_block:
        raise InventoryError("Источник и получатель — один и тот же владелец.")
    if src_ledger == dst_ledger:
        raise InventoryError("У сторон один и тот же журнал; transfer требует разные журналы.")
    if args.qty < 1:
        raise InventoryError("Количество должно быть ≥ 1.")
    same_sheet = src_sheet == dst_sheet

    locks = sorted({src_ledger, dst_ledger}, key=lambda p: str(p).casefold())
    with contextlib.ExitStack() as stack:
        for path in locks:
            stack.enter_context(file_lock(path))

        if same_sheet:
            src_text, src_inv = _load_sheet(src_sheet, src_block)
            dst_span = find_block(src_text, dst_block)
            if dst_span is None:
                raise InventoryError(f"В {src_sheet} нет блока INVENTORY:{dst_block}.")
            dst_inv = parse_block(src_text[dst_span.body_start:dst_span.body_end])
            dst_text = src_text
        else:
            src_text, src_inv = _load_sheet(src_sheet, src_block)
            dst_text, dst_inv = _load_sheet(dst_sheet, dst_block)
        src_ledger_text = load_ledger(src_ledger, src_name, args.date, src_inv)
        dst_ledger_text = load_ledger(dst_ledger, dst_name, args.date, dst_inv)

        item = one_item(src_inv, args.item, args.from_where)
        if item.qty < args.qty:
            raise InventoryError(
                f"У {src_name} только {item.qty} × {item.name}, нельзя передать {args.qty}."
            )
        moved_charges = item.charges if args.qty == 1 else None
        target_matches = find_items(dst_inv, item.name, args.to_where)
        if target_matches:
            if len(target_matches) > 1:
                places = ", ".join(repr(i.where) for i in target_matches)
                raise InventoryError(
                    f"У получателя несколько {item.name!r}: {places}. Уточни --to-where."
                )
            if moved_charges is not None:
                raise InventoryError(
                    f"У получателя уже есть {item.name!r}; заряды не переносятся "
                    "в существующую строку. Используй add/remove."
                )
            if target_matches[0].charges is not None:
                raise InventoryError(
                    f"У получателя {item.name!r} с зарядами; не смешивай с обычным предметом."
                )

        source_where = item.where
        source_note = item.note
        remove_item(src_inv, item.name, qty=args.qty, where=args.from_where)
        source_state = format_item_state(item) if item in src_inv.items else "0"

        target_item = add_item(
            dst_inv,
            item.name,
            qty=args.qty,
            where=args.to_where,
            note=source_note,
            default_where="при нём",
        )
        if moved_charges is not None:
            target_item.charges = moved_charges

        if same_sheet:
            src_span = find_block(src_text, src_block)
            assert src_span is not None
            src_text = replace_block(src_text, src_span, src_inv, src_block)
            dst_span = find_block(src_text, dst_block)
            assert dst_span is not None
            src_text = replace_block(src_text, dst_span, dst_inv, dst_block)
            dst_text = src_text
        else:
            src_span = find_block(src_text, src_block)
            dst_span = find_block(dst_text, dst_block)
            assert src_span is not None and dst_span is not None
            src_text = replace_block(src_text, src_span, src_inv, src_block)
            dst_text = replace_block(dst_text, dst_span, dst_inv, dst_block)

        src_ledger_text = append_item_row(
            src_ledger_text,
            args.date,
            args.scene,
            "→",
            item.name,
            str(args.qty),
            source_state,
            source_where,
            args.comment or f"передано: {dst_name}",
        )
        dst_ledger_text = append_item_row(
            dst_ledger_text,
            args.date,
            args.scene,
            "←",
            item.name,
            str(args.qty),
            format_item_state(target_item),
            target_item.where,
            args.comment or f"получено от: {src_name}",
        )

        if same_sheet:
            writes = [
                (src_ledger, src_ledger_text),
                (dst_ledger, dst_ledger_text),
                (src_sheet, src_text),
            ]
        else:
            writes = [
                (src_ledger, src_ledger_text),
                (src_sheet, src_text),
                (dst_ledger, dst_ledger_text),
                (dst_sheet, dst_text),
            ]
        write_many(writes, dry_run=args.dry_run)

    prefix = "DRY: " if args.dry_run else ""
    print(f"{prefix}Передано: {item.name} ×{args.qty}: {src_name} → {dst_name}")
    print(f"  у {src_name}: {source_state}; у {dst_name}: {format_item_state(target_item)}")
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    """Append opening rows for items that have no ledger row yet (migration)."""
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None:
        raise InventoryError("Для этого листа нужен --ledger.")
    with file_lock(ledger):
        _, inv = _load_sheet(sheet, block_id)
        ledger_text = load_ledger(ledger, name, args.date, inv)
        existing = _parse_ledger_items(ledger_text)
        added = 0
        for item in inv.items:
            key = (item.name.casefold(), item.where.casefold())
            if key in existing:
                continue
            ledger_text = append_item_row(
                ledger_text,
                args.date,
                args.scene,
                "старт",
                item.name,
                DASH,
                format_item_state(item),
                item.where,
                args.comment or "блок INVENTORY",
            )
            added += 1
        if added and not args.dry_run:
            atomic_write(ledger, ledger_text)
    print(f"Добавлено строк открытия: {added}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    sheet, name, block_id, ledger, _ = _resolve(args)
    if ledger is None or not ledger.exists():
        raise InventoryError("Журнал не найден: укажи --ledger или создай его через init.")
    _, inv = _load_sheet(sheet, block_id)
    ledger_text = read_normalized(ledger)
    report = check_inventory(inv, ledger_text)
    if args.write and not args.dry_run:
        with file_lock(ledger):
            ledger_text = read_normalized(ledger)
            report = check_inventory(inv, ledger_text)
            sheets_summary = _items_summary(inv)
            ledger_summary = sheets_summary if report["ok"] else _ledger_items_summary(ledger_text)
            ledger_text = append_check_row(
                ledger_text,
                args.date,
                args.scene,
                format_money(inv.money_cp),
                f"{report['money_ledger']} мм" if report["money_ledger"] is not None else DASH,
                sheets_summary,
                ledger_summary,
                "сходится" if report["ok"] else "расхождение",
            )
            atomic_write(ledger, ledger_text)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        ledger_money = DASH if report["money_ledger"] is None else f"{report['money_ledger']} мм"
        print(f"Деньги: лист {inv.money_cp} мм; журнал {ledger_money}"
              + ("" if report["money_ok"] else "  ← РАСХОЖДЕНИЕ"))
        if report["item_issues"]:
            for issue in report["item_issues"]:
                print("  " + issue)
        else:
            print("Предметы: расхождений нет")
        print("ИТОГ: сходится" if report["ok"] else "ИТОГ: расхождение")
    return 0 if report["ok"] else 1


# ---------------------------------------------------------------------------
# argparse
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inventory.py",
        description="Детерминированный учёт денег и снаряжения: лист + LEDGER.md.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--sheet", required=True, help="лист героя или NPC-CAST.md с блоком INVENTORY")
        p.add_argument("--ledger", help="путь к LEDGER.md (для NPC обязателен, если не задан --npc)")
        p.add_argument("--name", help="имя владельца для заголовка журнала")
        p.add_argument("--block", default="", help="ID блока (для NPC: npc-имя)")
        p.add_argument("--npc", help="имя НПЦ: ищет раздел в NPC-CAST.md и блок npc-<id>")
        p.add_argument("--section", help="раздел листа для вставки блока при init")
        p.add_argument("--date", default=today(), help="дата операции (YYYY-MM-DD)")
        p.add_argument("--scene", help="сцена/обмен для журнала")
        p.add_argument("--dry-run", action="store_true", help="показать, но не писать")
        p.add_argument("--json", action="store_true", help="машинный вывод")

    init_p = sub.add_parser("init", help="создать блок INVENTORY и журнал")
    common(init_p)
    init_p.add_argument("--money", default="0", help="стартовые деньги: 3gp, 300мм")
    init_p.add_argument("--item", action="append", help='предмет: "Имя|кол-во|заряды|где|примечание"')
    init_p.add_argument("--from-json", help="JSON с money и items")
    init_p.add_argument("--replace-section", help="заменить содержимое этого раздела блоком")
    init_p.add_argument("--force", action="store_true", help="заменить существующий блок")
    init_p.add_argument("--no-ledger", action="store_true", help="не создавать журнал")
    init_p.set_defaults(func=cmd_init)

    add_p = sub.add_parser("add", help="добавить предмет")
    common(add_p)
    add_p.add_argument("--item", required=True)
    add_p.add_argument("--qty", type=int, default=1)
    add_p.add_argument("--charges", type=int)
    add_p.add_argument("--where")
    add_p.add_argument("--note")
    add_p.add_argument("--comment")
    add_p.add_argument("--default-where", default="при нём")
    add_p.set_defaults(func=cmd_add)

    remove_p = sub.add_parser("remove", help="списать предмет или заряд")
    common(remove_p)
    remove_p.add_argument("--item", required=True)
    remove_p.add_argument("--qty", type=int)
    remove_p.add_argument("--charges", type=int)
    remove_p.add_argument("--where")
    remove_p.add_argument("--comment")
    remove_p.set_defaults(func=cmd_remove)

    recharge_p = sub.add_parser("recharge", help="восстановить заряды предмета")
    common(recharge_p)
    recharge_p.add_argument("--item", required=True)
    recharge_group = recharge_p.add_mutually_exclusive_group(required=True)
    recharge_group.add_argument("--charges", type=int, help="добавить N зарядов")
    recharge_group.add_argument("--to", type=int, help="установить ровно N зарядов")
    recharge_p.add_argument("--where")
    recharge_p.add_argument("--note")
    recharge_p.add_argument("--comment")
    recharge_p.set_defaults(func=cmd_recharge)

    transfer_p = sub.add_parser("transfer", help="передать предмет другому владельцу")
    transfer_p.add_argument("--from-sheet", required=True)
    transfer_p.add_argument("--from-ledger")
    transfer_p.add_argument("--from-name")
    transfer_p.add_argument("--from-block", default="")
    transfer_p.add_argument("--from-npc")
    transfer_p.add_argument("--from-where")
    transfer_p.add_argument("--to-sheet", required=True)
    transfer_p.add_argument("--to-ledger")
    transfer_p.add_argument("--to-name")
    transfer_p.add_argument("--to-block", default="")
    transfer_p.add_argument("--to-npc")
    transfer_p.add_argument("--to-where")
    transfer_p.add_argument("--item", required=True)
    transfer_p.add_argument("--qty", type=int, default=1)
    transfer_p.add_argument("--comment")
    transfer_p.add_argument("--date", default=today())
    transfer_p.add_argument("--scene")
    transfer_p.add_argument("--dry-run", action="store_true")
    transfer_p.set_defaults(func=cmd_transfer)

    money_p = sub.add_parser("money", help="изменить деньги")
    common(money_p)
    money_group = money_p.add_mutually_exclusive_group(required=True)
    money_group.add_argument("--spend", help="потратить: 5cp, 1gp (без минуса)")
    money_group.add_argument("--receive", help="получить: 2gp, 12sp")
    money_group.add_argument("--amount", help="знаковая сумма: --amount=-5cp; без единицы — медь")
    money_p.add_argument("--comment")
    money_p.add_argument("--force", action="store_true", help="разрешить отрицательный остаток (долг)")
    money_p.set_defaults(func=cmd_money)

    set_p = sub.add_parser("set-money", help="установить абсолютный остаток")
    common(set_p)
    set_p.add_argument("--amount", required=True)
    set_p.add_argument("--comment")
    set_p.set_defaults(func=cmd_set_money)

    list_p = sub.add_parser("list", help="показать текущее состояние")
    common(list_p)
    list_p.set_defaults(func=cmd_list)

    check_p = sub.add_parser("check", help="сверить лист и журнал")
    common(check_p)
    check_p.add_argument("--write", action="store_true", help="добавить строку в ## Сверка")
    check_p.set_defaults(func=cmd_check)

    snapshot_p = sub.add_parser("snapshot", help="добавить строки открытия для предметов без строки")
    common(snapshot_p)
    snapshot_p.add_argument("--comment", default="блок INVENTORY")
    snapshot_p.set_defaults(func=cmd_snapshot)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return args.func(args)
    except InventoryError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except TimeoutError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except KeyError as exc:
        print(f"Ошибка: в JSON нет поля {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Ошибка файла: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
