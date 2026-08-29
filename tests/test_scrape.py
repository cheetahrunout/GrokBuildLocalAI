from bricklink_cart.scrape import condition_of, parse_count, parse_money, parse_offer, seller_from_href


def test_prices_in_the_formats_bricklink_prints():
    assert parse_money("~EUR 0,0345") == ("EUR", 0.0345)
    assert parse_money("EUR 0.0345") == ("EUR", 0.0345)
    assert parse_money("US $1,234.56") == ("USD", 1234.56)
    assert parse_money("€0,05") == ("€", 0.05)
    assert parse_money("GBP 12.50") == ("GBP", 12.5)
    assert parse_money("Brick 2 x 4") is None
    assert parse_money("") is None


def test_counts_with_labels_and_separators():
    assert parse_count("Qty: 1,250") == 1250
    assert parse_count("250") == 250
    assert parse_count("Available: 7") == 7
    assert parse_count("no digits") is None


def test_condition_comes_from_its_own_cell_not_a_store_name():
    assert condition_of(["New", "Qty: 4", "Newbury Bricks"]) == "N"
    assert condition_of(["Used", "Qty: 4", "Newbury Bricks"]) == "U"
    assert condition_of(["Qty: 4", "Newbury Bricks"]) == ""


def test_seller_name_from_store_link():
    assert seller_from_href("https://www.bricklink.com/v2/store/home.page?p=brickshop&x=1") == "brickshop"
    assert seller_from_href("https://www.bricklink.com/v2/main.page") == ""


def test_full_row_becomes_an_offer():
    offer = parse_offer(
        row_index=3,
        cells=["New", "Red Brick 2 x 4", "Qty: 120", "~EUR 0,0300", "BrickShop NL"],
        links=[("BrickShop NL", "https://www.bricklink.com/v2/store/home.page?p=brickshop")],
        hints=["Netherlands"],
        countries={"netherlands": "NL"},
    )
    assert (offer.condition, offer.quantity, offer.unit_price, offer.currency) == ("N", 120, 0.03, "EUR")
    assert (offer.store, offer.seller_country, offer.row_index) == ("BrickShop NL", "NL", 3)
    assert offer.ships_to_me is None
    assert offer.total_for(10) == 0.3


def test_a_row_that_cannot_ship_is_marked():
    offer = parse_offer(0, ["New", "Qty: 9", "EUR 0.01", "Faraway", "Does not ship to your country"])
    assert offer.ships_to_me is False


def test_price_cell_is_never_mistaken_for_the_quantity():
    offer = parse_offer(0, ["New", "EUR 0.0300", "Qty: 12"])
    assert (offer.quantity, offer.unit_price) == (12, 0.03)
