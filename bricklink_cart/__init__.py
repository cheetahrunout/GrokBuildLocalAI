"""Fill a BrickLink shopping cart from a CSV part list.

The package splits cleanly in two:

* pure logic (CSV loading, colour checks, deep links, lot selection, reports)
  that runs offline and is unit tested;
* a Playwright layer that drives ``www.bricklink.com`` in your own logged-in
  browser profile.

Nothing here ever checks out or pays. The automation stops at "in the cart".
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
