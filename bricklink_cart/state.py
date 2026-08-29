"""Remember what a run already put in the cart.

A cart is not idempotent: running the tool twice must not order every part
twice. Anything that was clicked is recorded here and skipped next time unless
you ask for it back.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .models import STATUS_ADDED, STATUS_FAILED, STATUS_PARTIAL, ItemResult, WantedItem

DEFAULT_STATE_DIR = Path.home() / ".bricklink-cart" / "state"
# Statuses that put something in the cart, or might have.
COMMITTED = {STATUS_ADDED, STATUS_PARTIAL, STATUS_FAILED}


def default_state_path(csv_path: str | Path) -> Path:
    stem = Path(csv_path).stem or "parts"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in stem)[:60]
    return DEFAULT_STATE_DIR / f"{safe}.json"


@dataclass
class RunState:
    path: Path
    entries: dict[str, dict] = field(default_factory=dict)
    enabled: bool = True

    @staticmethod
    def key(item: WantedItem) -> str:
        return f"{item.item_no}|{item.color_id}"

    @classmethod
    def load(cls, path: str | Path | None, enabled: bool = True) -> "RunState":
        if path is None or not enabled:
            return cls(path=Path(path) if path else Path(), enabled=False)
        target = Path(path)
        entries: dict[str, dict] = {}
        if target.exists():
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                entries = dict(raw.get("items") or {})
            except (json.JSONDecodeError, OSError):
                entries = {}
        return cls(path=target, entries=entries)

    def save(self) -> None:
        if not self.enabled:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": self.entries}
        self.path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    def record(self, result: ItemResult, clicked: bool) -> None:
        if not self.enabled:
            return
        self.entries[self.key(result.item)] = {
            "status": result.status,
            "added_qty": result.added_qty,
            "wanted_qty": result.item.qty,
            "clicked": clicked,
            "stores": result.stores(),
            "message": result.message,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    def skip_reason(self, item: WantedItem, retry_failed: bool = False) -> str:
        """Why this item should not be attempted again, or an empty string."""

        if not self.enabled:
            return ""
        entry = self.entries.get(self.key(item))
        if not entry:
            return ""
        status = entry.get("status", "")
        clicked = bool(entry.get("clicked"))
        if status == STATUS_ADDED:
            return f"already added on {entry.get('at', 'an earlier run')}"
        if status == STATUS_PARTIAL:
            added = entry.get("added_qty", 0)
            return f"{added} of {entry.get('wanted_qty', item.qty)} already added earlier"
        if clicked and not retry_failed:
            return "an earlier run clicked Add to Cart but could not confirm it; check your cart"
        return ""

    def forget(self, item: WantedItem) -> None:
        self.entries.pop(self.key(item), None)
