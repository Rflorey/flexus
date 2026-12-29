"""Which loads the model is shown with, held to the LoadCases and Combinations boards (docs/design/
mockups), in every look: the card over the 3D view with its dropdown, This case | All cases and the
line under them, the stepper's words and ticks, and the count over the table of loads. Each part
stands where Chrome puts it, in the colours that it paints (cases_mockup.py, measured in headless
Edge, never the app's own numbers). The window has the boards' own footbridge, so it says what they
say of itself; what the parts do is held in test_model_loads.py.
"""

import re

import numpy as np
import pytest

from flexus.core.model.project import StudyLoads

from test_envelopes import bridge

from .cases_mockup import ORACLE
from .pictures import extent, ink, near, view_colours
from .test_envelope_look import EDGE, check_ink, check_stepper, corners, css
from .test_results_look import LOOKS, TEXT_SLACK, crop, picture, shown, snapped, where

#: What each board shows the model with: the current load case, or a combination.
SHOWN = {"LoadCases": StudyLoads("case", 3), "Combinations": StudyLoads("combination", 1)}
BOARDS = pytest.mark.parametrize(("board", "name"),
                                 [(board, name) for board in SHOWN for name in LOOKS])


def as_on(board, qtbot, dialogs, settings, name):
    """The window in the look ``name``, with the footbridge as ``board`` shows it."""
    window, _ = shown(qtbot, dialogs, settings, name)
    project = bridge(2)
    project.current_case = 3
    window.session.load(project)
    window.open_table("member_loads")
    window.show_loads(SHOWN[board])
    qtbot.wait(20)
    return window


def over_view(colour, name, y, height):
    """``colour``, Chrome's, over the 3D view's background at the row ``y`` of its ``height``."""
    red, green, blue, *share = (float(v) for v in re.findall(r"[\d.]+", colour))
    share = share[0] if share else 1.0
    colours = view_colours(name)
    foot, top = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)])
                 for c in (colours["background"], colours["top"] or colours["background"]))
    behind = top + (foot - top) * (y + 0.5) / height
    return tuple(share * np.array([red, green, blue]) + (1 - share) * behind)


def away(pixels, box, theirs, threshold):
    """How far the ink in ``box`` of ``pixels`` starts and ends from ``theirs``, the mockup's: its
    first and last column, then its first and last row."""
    found = np.ravel(extent(ink(pixels, box, threshold=threshold)))
    return found + np.repeat(box[:2], 2) - np.ravel(theirs)


@BOARDS
def test_the_card_over_the_model_is_the_boards(qtbot, dialogs, settings, board, name):
    """Where it stands and how large it is; its dropdown; and This case | All cases, the choice on
    the soft accent, on the board that has it: each box to the px, and every text's ink."""
    window = as_on(board, qtbot, dialogs, settings, name)
    look, card, want = window.look, window.view.loads_card, ORACLE[board][name]["card"]
    assert card.isVisible() and not window.view.card.isVisible()
    assert card.geometry().getRect() == corners(want["rect"])
    assert want["radius"] == want["select"]["radius"] == f"{look.px('r'):g}px"
    pixels = crop(picture(window), window, *where(window, window.view),
                  card.x() + card.width() + 4, card.y() + card.height() + 4)

    def at(rect, dx, dy):
        """The colour ``dx``, ``dy`` px in from the left and top of ``rect``, or from its right and
        foot where they are less than 0."""
        x, y, w, h = corners(rect)
        return tuple(pixels[y + dy + h * (dy < 0), x + dx + w * (dx < 0)])

    height = window.view.height()
    _, y, _, h = corners(want["rect"])
    for dx, dy in ((4, 4), (-5, 4), (4, -5), (-5, -5)):
        row = y + dy + h * (dy < 0)
        assert near(at(want["rect"], dx, dy), over_view(want["bg"], name, row, height), 4)
    assert near(at(want["rect"], 40, 0), css(want["bc"]), 6)
    boxes = [(card.choice, want["select"])]
    if board == "LoadCases":
        boxes.append((card.which, want["choices"][0]))
        assert abs(card.which.natural() - want["choices"][0]["rect"][2]) <= 0.5
    assert card.which.isVisible() == (board == "LoadCases") == bool(want["choices"])
    for part, wanted in boxes:
        place = part.geometry().translated(card.pos()).getRect()
        assert np.abs(np.subtract(place, wanted["rect"])).max() <= EDGE, part
        for dx, dy in ((0, 12), (-1, 12), (30, 0), (30, -1)):
            assert near(at(place, dx, dy), css(wanted["bc"]), 6), (part, dx, dy)
        assert near(at(place, 6, 4), css(wanted["bg"]), 3) or part is card.which
    for choice, each in zip(want["choices"][1:], ("This case", "All cases"), strict=False):
        chosen = each == card.which.value
        assert chosen == (choice["bg"] != "rgba(0, 0, 0, 0)")
        fill = choice["bg"] if chosen else want["choices"][0]["bg"]
        assert near(at(choice["rect"], 5, 3), css(fill), 3), each
    # The texts, the one chosen in the dropdown among them, and the chevron.
    check_ink(pixels, want["texts"], name)
    x, y, w, h = corners(want["select"]["rect"])
    off = away(pixels, (x + 7, y + 3, x + w - 28, y + h - 3), want["select"]["ink"], 48)
    assert np.abs(off).max() <= TEXT_SLACK + look.dark + (name == "drafting"), off
    assert abs(off[2] + off[3]) <= 1, off  # it stands on the board's own baseline
    (x, y, w, h), theirs = want["chevron"]
    x, y = snapped(x) - 1, snapped(y) - 1
    assert np.abs(away(pixels, (x, y, x + w + 2, y + h + 2), theirs, 16)).max() <= 1


@BOARDS
def test_the_stepper_is_the_boards(qtbot, dialogs, settings, board, name):
    """"Load case 3 / 3 · Wind" after a track with a tick for each case, its thumb at the last; and
    "Combination 1 / 15 · ULS-1", at the first of fifteen."""
    window = as_on(board, qtbot, dialogs, settings, name)
    check_stepper(window, ORACLE[board][name]["strip"], name)


@pytest.mark.parametrize("name", LOOKS)
def test_the_count_over_the_loads_of_one_load_case_is_the_boards(qtbot, dialogs, settings, name):
    """"23 member loads in Wind", and after it the (i) and the filter."""
    window = as_on("LoadCases", qtbot, dialogs, settings, name)
    strip, want = window.table_pages["member_loads"].strip, ORACLE["LoadCases"][name]["table"]
    assert (0, 0, *strip.size().toTuple()) == want["rect"]
    pixels = crop(picture(window), window, *where(window, strip), strip.width(), strip.height())
    check_ink(pixels, want["texts"], name)
    assert np.abs(np.subtract(strip.filter.geometry().getRect(), want["filter"])).max() <= EDGE
    left, _, width, _ = want["info"]
    assert abs(strip.info.x() + strip.info.width() / 2 - (left + width / 2)) <= EDGE
