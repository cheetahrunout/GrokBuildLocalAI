"""Console summary and CSV report for a run."""

from __future__ import annotations

import csv
from pathlib import Path

from .models import (
    STATUS_ADDED,
    STATUS_FAILED,
    STATUS_NO_OFFERS,
    STATUS_PARTIAL,
    STATUS_PLANNED,
    STATUS_SKIPPED,
    ItemResult,
)

STATUS_ORDER = [STATUS_ADDED, STATUS_PLANNED, STATUS_PARTIAL, STATUS_NO_OFFERS, STATUS_FAILED, STATUS_SKIPPED]
STATUS_TEXT = {
    STATUS_ADDED: "added to cart",
    STATUS_PLANNED: "planned (dry run)",
    STATUS_PARTIAL: "partly added",
    STATUS_NO_OFFERS: "nothing available",
    STATUS_FAILED: "failed",
    STATUS_SKIPPED: "skipped",
}

FIELDS = [
    "item_no",
    "color_id",
    "color_name",
    "part_name",
    "wanted_qty",
    "added_qty",
    "missing_qty",
    "status",
    "stores",
    "lots",
    "currency",
    "subtotal",
    "message",
    "url",
]


def lots_text(result: ItemResult) -> str:
    parts = []
    for allocation in result.allocations:
        offer = allocation.offer
        price = "?" if offer.unit_price is None else f"{offer.unit_price:.4f}"
        parts.append(f"{offer.store or '?'} x{allocation.qty} @ {price}")
    return "; ".join(parts)


def write_csv(path: str | Path, results: list[ItemResult]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for result in results:
            cost = result.cost()
            currency = result.allocations[0].offer.currency if result.allocations else ""
            writer.writerow(
                {
                    "item_no": result.item.item_no,
                    "color_id": result.item.color_id,
                    "color_name": result.item.color_name,
                    "part_name": result.item.part_name,
                    "wanted_qty": result.item.qty,
                    "added_qty": result.added_qty,
                    "missing_qty": result.missing_qty,
                    "status": result.status,
                    "stores": ", ".join(result.stores()),
                    "lots": lots_text(result),
                    "currency": currency,
                    "subtotal": "" if cost is None else f"{cost:.4f}",
                    "message": result.message,
                    "url": result.url,
                }
            )
    return target


def store_totals(results: list[ItemResult]) -> list[tuple[str, int, int, float | None]]:
    """(store, lots, pieces, spend) sorted by spend, for a shipping-cost view."""

    totals: dict[str, list] = {}
    for result in results:
        for allocation in result.allocations:
            store = allocation.offer.store or "?"
            entry = totals.setdefault(store, [0, 0, 0.0, True])
            entry[0] += 1
            entry[1] += allocation.qty
            subtotal = allocation.subtotal()
            if subtotal is None:
                entry[3] = False
            else:
                entry[2] += subtotal
    rows = [(store, v[0], v[1], round(v[2], 4) if v[3] else None) for store, v in totals.items()]
    return sorted(rows, key=lambda r: (-(r[3] or 0), r[0]))


def summary(results: list[ItemResult], dry_run: bool) -> str:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1

    wanted = sum(r.item.qty for r in results)
    got = sum(r.added_qty for r in results)
    costs = [r.cost() for r in results if r.allocations]
    total = round(sum(c for c in costs if c is not None), 2) if costs and all(c is not None for c in costs) else None
    currency = next((r.allocations[0].offer.currency for r in results if r.allocations), "")

    lines = ["", "=" * 68]
    lines.append("DRY RUN - nothing was added to your cart" if dry_run else "CART RUN")
    lines.append("=" * 68)
    for status in STATUS_ORDER:
        if counts.get(status):
            lines.append(f"  {STATUS_TEXT[status]:<20} {counts[status]:>4} lots")
    lines.append(f"  {'pieces':<20} {got:>4} of {wanted}")
    if total is not None:
        lines.append(f"  {'parts cost':<20} ~{currency}{total:.2f} (excluding shipping)")

    stores = store_totals(results)
    if stores:
        lines.append("")
        lines.append(f"  {len(stores)} store(s) -- each is a separate order and its own shipping:")
        for store, lots, pieces, spend in stores[:15]:
            money = "" if spend is None else f"  ~{currency}{spend:.2f}"
            lines.append(f"    {store:<32} {lots:>3} lots {pieces:>5} pcs{money}")
        if len(stores) > 15:
            lines.append(f"    ... and {len(stores) - 15} more")

    problems = [r for r in results if r.status in {STATUS_FAILED, STATUS_NO_OFFERS, STATUS_PARTIAL}]
    if problems:
        lines.append("")
        lines.append("  needs your attention:")
        for result in problems[:25]:
            lines.append(f"    {result.item.label()}")
            lines.append(f"      {result.status}: {result.message or 'no detail'}")
        if len(problems) > 25:
            lines.append(f"    ... and {len(problems) - 25} more (see the CSV report)")
    lines.append("=" * 68)
    return "\n".join(lines)
