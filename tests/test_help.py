"""The help texts that any window shows."""

import re

import pytest

from flexus.app.help import CONVENTIONS, QUICK_START, is_heading


def test_headings_are_short_lines_that_start_with_neither_a_digit_nor_a_bullet():
    assert [line for line in QUICK_START.splitlines() if is_heading(line)] == [
        "Then look at:", "Tips"]
    assert [line for line in CONVENTIONS.splitlines() if is_heading(line)] == [
        "Units", "Global axes", "Member axes", "Sections", "Member results", "End releases",
        "Analysis"]
    assert is_heading("x" * 39) and not is_heading("x" * 40) and not is_heading("")
    assert not is_heading("5.  Press Run analysis (F5).") and not is_heading("•  Tips")


@pytest.mark.parametrize("text", [QUICK_START, CONVENTIONS], ids=["Quick start", "Units and axes"])
def test_the_texts_say_nowhere_that_only_one_desktop_app_has(text):
    """Both desktop apps show these texts, but the Tk app keeps its commands in menus and a
    toolbar, and the new one on its command bar's tabs: a path to a command, as File ▸ New
    from example, or the toolbar, would send the person somewhere that one of them lacks."""
    assert re.findall(r"\S*\s?▸\s?\S*|\b(?:menu|toolbar|ribbon|tab)s?\b", text, re.IGNORECASE) == []


def test_the_new_apps_help_says_units_can_be_chosen_and_the_tk_apps_stays_metric():
    from flexus.app.help import QT_CONVENTIONS, QT_QUICK_START

    assert [line for line in QT_CONVENTIONS.splitlines() if is_heading(line)] == [
        line for line in CONVENTIONS.splitlines() if is_heading(line)]
    assert [line for line in QT_QUICK_START.splitlines() if is_heading(line)] == [
        line for line in QUICK_START.splitlines() if is_heading(line)]
    assert "Settings ▸ Units" in QT_CONVENTIONS and "status bar" in QT_CONVENTIONS
    assert "SI · kN, m" in QT_CONVENTIONS and "store SI base units" in QT_CONVENTIONS
    assert "Lengths in m" not in QT_CONVENTIONS and "stresses in MPa." not in QT_CONVENTIONS
    assert "Coordinates are in metres" not in QT_QUICK_START
    assert "(kN)" not in QT_QUICK_START and "(kN/m)" not in QT_QUICK_START
    # The tips on load cases and the design data, which the Tk app doesn't have.
    assert "load cases" in QT_QUICK_START and "load cases" not in QUICK_START
    assert "Buckling lengths" in QT_QUICK_START and "design code" not in QUICK_START
    assert "flexus design" in QT_QUICK_START
    assert "Coordinates are in metres" in QUICK_START and "Lengths in m" in CONVENTIONS
