"""Tables from CSV, TSV and Excel files, as sheets of rows of cells.

A cell is a float, a text or None for a blank; a date is its ISO text, and true and false are
"TRUE" and "FALSE". Rows and columns keep their places, so a row's number is the one a
spreadsheet shows. Excel formulas are read as the values the file holds for them, not as
formulas. openpyxl reads Excel files, and is imported when one is read.
"""

from __future__ import annotations

import codecs
import csv
import io
import math
import re
import warnings
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from .files import ReadError, check_size, missing_library

__all__ = ["SHEET_SUFFIXES", "Sheet", "read_sheets"]

SHEET_SUFFIXES = (".csv", ".tsv", ".xlsx", ".xlsm")
#: The most rows and columns a sheet may have.
MOST_ROWS, MOST_COLUMNS = 100_000, 500

_NUMBER = re.compile(r"[+-]?(?!0\d)(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_COMMA_NUMBER = re.compile(r"[+-]?(?!0\d)\d+,\d+([eE][+-]?\d+)?")
#: A number with dots between its thousands, as 1.000 or 12.500,75 in a file with decimal
#: commas.
_GROUPED_NUMBER = re.compile(r"[+-]?[1-9]\d{0,2}(\.\d{3})+(,\d+)?")


@dataclass
class Sheet:
    name: str
    rows: list  # of lists of cells, the first being the file's row 1


def read_sheets(path):
    """The sheets of the table file at ``path``; a CSV file is one sheet, named after it."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".xls":
        raise ReadError("Flexus doesn't read the old .xls format: save it as .xlsx or .csv.")
    if suffix not in SHEET_SUFFIXES:
        raise ReadError(f"{path.name} isn't a CSV or Excel file.")
    check_size(path)
    if suffix in (".xlsx", ".xlsm"):
        return _excel(path)
    return [Sheet(path.stem, _delimited(path, suffix))]


def _trimmed(rows, name):
    """``rows`` without the blank cells at each row's end and the blank rows at the end."""
    kept, blank = [], 0
    for row in rows:
        row = list(row)
        while row and row[-1] is None:
            row.pop()
        if not row:
            blank += 1
            continue
        if len(row) > MOST_COLUMNS or len(kept) + blank >= MOST_ROWS:
            raise ReadError(f"{name} has more than {MOST_ROWS} rows or {MOST_COLUMNS} columns, "
                            "which is too many to read.")
        kept += [[] for _ in range(blank)]
        kept.append(row)
        blank = 0
    return kept


def _text(path):
    raw = path.read_bytes()
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _delimiter(text):
    """The one of tab, semicolon and comma that most of the first lines have. Semicolons come
    before commas, which a file with semicolons uses for decimals."""
    lines = [line for line in text[:20_000].splitlines() if line.strip()][:20]
    for delimiter in ("\t", ";", ","):
        if 2 * sum(delimiter in line for line in lines) > len(lines):
            return delimiter
    return next((d for d in ("\t", ";", ",") if any(d in line for line in lines)), ",")


def _delimited(path, suffix):
    text = _text(path)
    delimiter = "\t" if suffix == ".tsv" else _delimiter(text)
    try:
        raw = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error as exc:
        raise ReadError(f"{path.name} couldn't be read as a table ({exc}).") from None
    # A file with semicolons may write decimals with commas. Once one of its numbers does, a
    # dot in another groups thousands, as it does where decimal commas are written: 1.000 is a
    # thousand there, not one.
    commas = delimiter == ";" and any(
        _COMMA_NUMBER.fullmatch(v.strip()) or ("," in v and _GROUPED_NUMBER.fullmatch(v.strip()))
        for row in raw for v in row)

    def cell(value):
        value = value.strip()
        if not value:
            return None
        number = value
        if commas and _GROUPED_NUMBER.fullmatch(value):
            number = value.replace(".", "").replace(",", ".")
        elif commas and _COMMA_NUMBER.fullmatch(value):
            number = value.replace(",", ".")
        if _NUMBER.fullmatch(number) and math.isfinite(float(number)):
            return float(number)
        return value

    return _trimmed(([cell(v) for v in row] for row in raw), path.name)


def _excel_cell(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else str(value)
    if isinstance(value, datetime):
        return (value.date() if value.time() == time() else value).isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value).strip() or None


def _excel(path):
    try:
        import openpyxl
    except ImportError:
        raise missing_library("Excel files", "openpyxl") from None
    try:
        # openpyxl's warnings can quote a cell, and nothing from a file is logged.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
            try:
                sheets = []
                for sheet in book.worksheets:
                    sheet.reset_dimensions()  # some programs write them wrong
                    rows = ([_excel_cell(v) for v in row]
                            for row in sheet.iter_rows(values_only=True))
                    sheets.append(Sheet(sheet.title, _trimmed(rows, path.name)))
                return sheets
            finally:
                book.close()
    except (ReadError, OSError):
        raise
    except Exception:  # a damaged file raises whatever its damage leads to
        raise ReadError(f"{path.name} couldn't be read as an Excel file. It may be damaged or "
                        "protected with a password.") from None
