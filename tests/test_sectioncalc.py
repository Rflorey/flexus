"""The section calculator's logic (flexus.app.sectioncalc) and drawing (sectiondrawing)."""

import pathlib
import re

import pytest

from flexus.app import sectioncalc as calc
from flexus.app import sectiondrawing
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import SectionDef
from flexus.core.sections import catalogues
from flexus.app.templates import portal_frame


@pytest.fixture(autouse=True)
def table_units():
    """The units the boards show: cm² and cm⁴."""
    units.use(units.current().with_unit("area", "cm²").with_unit("inertia", "cm⁴"))
    yield
    units.use(None)


def made(shape, **params):
    definition = SectionDef(shape, params or dict(calc.STARTS[shape]))
    definition.check()
    return definition


def values(definition):
    left, right = calc.property_rows(definition)
    return {calc.plain(label): (value, unit) for label, value, unit in [*left, *right]}


def test_the_boards_two_sections_give_the_boards_numbers():
    ipe = values(catalogues.lookup("IPE 300"))
    assert ipe["A"] == ("53.81", "cm²") and ipe["Iy"] == ("8356", "cm⁴")
    assert ipe["Wel,z"] == ("80.50", "cm³") and ipe["iz"] == ("3.35", "cm")
    assert ipe["Iw"] == ("125.9", "× 10³ cm⁶") and ipe["Mass"] == ("42.2", "kg/m")
    angle = values(made("angle"))
    assert angle["Iy = Iz"] == ("177", "cm⁴") and angle["Iv"] == ("73.0", "cm⁴")
    assert angle["cy = cz"] == ("28.2", "mm")
    assert calc.shape_note(made("angle")) == "Equal angle: the principal axes are at 45°."
    assert calc.name_for(made("angle")) == "L 100 × 100 × 10"
    assert "EN 10056-1" in calc.notes(made("angle"))[0]
    assert "EN 10365" in calc.notes(catalogues.lookup("IPE 300"))[0]
    assert calc.notes(catalogues.lookup("IPE 300"))[1].endswith("Root radius 15 mm.")


@pytest.mark.parametrize("label, runs, plain", [
    ("I_{y} = I_{z}", [("I", False), ("y", True), (" = I", False), ("z", True)], "Iy = Iz"),
    # what is in braces of its own is a symbol: they mark it, and aren't read
    ("Resistance factors {φ}", [("Resistance factors φ", False)], "Resistance factors φ"),
    ("{C}_{1}", [("C", False), ("1", True)], "C1"),
    ("{L}_{c}{/r}", [("L", False), ("c", True), ("/r", False)], "Lc/r"),
    ("Length (m)", [("Length (m)", False)], "Length (m)"), ("", [], "")])
def test_a_labels_marks_say_what_is_below_the_line_and_what_is_a_symbol(label, runs, plain):
    assert calc.runs(label) == runs and calc.plain(label) == plain


def test_the_values_follow_the_projects_units():
    units.use("US · kip, in")
    found = values(catalogues.lookup("W14x22"))
    assert found["A"][1] == "in²" and found["iy"][1] == "in" and found["Mass"][1] == "lb/ft"
    assert float(found["Mass"][0]) == pytest.approx(22, abs=0.3)


def test_the_catalogue_rows_and_search():
    assert calc.row_text(catalogues.entry("IPE 300")) == ("IPE 300",
                                                          "300 × 150 · 42.2 kg/m")
    assert calc.row_text(catalogues.entry("W14x22"))[1].endswith("lb/ft")
    assert calc.families("AISC") == ("W", "HSS", "Pipe")
    assert calc.search("EN", "IPE", "IPE 3").designation == "IPE 300"
    assert calc.search("EN", "IPE", "33").designation == "IPE 330"
    assert calc.search("EN", "IPE", "heb 2").designation == "HEB 200"
    assert calc.search("EN", "IPE", "zz") is None and calc.search("EN", "IPE", " ") is None


def test_every_catalogue_size_draws_and_lists():
    for entry in catalogues.entries()[::23]:
        definition = catalogues.lookup(entry.designation)
        assert sectiondrawing.drawing(definition).rings
        assert calc.property_rows(definition)[0] and calc.row_text(entry)


