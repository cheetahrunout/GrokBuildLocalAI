from __future__ import annotations

import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def chromium_path() -> str | None:
    """Where this machine keeps Chromium, if Playwright's own copy is missing."""

    explicit = os.environ.get("BRICKLINK_CHROMIUM")
    if explicit and Path(explicit).exists():
        return explicit
    for candidate in ("/opt/pw-browsers/chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if Path(candidate).exists():
            return candidate
    return None


@pytest.fixture(scope="session")
def browser_session(tmp_path_factory):
    playwright = pytest.importorskip("playwright.sync_api", reason="playwright is not installed")
    from bricklink_cart.browser import BrickLinkSession, BrowserOptions

    options = BrowserOptions(
        profile_dir=tmp_path_factory.mktemp("profile"),
        headless=True,
        executable_path=chromium_path(),
        extra_args=["--no-sandbox"],
        timeout_ms=10_000,
    )
    try:
        session = BrickLinkSession(options).start()
    except Exception as exc:  # no browser binary on this machine
        pytest.skip(f"cannot start Chromium: {exc}")
    yield session
    session.stop()


@pytest.fixture
def for_sale_url() -> str:
    return (FIXTURES / "for_sale.html").as_uri()


@pytest.fixture
def modal_url() -> str:
    return (FIXTURES / "for_sale_modal.html").as_uri()


@pytest.fixture
def no_lots_url() -> str:
    return (FIXTURES / "no_lots.html").as_uri()


@pytest.fixture
def stale_toast_url() -> str:
    return (FIXTURES / "stale_toast.html").as_uri()
