"""Fixtures for browser (UI) tests.

The app is started from a Docker image, because only the image contains the
vendored browser libraries (Alpine, Tailwind) the page needs. The image is
chosen with ND_UI_IMAGE, so the same test can run against the version before
and after a fix:

    ND_UI_IMAGE=notediscovery:przed pytest tests/ui     # before the fix
    pytest tests/ui                                     # current build
"""

import os

import pytest

from tests.ui.app import DEFAULT_IMAGE, NOTE_NAME, AppUnavailable, running_app  # noqa: F401
from tests.ui.cdp import Browser, find_chrome


def pytest_configure(config):
    config.addinivalue_line("markers", "ui: browser tests (need Docker and Chrome)")


@pytest.fixture(scope="session")
def app_url():
    image = os.environ.get("ND_UI_IMAGE", DEFAULT_IMAGE)
    try:
        with running_app(image) as url:
            yield url
    except AppUnavailable as e:
        pytest.skip(str(e))


@pytest.fixture(scope="session")
def chrome():
    path = find_chrome()
    if not path:
        pytest.skip("Chrome is not installed")
    browser = Browser(path)
    yield browser
    browser.close()


@pytest.fixture
def home(app_url, chrome):
    """Open the home page in the given view ('cards' or 'list') with a fresh focus."""

    def _open(view):
        chrome.goto(app_url + "/")
        chrome.js(f"localStorage.setItem('homepageView', '{view}')")
        chrome.goto(app_url + "/")
        selector = ".homepage-card" if view == "cards" else ".homepage-list-row"
        assert chrome.wait_for(f"document.querySelector('{selector}') !== null"), f"{view} view did not render"
        assert chrome.wait_for("document.querySelector('.note-item') !== null"), "sidebar did not render"
        return chrome

    return _open
