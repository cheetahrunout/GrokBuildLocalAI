"""Playwright session against BrickLink, using your own browser profile.

The profile directory is persistent, so you sign in once by hand and the tool
reuses that session afterwards. Playwright is imported lazily: everything else
in this package works without it installed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import pagejs
from .urls import BASE, CART_URL, LOGIN_URL

DEFAULT_PROFILE_DIR = Path.home() / ".bricklink-cart" / "profile"


class BrowserError(RuntimeError):
    """The browser could not be started or driven."""


@dataclass
class BrowserOptions:
    profile_dir: Path = DEFAULT_PROFILE_DIR
    headless: bool = False
    slow_mo_ms: int = 0
    timeout_ms: int = 30_000
    executable_path: str | None = None
    debug_dir: Path | None = None
    locale: str = "en-US"
    viewport: tuple[int, int] = (1440, 1000)
    extra_args: list[str] = field(default_factory=list)


class BrickLinkSession:
    def __init__(self, options: BrowserOptions | None = None) -> None:
        self.options = options or BrowserOptions()
        self._playwright = None
        self.context = None
        self.page = None
        self.dumps: list[Path] = []

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> "BrickLinkSession":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - depends on the env
            raise BrowserError(
                "Playwright is not installed. Run:\n"
                "  pip install playwright\n"
                "  playwright install chromium"
            ) from exc

        opts = self.options
        opts.profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        launch: dict[str, Any] = {
            "user_data_dir": str(opts.profile_dir),
            "headless": opts.headless,
            "locale": opts.locale,
            "viewport": {"width": opts.viewport[0], "height": opts.viewport[1]},
            "args": ["--disable-blink-features=AutomationControlled", *opts.extra_args],
        }
        if opts.slow_mo_ms:
            launch["slow_mo"] = opts.slow_mo_ms
        if opts.executable_path:
            launch["executable_path"] = opts.executable_path
        try:
            self.context = self._playwright.chromium.launch_persistent_context(**launch)
        except Exception as exc:  # pragma: no cover - depends on the env
            self.stop()
            raise BrowserError(f"could not start Chromium: {exc}") from exc
        self.context.set_default_timeout(opts.timeout_ms)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        # BrickLink occasionally throws a native confirm; never leave one hanging.
        self.page.on("dialog", lambda dialog: dialog.accept())
        return self

    def stop(self) -> None:
        for closer in (getattr(self.context, "close", None), getattr(self._playwright, "stop", None)):
            if closer is None:
                continue
            try:
                closer()
            except Exception:  # pragma: no cover - best effort teardown
                pass
        self.context = None
        self.page = None
        self._playwright = None

    def __enter__(self) -> "BrickLinkSession":
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    # -- navigation --------------------------------------------------------
    def goto(self, url: str, fresh: bool = False, wait: str = "domcontentloaded") -> None:
        if self.page is None:
            raise BrowserError("session is not started")
        if fresh:
            # Two URLs differing only in their #fragment would not reload, and
            # the for-sale tab is entirely fragment driven.
            self.page.goto("about:blank")
        self.page.goto(url, wait_until=wait)

    def evaluate(self, script: str, arg: object = None) -> Any:
        if self.page is None:
            raise BrowserError("session is not started")
        return self.page.evaluate(script, arg) if arg is not None else self.page.evaluate(script)

    # -- account -----------------------------------------------------------
    def login_state(self) -> dict:
        return self.evaluate(pagejs.READ_LOGIN_STATE) or {}

    def is_logged_in(self) -> bool:
        return bool(self.login_state().get("loggedIn"))

    def ensure_login(self, timeout_s: float = 300.0, poll_s: float = 2.0, prompt=print) -> bool:
        """Return once the profile is signed in, or when the wait runs out."""

        self.goto(f"{BASE}/v2/main.page")
        if self.is_logged_in():
            return True
        if self.options.headless:
            raise BrowserError(
                "not signed in, and --headless cannot show you the login form. "
                "Run once without --headless to sign in; the profile is remembered."
            )
        self.goto(LOGIN_URL)
        prompt("Sign in to BrickLink in the browser window that just opened. Waiting...")
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            time.sleep(poll_s)
            try:
                if self.is_logged_in():
                    prompt("Signed in.")
                    return True
            except Exception:  # page mid-navigation
                continue
        return False

    # -- page reads --------------------------------------------------------
    def cart_count(self) -> int | None:
        try:
            value = self.evaluate(pagejs.READ_CART_COUNT)
        except Exception:
            return None
        return int(value) if isinstance(value, (int, float)) else None

    def scrape_rows(self, max_rows: int = 200) -> dict:
        return self.evaluate(pagejs.SCRAPE_ROWS, {"maxRows": max_rows}) or {}

    def color_context(self) -> dict:
        return self.evaluate(pagejs.READ_COLOR_CONTEXT) or {}

    def add_feedback(self) -> dict:
        return self.evaluate(pagejs.READ_ADD_FEEDBACK) or {}

    def ship_to_country(self) -> dict:
        return self.evaluate(pagejs.READ_SHIP_TO_COUNTRY) or {}

    def ensure_ships_to_filter(self) -> dict:
        return self.evaluate(pagejs.ENSURE_SHIPS_TO_FILTER) or {}

    def find_confirm_dialog(self) -> dict:
        return self.evaluate(pagejs.FIND_CONFIRM_DIALOG) or {}

    def open_cart(self) -> None:
        self.goto(CART_URL, fresh=True)

    # -- debugging ---------------------------------------------------------
    def dump(self, name: str) -> Path | None:
        """Save HTML and a screenshot so a broken selector is a five minute fix."""

        if self.options.debug_dir is None or self.page is None:
            return None
        directory = Path(self.options.debug_dir)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%H%M%S")
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:80]
        base = directory / f"{stamp}-{safe}"
        try:
            base.with_suffix(".html").write_text(self.page.content(), encoding="utf-8")
            self.page.screenshot(path=str(base.with_suffix(".png")), full_page=True)
        except Exception:  # pragma: no cover - best effort
            return None
        self.dumps.append(base)
        return base
