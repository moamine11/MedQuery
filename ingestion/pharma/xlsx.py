"""Stream decoded XLSX cells alongside Excel's original serialized values."""

from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile
import posixpath
import xml.etree.ElementTree as ET

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def worksheet_parts(archive):
    book = ET.fromstring(archive.read("xl/workbook.xml"))
    links = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    paths = {link.attrib["Id"]: link.attrib["Target"] for link in links.findall(PKG_REL + "Relationship")
             if link.attrib.get("TargetMode") != "External"}
    for sheet in book.findall(f"{NS}sheets/{NS}sheet"):
        path = paths[sheet.attrib[REL + "id"]]
        path = posixpath.normpath(path.lstrip("/") if path.startswith("/") else f"xl/{path}")
        if ".." in PurePosixPath(path).parts or not path.startswith("xl/"):
            raise ValueError("Invalid worksheet part path")
        yield sheet.attrib["name"], path


def raw_rows(stream):
    for event, node in ET.iterparse(stream, events=("start", "end")):
        if event == "start" and node.tag == NS + "sheetData":
            sheet_data = node
        if event == "end" and node.tag == NS + "row":
            raw = {}
            for cell in node.findall(NS + "c"):
                formula = cell.find(NS + "f")
                raw[cell.attrib["r"]] = {
                    "xlsx_type": cell.get("t", "n"),
                    "serialized": cell.findtext(NS + "v"),
                    "formula": formula.text if formula is not None else None,
                    "formula_attributes": dict(formula.attrib) if formula is not None else None,
                }
            yield int(node.attrib["r"]), raw
            sheet_data.remove(node)


def decoded(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return {"days": value.days, "seconds": value.seconds, "microseconds": value.microseconds}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    # Array/data-table formulas have their source lexical data in the XML fields.
    return None


class Workbook:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        self.archive = ZipFile(BytesIO(self.payload))
        try:
            self.parts = dict(worksheet_parts(self.archive))
            self.book = load_workbook(BytesIO(self.payload), read_only=True, data_only=False,
                                      keep_links=False)
        except BaseException:
            self.archive.close()
            raise
        return self

    def __exit__(self, *exc):
        self.book.close()
        self.archive.close()

    def rows(self, name, mapped_columns=(), *, max_row=None):
        sheet = self.book[name]
        # Some publishers leave inaccurate worksheet dimension metadata.
        sheet.reset_dimensions()
        with self.archive.open(self.parts[name]) as stream:
            raw_iterator = raw_rows(stream)
            raw_no, raw = next(raw_iterator, (None, {}))
            for row_no, row in enumerate(sheet.iter_rows(max_row=max_row), 1):
                if row_no != raw_no:
                    continue
                cells = {}
                for col_no, cell in enumerate(row, 1):
                    address = f"{get_column_letter(col_no)}{row_no}"
                    if address in raw or cell.value is not None:
                        cells[address] = {"type": cell.data_type, "value": decoded(cell.value),
                                          "format": cell.number_format, **raw.get(address, {})}
                if any(cell["value"] is not None or cell.get("formula_attributes") is not None
                       for cell in cells.values()):
                    for col in mapped_columns:
                        cells.setdefault(f"{col}{row_no}", {"type": "blank", "value": None, "format": None})
                    yield row_no, cells
                raw_no, raw = next(raw_iterator, (None, {}))
