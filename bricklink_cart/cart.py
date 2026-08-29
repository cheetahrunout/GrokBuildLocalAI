"""Drive one item, and then a whole list, into the BrickLink cart."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable
from urllib.parse import urlparse

from . import colors as colormod
from .browser import BrickLinkSession
from .choose import Plan, Policy, plan_item
from .countries import NAME_TO_CODE
from .models import (
    STATUS_ADDED,
    STATUS_FAILED,
    STATUS_NO_OFFERS,
    STATUS_PARTIAL,
    STATUS_PLANNED,
    STATUS_SKIPPED,
    Allocation,
    ItemResult,
    LotOffer,
    WantedItem,
)
from .scrape import parse_offer
from .state import RunState
from .urls import item_for_sale_url


@dataclass
class RunOptions:
    policy: Policy = field(default_factory=Policy)
    dry_run: bool = True
    max_rows: int = 150
    delay_s: float = 2.0
    verify_color: bool = True
    strict_color: bool = False
    for_sale_options: dict | None = None
    table_timeout_s: float = 15.0
    confirm_timeout_s: float = 8.0
    retry_failed: bool = False


ColorVerdict = tuple[bool | None, str]


def verify_color(session: BrickLinkSession, item: WantedItem, table: dict[int, str] | None) -> ColorVerdict:
    """``True`` confirmed, ``False`` contradicted, ``None`` page did not say.

    A colour drop-down is authoritative: whatever option is selected is the
    colour BrickLink is showing. Only if no drop-down names a colour do we fall
    back to the heading and other colour-ish text on the page.
    """

    context = session.color_context()
    extra = (item.color_name,) if item.color_name else ()

    for select in context.get("selects", []):
        token = _color_token(select.get("text", ""))
        found = colormod.find_known_color(token, table, extra) if token else None
        if found is None:
            continue  # not a colour drop-down
        if colormod.matches(item.color_id, token, item.color_name, table):
            return True, token
        return False, token

    contradiction = ""
    texts = [t for t in context.get("tagged", []) if t]
    texts += [context.get("heading", ""), context.get("title", "")]
    for text in (t for t in texts if t.strip()):
        found = colormod.find_known_color(text, table, extra)
        if found is None:
            continue
        if colormod.matches(item.color_id, text, item.color_name, table):
            return True, text
        contradiction = contradiction or found[1]
    if contradiction:
        return False, contradiction
    return None, "; ".join(texts[:3])[:200]


def _color_token(text: str) -> str:
    """``"Red (1,204)"`` -> ``"Red"``; drops the label and any lot count."""

    cleaned = re.sub(r"\(.*?\)", " ", text or "")
    cleaned = re.sub(r"^\s*colou?r\s*:\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def wait_for_rows(session: BrickLinkSession, options: RunOptions) -> dict:
    """Poll until the lots table renders, it says there is nothing, or we give up."""

    deadline = time.time() + options.table_timeout_s
    result: dict = {}
    while time.time() < deadline:
        result = session.scrape_rows(options.max_rows)
        if result.get("rows") or result.get("empty") or result.get("signedOut"):
            return result
        time.sleep(0.5)
    return result


def offers_from(rows: Iterable[dict]) -> list[LotOffer]:
    countries = NAME_TO_CODE
    offers = []
    for row in rows:
        offers.append(
            parse_offer(
                row_index=int(row.get("index", 0)),
                cells=list(row.get("cells") or []),
                links=[tuple(pair) for pair in (row.get("links") or []) if len(pair) == 2],
                hints=list(row.get("hints") or []),
                countries=countries,
            )
        )
    return offers


def _relocate(session: BrickLinkSession, offer: LotOffer, options: RunOptions) -> int | None:
    """Find a lot again after the table re-rendered, by store and price."""

    fresh = session.scrape_rows(options.max_rows)
    for candidate in offers_from(fresh.get("rows") or []):
        same_store = candidate.store and candidate.store == offer.store
        same_price = (
            candidate.unit_price is not None
            and offer.unit_price is not None
            and abs(candidate.unit_price - offer.unit_price) < 1e-6
        )
        if same_store and (same_price or offer.unit_price is None):
            return candidate.row_index
    return None


def add_allocation(
    session: BrickLinkSession, allocation: Allocation, options: RunOptions
) -> tuple[bool, bool, str]:
    """Click one lot into the cart. Returns (clicked, confirmed, message)."""

    page = session.page
    row_index = allocation.offer.row_index
    before = session.cart_count()
    # A confirmation left over from the previous lot must not count as this
    # one's; only a message that appears after this click does.
    stale = session.add_feedback()

    qty_field = page.query_selector(f'[data-blcart-qty="{row_index}"]')
    if qty_field:
        try:
            qty_field.fill(str(allocation.qty))
        except Exception as exc:
            return False, False, f"could not type the quantity: {exc}"

    button = page.query_selector(f'[data-blcart-add="{row_index}"]')
    if button is None:
        return False, False, "the Add to Cart control was no longer on the row"
    try:
        button.click()
    except Exception as exc:
        return False, False, f"clicking Add to Cart failed: {exc}"

    dialog = session.find_confirm_dialog()
    if dialog.get("found"):
        if dialog.get("hasQty"):
            field = page.query_selector('[data-blcart-confirm-qty="1"]')
            if field:
                try:
                    field.fill(str(allocation.qty))
                except Exception:
                    pass
        confirm = page.query_selector('[data-blcart-confirm="1"]')
        if confirm is not None:
            try:
                confirm.click()
            except Exception as exc:
                return True, False, f"clicking the confirmation failed: {exc}"

    deadline = time.time() + options.confirm_timeout_s
    error = ""
    while time.time() < deadline:
        feedback = session.add_feedback()
        if feedback.get("ok") and not stale.get("ok"):
            return True, True, "page confirmed the add"
        fresh_error = feedback.get("error") or ""
        if fresh_error and fresh_error != stale.get("error"):
            error = fresh_error
        after = session.cart_count()
        if before is not None and after is not None and after > before:
            return True, True, f"cart went from {before} to {after}"
        time.sleep(0.5)

    if error:
        return True, False, f"BrickLink said: {error}"
    return True, False, "could not confirm the lot reached the cart"


def process_item(
    session: BrickLinkSession,
    item: WantedItem,
    options: RunOptions,
    used_stores: set[str] | None = None,
    colors_table: dict[int, str] | None = None,
) -> ItemResult:
    url = item_for_sale_url(
        item.item_no,
        item.color_id,
        item_type=item.item_type,
        condition=options.policy.condition,
        options=options.for_sale_options,
    )
    result = ItemResult(item=item, status=STATUS_FAILED, url=url)

    session.goto(url, fresh=True)
    ships_filter = session.ensure_ships_to_filter()
    if ships_filter.get("changed"):
        time.sleep(1.5)  # the table re-renders when the filter is ticked

    if options.verify_color:
        verdict, evidence = verify_color(session, item, colors_table)
        if verdict is False:
            session.dump(f"colour-{item.item_no}-{item.color_id}")
            result.status = STATUS_SKIPPED
            result.message = f"page shows colour {evidence!r}, not {item.color_name or item.color_id}"
            return result
        if verdict is None:
            note = "colour not confirmed on the page"
            if options.strict_color:
                session.dump(f"colour-unverified-{item.item_no}-{item.color_id}")
                result.status = STATUS_SKIPPED
                result.message = note + " (--strict-color)"
                return result
            result.message = note

    scraped = wait_for_rows(session, options)
    if scraped.get("signedOut"):
        result.status = STATUS_FAILED
        result.message = "BrickLink is asking for a login on this page"
        session.dump(f"signedout-{item.item_no}")
        return result

    rows = scraped.get("rows") or []
    if not rows:
        result.status = STATUS_NO_OFFERS
        result.message = "no lots for sale in this colour" if scraped.get("empty") else "no rows found on the page"
        if not scraped.get("empty"):
            session.dump(f"norows-{item.item_no}-{item.color_id}")
        return result

    offers = offers_from(rows)
    plan = plan_item(item.qty, offers, options.policy, used_stores)
    result.allocations = list(plan.allocations)
    if not plan.allocations:
        result.status = STATUS_NO_OFFERS
        result.message = _rejection_summary(plan)
        return result

    if options.dry_run:
        result.status = STATUS_PLANNED
        result.added_qty = plan.qty
        result.message = plan.note
        return result

    return _perform_adds(session, result, plan, options)


def _perform_adds(
    session: BrickLinkSession, result: ItemResult, plan: Plan, options: RunOptions
) -> ItemResult:
    confirmed: list[Allocation] = []
    problems: list[str] = []
    for position, allocation in enumerate(plan.allocations):
        if position > 0:
            time.sleep(0.8)
            _back_to_item(session, result.url)
            relocated = _relocate(session, allocation.offer, options)
            if relocated is None:
                problems.append(f"lost the row for {allocation.offer.store or 'a seller'} after the first add")
                continue
            allocation.offer.row_index = relocated
        clicked, ok, message = add_allocation(session, allocation, options)
        result.clicked = result.clicked or clicked
        if ok:
            confirmed.append(allocation)
        else:
            problems.append(f"{allocation.offer.store or 'seller'}: {message}")
            session.dump(f"add-{result.item.item_no}-{result.item.color_id}-{position}")

    result.allocations = confirmed
    result.added_qty = sum(a.qty for a in confirmed)
    notes = [note for note in (plan.note, *problems) if note]
    result.message = "; ".join(notes)
    if result.added_qty >= result.item.qty:
        result.status = STATUS_ADDED
    elif result.added_qty > 0:
        result.status = STATUS_PARTIAL
    else:
        result.status = STATUS_FAILED
    return result


def _back_to_item(session: BrickLinkSession, url: str) -> None:
    """Adding a lot can bounce you to the cart; come back before the next one."""

    if not url:
        return
    try:
        current = session.page.url or ""
    except Exception:
        return
    if urlparse(current).path == urlparse(url).path:
        return
    session.goto(url, fresh=True)
    time.sleep(0.5)


def _rejection_summary(plan: Plan) -> str:
    if not plan.rejected:
        return plan.note or "no lots for sale"
    counts: dict[str, int] = {}
    for _offer, reason in plan.rejected:
        counts[reason] = counts.get(reason, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
    detail = "; ".join(f"{reason} ({count})" for reason, count in ranked)
    return f"{plan.note}: {detail}"


def run_list(
    session: BrickLinkSession,
    items: list[WantedItem],
    options: RunOptions,
    state: RunState | None = None,
    log: Callable[[str], None] = print,
    colors_table: dict[int, str] | None = None,
) -> list[ItemResult]:
    """Work through the list, keeping the cart to as few stores as possible."""

    results: list[ItemResult] = []
    used_stores: set[str] = set()
    total = len(items)
    for position, item in enumerate(items, start=1):
        prefix = f"[{position}/{total}] {item.label()}"
        if state is not None:
            reason = state.skip_reason(item, options.retry_failed)
            if reason:
                log(f"{prefix}\n    skipped: {reason}")
                results.append(ItemResult(item=item, status=STATUS_SKIPPED, message=reason))
                continue
        log(prefix)
        try:
            result = process_item(session, item, options, used_stores, colors_table)
        except Exception as exc:  # one bad page must not end the run
            session.dump(f"error-{item.item_no}-{item.color_id}")
            result = ItemResult(item=item, status=STATUS_FAILED, message=f"{type(exc).__name__}: {exc}")
        results.append(result)
        for store in result.stores():
            used_stores.add(store.strip().lower())
        if state is not None:
            state.record(result, clicked=result.clicked)
            state.save()
        log("    " + describe(result))
        if position < total and options.delay_s > 0:
            time.sleep(options.delay_s)
    return results


def describe(result: ItemResult) -> str:
    bits = [result.status]
    if result.allocations:
        detail = ", ".join(f"{a.qty} from {a.offer.store or '?'} @ {a.offer.currency}{a.offer.unit_price:.4f}"
                           if a.offer.unit_price is not None else f"{a.qty} from {a.offer.store or '?'}"
                           for a in result.allocations)
        bits.append(detail)
    cost = result.cost()
    if cost is not None and result.allocations:
        bits.append(f"~{result.allocations[0].offer.currency}{cost:.2f}")
    if result.missing_qty and result.status not in {STATUS_SKIPPED}:
        bits.append(f"{result.missing_qty} short")
    if result.message:
        bits.append(result.message)
    return " | ".join(bits)
