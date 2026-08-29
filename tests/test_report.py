import csv

from bricklink_cart.models import (
    STATUS_ADDED,
    STATUS_NO_OFFERS,
    STATUS_PARTIAL,
    Allocation,
    ItemResult,
    LotOffer,
    WantedItem,
)
from bricklink_cart.report import store_totals, summary, write_csv


def offer(store, price):
    return LotOffer(0, store=store, quantity=999, unit_price=price, currency="EUR", condition="N")


RESULTS = [
    ItemResult(
        WantedItem("3001", 5, 6, "Brick 2 x 4", "Red"),
        STATUS_ADDED,
        6,
        [Allocation(offer("Big Bricks", 0.03), 6)],
        "one seller covers all 6",
    ),
    ItemResult(
        WantedItem("3002", 3, 12, "Brick 2 x 3", "Yellow"),
        STATUS_PARTIAL,
        8,
        [Allocation(offer("Big Bricks", 0.02), 5), Allocation(offer("Steine", 0.04), 3)],
        "8 of 12 covered",
    ),
    ItemResult(WantedItem("9999", 7, 4, "Rare", "Blue"), STATUS_NO_OFFERS, 0, [], "no lots for sale"),
]


def test_store_totals_group_the_order_by_shop():
    totals = dict((row[0], row[1:]) for row in store_totals(RESULTS))
    assert totals["Big Bricks"] == (2, 11, 0.28)
    assert totals["Steine"] == (1, 3, 0.12)


def test_summary_counts_pieces_stores_and_problems():
    text = summary(RESULTS, dry_run=False)
    assert "pieces                 14 of 22" in text
    assert "2 store(s)" in text
    assert "~EUR0.40" in text
    assert "4x Blue Rare (9999, BLColorId 7)" in text
    assert "no lots for sale" in text


def test_dry_run_says_so_loudly():
    assert "nothing was added to your cart" in summary(RESULTS, dry_run=True)


def test_csv_report_has_a_row_per_part(tmp_path):
    path = write_csv(tmp_path / "report.csv", RESULTS)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [r["item_no"] for r in rows] == ["3001", "3002", "9999"]
    assert rows[1]["lots"] == "Big Bricks x5 @ 0.0200; Steine x3 @ 0.0400"
    assert rows[1]["missing_qty"] == "4"
    assert rows[2]["status"] == "no_offers"
