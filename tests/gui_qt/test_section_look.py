"""The Section dialog and Properties' SECTION block held to their boards (docs/design/mockups/
Section, SectionShape and Solid .dc.html), in every look at 100 %: each part where Chrome lays
the board out (section_mockup.py, measured by section_measure.py in headless Edge), its words
on their baselines, read from the ink, and its colours the look's tokens. The drawing's lines
and chips are held to the boards' own in tests/test_sectioncalc.py."""

import sys

import pytest
from PySide6.QtCore import QPoint

from flexus.core import units
from flexus.gui import themes
from flexus.gui.qt.chrome import DialogButton, restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.properties import SectionBlock
from flexus.gui.qt.sectiondialog import SectionDialog

from .pictures import apart, at, channels, extent, ink, pixel, rgb
from .section_mockup import ORACLE

WINDOWS = sys.platform == "win32"
#: Where a box stands: to a px where Chrome and Qt lay out alike.
SLACK = 1.01 if WINDOWS else 3
#: A place or size that a text's width decides.
WIDE = 3.5 if WINDOWS else 7.0
#: How far a colour read from the ink may be from the look's, in a channel.
NEAR = 3
#: The board's dialog, in the app's client px: inside its border and under its header.
ORIGIN = (1, 41)


@pytest.fixture(autouse=True)
def board_units():
    units.use(units.current().with_unit("area", "cm²").with_unit("inertia", "cm⁴"))
    yield
    units.use(None)


@pytest.fixture(params=themes.NAMES)
def look(request, window):
    window.appearance.choose(request.param)
    units.use(units.current().with_unit("area", "cm²").with_unit("inertia", "cm⁴"))
    return Look(request.param)


def dialog_of(window, qtbot, look, page="catalogue"):
    dialog = SectionDialog(window)
    restyle_all(dialog, look)
    qtbot.addWidget(dialog)
    dialog.show_page(page)
    dialog.show()
    dialog.add_button.setFocus()  # no field's ring, as the boards draw none
    return dialog


def want(entry):
    """A measured part's box in the dialog's px."""
    x, y, w, h = entry["rect"]
    return x - ORIGIN[0], y - ORIGIN[1], w, h


def spot(text):
    """A measured word's (x, baseline) in the dialog's px."""
    return text["x"] - ORIGIN[0], text["base"] - ORIGIN[1]


class Differences:
    """What differs from the board, so that a failure lists all of it."""

    def __init__(self):
        self.bad = []

    def rect(self, name, found, wanted, slack=(SLACK,) * 4):
        off = tuple(round(a - b, 2) for a, b in zip(found, wanted, strict=True))
        if any(abs(d) > s for d, s in zip(off, slack, strict=True)):
            self.bad.append((name, off))

    def at(self, name, found, wanted, slack=SLACK):
        if abs(found - wanted) > slack:
            self.bad.append((name, round(found - wanted, 2)))


def ink_box(pixels, x0, y0, x1, y1):
    """(left, right, bottom) of what is drawn in the box, in the picture's px."""
    found = extent(ink(pixels, (round(x0), round(y0), round(x1), round(y1))))
    assert found is not None, (x0, y0, x1, y1)
    (left, right), (_top, bottom) = found
    return round(x0) + left, round(x0) + right + 1, round(y0) + bottom + 1


def words(d, pixels, name, text, width=40):
    """A word without descenders stands at the board's x, on its baseline."""
    x, base = spot(text)
    left, _right, bottom = ink_box(pixels, x - 3, base - 11, x + width, base + 4)
    d.at(f"{name} x", left, x, 2.5)
    d.at(f"{name} baseline", bottom, base, 1.6 if WINDOWS else 3)


