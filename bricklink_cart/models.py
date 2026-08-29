"""Value types shared by the CSV, selection and browser layers."""

from __future__ import annotations

from dataclasses import dataclass, field

CONDITION_NEW = "N"
CONDITION_USED = "U"
CONDITION_ANY = "A"

CONDITION_LABELS = {CONDITION_NEW: "New", CONDITION_USED: "Used", CONDITION_ANY: "Any"}


@dataclass(frozen=True)
class WantedItem:
    """One part, in one colour, in the quantity the build needs."""

    item_no: str
    color_id: int
    qty: int
    part_name: str = ""
    color_name: str = ""
    item_type: str = "P"
    element_ids: tuple[str, ...] = ()
    source_rows: tuple[int, ...] = ()

    @property
    def key(self) -> tuple[str, int]:
        return (self.item_no, self.color_id)

    def label(self) -> str:
        color = self.color_name or f"color {self.color_id}"
        name = self.part_name or self.item_no
        return f"{self.qty}x {color} {name} ({self.item_no}, BLColorId {self.color_id})"


@dataclass
class LotOffer:
    """A single seller's lot as scraped from the "Lots For Sale" table."""

    row_index: int
    store: str = ""
    store_url: str = ""
    seller_country: str = ""
    condition: str = ""
    quantity: int = 0
    unit_price: float | None = None
    currency: str = ""
    ships_to_me: bool | None = None
    raw_text: str = ""

    def is_new(self) -> bool:
        return self.condition == CONDITION_NEW

    def total_for(self, qty: int) -> float | None:
        if self.unit_price is None:
            return None
        return round(self.unit_price * qty, 4)

    def describe(self) -> str:
        price = "?" if self.unit_price is None else f"{self.currency}{self.unit_price:.4f}"
        country = f" [{self.seller_country}]" if self.seller_country else ""
        return f"{self.store or '?'}{country} qty {self.quantity} @ {price}"


@dataclass
class Allocation:
    """Take ``qty`` pieces out of ``offer``."""

    offer: LotOffer
    qty: int

    def subtotal(self) -> float | None:
        return self.offer.total_for(self.qty)


STATUS_ADDED = "added"
STATUS_PARTIAL = "partial"
STATUS_PLANNED = "planned"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"
STATUS_NO_OFFERS = "no_offers"


@dataclass
class ItemResult:
    """What happened to one wanted item during a run."""

    item: WantedItem
    status: str
    added_qty: int = 0
    allocations: list[Allocation] = field(default_factory=list)
    message: str = ""
    url: str = ""
    # True once Add to Cart has been clicked, whatever came of it. A re-run
    # must not click again on the strength of an unconfirmed first attempt.
    clicked: bool = False

    @property
    def missing_qty(self) -> int:
        return max(0, self.item.qty - self.added_qty)

    def cost(self) -> float | None:
        subtotals = [a.subtotal() for a in self.allocations]
        if not subtotals or any(s is None for s in subtotals):
            return None
        return round(sum(s for s in subtotals if s is not None), 4)

    def stores(self) -> list[str]:
        seen: list[str] = []
        for allocation in self.allocations:
            if allocation.offer.store and allocation.offer.store not in seen:
                seen.append(allocation.offer.store)
        return seen
