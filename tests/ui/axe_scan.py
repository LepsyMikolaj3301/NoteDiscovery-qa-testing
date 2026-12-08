"""Scan NoteDiscovery pages with axe-core.

axe-core (vendor/axe.min.js, MPL-2.0, Deque Systems) is injected into the page
and run with its default rules, in the conditions:
window 1400x760, dark theme "dracula", English, one note.

"""

import json
import time
import urllib.parse
from pathlib import Path

from tests.ui.app import DEFAULT_IMAGE, NOTE_NAME, running_app
from tests.ui.cdp import Browser, find_chrome

AXE_JS = Path(__file__).parent / "vendor" / "axe.min.js"
THEME = "dracula"

RUN_AXE = """axe.run(document).then(r => JSON.stringify({
    version: r.testEngine.version,
    passes: r.passes.length,
    incomplete: r.incomplete.map(v => ({id: v.id, nodes: v.nodes.length})),
    violations: r.violations.map(v => ({
        id: v.id,
        impact: v.impact,
        help: v.help,
        nodes: v.nodes.map(n => n.target.join(' ')),
    })),
}))"""

SHARE_PATH_VIEWS = {
    "home": "1. Strona główna",
    "note": "2. Notatka",
    "dialog": "3. Okno przed utworzeniem linku",
    "dialog_link": "4. Okno z linkiem",
    "shared_page": "5. Strona odbiorcy",
}


def _chrome():
    path = find_chrome()
    if not path:
        raise RuntimeError("Chrome is not installed")
    return Browser(path)


def _axe(browser):
    """Inject axe into the current page and return its result."""
    time.sleep(1)  # let the theme stylesheet and late rendering settle
    browser.js(AXE_JS.read_text(encoding="utf-8") + ";0")
    return json.loads(browser.js(RUN_AXE))


def _set_theme(browser, url):
    browser.goto(url + "/")
    browser.js(f"localStorage.setItem('noteDiscoveryTheme', '{THEME}')")


def _wait(browser, expression, what):
    if not browser.wait_for(expression):
        raise RuntimeError(f"{what} did not appear")


def scan_home(image=DEFAULT_IMAGE, views=("cards", "list")):
    """Run axe on the home page in each view; return {view: result}."""
    results = {}
    with running_app(image) as url:
        browser = _chrome()
        try:
            _set_theme(browser, url)
            for view in views:
                browser.js(f"localStorage.setItem('homepageView', '{view}')")
                browser.goto(url + "/")
                selector = ".homepage-card" if view == "cards" else ".homepage-list-row"
                _wait(browser, f"document.querySelector('{selector}') !== null", f"{view} view")
                results[view] = _axe(browser)
        finally:
            browser.close()
    return results


def scan_share_path(image=DEFAULT_IMAGE):
    """Run axe on the 5 views of the task "share a note as a read-only link"."""
    button = "document.querySelector('button[title=\"{}\"]')".format
    text_button = ("[...document.querySelectorAll('button')]"
                   ".find(b => b.offsetWidth && b.textContent.trim() === '{}')").format
    results = {}
    with running_app(image) as url:
        browser = _chrome()
        try:
            _set_theme(browser, url)
            browser.goto(url + "/")
            _wait(browser, "document.querySelector('.homepage-card') !== null", "home page")
            results["home"] = _axe(browser)

            browser.goto(f"{url}/{urllib.parse.quote(NOTE_NAME)}")
            _wait(browser, button("Share note") + " !== null", "note")
            results["note"] = _axe(browser)

            browser.click(button("Share note"))
            _wait(browser, text_button("Create Share Link") + " !== undefined", "share dialog")
            results["dialog"] = _axe(browser)

            browser.click(text_button("Create Share Link"))
            link = ("[...document.querySelectorAll('p')].map(e => e.textContent.trim())"
                    ".find(t => /^http.*share/.test(t))")
            _wait(browser, link + " !== undefined", "share link")
            shared_url = browser.js(link)
            results["dialog_link"] = _axe(browser)

            browser.goto(shared_url, ready="true")
            results["shared_page"] = _axe(browser)
        finally:
            browser.close()
    return results