def test_the_drawing_is_to_scale():
    out = sectiondrawing.drawing(catalogues.lookup("IPE 300"))
    left, top, right, bottom = out.box
    assert (right - left) / (bottom - top) == pytest.approx(150 / 300)
    xs = [x for ring in out.rings for x, y in ring if y == pytest.approx(top)]
    assert max(xs) - min(xs) == pytest.approx(right - left)  # the top flange's width
    # Where the board draws it, 2 px down being its viewBox's.
    assert out.box == pytest.approx((125, 26, 275, 326))
    assert [(c.text, c.rect[2]) for c in out.chips] == [
        ("h 300", 48), ("b 150", 48), ("tw 7.1", 52), ("tf 10.7", 56)]
    assert sectiondrawing.drawing(made("angle")).box == pytest.approx((150, 56, 410, 316))


@pytest.mark.parametrize("shape", list(calc.STARTS))
def test_every_shape_draws_inside_its_canvas(shape):
    out = sectiondrawing.drawing(made(shape))
    for chip in out.chips:
        x, y, w, h = chip.rect
        assert 0 <= x and x + w <= out.width and 0 <= y and y + h <= out.height, chip.text
    small = sectiondrawing.thumbnail(made(shape))
    left, top, right, bottom = small.box
    assert bottom - top <= 100.001 and right - left <= 60.001 and not small.chips


def names(definition):
    return [label.text for label in sectiondrawing.drawing(definition).labels]


def test_the_principal_axes_show_only_at_an_angle_and_s_only_off_the_centroid():
    assert names(catalogues.lookup("IPE 300")) == ["y", "z"]
    assert names(made("angle")) == ["y", "z", "u", "v", "S"]
    assert names(made("channel")) == ["y", "z", "S"]
    assert sectiondrawing.drawing(catalogues.lookup("IPE 300")).shear_centre is None


def test_a_general_section_has_numbers_and_no_drawing():
    general = made("general", A=0.01, Iy=1e-4, Iz=2e-5, J=1e-6)
    assert sectiondrawing.drawing(general) is None and sectiondrawing.thumbnail(general) is None
    assert [row[0] for row in calc.block_rows(general)] == ["A", "I_{y}", "I_{z}"]
    assert [row[0] for row in calc.block_rows(made("angle"))] == ["A", "I_{u}", "I_{v}"]


def test_an_outlines_text_reads_back():
    rings = (((0.0, 0.0), (0.2, 0.0), (0.2, 0.1), (0.0, 0.1)),
             ((0.05, 0.03), (0.15, 0.03), (0.15, 0.07)))
    text = calc.outline_text(rings)
    assert text.startswith("0, 0\n200, 0\n") and "\n\n50, 30" in text
    back = calc.parse_outline(text)
    assert [len(ring) for ring in back] == [4, 3]
    assert [v for ring in back for p in ring for v in p] == pytest.approx(
        [v for ring in rings for p in ring for v in p])
    assert len(calc.parse_outline("0 0; \n10\t0\n0;10\n")[0]) == 3


@pytest.mark.parametrize("text, said", [
    ("0, 0\n100\n0, 100", "Line 2"), ("0, 0\nten, 0", "Line 2"),
    ("0,0\n1,2,3", "Line 2"), ("  \n", "Type the outline")])
def test_an_outlines_text_says_what_is_wrong(text, said):
    with pytest.raises(ValueError, match=said):
        calc.parse_outline(text)


