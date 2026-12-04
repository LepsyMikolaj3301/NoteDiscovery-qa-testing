"""Opening a note with the keyboard only,

Before the fix the note names in the sidebar, on the home cards and in the
home list could not receive focus, so Tab never reached a note, and the
"Delete note" buttons on the sidebar and on the cards stayed invisible
(opacity 0) while focused.
"""

import time

import pytest

from tests.ui.conftest import NOTE_NAME

pytestmark = pytest.mark.ui

VIEWS = ["cards", "list"]
MAX_TABS = 40
TRANSITION_S = 0.3

# What has focus now: tag, accessible text, outline and opacity.
# Each element is marked on its first visit, so a second visit (focus wrapped
# around to the top of the page) ends the walk.
FOCUS = """(() => {
    const e = document.activeElement;
    if (!e || e === document.body) return null;
    if (e.dataset.uiVisited) return 'seen';
    e.dataset.uiVisited = '1';
    const s = getComputedStyle(e);
    return {
        tag: e.tagName,
        text: (e.innerText || '').trim(),
        title: e.title || '',
        outlineStyle: s.outlineStyle,
        outlineWidth: parseFloat(s.outlineWidth) || 0,
        opacity: parseFloat(s.opacity),
    };
})()"""


def focus_stops(browser):
    """Press Tab once around the page; return what had focus at each stop."""
    stops = []
    for _ in range(MAX_TABS):
        browser.press("Tab")
        time.sleep(TRANSITION_S)  # delete buttons fade in with a 0.2 s opacity transition
        info = browser.js(FOCUS)
        if info is None or info == "seen":
            break
        stops.append(info)
    return stops


def is_note_name(stop):
    return stop["text"] == NOTE_NAME


def is_delete(stop):
    return stop["tag"] == "BUTTON" and stop["title"] == "Delete note"


@pytest.mark.parametrize("view", VIEWS)
def test_tab_reaches_every_note_name(home, view):
    """K1, K2: the note can be focused in the sidebar and in the home view."""
    stops = focus_stops(home(view))
    assert sum(is_note_name(s) for s in stops) == 2


@pytest.mark.parametrize("key", ["Enter", " "])
@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("place", [0, 1], ids=["sidebar", "home"])
def test_key_on_note_name_opens_note(home, view, place, key):
    """K3: Enter and Space on a focused note name open that note."""
    browser = home(view)
    positions = [i for i, s in enumerate(focus_stops(browser)) if is_note_name(s)]
    assert len(positions) > place, "note name never received focus"

    browser = home(view)
    for _ in range(positions[place] + 1):
        browser.press("Tab")
    assert browser.js("document.activeElement.innerText.trim()") == NOTE_NAME
    browser.press(key)
    assert browser.wait_for("location.pathname !== '/'", timeout=5)
    assert browser.js("decodeURIComponent(location.pathname)") == "/" + NOTE_NAME


@pytest.mark.parametrize("view", VIEWS)
def test_focused_note_name_has_visible_outline(home, view):
    """K4: a focused note name shows an outline at least 2 px wide."""
    names = [s for s in focus_stops(home(view)) if is_note_name(s)]
    assert len(names) == 2
    for stop in names:
        assert stop["outlineStyle"] not in ("none", "")
        assert stop["outlineWidth"] >= 2


@pytest.mark.parametrize("view", VIEWS)
def test_focused_delete_button_is_visible(home, view):
    """K5: a focused 'Delete note' button is not transparent."""
    deletes = [s for s in focus_stops(home(view)) if is_delete(s)]
    assert len(deletes) == 2
    assert [s["opacity"] for s in deletes] == [1, 1]
