import pytest

from bricklink_cart.choose import Policy, effective_price, filter_offers, plan_item
from bricklink_cart.models import LotOffer


def lot(index, store, qty, price, condition="N", country="NL", ships=None):
    return LotOffer(
        row_index=index,
        store=store,
        quantity=qty,
        unit_price=price,
        currency="EUR",
        condition=condition,
        seller_country=country,
        ships_to_me=ships,
    )


def test_new_only_is_the_default():
    kept, rejected = filter_offers([lot(0, "A", 10, 0.02), lot(1, "B", 10, 0.01, condition="U")], Policy())
    assert [o.store for o in kept] == ["A"]
    assert rejected[0][1] == "condition is Used"


def test_a_row_with_no_readable_condition_is_never_bought():
    _kept, rejected = filter_offers([lot(0, "A", 10, 0.02, condition="")], Policy())
    assert rejected[0][1] == "condition could not be read from the row"


def test_used_can_be_asked_for_explicitly():
    kept, _ = filter_offers([lot(0, "B", 10, 0.01, condition="U")], Policy(condition="U"))
    assert [o.store for o in kept] == ["B"]


def test_non_shipping_sellers_are_dropped():
    _kept, rejected = filter_offers([lot(0, "A", 10, 0.02, ships=False)], Policy())
    assert rejected[0][1] == "seller does not ship to your country"


def test_country_price_and_lot_size_limits():
    offers = [lot(0, "DE", 10, 0.02, country="DE"), lot(1, "NL", 10, 0.02), lot(2, "Pricey", 10, 9.0), lot(3, "Tiny", 1, 0.01)]
    kept, rejected = filter_offers(offers, Policy(allowed_countries=("NL",), max_unit_price=1.0, min_lot_qty=2))
    assert [o.store for o in kept] == ["NL"]
    reasons = {o.store: r for o, r in rejected}
    assert "not in NL" in reasons["DE"]
    assert "over the" in reasons["Pricey"]
    assert "below the 2 minimum" in reasons["Tiny"]


def test_country_names_and_codes_are_interchangeable():
    kept, _ = filter_offers([lot(0, "A", 10, 0.02, country="Netherlands")], Policy(allowed_countries=("NL",)))
    assert len(kept) == 1


def test_one_seller_who_can_cover_it_all_wins():
    plan = plan_item(30, [lot(0, "Tiny", 2, 0.01), lot(1, "Big", 50, 0.05)], Policy())
    assert [(a.offer.store, a.qty) for a in plan.allocations] == [("Big", 30)]
    assert plan.note == "one seller covers all 30"
    assert plan.cost() == 1.5


def test_cheapest_of_the_sellers_who_can_cover_it():
    offers = [lot(0, "Dear", 50, 0.05), lot(1, "Cheap", 50, 0.02), lot(2, "Cheapest but small", 5, 0.01)]
    plan = plan_item(30, offers, Policy())
    assert [(a.offer.store, a.qty) for a in plan.allocations] == [("Cheap", 30)]


def test_split_prefers_lots_big_enough_to_finish_the_job():
    offers = [lot(0, "Twenty", 20, 0.02), lot(1, "AlsoTwenty", 20, 0.03), lot(2, "Five", 5, 0.01)]
    plan = plan_item(60, offers, Policy(max_sellers_per_item=2))
    assert [(a.offer.store, a.qty) for a in plan.allocations] == [("Twenty", 20), ("AlsoTwenty", 20)]
    assert "40 of 60" in plan.note


def test_split_skips_a_tiny_cheap_lot_that_would_cost_a_parcel():
    offers = [lot(0, "Twenty", 20, 0.02), lot(1, "Rest", 20, 0.03), lot(2, "Two", 2, 0.001)]
    plan = plan_item(30, offers, Policy(max_sellers_per_item=3))
    assert [(a.offer.store, a.qty) for a in plan.allocations] == [("Twenty", 20), ("Rest", 10)]


def test_stores_already_in_the_cart_are_favoured():
    offers = [lot(0, "New shop", 50, 0.020), lot(1, "In cart", 50, 0.022)]
    assert [a.offer.store for a in plan_item(10, offers, Policy()).allocations] == ["New shop"]
    consolidated = plan_item(10, offers, Policy(), used_stores={"in cart"})
    assert [a.offer.store for a in consolidated.allocations] == ["In cart"]


def test_consolidation_does_not_override_a_big_price_gap():
    offers = [lot(0, "New shop", 50, 0.02), lot(1, "In cart", 50, 0.20)]
    plan = plan_item(10, offers, Policy(), used_stores={"in cart"})
    assert [a.offer.store for a in plan.allocations] == ["New shop"]


def test_preferred_and_blocked_stores():
    offers = [lot(0, "Cheap", 50, 0.020), lot(1, "Favourite", 50, 0.022)]
    plan = plan_item(10, offers, Policy(preferred_stores=("favourite",)))
    assert [a.offer.store for a in plan.allocations] == ["Favourite"]
    blocked = plan_item(10, offers, Policy(blocked_stores=("Cheap",)))
    assert [a.offer.store for a in blocked.allocations] == ["Favourite"]


def test_partial_fills_are_allowed_but_visible():
    plan = plan_item(100, [lot(0, "Small", 10, 0.02)], Policy())
    assert plan.qty == 10
    assert "10 of 100" in plan.note


def test_no_partial_means_all_or_nothing():
    plan = plan_item(100, [lot(0, "Small", 10, 0.02)], Policy(allow_partial=False))
    assert plan.allocations == []
    assert "could not cover 100" in plan.note


def test_no_usable_lots_explains_itself():
    plan = plan_item(5, [lot(0, "Used", 50, 0.01, condition="U")], Policy())
    assert plan.allocations == []
    assert plan.note == "no lot passed the filters"
    assert plan_item(5, [], Policy()).note == "no lots for sale"


def test_a_lot_with_no_readable_price_is_left_alone():
    unpriced = lot(0, "Mystery", 50, None)
    plan = plan_item(5, [unpriced], Policy())
    assert plan.allocations == []
    assert plan.rejected[0][1] == "price could not be read from the row"
    assert effective_price(unpriced, Policy(), set()) == float("inf")