def test_a_dxfs_closed_polylines_make_an_outline(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 5  # cm
    space = drawing.modelspace()
    space.add_lwpolyline([(12, 12), (18, 12), (18, 18), (12, 18)], close=True)  # the hole
    space.add_lwpolyline([(10, 10), (30, 10), (30, 20), (10, 20)], close=True)
    space.add_lwpolyline([(0, 0), (5, 0), (5, 5)])  # open: not an outline
    path = tmp_path / "shape.dxf"
    drawing.saveas(path)
    outer, hole = calc.read_outline(path)
    assert max(y for y, _ in outer) == pytest.approx(0.2)
    assert min(y for y, _ in hole) == pytest.approx(0.02)
    empty = ezdxf.new()
    empty.saveas(tmp_path / "empty.dxf")
    with pytest.raises(ValueError, match="no closed polyline"):
        calc.read_outline(tmp_path / "empty.dxf")


def test_adding_and_updating_are_one_step_each():
    session = ProjectSession(portal_frame())
    name = next(iter(session.project.sections))
    users = session.project.section_users(name)
    edit = calc.edit(session.project, None, "IPE 450", catalogues.lookup("IPE 450"))
    session.edit(edit.label, edit.change)
    assert "IPE 450" in session.project.sections and session.undo_steps == 1
    edit = calc.edit(session.project, name, "Renamed", catalogues.lookup("HEA 200"))
    session.edit(edit.label, edit.change)
    assert session.undo_steps == 2
    assert session.project.section_users("Renamed") == users
    session.undo()
    assert session.project.section_users(name) == users and session.undo_steps == 1
    with pytest.raises(ValueError, match="already a section called 'IPE 450'"):
        edit = calc.edit(session.project, name, "IPE 450", catalogues.lookup("HEA 200"))
        session.edit(edit.label, edit.change)
    kept = session.project.sections[name]
    assert calc.edit(session.project, name, name, kept) is None  # nothing changes


def test_a_section_keeps_how_it_is_made_with_other_sizes_of_its_shape():
    session = ProjectSession(portal_frame())

    def update(definition, name="Tube"):
        edit = calc.edit(session.project, "Tube", name, definition)
        if edit is not None:
            session.edit(edit.label, edit.change)
        return edit and session.project.sections["Tube"].made

    tube = catalogues.lookup("CHS 168.3x8")  # hot finished, unless a person says it isn't
    tube.made = "cold"
    session.edit("Add a tube", lambda project: project.add_section("Tube", tube))
    assert update(catalogues.lookup("CHS 168.3x8")) is None  # nothing changes
    assert update(catalogues.lookup("CHS 139.7x5")) == "cold"
    assert update(catalogues.lookup("SHS 100x100x5")) is None  # another shape: as EN 10210 says
    session.undo()
    welded = made("i", h=0.4, b=0.2, tw=0.01, tf=0.015, r=0.01)
    session.edit("Add an I", lambda project: project.update_section(
        "Tube", "Tube", SectionDef("i", dict(welded.params), made="welded")))
    assert update(made("i", h=0.5, b=0.2, tw=0.01, tf=0.015, r=0.01)) == "welded"
    assert update(catalogues.lookup("IPE 300")) is None  # typed before, and now a rolled size
    assert session.project.sections["Tube"].size == "IPE 300"


# ---- the drawing against the boards' own ---------------------------------------------------------

BOARDS = pathlib.Path(__file__).resolve().parents[1] / "docs" / "design" / "mockups"


def board_svg(name):
    """(the viewBox's top, the lines (x1, y1, x2, y2), the chips (x, y, w, h)) of a board's
    drawing, in its canvas's px."""
    text = (BOARDS / f"{name}.dc.html").read_text(encoding="utf-8")
    svg = text[text.index('viewBox="0 ', text.index("<main")):]
    top = float(svg.split('"')[1].split()[1])
    svg = svg[:svg.index("</svg>")]
    number = r"(-?[\d.]+)"
    # but for the centroid's cross, 1.2 wide, which the painter draws with its circle
    lines = [(float(a), float(b) - top, float(c), float(d) - top) for a, b, c, d, width in
             re.findall(f'<path d="M{number} {number}L{number} {number}" fill="none" '
                        f'stroke="[^"]*" stroke-width="{number}"', svg) if width != "1.2"]
    chips = [(float(x), float(y) - top, float(w), float(h)) for x, y, w, h in re.findall(
        f'<rect x="{number}" y="{number}" width="{number}" height="{number}"', svg)]
    return top, lines, chips


@pytest.mark.parametrize("name, definition", [
    ("Section", lambda: catalogues.lookup("IPE 300")),
    ("SectionShape", lambda: made("angle"))])
def test_the_drawing_is_the_boards(name, definition):
    _top, lines, chips = board_svg(name)
    out = sectiondrawing.drawing(definition())
    mine = [(*line.start, *line.end) for line in out.lines]
    for line in lines:
        assert any(line == pytest.approx(found, abs=0.6) for found in mine), line
    assert len(mine) == len(lines)
    for chip in chips:
        assert any(chip == pytest.approx(found.rect, abs=0.6) for found in out.chips), chip
    assert len(out.chips) == len(chips)
