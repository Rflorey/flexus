"""The command search (Ctrl+K) in the window: the button and the field, what it finds on the
footbridge, its keys and the mouse, running a command, a command that is off never running,
selecting a part as the Browser does, "N more in the Browser", and the speed of a keystroke on
a model of 20,000 members. The pictures are held to the mockup in test_u11_look.py."""

import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import search as finding
from flexus.app import templates

from .test_browser_fixes import big


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def type_in(window, text):
    window.search.activate()
    pump()
    QTest.keyClicks(window.search.edit, text)
    pump()
    return window.search


@pytest.fixture
def bridge(window):
    window.session.load(templates.footbridge())
    pump()
    return window


def test_it_is_a_button_that_ctrl_k_and_a_click_turn_into_the_field(bridge, qtbot):
    window = bridge
    search = window.search
    assert not search.active and not search.edit.isVisible() and not search.popup.isVisible()
    assert search.accessibleName() == "Search commands and model (Ctrl+K)"
    QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    pump()
    assert search.active and search.edit.isVisible() and search.edit.hasFocus()
    assert search.popup.isVisible()
    search.close_search()
    assert not search.active
    QTest.mouseClick(search, Qt.MouseButton.LeftButton, pos=QPoint(60, 14))
    pump()
    assert search.active and search.edit.hasFocus()


def test_the_field_is_300_wide_as_high_as_the_controls_and_the_popup_460_under_it(bridge):
    search = type_in(bridge, "load")
    box = search.box()
    assert box.width() == 300 and box.height() == search.look.px("ctrlH")
    popup = search.popup
    top_left = popup.mapTo(bridge, QPoint(0, 0))
    field_right = search.mapTo(bridge, box.toRect().bottomRight()).x() + 1
    field_bottom = search.mapTo(bridge, box.toRect().bottomRight()).y() + 1
    assert popup.width() == 460
    assert top_left.x() + popup.width() == field_right
    assert top_left.y() == field_bottom + 4


def test_typing_load_lists_commands_then_the_model_with_the_group_first(bridge):
    search = type_in(bridge, "load")
    results = search.results
    assert [(hit.label, hit.right) for hit in results.commands] == [
        ("Load cases", "Model ▸ Tables"), ("New load case", "Loads ▸ Load cases"),
        ("Point load", "Loads ▸ Loads"), ("Member load", "Loads ▸ Loads"),
        ("Point loads", "Model ▸ Tables")]
    first, *followers = results.parts
    assert (first.label, first.ref.kind) == ("Loads", "group")
    assert followers and all(hit.follower and hit.right == "in Loads" for hit in followers)
    assert results.more > 0
    assert [kind for kind, *_ in search.popup.lines if kind == "heading"] == ["heading"] * 2


def test_the_first_row_starts_selected_and_up_and_down_move_it_round_the_ends(bridge):
    search = type_in(bridge, "load")
    count = len(search.popup.items)
    assert search.selected == 0 and search.popup.selected == 0
    QTest.keyClick(search.edit, Qt.Key.Key_Down)
    assert search.selected == 1
    QTest.keyClick(search.edit, Qt.Key.Key_Up)
    QTest.keyClick(search.edit, Qt.Key.Key_Up)
    assert search.selected == count - 1  # the "more" row
    QTest.keyClick(search.edit, Qt.Key.Key_Down)
    assert search.selected == 0


def test_the_matched_letters_are_marked_and_a_new_query_starts_at_the_first_row(bridge):
    search = type_in(bridge, "loa")
    QTest.keyClick(search.edit, Qt.Key.Key_Down)
    QTest.keyClicks(search.edit, "d")
    assert search.selected == 0
    hit = search.results.commands[0]
    assert hit.label[slice(*hit.spans[0])] == "Load"


def test_enter_runs_the_command_as_its_button_does(bridge):
    window = bridge
    search = type_in(window, "member load")
    assert search.results.commands[0].label == "Member load"
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    assert not search.active and not search.popup.isVisible()
    assert window.new_form is not None and window.new_form.kind == "member_load"


