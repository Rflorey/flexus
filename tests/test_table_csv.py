"""How a table is written as CSV (flexus.app.tables.export_texts, flexus.app.reports), without
Qt: the headings with their units in the unit shown, numbers in that unit to 6 significant
figures, a tick box as yes or no, and the file in UTF-8 with its mark, as Results ▸ CSV."""

import csv
import io

import pytest

from flexus.app import reports, tables, templates
from flexus.core import units


@pytest.fixture(autouse=True)
def metric_again():
    yield
    units.use(None)


def members():
    return next(spec for spec in tables.SPECS if spec.name == "members")


def test_a_number_is_written_to_6_figures_and_nothing_where_there_is_none():
    assert reports.number_text(1234.56789) == "1234.57"
    assert reports.number_text(0.000123456789) == "0.000123457"
    assert reports.number_text(None) == ""
    assert reports.number_text(3.0) == "3"


def test_a_results_table_is_its_rows_as_texts_with_its_label_first():
    table = reports.Table("T", ["Node", "Ux (mm)", "Uy (mm)"], [[1, 1234.56789, None], [2, 0.5, 2]])
    assert reports.table_texts(table) == [["1", "1234.57", ""], ["2", "0.5", "2"]]


def test_a_table_is_written_in_utf8_with_its_mark_headings_first(tmp_path):
    path = tmp_path / "t.csv"
    reports.write_table_csv(path, ["Node", "Ux (mm)"], [["1", "1234.57"], ["é", ""]])
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    assert rows == [["Node", "Ux (mm)"], ["1", "1234.57"], ["é", ""]]


def test_the_members_table_exports_its_headings_numbers_and_ticks():
    project = templates.footbridge()
    spec = members()
    keys = spec.keys(project)[:3]
    headings, rows = tables.export_texts(spec, project, keys)
    assert headings == [c.heading for c in spec.columns]
    assert len(rows) == 3 and all(len(row) == len(headings) for row in rows)
    shear = next(i for i, c in enumerate(spec.columns) if c.kind == "check")
    assert {row[shear] for row in rows} <= {"yes", "no"}
    assert rows[0][0] == str(keys[0])
    length = next(i for i, c in enumerate(spec.columns) if c.key == "length")
    assert rows[0][length] == f"{project.member_length(keys[0]):.6g}"


def test_a_ticked_box_is_yes_and_an_unticked_one_no():
    column = next(c for c in members().columns if c.kind == "check")
    assert tables.export_cell(column, True) == "yes"
    assert tables.export_cell(column, False) == "no"
    assert tables.export_cell(column, None) == ""


def test_numbers_are_in_the_unit_shown_and_so_are_the_headings():
    project = templates.footbridge()
    spec = members()
    key = spec.keys(project)[0]
    length = next(i for i, c in enumerate(spec.columns) if c.key == "length")
    metric = tables.export_texts(spec, project, [key])
    units.use("US · kip, ft")
    feet = tables.export_texts(spec, project, [key])
    assert "(m)" in metric[0][length] and "(ft)" in feet[0][length]
    assert float(feet[1][0][length]) == pytest.approx(float(metric[1][0][length]) / 0.3048,
                                                      rel=1e-5)


def test_a_row_the_project_no_longer_has_is_left_out():
    project = templates.footbridge()
    spec = members()
    keys = [*spec.keys(project)[:2], 99999]
    assert len(tables.export_texts(spec, project, keys)[1]) == 2
