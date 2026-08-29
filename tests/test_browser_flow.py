"""End to end over the browser layer, against a local BrickLink-shaped page.

Covers the parts that only exist inside a real DOM: row discovery, stamping,
quantity entry, the click, and confirming the lot landed in the cart.
"""

from __future__ import annotations

import pytest

from bricklink_cart import cart as cartmod
from bricklink_cart.cart import RunOptions, offers_from, process_item, verify_color, wait_for_rows
from bricklink_cart.choose import Policy
from bricklink_cart.models import STATUS_ADDED, STATUS_PLANNED, STATUS_SKIPPED, WantedItem


@pytest.fixture
def page_at(browser_session, for_sale_url):
    def go():
        browser_session.goto(for_sale_url, fresh=True)
        return browser_session

    return go


def test_scrapes_every_lot(page_at):
    session = page_at()
    scraped = session.scrape_rows(50)
    assert scraped["strategy"] == "cart-control"
    offers = offers_from(scraped["rows"])
    assert len(offers) == 5
    by_store = {o.store: o for o in offers}
    tiny = by_store["Tiny Lots"]
    assert (tiny.condition, tiny.quantity, tiny.unit_price, tiny.currency) == ("N", 4, 0.018, "EUR")
    assert by_store["Used World"].condition == "U"
    assert by_store["Faraway Bricks"].ships_to_me is False
    assert by_store["Steine Haus"].seller_country == "DE"
    assert by_store["Big Bricks NL"].seller_country == "NL"


def test_policy_rejects_used_and_non_shipping(page_at):
    session = page_at()
    offers = offers_from(session.scrape_rows(50)["rows"])
    from bricklink_cart.choose import filter_offers

    kept, rejected = filter_offers(offers, Policy())
    assert {o.store for o in kept} == {"Tiny Lots", "Big Bricks NL", "Steine Haus"}
    reasons = {o.store: r for o, r in rejected}
    assert reasons["Used World"] == "condition is Used"
    assert reasons["Faraway Bricks"] == "seller does not ship to your country"


def test_color_is_read_from_the_page(page_at):
    session = page_at()
    red = WantedItem("3001", 5, 6, "Brick 2 x 4", "Red")
    blue = WantedItem("3001", 7, 6, "Brick 2 x 4", "Blue")
    assert verify_color(session, red, None)[0] is True
    assert verify_color(session, blue, None)[0] is False


def test_ships_to_filter_is_ticked_once(page_at):
    session = page_at()
    first = session.ensure_ships_to_filter()
    assert first == {"found": True, "changed": True, "label": "Sellers that ship to me"}
    assert session.ensure_ships_to_filter()["changed"] is False


def test_cart_count_is_read(page_at):
    session = page_at()
    assert session.cart_count() == 0


def test_dry_run_plans_without_clicking(page_at, monkeypatch, for_sale_url):
    session = page_at()
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: for_sale_url)
    item = WantedItem("3001", 5, 30, "Brick 2 x 4", "Red")
    result = process_item(session, item, RunOptions(dry_run=True))
    assert result.status == STATUS_PLANNED
    assert [(a.offer.store, a.qty) for a in result.allocations] == [("Steine Haus", 30)]
    assert session.page.evaluate("window.added") == []


def test_buy_adds_the_right_quantity(page_at, monkeypatch, for_sale_url):
    session = page_at()
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: for_sale_url)
    item = WantedItem("3001", 5, 30, "Brick 2 x 4", "Red")
    result = process_item(session, item, RunOptions(dry_run=False))
    assert result.status == STATUS_ADDED
    assert result.added_qty == 30
    assert session.page.evaluate("window.added") == [{"store": "Steine Haus", "qty": 30}]
    assert session.cart_count() == 1


def test_split_across_sellers_when_no_single_lot_is_big_enough(page_at, monkeypatch, for_sale_url):
    session = page_at()
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: for_sale_url)
    item = WantedItem("3001", 5, 300, "Brick 2 x 4", "Red")
    result = process_item(session, item, RunOptions(dry_run=False))
    assert result.status == STATUS_ADDED
    # The second add cannot lean on the first one's toast; the cart count is
    # what confirms it.
    assert result.added_qty == 300
    assert session.page.evaluate("window.added") == [
        {"store": "Big Bricks NL", "qty": 250},
        {"store": "Steine Haus", "qty": 50},
    ]


def test_wrong_colour_page_is_skipped(page_at, monkeypatch, for_sale_url):
    session = page_at()
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: for_sale_url)
    item = WantedItem("3001", 7, 5, "Brick 2 x 4", "Blue")
    result = process_item(session, item, RunOptions(dry_run=False))
    assert result.status == STATUS_SKIPPED
    assert "not Blue" in result.message
    assert session.page.evaluate("window.added") == []


def test_seller_country_filter(page_at, monkeypatch, for_sale_url):
    session = page_at()
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: for_sale_url)
    item = WantedItem("3001", 5, 30, "Brick 2 x 4", "Red")
    options = RunOptions(dry_run=True, policy=Policy(allowed_countries=("NL",)))
    result = process_item(session, item, options)
    assert [(a.offer.store, a.qty) for a in result.allocations] == [("Big Bricks NL", 30)]


def test_confirmation_dialog_is_filled_and_confirmed(browser_session, monkeypatch, modal_url):
    browser_session.goto(modal_url, fresh=True)
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: modal_url)
    item = WantedItem("3021", 3, 8, "Plate 2 x 3", "Yellow")
    result = process_item(browser_session, item, RunOptions(dry_run=False))
    assert result.status == STATUS_ADDED
    assert browser_session.page.evaluate("window.added") == [{"store": "Plates NL", "qty": 8}]


def test_empty_colour_reports_no_offers(browser_session, monkeypatch, no_lots_url):
    from bricklink_cart.models import STATUS_NO_OFFERS

    browser_session.goto(no_lots_url, fresh=True)
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: no_lots_url)
    item = WantedItem("2456", 7, 1, "Brick 2 x 6", "Blue")
    options = RunOptions(dry_run=False, table_timeout_s=3.0)
    result = process_item(browser_session, item, options)
    assert result.status == STATUS_NO_OFFERS
    assert "no lots for sale" in result.message


def test_leaving_the_item_page_sends_you_back(browser_session, for_sale_url, no_lots_url):
    browser_session.goto(for_sale_url, fresh=True)
    cartmod._back_to_item(browser_session, for_sale_url)
    assert browser_session.page.url == for_sale_url, "same page, no reload"

    browser_session.goto(no_lots_url, fresh=True)
    cartmod._back_to_item(browser_session, for_sale_url)
    assert browser_session.page.url == for_sale_url, "bounced away, so navigate back"


def test_a_leftover_confirmation_is_not_treated_as_success(browser_session, monkeypatch, stale_toast_url):
    from bricklink_cart.models import STATUS_FAILED

    browser_session.goto(stale_toast_url, fresh=True)
    monkeypatch.setattr(cartmod, "item_for_sale_url", lambda *a, **k: stale_toast_url)
    item = WantedItem("87079", 3, 1, "Tile 2 x 4", "Yellow")
    options = RunOptions(dry_run=False, confirm_timeout_s=2.0)
    result = process_item(browser_session, item, options)
    assert result.status == STATUS_FAILED
    assert result.added_qty == 0
    assert "could not confirm" in result.message
    assert result.clicked is True, "a click that happened must be remembered"
