"""The window's status bar: what is selected and how long the analysis took. Properties is
test_properties.py's and test_properties_look.py's; the Browser's tests are test_browser.py's."""

from flexus.gui.qt.window import seconds


def test_how_long_an_analysis_took_is_said_to_a_tenth_of_a_second_under_ten():
    assert [seconds(s) for s in (0.04, 0.42, 4.25, 9.94, 9.96, 42.4)] == [
        "0.0 s", "0.4 s", "4.2 s", "9.9 s", "10 s", "42 s"]
