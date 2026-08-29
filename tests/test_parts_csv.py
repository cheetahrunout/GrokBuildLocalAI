from pathlib import Path

import pytest

from bricklink_cart.csvload import CsvError, load_csv, load_text

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lego_namen.csv"


def test_reads_the_real_sample_export():
    parts = load_csv(SAMPLE)
    assert parts.total_lots == 43
    assert parts.total_qty == 332
    assert parts.declared_total_qty == 332
    assert parts.totals_match() is True
    assert parts.skipped == []
    assert parts.warnings == []

    first = parts.items[0]
    assert (first.item_no, first.color_id, first.qty) == ("2456", 7, 1)
    assert first.part_name == "Brick 2 x 6"
    assert first.element_ids == ("4181139",)


def test_same_part_in_two_colours_stays_separate():
    parts = load_csv(SAMPLE)
    brick_3001 = [i for i in parts.items if i.item_no == "3001"]
    assert {(i.color_id, i.qty) for i in brick_3001} == {(3, 4), (7, 2), (5, 6)}


def test_letters_in_item_numbers_survive():
    parts = load_csv(SAMPLE)
    assert any(i.item_no == "3678b" for i in parts.items)


def test_duplicate_rows_are_merged_and_reported():
    parts = load_text("BLItemNo,BLColorId,Qty\n3001,5,6\n3001,5,4\n")
    assert [(i.item_no, i.color_id, i.qty) for i in parts.items] == [("3001", 5, 10)]
    assert "merged into 10 pieces" in parts.warnings[0]


def test_semicolons_bom_and_decimal_commas():
    parts = load_text("﻿BLItemNo;BLColorId;Qty;Weight\n3001;5;6;2,32\n")
    assert parts.items[0].qty == 6


def test_alternative_headers():
    parts = load_text("Part,Color ID,Quantity\n3001,5,6\n")
    assert [(i.item_no, i.color_id, i.qty) for i in parts.items] == [("3001", 5, 6)]


def test_thousands_separator_in_quantity():
    parts = load_text("BLItemNo,BLColorId,Qty\n3001,5,\"1,250\"\n")
    assert parts.items[0].qty == 1250


def test_bad_rows_are_skipped_with_a_reason():
    parts = load_text("BLItemNo,BLColorId,Qty\n3001,5,6\n3002,,4\n3003,5,0\n3004,5,x\n")
    assert len(parts.items) == 1
    assert [(s.line, s.reason) for s in parts.skipped] == [
        (3, "colour id '' is not a number"),
        (4, "quantity is 0"),
        (5, "quantity 'x' is not a number"),
    ]


def test_colour_name_contradicting_a_known_id_is_flagged():
    parts = load_text("BLItemNo,BLColorId,ColorName,Qty\n3001,5,Blue,6\n")
    assert "BLColorId 5 is 'Red' on BrickLink, but the CSV says 'Blue'" in parts.warnings


def test_one_id_used_for_two_names_is_flagged():
    parts = load_text("BLItemNo,BLColorId,ColorName,Qty\n3001,999,Sand Green,6\n3002,999,Sand Blue,2\n")
    assert any("more than one colour name" in w for w in parts.warnings)


def test_totals_row_that_disagrees_is_visible():
    parts = load_text("BLItemNo,BLColorId,Qty\n3001,5,6\nTotal qty,,\n99,,\n")
    assert parts.declared_total_qty == 99
    assert parts.totals_match() is False


def test_missing_columns_and_empty_files_raise():
    with pytest.raises(CsvError, match="colour id"):
        load_text("Part,Quantity\n3001,6\n")
    with pytest.raises(CsvError, match="empty"):
        load_text("   ")
    with pytest.raises(CsvError, match="no usable part rows"):
        load_text("BLItemNo,BLColorId,Qty\n")
