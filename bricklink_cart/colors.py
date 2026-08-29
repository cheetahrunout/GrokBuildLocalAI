"""BrickLink colour IDs.

The CSV carries both ``BLColorId`` and ``ColorName``, so the colour actually
ordered is driven by the ID from your file -- never by a name lookup here.
This module only *cross-checks* that pairing, in three independent ways:

1. the seed table below (a small set of long-stable BrickLink IDs);
2. an optional full table you can refresh yourself, see ``refresh_hint()``;
3. the file itself -- one ID used for two different names is a data error
   that no external table is needed to spot.

An unknown ID is never an error: BrickLink has hundreds of colours and this
table deliberately does not guess at them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# Long-stable BrickLink colour IDs. Kept deliberately small: every entry here
# is used to *contradict* a CSV, so a wrong guess would be worse than a gap.
SEED_COLORS: dict[int, str] = {
    0: "(Not Applicable)",
    1: "White",
    2: "Tan",
    3: "Yellow",
    4: "Orange",
    5: "Red",
    6: "Green",
    7: "Blue",
    8: "Brown",
    9: "Light Gray",
    10: "Dark Gray",
    11: "Black",
    85: "Dark Bluish Gray",
    86: "Light Bluish Gray",
    88: "Reddish Brown",
}

COLORS_ENV_VAR = "BRICKLINK_COLORS_FILE"
COLOR_TABLE_URL = "https://www.bricklink.com/catalogColors.asp"


def refresh_hint() -> str:
    return (
        f"Colour IDs come from {COLOR_TABLE_URL}. To use the full table, save it as "
        'JSON ({"5": "Red", ...}) and pass --colors-file, or set '
        f"{COLORS_ENV_VAR}."
    )


def normalize(name: str) -> str:
    """Fold a colour name so ``Dark Bluish Gray`` == ``dark bluish grey``."""

    folded = (name or "").strip().lower()
    folded = folded.replace("grey", "gray")
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    return folded.strip()


def load_table(path: str | Path | None = None) -> dict[int, str]:
    """Seed table, overlaid with a user supplied JSON table when given."""

    table = dict(SEED_COLORS)
    if path is None:
        return table
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a JSON object of {{color_id: name}}")
    for key, value in raw.items():
        try:
            color_id = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path}: colour id {key!r} is not a number") from exc
        table[color_id] = str(value)
    return table


def color_name(color_id: int, table: dict[int, str] | None = None) -> str | None:
    return (table if table is not None else SEED_COLORS).get(color_id)


def check_pair(color_id: int, name: str, table: dict[int, str] | None = None) -> str | None:
    """Return a warning when a known ID and the CSV's colour name disagree."""

    known = color_name(color_id, table)
    if known is None or not (name or "").strip():
        return None
    if normalize(known) == normalize(name):
        return None
    return f"BLColorId {color_id} is {known!r} on BrickLink, but the CSV says {name!r}"


def _phrase_re(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])")


def find_known_color(
    text: str, table: dict[int, str] | None = None, extra: tuple[str, ...] = ()
) -> tuple[int | None, str] | None:
    """The colour a piece of page text names, if any.

    Matching is on whole words, longest name first, so ``Reddish Brown`` is
    never read as ``Red`` and ``Dark Blue`` is never read as ``Blue``.
    """

    folded = normalize(text)
    if not folded:
        return None
    known = table if table is not None else SEED_COLORS
    candidates: list[tuple[str, int | None, str]] = [
        (normalize(name), color_id, name) for color_id, name in known.items() if name
    ]
    candidates += [(normalize(name), None, name) for name in extra if name]
    best: tuple[int | None, str] | None = None
    best_len = 0
    for folded_name, color_id, name in candidates:
        if not folded_name or len(folded_name) <= best_len:
            continue
        if _phrase_re(folded_name).search(folded):
            best, best_len = (color_id, name), len(folded_name)
    return best


def matches(color_id: int, observed: str, csv_name: str = "", table: dict[int, str] | None = None) -> bool:
    """Does a colour name read off a BrickLink page mean the colour we want?"""

    found = find_known_color(observed, table, extra=(csv_name,) if csv_name else ())
    if found is None:
        return False
    found_id, found_name = found
    if found_id is not None:
        return found_id == color_id
    return normalize(found_name) == normalize(csv_name)
