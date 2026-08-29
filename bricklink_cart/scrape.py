"""Turn a scraped "Lots For Sale" table row into a :class:`LotOffer`.

Kept free of Playwright on purpose: the browser layer hands over plain cell
text, link targets and image alt text, and every judgement about what a row
means is made here, where it can be tested against real BrickLink wording.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from .models import CONDITION_NEW, CONDITION_USED, LotOffer

CURRENCY_SYMBOLS = "$€£¥₽₪₩"
_MONEY_RE = re.compile(
    rf"(?:~\s*)?(?P<code>[A-Z]{{2,3}})?\s*(?P<sym>[{CURRENCY_SYMBOLS}])?\s*(?P<amount>\d[\d.,]*)",
)
_QTY_RE = re.compile(r"(?:qty|quantity|available)\D{0,4}(\d[\d.,]*)", re.IGNORECASE)
_INT_RE = re.compile(r"^\d[\d.,]*$")
_NEW_RE = re.compile(r"\bnew\b", re.IGNORECASE)
_USED_RE = re.compile(r"\bused\b", re.IGNORECASE)
_COUNTRY_CODE_RE = re.compile(r"^[A-Z]{2}$")
_NO_SHIP_RE = re.compile(
    r"(does not ship|doesn't ship|not ship to|cannot ship|no shipping to|does not sell to)",
    re.IGNORECASE,
)
_STORE_HREF_RE = re.compile(r"(store\.asp|store/home\.page|/store/)", re.IGNORECASE)


def parse_money(text: str) -> tuple[str, float] | None:
    """``"~EUR 0,03"`` -> ``("EUR", 0.03)``; ``"US $1,234.56"`` -> ``("USD", 1234.56)``."""

    if not text:
        return None
    match = _MONEY_RE.search(text)
    if not match or not (match.group("code") or match.group("sym")):
        return None
    currency = (match.group("code") or "").upper()
    symbol = match.group("sym") or ""
    if currency == "US" and symbol == "$":
        currency = "USD"
    label = currency or symbol
    amount = _to_float(match.group("amount"))
    if amount is None:
        return None
    return label, amount


def _to_float(raw: str) -> float | None:
    text = raw.strip()
    if not text:
        return None
    has_dot, has_comma = "." in text, "," in text
    if has_dot and has_comma:
        decimal = "." if text.rfind(".") > text.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        text = text.replace(thousands, "").replace(decimal, ".")
    elif has_comma:
        tail = text.rsplit(",", 1)[1]
        text = text.replace(",", "") if len(tail) == 3 else text.replace(",", ".")
    elif text.count(".") > 1:
        text = text.replace(".", "")  # 1.234.567 -- dots can only be thousands here
    try:
        return float(text)
    except ValueError:
        return None


def parse_count(text: str) -> int | None:
    """Read a piece count out of a cell such as ``"Qty: 1,250"`` or ``"250"``."""

    if not text:
        return None
    match = _QTY_RE.search(text)
    candidate = match.group(1) if match else (text.strip() if _INT_RE.match(text.strip()) else None)
    if candidate is None:
        return None
    value = _to_float(candidate.replace(".", "").replace(",", ""))
    return int(value) if value is not None else None


def condition_of(cells: list[str]) -> str:
    """Only a cell that *is* the condition counts, so store names never fool it."""

    for cell in cells:
        stripped = cell.strip()
        if _NEW_RE.fullmatch(stripped) or stripped.lower() in {"new", "n"}:
            return CONDITION_NEW
        if _USED_RE.fullmatch(stripped) or stripped.lower() in {"used", "u"}:
            return CONDITION_USED
    for cell in cells[:3]:
        if _NEW_RE.search(cell) and not _USED_RE.search(cell):
            return CONDITION_NEW
        if _USED_RE.search(cell) and not _NEW_RE.search(cell):
            return CONDITION_USED
    return ""


def seller_from_href(href: str) -> str:
    try:
        query = parse_qs(urlparse(href).query)
    except ValueError:
        return ""
    for key in ("p", "storeName", "sid"):
        if key in query and query[key]:
            return query[key][0]
    return ""


def parse_offer(
    row_index: int,
    cells: list[str],
    links: list[tuple[str, str]] = (),
    hints: list[str] = (),
    countries: dict[str, str] | None = None,
) -> LotOffer:
    """Build a :class:`LotOffer` from one table row.

    ``cells`` is the visible text per column, ``links`` are ``(text, href)``
    pairs and ``hints`` is extra text such as flag ``alt`` attributes.
    """

    cells = [c or "" for c in cells]
    joined = " | ".join(cells + list(hints))
    offer = LotOffer(row_index=row_index, raw_text=joined)
    offer.condition = condition_of(cells)

    for text, href in links or ():
        if href and _STORE_HREF_RE.search(href):
            offer.store = (text or "").strip() or seller_from_href(href)
            offer.store_url = href
            break

    price_cells = [c for c in cells if parse_money(c)]
    if price_cells:
        money = parse_money(price_cells[0])
        if money:
            offer.currency, offer.unit_price = money

    for cell in cells:
        if parse_money(cell):
            continue
        count = parse_count(cell)
        if count is not None and count > 0:
            offer.quantity = count
            break

    offer.seller_country = _country(cells, list(hints), countries)
    if _NO_SHIP_RE.search(joined):
        offer.ships_to_me = False
    return offer


def _country(cells: list[str], hints: list[str], countries: dict[str, str] | None) -> str:
    names = countries or {}
    for text in hints + cells:
        stripped = (text or "").strip()
        if not stripped:
            continue
        if _COUNTRY_CODE_RE.match(stripped):
            return stripped
        code = names.get(stripped.lower())
        if code:
            return code
    return ""