def common(d, dialog, oracle, pixels):
    """What both pages have: the list, the drawing's place, PROPERTIES, the notes, the name
    and the foot."""
    assert (dialog.width(), dialog.height()) == (998, 658)
    for index, (item, entry) in enumerate(zip(dialog.items.values(), oracle["items"],
                                              strict=True)):
        d.rect(f"item {index}", at(dialog, item), want(entry))
    d.rect("list's rule", dialog.layout_parts()["navrule"].getRect(), want(oracle["navrule"]))
    words(d, pixels, "Tee", oracle["items"][3]["texts"][0], 30)
    d.rect("name", at(dialog, dialog.name_field), want(oracle["name"]))
    words(d, pixels, "Name", oracle["namelabel"]["texts"][0])
    preview = dialog.preview
    parts = preview.parts()
    px, py = preview.x(), preview.y()
    canvas = parts["canvas"].translated(px, py)
    d.rect("drawing", canvas.getRect(), want(oracle["svg"]))
    d.at("rule", parts["rule"].top() + py, want(oracle["headrow"])[1])
    d.at("columns", parts["columns"] + py, want(oracle["columns"][0])[1])
    for index, column in enumerate(oracle["columns"]):
        d.at(f"column {index}", px + 20 + index * (parts["rule"].width() - 16) / 2
             + index * 16, want(column)[0])
    words(d, pixels, "PROPERTIES", oracle["head"]["texts"][0], 90)
    said = oracle["drawingin"]["texts"][0]
    x, base = spot(said)
    _left, right, _bottom = ink_box(pixels, x - 6, base - 11, x + said["w"] + 8, base + 1)
    d.at("Drawing in mm ends", right, x + said["w"], 2.5)
    first = oracle["rows"][0]["texts"]
    words(d, pixels, "A", first[0], 14)
    value = first[1]
    x, base = spot(value)
    _left, right, bottom = ink_box(pixels, x - 8, base - 11, x + value["w"] + 3, base + 3)
    d.at("A's value ends", right, x + value["w"], 2.5)
    d.at("A's value baseline", bottom, base, 1.6 if WINDOWS else 3)
    words(d, pixels, "A's unit", first[2], 8)
    for index, (note, entry) in enumerate(zip(
            [n for n in parts["notes"]], oracle["notes"], strict=True)):
        d.at(f"note {index}", note[1] + py, want(entry)[1])
    for button, entry, width in ((dialog.add_button, oracle["buttons"][0], WIDE),
                                 (dialog.cancel_button, oracle["buttons"][1], SLACK)):
        x, y, w, h = at(dialog, button)
        if width == WIDE and dialog.look.name == "drafting":
            width += 1  # its 12.5 px words are drawn at 13
        d.rect(button.text(), (x, y, w, h), want(entry), (width, SLACK, width, SLACK))


def colours(dialog, look, image):
    """The list, its current row, the columns' rules and Add section, in the look's tokens."""
    item = dialog.items[dialog.page]
    x, y, w, h = at(dialog, item)
    assert apart(pixel(image, x + w - 8, y + h / 2), channels(look.color("accentSoft"))) <= NEAR \
        or look.theme.color("accentSoft").a < 1
    assert apart(pixel(image, 195, 300), channels(look.color("border"))) <= NEAR
    x, y, _w, h = at(dialog, dialog.add_button)
    assert apart(pixel(image, x + 6, y + h / 2), channels(look.color("accent"))) <= NEAR


def test_the_catalogue_page_is_the_boards(look, window, qtbot):
    dialog = dialog_of(window, qtbot, look)
    dialog.search.setText("IPE 3")
    oracle = ORACLE["Section"][look.name]
    image = dialog.grab().toImage()
    pixels = rgb(image)
    d = Differences()
    common(d, dialog, oracle, pixels)
    d.rect("segmented", at(dialog, dialog.standards), want(oracle["segmented"]))
    for index, entry in enumerate(oracle["segments"]):
        box = dialog.standards.segment(index).translated(dialog.standards.pos())
        d.rect(f"segment {index}", box.getRect(), want(entry))
    words(d, pixels, "Family", oracle["familylabel"]["texts"][0], 22)  # "Fam", no y
    box = dialog.families.box.translated(dialog.families.pos())
    d.rect("family", box.getRect(), want(oracle["family"]))
    d.rect("search", at(dialog, dialog.search), want(oracle["search"]))
    d.rect("sizes", at(dialog, dialog.sizes), want(oracle["list"]))
    for index, entry in enumerate(oracle["options"]):
        row = dialog.sizes.row_box(dialog.sizes.first + index).translated(dialog.sizes.pos())
        d.rect(f"size {index}", row.getRect(), want(entry))
    words(d, pixels, "IPE 240", oracle["options"][0]["texts"][0], 46)
    assert [dialog.sizes.rows[dialog.sizes.first + i][0] for i in range(6)] == [
        o["texts"][0]["text"] for o in oracle["options"]]
    assert [f"· {dialog.sizes.rows[dialog.sizes.first + i][1]}" for i in range(6)] == [
        o["texts"][1]["text"] for o in oracle["options"]]
    assert d.bad == []
    colours(dialog, look, image)
    # The drawing's flange, in the member colour, and the chosen size on the soft accent.
    canvas = dialog.preview.parts()["canvas"].translated(dialog.preview.pos())
    assert apart(pixel(image, canvas.left() + 150, canvas.top() + 31),
                 channels(look.color("member"))) <= NEAR