def test_a_click_on_a_command_row_runs_it(bridge):
    window = bridge
    search = type_in(window, "self-weight")
    popup = search.popup
    rect = popup.row_rect(0)
    QTest.mouseClick(popup, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    pump()
    assert not search.active
    assert window.session.project.self_weight is False  # the toggle was run


def test_a_command_that_is_off_is_listed_greyed_with_why_and_never_runs(bridge, dialogs):
    window = bridge
    assert not window.export_action.isEnabled()  # nothing solved yet
    search = type_in(window, "export results")
    hit = search.results.commands[0]
    assert (hit.label, hit.enabled) == ("Export results to CSV…", False)
    assert hit.right == window.export_action.toolTip()  # why: the tip the button has when off
    seen = []
    search.commandChosen.connect(seen.append)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    # the window is told, and looks at the command as it is now: off, so nothing runs
    assert len(seen) == 1 and dialogs.asked == []
    assert window.message.text() == window.export_action.toolTip()
    assert not search.active


def test_while_an_analysis_runs_a_command_that_is_off_says_to_wait(window, qtbot):
    from .runners import ManualRunner

    window.jobs.runner = ManualRunner()
    window.new_example("Footbridge 36 m")
    window.run_analysis()
    pump()
    search = type_in(window, "new")
    hit = next(h for h in search.results.commands if h.label == "New")
    assert hit.enabled is False and hit.right == "Wait for the analysis to finish."
    search.close_search()


def test_enter_on_a_part_selects_it_as_the_browser_does(bridge):
    window = bridge
    search = type_in(window, "member 7")
    first = search.results.parts[0]
    assert (first.label, first.ref.selects) == ("Member 7", ("member", 7))
    while search.popup.items[search.selected] is not first:  # the commands come first
        QTest.keyClick(search.edit, Qt.Key.Key_Down)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    assert window.selection == ("member", 7)
    assert window.view.selection == ("member", 7)  # the 3D view marks it
    assert window.selected.text() == window.selected.text() != ""  # the status bar counts it
    tree = window.browser_panel.tree
    index = tree.currentIndex()
    assert index.isValid() and index.data(0) == "Member 7"
    assert tree.isExpanded(index.parent())  # its group is open, the row in view


def test_a_click_on_a_part_selects_it_too(bridge):
    window = bridge
    search = type_in(window, "ipe 300")
    index = search.popup.items.index(search.results.parts[0])
    QTest.mouseClick(search.popup, Qt.MouseButton.LeftButton,
                     pos=search.popup.row_rect(index).center().toPoint())
    pump()
    assert window.selection == ("section", "IPE 300")


def test_a_study_is_chosen_as_the_browser_chooses_it(bridge):
    window = bridge
    modal = next(sid for sid, s in window.session.project.studies.items() if s.kind == "modal")
    assert window.current_study != modal
    search = type_in(window, "modal")
    study = next(h for h in search.results.parts if h.ref.kind == "study")
    index = search.popup.items.index(study)
    for _ in range(index):
        QTest.keyClick(search.edit, Qt.Key.Key_Down)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    assert window.current_study == modal
    assert window.selection == ("study", modal)


def test_a_group_row_opens_in_the_browser(bridge):
    window = bridge
    search = type_in(window, "sections")
    popup = search.popup
    index = popup.items.index(next(h for h in search.results.parts if h.label == "Sections"))
    for _ in range(index):
        QTest.keyClick(search.edit, Qt.Key.Key_Down)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    tree = window.browser_panel.tree
    assert tree.currentIndex().data(0) == "Sections"
    assert tree.isExpanded(tree.currentIndex())


def test_escape_closes_it_and_gives_the_button_back(bridge):
    window = bridge
    search = type_in(window, "load")
    QTest.keyClick(search.edit, Qt.Key.Key_Escape)
    pump()
    assert not search.active and not search.popup.isVisible() and not search.edit.isVisible()
    assert search.edit.text() == ""
    assert window.selection is None


def test_a_press_elsewhere_closes_it(bridge):
    window = bridge
    search = type_in(window, "load")
    tree = window.browser_panel.tree
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(40, 300))
    pump()
    assert not search.active and not search.popup.isVisible()
    # and a press inside the field or the popup doesn't
    search = type_in(window, "load")
    QTest.mouseClick(search.popup, Qt.MouseButton.LeftButton, pos=QPoint(100, 4))  # a heading
    pump()
    assert search.active


def test_n_more_in_the_browser_puts_the_query_in_the_browsers_filter(bridge):
    window = bridge
    search = type_in(window, "member")
    more = search.results.more
    assert more > 0
    assert search.popup.items[-1] == "more"
    index = len(search.popup.items) - 1
    QTest.mouseClick(search.popup, Qt.MouseButton.LeftButton,
                     pos=search.popup.row_rect(index).center().toPoint())
    pump()
    panel = window.browser_panel
    assert not search.active
    assert panel.field_row.isVisible() and panel.field.text() == "member"
    assert panel.model.top[0].label == "Geometry"  # the filter is applied: only matches remain
    assert all("member" in row.label.lower() or row.children for row in panel.model.top)


