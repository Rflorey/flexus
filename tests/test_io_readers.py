"""The readers of what a model can come from (flexus.io: sheets, dxf, pictures). Those that
need a library of the files extra skip without it."""

import io
import sys

import pytest
from made_files import cache_value, write_frame_dxf, write_pdf, write_photo, write_xlsx

from flexus.io.dxf import ARC, read_dxf
from flexus.io.files import ReadError
from flexus.io.pictures import (LONG_EDGE, image_size, pdf_page_count, pdf_render, pdf_text,
                                read_image)
from flexus.io.sheets import read_sheets


def rows_of(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    sheet, = read_sheets(path)
    return sheet.rows


def test_a_csv_with_commas(tmp_path):
    rows = rows_of(tmp_path / "n.csv", 'Node,X (m),Name,Code\n1,2.5,"Beam, top",007\n\n2,-1e3,,\n')
    assert rows == [["Node", "X (m)", "Name", "Code"], [1.0, 2.5, "Beam, top", "007"], [],
                    [2.0, -1000.0]]


def test_semicolons_with_decimal_commas_tabs_and_encodings(tmp_path):
    assert rows_of(tmp_path / "a.csv", "X;Y;Z\n1,5;0,25;0\n") == [["X", "Y", "Z"],
                                                                [1.5, 0.25, 0.0]]
    assert rows_of(tmp_path / "b.csv", "X\tY\n1\t2\n") == [["X", "Y"], [1.0, 2.0]]
    assert rows_of(tmp_path / "c.tsv", "X\tName\n1\ta, b\n") == [["X", "Name"], [1.0, "a, b"]]
    assert rows_of(tmp_path / "d.csv", "Section,A\nIPE,1\n", "utf-8-sig")[0][0] == "Section"
    assert rows_of(tmp_path / "e.csv", "Name,n\nPoutre 20°,1\n", "cp1252")[1][0] == "Poutre 20°"
    assert rows_of(tmp_path / "f.csv", "X,Y\n1,nan\n")[1] == [1.0, "nan"]


def test_dots_group_thousands_only_where_decimals_are_written_with_commas(tmp_path):
    # with decimal commas, 1.000 is a thousand; without, it is one
    assert rows_of(tmp_path / "a.csv", "X;Y;Z\n1.000;12.500,75;0,5\n")[1] == [1000.0, 12500.75,
                                                                              0.5]
    assert rows_of(tmp_path / "b.csv", "X;Y\n1.000;2.5\n")[1] == [1.0, 2.5]
    assert rows_of(tmp_path / "c.csv", "X,Y\n1.000,2\n")[1] == [1.0, 2.0]


def test_an_excel_file(tmp_path):
    pytest.importorskip("openpyxl")
    from datetime import datetime

    path = write_xlsx(tmp_path / "f.xlsx", {
        "Nodes": [["Node", "X", None, "Date", "Ok"], [1, 2.5, None, datetime(2026, 1, 2), True],
                  [], [2, "=1+2"], [None]],
        "Empty": []})
    cache_value(path, "1+2", 3)
    nodes, empty = read_sheets(path)
    assert (nodes.name, empty.name, empty.rows) == ("Nodes", "Empty", [])
    assert nodes.rows == [["Node", "X", None, "Date", "Ok"],
                          [1.0, 2.5, None, "2026-01-02", "TRUE"], [], [2.0, 3.0]]


def test_old_and_damaged_table_files_are_refused(tmp_path):
    (tmp_path / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ReadError, match="save it as .xlsx or .csv"):
        read_sheets(tmp_path / "old.xls")
    pytest.importorskip("openpyxl")
    (tmp_path / "bad.xlsx").write_bytes(b"not a zip")
    with pytest.raises(ReadError, match="couldn't be read as an Excel file"):
        read_sheets(tmp_path / "bad.xlsx")


def test_a_drawing_with_lines_polylines_and_blocks(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 6
    space = drawing.modelspace()
    space.add_line((0, 0, 0), (1, 0, 0), dxfattribs={"layer": "A"})
    space.add_lwpolyline([(0, 0, 0), (2, 0, 1), (2, 2, 0)], format="xyb", close=True,
                         dxfattribs={"layer": "LW"})  # the second side is an arc
    space.add_polyline3d([(0, 0, 0), (0, 0, 3), (0, 3, 3)], dxfattribs={"layer": "P3"})
    space.add_polyline2d([(0, 0), (4, 0)], dxfattribs={"layer": "P2"})
    block = drawing.blocks.new("BRACE")
    block.add_line((0, 0), (1, 1), dxfattribs={"layer": "0"})
    block.add_line((0, 0), (1, 0), dxfattribs={"layer": "OWN"})
    block.add_circle((0, 0), 1)
    space.add_blockref("BRACE", (10, 20), dxfattribs={"layer": "B", "xscale": 2, "yscale": 2})
    space.add_circle((5, 5), 1, dxfattribs={"layer": "A"})
    space.add_text("note", dxfattribs={"layer": "A"})
    drawing.saveas(tmp_path / "d.dxf")

    read = read_dxf(tmp_path / "d.dxf")
    assert read.unit == "m"
    lines = {layer: [(s.start, s.end) for s in read.segments if s.layer == layer]
             for layer in read.layers}
    assert lines["A"] == [((0, 0, 0), (1, 0, 0))]
    assert lines["LW"] == [((0, 0, 0), (2, 0, 0)), ((2, 2, 0), (0, 0, 0))]
    assert len(lines["P3"]) == 2 and lines["P3"][1] == ((0, 0, 3), (0, 3, 3))
    assert lines["P2"] == [((0, 0, 0), (4, 0, 0))]
    assert lines["B"] == [((10, 20, 0), (12, 22, 0))]  # layer 0 takes the block's layer
    assert lines["OWN"] == [((10, 20, 0), (12, 20, 0))]
    assert read.skipped[ARC, "LW"] == 1 and read.skipped["TEXT", "A"] == 1
    assert read.skipped["CIRCLE", "A"] == 1 and read.entities["INSERT", "B"] == 1
    assert sum(n for (kind, _), n in read.skipped.items() if kind != ARC) == 3


def test_a_mirrored_polyline_is_read_in_world_coordinates(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    drawing = ezdxf.new()
    drawing.modelspace().add_lwpolyline([(1, 0), (2, 0)], dxfattribs={"extrusion": (0, 0, -1)})
    drawing.saveas(tmp_path / "m.dxf")
    segment, = read_dxf(tmp_path / "m.dxf").segments
    assert (segment.start, segment.end) == ((-1, 0, 0), (-2, 0, 0))


@pytest.mark.parametrize("code, unit, name", [(4, "mm", None), (0, None, None),
                                               (10, None, "yards"), (2, "ft", None)])
def test_a_drawing_s_units(tmp_path, code, unit, name):
    pytest.importorskip("ezdxf")
    read = read_dxf(write_frame_dxf(tmp_path / "u.dxf", code))
    assert (read.unit, read.unit_name) == (unit, name)


def test_dwg_and_damaged_drawings_are_refused(tmp_path):
    (tmp_path / "a.dwg").write_bytes(b"AC1032")
    (tmp_path / "b.dxf").write_bytes(b"AC1032 renamed")
    with pytest.raises(ReadError, match="save it as DXF"):
        read_dxf(tmp_path / "a.dwg")
    with pytest.raises(ReadError, match="save it as DXF"):
        read_dxf(tmp_path / "b.dxf")
    pytest.importorskip("ezdxf")
    (tmp_path / "c.dxf").write_text("nonsense")
    with pytest.raises(ReadError, match="couldn't be read"):
        read_dxf(tmp_path / "c.dxf")


def opened(media_type, data):
    from PIL import Image

    image = Image.open(io.BytesIO(data))
    assert image.format == media_type.split("/")[1].upper()
    return image


def test_an_image_is_shrunk_cut_and_stripped(tmp_path):
    pytest.importorskip("PIL")
    path = write_photo(tmp_path / "p.jpg", (4000, 2000))
    assert image_size(path) == (4000, 2000)
    image = opened(*read_image(path))
    assert image.size == (LONG_EDGE, LONG_EDGE // 2)
    assert not image.getexif() and "exif" not in image.info
    right = opened(*read_image(path, [0.5, 0, 1, 0.5]))
    assert right.size == (LONG_EDGE, LONG_EDGE // 2)
    assert min(right.convert("RGB").getpixel((100, 100))) > 240  # the white half
    small = opened(*read_image(path, [0, 0, 0.1, 0.1]))
    assert small.size == (400, 200)  # not made bigger


def test_a_png_keeps_no_text_and_a_damaged_image_is_refused(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image, PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "someone")
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(tmp_path / "t.png", pnginfo=info)
    image = opened(*read_image(tmp_path / "t.png"))
    assert "Author" not in image.info and image.getpixel((0, 0)) == (255, 255, 255)
    (tmp_path / "bad.png").write_bytes(b"not an image")
    with pytest.raises(ReadError, match="couldn't be read as an image"):
        read_image(tmp_path / "bad.png")


def test_a_pdf_s_text_and_pages(tmp_path):
    pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")
    path = write_pdf(tmp_path / "s.pdf", ["Span 6 m", "Load 10 kN"])
    assert pdf_page_count(path) == 2
    assert [t.strip() for t in pdf_text(path, [2, 1])] == ["Load 10 kN", "Span 6 m"]
    whole, = pdf_render(path, [1])
    image = opened(*whole)
    assert image.width == LONG_EDGE and abs(image.height - LONG_EDGE * 2 / 3) <= 1
    assert image.convert("L").getextrema()[0] < 100  # the text is drawn
    top_left, = pdf_render(path, [1], [0, 0, 0.5, 0.25])
    bottom, = pdf_render(path, [1], [0, 0.5, 1, 1])
    assert opened(*top_left).convert("L").getextrema()[0] < 100
    assert opened(*bottom).convert("L").getextrema()[0] == 255


def test_a_damaged_or_locked_pdf_is_refused(tmp_path):
    pypdfium2 = pytest.importorskip("pypdfium2")
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.4 nothing")
    with pytest.raises(ReadError, match="couldn't be read as a PDF"):
        pdf_page_count(tmp_path / "bad.pdf")

    def locked(*args, **kwargs):
        raise pypdfium2.PdfiumError("Failed to load document (PDFium: Incorrect password).")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pypdfium2, "PdfDocument", locked)
        with pytest.raises(ReadError, match="protected with a password"):
            pdf_page_count(tmp_path / "bad.pdf")


@pytest.mark.parametrize("module, name, read", [
    ("openpyxl", "a.xlsx", read_sheets), ("ezdxf", "a.dxf", read_dxf),
    ("pypdfium2", "a.pdf", pdf_page_count), ("PIL", "a.png", image_size)])
def test_a_missing_library_is_named_with_the_extra(tmp_path, monkeypatch, module, name, read):
    (tmp_path / name).write_bytes(b"data")
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ReadError, match=r'pip install "flexus\[files\]"'):
        read(tmp_path / name)
