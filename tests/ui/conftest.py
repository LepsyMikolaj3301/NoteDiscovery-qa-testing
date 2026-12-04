"""Fixtures for browser (UI) tests.

The app is started from a Docker image, because only the image contains the
vendored browser libraries (Alpine, Tailwind) the page needs. The image is
chosen with ND_UI_IMAGE, so the same test can run against the version before
and after a fix:

    ND_UI_IMAGE=notediscovery:przed pytest tests/ui     # before the fix
    pytest tests/ui                                     # current build
"""

import json
import os
import shutil
import subprocess
import time
import urllib.request

import pytest

from tests.ui.cdp import Browser, find_chrome

DEFAULT_IMAGE = "notediscovery-qa-testing-notediscovery:latest"
NOTE_NAME = "Biologia - kolokwium"


def pytest_configure(config):
    config.addinivalue_line("markers", "ui: browser tests (need Docker and Chrome)")


def _docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


@pytest.fixture(scope="session")
def app_url():
    image = os.environ.get("ND_UI_IMAGE", DEFAULT_IMAGE)
    if not shutil.which("docker") or _docker("image", "inspect", image).returncode != 0:
        pytest.skip(f"Docker image {image} is not available")

    run = _docker("run", "-d", "--rm", "-p", "127.0.0.1::8000", image)
    if run.returncode != 0:
        pytest.skip(f"cannot start {image}: {run.stderr.strip()}")
    container = run.stdout.strip()
    try:
        port = _docker("port", container, "8000/tcp").stdout.split(":")[-1].strip()
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 60
        while True:
            try:
                urllib.request.urlopen(url + "/health", timeout=2)
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"{image} did not become healthy")
                time.sleep(0.5)

        # One note in an otherwise empty vault, as in the manual check
        req = urllib.request.Request(
            f"{url}/api/notes/{urllib.request.quote(NOTE_NAME)}.md",
            data=json.dumps({"content": f"# {NOTE_NAME}\n\nTreść notatki.\n"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
        yield url
    finally:
        _docker("stop", container)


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