def test_nothing_typed_or_nothing_found_says_so(bridge):
    search = type_in(bridge, "")
    assert search.popup.items == [] and any(k == "note" for k, *_ in search.popup.lines)
    QTest.keyClicks(search.edit, "zzzzq")
    assert search.results.hits == () and any(k == "note" for k, *_ in search.popup.lines)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)  # nothing to choose: nothing happens
    assert search.active and window_selection_is_none(search)


def window_selection_is_none(search):
    return search.window().selection is None


def test_a_keystroke_on_20000_members_takes_under_100_ms_through_the_window(window):
    window.session.load(big(20_000))
    pump()
    search = type_in(window, "memb")
    best = 9.0
    for _ in range(3):
        search.edit.setText("memb")
        pump()
        start = time.perf_counter()
        QTest.keyClick(search.edit, Qt.Key.Key_E)
        best = min(best, time.perf_counter() - start)
        QTest.keyClick(search.edit, Qt.Key.Key_Backspace)
        pump()
    assert search.results.more > 19_000
    assert best < 0.1, best
    assert isinstance(search.results, finding.Results)


def test_a_command_that_went_off_after_it_was_listed_does_not_run(bridge, dialogs):
    window = bridge
    command = next(c for c in window._search_commands() if c.key is window.export_action)
    assert not command.key.isEnabled()
    window._search_command(command)  # chosen, but off now: nothing happens
    assert dialogs.asked == []


def test_a_long_where_it_lives_keeps_to_55_percent_of_the_row_and_the_name_stays(bridge):
    window = bridge
    from flexus.app import search as finding

    why = "x" * 120
    window.search.provider = lambda: ([finding.Command(1, "Point load", "", why, "", "load")],
                                      [], [])
    search = type_in(window, "load")
    popup = search.popup
    image = popup.grab().toImage()
    row = popup.row_rect(0)
    from .pictures import apart
    from .test_u11_look import px as pixel

    behind = pixel(image, row.left() + 2, row.top() + 2)
    lit = [x for x in range(round(row.left() + 120), round(row.left() + 200))
           if any(apart(pixel(image, x, y), behind) > 40
                  for y in range(round(row.top() + 3), round(row.bottom() - 3)))]
    assert lit == []  # the name ends well before, and the muted text starts after
    far = [x for x in range(round(row.left() + 260), round(row.right() - 8))
           if any(apart(pixel(image, x, y), behind) > 40
                  for y in range(round(row.top() + 3), round(row.bottom() - 3)))]
    assert far


@pytest.mark.parametrize("key, modifier", [
    (Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier),
    (Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier),
    (Qt.Key.Key_H, Qt.KeyboardModifier.AltModifier),
], ids=["Tab", "Backtab", "Alt+H"])
def test_a_key_that_moves_the_keyboard_on_closes_the_search(bridge, monkeypatch, key, modifier):
    from flexus.gui.qt.search import SearchBox

    search = type_in(bridge, "load")
    assert search.active and search.popup.isVisible()
    QTest.keyClick(search.edit, key, modifier)
    pump()
    assert not search.active and not search.popup.isVisible() and not search.edit.isVisible()
    # its app-wide filter is gone: the keys that follow reach no search
    calls = []
    original = SearchBox.eventFilter
    monkeypatch.setattr(SearchBox, "eventFilter",
                        lambda self, watched, event: calls.append(1) or original(
                            self, watched, event))
    QTest.keyClick(bridge, Qt.Key.Key_Escape)
    pump()
    assert calls == []


def test_a_menu_item_is_off_when_its_button_is_off_as_found_when_it_is_chosen(bridge, dialogs):
    window = bridge
    search = type_in(window, "static")
    hit = next(h for h in search.results.commands if h.ref.where.endswith("New study"))
    assert hit.enabled and hit.ref.parent is window.new_study_action
    studies = dict(window.session.project.studies)
    asked = len(dialogs.asked)
    # the button goes off after the search opened, with the row listed as on
    window.new_study_action.setEnabled(False)
    search.selected = search.popup.items.index(hit)
    search.choose()
    pump()
    assert window.session.project.studies == studies and len(dialogs.asked) == asked
    assert window.message.text() == window.new_study_action.toolTip()
    # and one that was off when it opened but is on when chosen does run
    window.new_study_action.setEnabled(True)
    command = hit.ref
    window._search_command(command)
    pump()
    assert window.session.project.studies != studies or len(dialogs.asked) > asked
