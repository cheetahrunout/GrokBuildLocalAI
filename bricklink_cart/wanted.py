"""Export a part list as a BrickLink Wanted List XML file.

Upload it at /v2/wanted/upload.page. This is the route BrickLink itself
sanctions, and the fallback when the browser automation cannot reach a part:
a wanted list can still be bought in bulk from the site.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from .models import WantedItem

CONDITION_XML = {"N": "N", "U": "U", "A": "X"}


def build_xml(
    items: list[WantedItem],
    condition: str = "N",
    wanted_list_id: str | None = None,
    notify: bool = False,
    remarks: str = "",
) -> str:
    root = ET.Element("INVENTORY")
    for item in items:
        node = ET.SubElement(root, "ITEM")
        ET.SubElement(node, "ITEMTYPE").text = item.item_type
        ET.SubElement(node, "ITEMID").text = item.item_no
        ET.SubElement(node, "COLOR").text = str(item.color_id)
        ET.SubElement(node, "MINQTY").text = str(item.qty)
        cond = CONDITION_XML.get(condition, "N")
        if cond != "X":
            ET.SubElement(node, "CONDITION").text = cond
        ET.SubElement(node, "NOTIFY").text = "Y" if notify else "N"
        if wanted_list_id:
            ET.SubElement(node, "WANTEDLISTID").text = str(wanted_list_id)
        if remarks:
            ET.SubElement(node, "REMARKS").text = remarks
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n'


def write_xml(path: str | Path, items: list[WantedItem], **kwargs) -> Path:
    target = Path(path)
    target.write_text(build_xml(items, **kwargs), encoding="utf-8")
    return target
