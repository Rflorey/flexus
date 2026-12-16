"""The help texts that any window shows."""

from flexus.app.help import CONVENTIONS, QUICK_START, is_heading


def test_headings_are_short_lines_that_start_with_neither_a_digit_nor_a_bullet():
    assert [line for line in QUICK_START.splitlines() if is_heading(line)] == [
        "Then look at:", "Tips"]
    assert [line for line in CONVENTIONS.splitlines() if is_heading(line)] == [
        "Units", "Global axes", "Member axes", "Sections", "Member results", "End releases",
        "Analysis"]
    assert is_heading("x" * 39) and not is_heading("x" * 40) and not is_heading("")
    assert not is_heading("5.  Press Run analysis (F5).") and not is_heading("•  Tips")
