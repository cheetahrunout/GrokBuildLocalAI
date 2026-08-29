"""Read a part list CSV into ``WantedItem`` objects.

Tolerant of what spreadsheets actually produce: a UTF-8 BOM, semicolon
delimiters from a Dutch Excel, decimal commas, thousands separators, blank
padding rows and a trailing ``Total qty`` summary block.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .colors import check_pair, normalize
from .models import WantedItem

# Header aliases, lower-cased and stripped of non-alphanumerics.
ITEM_NO_KEYS = ("blitemno", "itemno", "itemnumber", "blitemnumber", "partno", "partnum", "part", "design", "designid", "blid", "itemid")
COLOR_ID_KEYS = ("blcolorid", "blcolourid", "colorid", "colourid", "blcolor", "blcolour", "color", "colour")
QTY_KEYS = ("qty", "quantity", "qtyneeded", "needed", "count", "amount", "aantal")
PART_NAME_KEYS = ("partname", "name", "description", "itemname", "desc")
COLOR_NAME_KEYS = ("colorname", "colourname", "color", "colour")
ELEMENT_KEYS = ("elementid", "element", "elementno", "legoelementid")
ITEM_TYPE_KEYS = ("itemtype", "type", "bltype")

VALID_ITEM_TYPES = {"P", "S", "M", "B", "G", "C", "I", "O"}
_ITEM_NO_RE = re.compile(r"^[0-9][0-9A-Za-z._\-]*$")


class CsvError(ValueError):
    """The file cannot be read as a BrickLink part list."""


@dataclass
class SkippedRow:
    line: int
    reason: str
    raw: dict[str, str]


@dataclass
class PartsList:
    items: list[WantedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped: list[SkippedRow] = field(default_factory=list)
    declared_total_qty: int | None = None
    source: str = ""

    @property
    def total_qty(self) -> int:
        return sum(item.qty for item in self.items)

    @property
    def total_lots(self) -> int:
        return len(self.items)

    def totals_match(self) -> bool | None:
        """``None`` when the CSV declared no total to check against."""

        if self.declared_total_qty is None:
            return None
        return self.declared_total_qty == self.total_qty


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (header or "").lower())


def _resolve(headers: list[str], candidates: tuple[str, ...]) -> str | None:
    keyed = {_key(h): h for h in headers if h}
    for candidate in candidates:
        if candidate in keyed:
            return keyed[candidate]
    return None


def _parse_int(value: str | None) -> int | None:
    text = (value or "").strip().replace(" ", "")
    if not text:
        return None
    text = text.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+", text) else text
    text = text.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", text) else text
    try:
        return int(text)
    except ValueError:
        try:
            as_float = float(text.replace(",", "."))
        except ValueError:
            return None
        return int(as_float) if as_float.is_integer() else None


def _sniff(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample.splitlines() else ""
        return max(",;\t|", key=first.count) if first else ","


def load_csv(path: str | Path, colors_table: dict[int, str] | None = None) -> PartsList:
    """Parse ``path`` and aggregate duplicate part/colour pairs."""

    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise CsvError(f"no such file: {source}") from exc
    except UnicodeDecodeError:
        text = source.read_bytes().decode("latin-1")
    return load_text(text, source=str(source), colors_table=colors_table)


def load_text(text: str, source: str = "<text>", colors_table: dict[int, str] | None = None) -> PartsList:
    if not text.strip():
        raise CsvError(f"{source}: file is empty")
    reader = csv.DictReader(io.StringIO(text), delimiter=_sniff(text[:4096]))
    headers = [h for h in (reader.fieldnames or []) if h is not None]
    if not headers:
        raise CsvError(f"{source}: no header row found")

    item_col = _resolve(headers, ITEM_NO_KEYS)
    color_col = _resolve(headers, COLOR_ID_KEYS)
    qty_col = _resolve(headers, QTY_KEYS)
    missing = [
        label
        for label, col in (("item number", item_col), ("colour id", color_col), ("quantity", qty_col))
        if col is None
    ]
    if missing:
        raise CsvError(
            f"{source}: could not find a column for {', '.join(missing)}. "
            f"Headers seen: {', '.join(headers)}"
        )
    name_col = _resolve(headers, PART_NAME_KEYS)
    color_name_col = _resolve(headers, COLOR_NAME_KEYS)
    if color_name_col == color_col:
        color_name_col = None
    element_col = _resolve(headers, ELEMENT_KEYS)
    type_col = _resolve(headers, ITEM_TYPE_KEYS)

    result = PartsList(source=source)
    in_totals_block = False
    ordered: list[tuple[str, int]] = []
    merged: dict[tuple[str, int], dict] = {}
    names_by_color: dict[int, dict[str, int]] = {}

    for offset, row in enumerate(reader):
        line = offset + 2  # +1 for the header, +1 for 1-based lines
        raw = {k: (v or "").strip() for k, v in row.items() if k}
        item_no = raw.get(item_col, "")
        color_raw = raw.get(color_col, "")
        qty_raw = raw.get(qty_col, "")

        if not any(raw.values()):
            continue  # blank padding row
        if not item_no:
            result.skipped.append(SkippedRow(line, "no item number", raw))
            continue

        color_id = _parse_int(color_raw)
        qty = _parse_int(qty_raw)

        if _looks_like_total_label(item_no):
            # A trailing "Total qty, Total Weight" header; its numbers are on
            # the next row, in the same columns.
            in_totals_block = True
            continue
        if in_totals_block and color_id is None and qty is None:
            total = _parse_int(item_no)
            if total is not None:
                result.declared_total_qty = total
            in_totals_block = False
            continue
        if color_id is None:
            result.skipped.append(SkippedRow(line, f"colour id {color_raw!r} is not a number", raw))
            continue
        if qty is None:
            result.skipped.append(SkippedRow(line, f"quantity {qty_raw!r} is not a number", raw))
            continue
        if qty <= 0:
            result.skipped.append(SkippedRow(line, f"quantity is {qty}", raw))
            continue
        if not _ITEM_NO_RE.match(item_no):
            result.skipped.append(SkippedRow(line, f"item number {item_no!r} looks wrong", raw))
            continue

        item_type = (raw.get(type_col, "") or "P").upper()[:1] if type_col else "P"
        if item_type not in VALID_ITEM_TYPES:
            item_type = "P"
        color_name = raw.get(color_name_col, "") if color_name_col else ""
        part_name = raw.get(name_col, "") if name_col else ""
        element = raw.get(element_col, "") if element_col else ""

        if color_name:
            names_by_color.setdefault(color_id, {})
            names_by_color[color_id][color_name] = names_by_color[color_id].get(color_name, 0) + 1

        key = (item_no, color_id)
        if key not in merged:
            ordered.append(key)
            merged[key] = {
                "qty": 0,
                "part_name": part_name,
                "color_name": color_name,
                "item_type": item_type,
                "elements": [],
                "lines": [],
            }
        entry = merged[key]
        entry["qty"] += qty
        entry["part_name"] = entry["part_name"] or part_name
        entry["color_name"] = entry["color_name"] or color_name
        entry["lines"].append(line)
        if element and element not in entry["elements"]:
            entry["elements"].append(element)

    for key in ordered:
        item_no, color_id = key
        entry = merged[key]
        if len(entry["lines"]) > 1:
            lines = ", ".join(str(n) for n in entry["lines"])
            result.warnings.append(
                f"{item_no} in colour {color_id} appears on lines {lines}; merged into {entry['qty']} pieces"
            )
        result.items.append(
            WantedItem(
                item_no=item_no,
                color_id=color_id,
                qty=entry["qty"],
                part_name=entry["part_name"],
                color_name=entry["color_name"],
                item_type=entry["item_type"],
                element_ids=tuple(entry["elements"]),
                source_rows=tuple(entry["lines"]),
            )
        )

    result.warnings.extend(_color_warnings(names_by_color, colors_table))
    if not result.items:
        raise CsvError(f"{source}: no usable part rows found")
    return result


def _looks_like_total_label(value: str) -> bool:
    return normalize(value).startswith("total")


def _color_warnings(
    names_by_color: dict[int, dict[str, int]], colors_table: dict[int, str] | None
) -> list[str]:
    warnings: list[str] = []
    for color_id in sorted(names_by_color):
        names = names_by_color[color_id]
        distinct = {normalize(n) for n in names}
        if len(distinct) > 1:
            listed = ", ".join(sorted(repr(n) for n in names))
            warnings.append(f"BLColorId {color_id} is used for more than one colour name in this file: {listed}")
        most_common = max(names.items(), key=lambda kv: kv[1])[0]
        mismatch = check_pair(color_id, most_common, colors_table)
        if mismatch:
            warnings.append(mismatch)
    return warnings
