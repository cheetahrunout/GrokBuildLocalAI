from xml.etree import ElementTree as ET

from bricklink_cart.models import WantedItem
from bricklink_cart.urls import catalog_url, for_sale_options, item_for_sale_url
from bricklink_cart.wanted import build_xml, write_xml

ITEMS = [
    WantedItem("3001", 5, 6, "Brick 2 x 4", "Red"),
    WantedItem("3660b", 3, 12, "Slope", "Yellow"),
]


def test_wanted_xml_shape():
    root = ET.fromstring(build_xml(ITEMS))
    assert root.tag == "INVENTORY"
    first = root[0]
    assert [child.tag for child in first] == ["ITEMTYPE", "ITEMID", "COLOR", "MINQTY", "CONDITION", "NOTIFY"]
    assert first.findtext("ITEMID") == "3001"
    assert first.findtext("COLOR") == "5"
    assert first.findtext("MINQTY") == "6"
    assert first.findtext("CONDITION") == "N"


def test_any_condition_leaves_the_field_out():
    root = ET.fromstring(build_xml(ITEMS, condition="A"))
    assert root[0].find("CONDITION") is None


def test_written_file_parses(tmp_path):
    path = write_xml(tmp_path / "wanted.xml", ITEMS, wanted_list_id="12345")
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    assert len(root) == 2
    assert root[1].findtext("WANTEDLISTID") == "12345"


def test_for_sale_link_carries_colour_and_condition():
    url = item_for_sale_url("3001", 5)
    assert url.startswith("https://www.bricklink.com/v2/catalog/catalogitem.page?P=3001#")
    assert "C=5" in url
    assert "%22cond%22%3A%22N%22" in url


def test_used_and_any_conditions():
    assert for_sale_options("U")["cond"] == "U"
    assert "cond" not in for_sale_options("A")


def test_extra_options_are_merged():
    assert for_sale_options("N", {"rpp": 500})["rpp"] == 500


def test_letters_in_part_numbers_are_kept():
    assert "P=3660b" in item_for_sale_url("3660b", 5)
    assert catalog_url("3660b", color_id=5).endswith("P=3660b&idColor=5")
