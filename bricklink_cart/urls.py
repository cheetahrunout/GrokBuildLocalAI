"""BrickLink deep links.

The catalogue page takes the item in the query string and the state of the
"Lots For Sale" tab in the fragment::

    /v2/catalog/catalogitem.page?P=3001#T=S&C=5&O={"cond":"N","rpp":100}

``T=S`` selects the for-sale tab, ``C`` is the BrickLink colour ID and ``O`` is
a JSON blob of tab options. Only options we are sure of are sent by default --
price sorting and shipping checks are done on the scraped rows instead, so a
changed option key can never quietly widen what gets bought.
"""

from __future__ import annotations

import json
from urllib.parse import quote, urlencode

BASE = "https://www.bricklink.com"
CATALOG_PATH = "/v2/catalog/catalogitem.page"
CART_URL = f"{BASE}/v2/globalcart.page"
LOGIN_URL = f"{BASE}/v2/login.page?logInTo=%2Fv2%2Fmain.page"
WANTED_UPLOAD_URL = f"{BASE}/v2/wanted/upload.page"

ITEM_TYPE_PARAM = {"P": "P", "S": "S", "M": "M", "B": "B", "G": "G", "C": "C", "I": "I", "O": "O"}

DEFAULT_FOR_SALE_OPTIONS: dict[str, object] = {"cond": "N", "rpp": 100}

CONDITION_OPTION = {"N": "N", "U": "U", "A": ""}


def for_sale_options(condition: str = "N", extra: dict | None = None) -> dict:
    options = dict(DEFAULT_FOR_SALE_OPTIONS)
    cond = CONDITION_OPTION.get(condition, "N")
    if cond:
        options["cond"] = cond
    else:
        options.pop("cond", None)
    if extra:
        options.update(extra)
    return options


def catalog_url(item_no: str, item_type: str = "P", color_id: int | None = None) -> str:
    param = ITEM_TYPE_PARAM.get(item_type.upper(), "P")
    query = {param: item_no}
    if color_id is not None:
        query["idColor"] = str(color_id)
    return f"{BASE}{CATALOG_PATH}?{urlencode(query)}"


def item_for_sale_url(
    item_no: str,
    color_id: int,
    item_type: str = "P",
    condition: str = "N",
    options: dict | None = None,
) -> str:
    """Link straight to the lots for sale of one part in one colour."""

    param = ITEM_TYPE_PARAM.get(item_type.upper(), "P")
    opts = for_sale_options(condition, options)
    blob = quote(json.dumps(opts, separators=(",", ":"), sort_keys=True), safe="")
    return f"{BASE}{CATALOG_PATH}?{param}={quote(str(item_no), safe='')}#T=S&C={int(color_id)}&O={blob}"


def store_url(seller: str) -> str:
    return f"{BASE}/v2/store/home.page?p={quote(seller, safe='')}"
