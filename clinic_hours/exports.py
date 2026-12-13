"""Portable records, with spreadsheet formulas disabled in user-entered text."""

import csv
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook

from .domain import totals
from .files import fetch


def safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def rows(records, parties):
    yield [
        "Type",
        "Date",
        "Workplace or vendor",
        "Hours",
        "Rate CAD",
        "Gross CAD",
        "Business portion CAD",
        "Category",
        "Needs review",
        "Frequency",
        "Period start",
        "Period end",
        "Notes",
        "Receipt file",
    ]
    for r in records:
        yield [
            safe(x)
            for x in (
                r.kind,
                str(r.day),
                parties[r.party]["name"] if r.party else r.vendor,
                round(r.minutes / 60, 4),
                r.rate,
                r.amount,
                r.business if r.kind == "expense" else "",
                r.category,
                r.review,
                r.frequency,
                r.start,
                r.end,
                r.notes,
                r.receipt,
            )
        ]


def csv_data(records, parties):
    stream = StringIO()
    csv.writer(stream).writerows(rows(records, parties))
    return stream.getvalue().encode("utf-8-sig")


def workbook(records, parties, year=None):
    stream = BytesIO()
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Entries"
    for row in rows(records, parties):
        sheet.append(row)
    sheet.freeze_panes = "A2"
    if year:
        tab = book.create_sheet("Summary", 0)
        tab.append([year, "CAD or minutes"])
        for k, v in totals(records, year).items():
            tab.append([k.replace("_", " ").title(), v])
        tab.append(["Annual pay replaces pay periods per employer. Do not sum raw records."])
        tab.column_dimensions["A"].width = 40
    book.save(stream)
    return stream.getvalue()


def bundle(records, parties, year):
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr(f"{year}-summary.xlsx", workbook(records, parties, year))
        for key in {r.receipt for r in records if r.receipt}:
            archive.writestr("receipts/" + key, fetch(key))
    return stream.getvalue()