def test_the_shape_page_is_the_boards(look, window, qtbot):
    dialog = dialog_of(window, qtbot, look, "angle")
    oracle = ORACLE["SectionShape"][look.name]
    image = dialog.grab().toImage()
    pixels = rgb(image)
    d = Differences()
    common(d, dialog, oracle, pixels)
    words(d, pixels, "DIMENSIONS", oracle["dimhead"]["texts"][0], 90)
    words(d, pixels, "Thickness t", oracle["labels"][2]["texts"][0], 60)
    fields = [dialog.fields["angle", key] for key in ("h", "b", "t", "r1", "r2")]
    for index, (field, entry) in enumerate(zip(fields, oracle["fields"], strict=True)):
        d.rect(f"field {index}", at(dialog, field), want(entry))
    words(d, pixels, "mm", oracle["units"][0]["texts"][0], 25)
    d.at("note", dialog.layout_parts()["note"].top(), want(oracle["note"])[1])
    assert dialog.messages()[0] == oracle["note"]["texts"][0]["text"]
    assert dialog.name_field.text() == "L 100 × 100 × 10"
    assert d.bad == []
    colours(dialog, look, image)


def test_properties_block_is_the_boards(look, window):
    window.new_example("Footbridge 36 m")
    project = window.session.project
    window.session.edit("Add", lambda p: p.add_section("IPE 300 beam", _ipe()))
    member = next(iter(project.members))
    window.session.edit("Change", lambda p: setattr(p.members[member], "section",
                                                    "IPE 300 beam"))
    window.setMinimumSize(0, 0)
    window.resize(1440, 900 - round(look.px("titleH")))
    window.reset_layout()
    window.select(("member", member))
    for _ in range(5):
        window.repaint()
    oracle = ORACLE["Solid"][look.name]
    body = window.properties_panel.body
    (block,) = body.findChildren(SectionBlock)
    (button,) = [b for b in body.findChildren(DialogButton) if b.text() == "Edit section…"]
    heading = body.view("section").heading
    origin = (look.px("padX"), heading.mapTo(body, QPoint(0, 0)).y())
    board = oracle["head"]["rect"]

    def here(widget):
        corner = widget.mapTo(body, QPoint(0, 0))
        return corner.x() - origin[0], corner.y() - origin[1], widget.width(), widget.height()

    def there(rect):
        return rect[0] - board[0], rect[1] - board[1], rect[2], rect[3]

    d = Differences()
    x, y, _w, _h = here(block)
    d.rect("drawing", (x, y, SectionBlock.SIZE, SectionBlock.HIGH), there(oracle["svg"]["rect"]))
    d.rect("button", here(button), there(oracle["button"]["rect"]), (SLACK, SLACK, WIDE, SLACK))
    pixels = rgb(block.grab().toImage())
    for name, entry, width in (("name", oracle["name"], 20), ("A", oracle["rows"][0], 9)):
        text = entry["texts"][0]
        bx = text["x"] - oracle["svg"]["rect"][0]
        base = text["base"] - oracle["svg"]["rect"][1]
        left, _right, bottom = ink_box(pixels, bx - 3, base - 11, bx + width, base + 1)
        d.at(f"{name} x", left, bx, 2.5)
        d.at(f"{name} baseline", bottom, base, 1.6 if WINDOWS else 3)
    assert d.bad == []
    assert [row[0] for row in block.line.values] == ["A", "I_{y}", "I_{z}"]
    assert [row[1] for row in block.line.values] == [
        r["texts"][-2]["text"] for r in oracle["rows"]]


def _ipe():
    from flexus.core.sections import catalogues

    return catalogues.lookup("IPE 300")
