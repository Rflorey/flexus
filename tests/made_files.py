"""Made-up files for the tests of what Flexus reads: none is kept in the repository. Those that
need a library of the files extra import it when called."""

import zipfile
from pathlib import Path


def write_pdf(path, texts, width=600, height=400):
    """A minimal PDF with one page per text, written in Helvetica near its top left."""
    count = len(texts)
    font = 3 + 2 * count
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(count))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {count} >>"]
    for i, text in enumerate(texts):
        content = f"BT /F1 24 Tf 40 {height - 60} Td ({text}) Tj ET"
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                       f"/Resources << /Font << /F1 {font} 0 R >> >> "
                       f"/Contents {4 + 2 * i} 0 R >>")
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    data += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n"
             "%%EOF\n").encode()
    Path(path).write_bytes(data)
    return Path(path)


def write_xlsx(path, sheets):
    """An Excel file of ``sheets``, {name: rows}."""
    import openpyxl

    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(path)
    return Path(path)


def cache_value(path, formula, value):
    """Give the formula ``formula`` of the Excel file at ``path`` the computed ``value``, as
    Excel keeps one; openpyxl computes none."""
    with zipfile.ZipFile(path) as old:
        parts = {name: old.read(name) for name in old.namelist()}
    for name, data in parts.items():
        if name.startswith("xl/worksheets/"):
            for empty in ("<v />", "<v></v>"):
                data = data.replace(f"<f>{formula}</f>{empty}".encode(),
                                    f"<f>{formula}</f><v>{value}</v>".encode())
            parts[name] = data
    with zipfile.ZipFile(path, "w") as new:
        for name, data in parts.items():
            new.writestr(name, data)


def write_frame_dxf(path, units=4):
    """A portal frame's elevation, 6000 by 4000 (mm, unless ``units`` says otherwise): columns
    on layer COLS, the beam on BEAM, and a note on NOTES."""
    import ezdxf

    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = units
    space = drawing.modelspace()
    space.add_line((0, 0), (0, 4000), dxfattribs={"layer": "COLS"})
    space.add_line((6000, 0), (6000, 4000), dxfattribs={"layer": "COLS"})
    space.add_lwpolyline([(0, 4000), (3000, 4000), (6000, 4000)],
                         dxfattribs={"layer": "BEAM"})
    space.add_text("Elevation A", dxfattribs={"layer": "NOTES"})
    drawing.saveas(path)
    return Path(path)


def write_photo(path, size=(400, 200), exif=True):
    """A JPEG, or what the name says, with a red left half, and with EXIF saying where it was
    taken."""
    from PIL import Image

    image = Image.new("RGB", size, "white")
    image.paste((255, 0, 0), (0, 0, size[0] // 2, size[1]))
    options = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "A camera"
        data.get_ifd(0x8825)[1] = "N"  # GPS
        options["exif"] = data.tobytes()
    image.save(path, **options)
    return Path(path)
