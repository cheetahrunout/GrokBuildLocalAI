"""Decide which lots to buy for one wanted item.

Pure functions over :class:`LotOffer` lists. Every rejection carries a reason,
so the run report can say *why* a part was skipped instead of just failing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .countries import matches as country_matches
from .models import CONDITION_ANY, CONDITION_LABELS, Allocation, LotOffer


@dataclass
class Policy:
    """Buying rules. The defaults are "new parts, sellers that ship to me"."""

    condition: str = "N"
    max_sellers_per_item: int = 3
    max_unit_price: float | None = None
    min_lot_qty: int = 1
    allowed_countries: tuple[str, ...] = ()
    blocked_stores: tuple[str, ...] = ()
    preferred_stores: tuple[str, ...] = ()
    require_ships_to: bool = True
    require_known_price: bool = True
    consolidate: bool = True
    consolidation_bonus: float = 0.15
    allow_partial: bool = True

    def store_blocked(self, store: str) -> bool:
        folded = (store or "").strip().lower()
        return any(folded == b.strip().lower() for b in self.blocked_stores)

    def store_preferred(self, store: str) -> bool:
        folded = (store or "").strip().lower()
        return any(folded == p.strip().lower() for p in self.preferred_stores)


@dataclass
class Plan:
    allocations: list[Allocation] = field(default_factory=list)
    rejected: list[tuple[LotOffer, str]] = field(default_factory=list)
    note: str = ""

    @property
    def qty(self) -> int:
        return sum(a.qty for a in self.allocations)

    def cost(self) -> float | None:
        parts = [a.subtotal() for a in self.allocations]
        if not parts or any(p is None for p in parts):
            return None
        return round(sum(p for p in parts if p is not None), 4)


def filter_offers(offers: list[LotOffer], policy: Policy) -> tuple[list[LotOffer], list[tuple[LotOffer, str]]]:
    kept: list[LotOffer] = []
    rejected: list[tuple[LotOffer, str]] = []
    for offer in offers:
        reason = _reject_reason(offer, policy)
        if reason:
            rejected.append((offer, reason))
        else:
            kept.append(offer)
    return kept, rejected


def _reject_reason(offer: LotOffer, policy: Policy) -> str:
    if policy.condition != CONDITION_ANY:
        if offer.condition and offer.condition != policy.condition:
            return f"condition is {CONDITION_LABELS.get(offer.condition, offer.condition)}"
        if not offer.condition:
            return "condition could not be read from the row"
    if offer.quantity <= 0:
        return "no quantity on the row"
    if offer.quantity < policy.min_lot_qty:
        return f"lot has {offer.quantity}, below the {policy.min_lot_qty} minimum"
    if policy.require_ships_to and offer.ships_to_me is False:
        return "seller does not ship to your country"
    if policy.store_blocked(offer.store):
        return f"store {offer.store!r} is on the block list"
    if policy.allowed_countries and not country_matches(offer.seller_country, policy.allowed_countries):
        seen = offer.seller_country or "unknown"
        return f"seller country {seen} is not in {','.join(policy.allowed_countries)}"
    if offer.unit_price is None and policy.require_known_price:
        return "price could not be read from the row"
    if policy.max_unit_price is not None and offer.unit_price is not None and offer.unit_price > policy.max_unit_price:
        return f"unit price {offer.unit_price:.4f} is over the {policy.max_unit_price:.4f} cap"
    return ""


def effective_price(offer: LotOffer, policy: Policy, used_stores: set[str]) -> float:
    """Price used for ranking only -- never what gets paid.

    Lots from a store already in this run's cart are ranked as if they were
    cheaper, because one more line in an existing order beats a second parcel.
    """

    if offer.unit_price is None:
        return float("inf")
    price = offer.unit_price
    folded = (offer.store or "").strip().lower()
    discount = 0.0
    if policy.consolidate and folded and folded in used_stores:
        discount += policy.consolidation_bonus
    if policy.store_preferred(offer.store):
        discount += policy.consolidation_bonus
    return price * max(0.0, 1.0 - min(discount, 0.9))


def plan_item(
    qty: int,
    offers: list[LotOffer],
    policy: Policy,
    used_stores: set[str] | None = None,
) -> Plan:
    """Pick lots covering ``qty`` pieces, preferring a single seller."""

    used = {s.strip().lower() for s in (used_stores or set()) if s}
    kept, rejected = filter_offers(offers, policy)
    plan = Plan(rejected=rejected)
    if qty <= 0:
        plan.note = "nothing to buy"
        return plan
    if not kept:
        plan.note = "no lot passed the filters" if offers else "no lots for sale"
        return plan

    ranked = sorted(kept, key=lambda o: (effective_price(o, policy, used), -o.quantity, o.row_index))

    single = [o for o in ranked if o.quantity >= qty]
    if single:
        winner = single[0]
        plan.allocations.append(Allocation(winner, qty))
        plan.note = f"one seller covers all {qty}"
        return plan

    if policy.max_sellers_per_item <= 1:
        best = ranked[0]
        if not policy.allow_partial:
            plan.note = f"no single seller has {qty} and splitting is off"
            return plan
        plan.allocations.append(Allocation(best, best.quantity))
        plan.note = f"only {best.quantity} of {qty} available from one seller"
        return plan

    remaining = qty
    pool = list(ranked)
    while remaining > 0 and pool and len(plan.allocations) < policy.max_sellers_per_item:
        slots_left = policy.max_sellers_per_item - len(plan.allocations)
        # Each remaining seller has to carry this much for the split to close.
        share = -(-remaining // slots_left)
        big_enough = [o for o in pool if o.quantity >= share]
        # Cheapest lot that still lets the split finish; otherwise the biggest
        # lot going, so a scarce seller slot is never spent on a handful.
        offer = big_enough[0] if big_enough else max(pool, key=lambda o: (o.quantity, -effective_price(o, policy, used)))
        pool.remove(offer)
        take = min(offer.quantity, remaining)
        if take <= 0:
            continue
        plan.allocations.append(Allocation(offer, take))
        remaining -= take

    if remaining > 0:
        if not policy.allow_partial:
            plan.allocations.clear()
            plan.note = f"could not cover {qty} within {policy.max_sellers_per_item} sellers"
            return plan
        plan.note = f"{qty - remaining} of {qty} covered by {len(plan.allocations)} seller(s); {remaining} short"
    else:
        plan.note = f"split across {len(plan.allocations)} sellers"
    return plan
