"""Country names as BrickLink prints them, mapped to ISO codes.

Only used to filter and label sellers, so a missing entry costs nothing: an
unrecognised country is reported as-is and, under ``--seller-countries``,
matched by name.
"""

from __future__ import annotations

import re

NAME_TO_CODE: dict[str, str] = {
    "netherlands": "NL",
    "the netherlands": "NL",
    "holland": "NL",
    "belgium": "BE",
    "germany": "DE",
    "france": "FR",
    "luxembourg": "LU",
    "denmark": "DK",
    "sweden": "SE",
    "norway": "NO",
    "finland": "FI",
    "austria": "AT",
    "switzerland": "CH",
    "italy": "IT",
    "spain": "ES",
    "portugal": "PT",
    "ireland": "IE",
    "united kingdom": "GB",
    "great britain": "GB",
    "england": "GB",
    "poland": "PL",
    "czech republic": "CZ",
    "czechia": "CZ",
    "slovakia": "SK",
    "slovenia": "SI",
    "hungary": "HU",
    "croatia": "HR",
    "romania": "RO",
    "bulgaria": "BG",
    "greece": "GR",
    "estonia": "EE",
    "latvia": "LV",
    "lithuania": "LT",
    "united states": "US",
    "usa": "US",
    "canada": "CA",
    "australia": "AU",
    "new zealand": "NZ",
    "japan": "JP",
    "china": "CN",
    "hong kong": "HK",
    "singapore": "SG",
    "israel": "IL",
    "turkey": "TR",
    "ukraine": "UA",
    "serbia": "RS",
    "brazil": "BR",
    "mexico": "MX",
    "south africa": "ZA",
    "india": "IN",
    "malaysia": "MY",
    "thailand": "TH",
    "philippines": "PH",
    "south korea": "KR",
    "taiwan": "TW",
    "iceland": "IS",
    "malta": "MT",
    "cyprus": "CY",
}

CODE_TO_NAME = {code: name.title() for name, code in NAME_TO_CODE.items() if len(name) > 3}


def to_code(value: str) -> str:
    """``"Netherlands"``/``"nl"`` -> ``"NL"``; anything unknown comes back upper-cased."""

    text = re.sub(r"\s+", " ", (value or "").strip()).lower()
    if not text:
        return ""
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return NAME_TO_CODE.get(text, value.strip().upper())


def matches(value: str, wanted: tuple[str, ...]) -> bool:
    if not wanted:
        return True
    code = to_code(value)
    return any(code == to_code(w) for w in wanted)
