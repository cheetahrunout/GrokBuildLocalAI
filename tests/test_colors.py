import pytest

from bricklink_cart.colors import check_pair, find_known_color, load_table, matches, normalize


def test_normalize_folds_spelling_and_punctuation():
    assert normalize("Dark Bluish Grey") == normalize("dark bluish gray")
    assert normalize("Trans-Clear") == "trans clear"


def test_known_pairs_agree_and_disagree():
    assert check_pair(5, "Red") is None
    assert check_pair(5, "red") is None
    assert "says 'Blue'" in check_pair(5, "Blue")
    assert check_pair(4242, "Whatever") is None, "unknown ids must never be contradicted"


def test_longest_colour_name_wins():
    assert find_known_color("Reddish Brown Brick 2 x 4") == (88, "Reddish Brown")
    assert find_known_color("Dark Bluish Gray Plate") == (85, "Dark Bluish Gray")


def test_word_boundaries_stop_red_matching_reddish():
    assert matches(5, "Red Brick 2 x 4") is True
    assert matches(5, "Reddish Brown Brick 2 x 4") is False
    assert matches(88, "Reddish Brown Brick 2 x 4") is True


def test_csv_name_covers_ids_outside_the_seed_table():
    assert matches(999, "Sand Green Plate 2 x 2", csv_name="Sand Green") is True
    assert matches(999, "Sand Blue Plate 2 x 2", csv_name="Sand Green") is False


def test_no_colour_in_the_text_is_not_a_match():
    assert matches(5, "Brick 2 x 4") is False
    assert matches(5, "") is False


def test_user_table_overlays_the_seed(tmp_path):
    path = tmp_path / "colors.json"
    path.write_text('{"999": "Sand Green", "5": "Red"}', encoding="utf-8")
    table = load_table(path)
    assert table[999] == "Sand Green"
    assert table[5] == "Red"
    assert table[11] == "Black", "seed entries stay unless overridden"
    assert matches(999, "Sand Green Plate", table=table) is True


def test_bad_user_table_is_rejected(tmp_path):
    path = tmp_path / "colors.json"
    path.write_text('{"red": "Red"}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a number"):
        load_table(path)
