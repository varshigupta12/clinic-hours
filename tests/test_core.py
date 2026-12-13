from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest
from hypothesis import given
from hypothesis import strategies as strategies
from PIL import Image
from pypdf import PdfReader

from clinic_hours import db, exports, files, invoicing, voice
from clinic_hours.domain import Record, monthly, totals

day = date(2024, 2, 29)


def shift(minutes=450, rate="60", party=1, when=day):
    return Record(kind="shift", day=when, minutes=minutes, rate=Decimal(rate), party=party)


@given(strategies.integers(1, 1440), strategies.integers(100, 500000))
def test_money(minutes, pennies):
    r = shift(minutes, Decimal(pennies) / 100)
    assert r.amount * 100 == (minutes * pennies + 30) // 60


def test_year_end():
    pay = Record(
        kind="pay",
        party=2,
        day=date(2024, 1, 1),
        amount=40000,
        minutes=72000,
        start=date(2023, 2, 1),
        end=date(2023, 12, 31),
    )
    annual = Record(kind="annual", party=2, day=date(2024, 12, 31), amount=42000)
    expense = Record(kind="expense", day=day, vendor="City", amount=100, category="Other", percent=75)
    data = [
        shift(),
        pay,
        annual,
        expense,
        expense.model_copy(update={"review": True}),
        shift(when=date(2025, 1, 1)),
    ]
    t = totals(data, 2024)
    assert t["employee"] == 42000 and t["gross"] == 42450 and t["combined"] == 42375
    assert t["employee_minutes"] == 72000 and t["pending"] == 75
    assert monthly(data, 2024)[0]["Employee pay"] == 40000
    assert totals(data, 2025)["gross"] == 450


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINIC_DATA", str(tmp_path))
    monkeypatch.delenv("CLINIC_BUCKET", raising=False)
    with db.connect("sqlite://").begin() as c:
        db.save_settings(c, {"name": "Example Professional", "registration": "1234"})
        for name in ("Maple", "Lake"):
            db.save_party(c, "clinic", name, 60, {"address": "1 Main St", "tax": "13"})
        yield c


def test_revision_and_payment(conn):
    uid = db.change(conn, shift())
    db.change(conn, shift(60, "65"))
    db.change(conn, shift(party=2))
    assert invoicing.sync(conn, day) == 0
    assert invoicing.sync(conn, date(2024, 3, 1)) == 2
    assert invoicing.sync(conn) == 0
    before = invoicing.history(conn)[-1]
    assert before["snapshot"]["total"] == "581.95"
    invoicing.finalize(conn, before)
    frozen = invoicing.history(conn)[-1]
    pdf = files.fetch(frozen["file"])
    assert "581.95" in PdfReader(BytesIO(pdf)).pages[0].extract_text()
    invoicing.payment(conn, frozen, date.today())
    db.change(conn, shift(300), uid, 1)
    assert invoicing.sync(conn) == 1
    assert invoicing.sync(conn) == 0
    new, _, old = invoicing.history(conn)
    assert new["revision"] == 2 and old["status"] == "Paid" and files.fetch(old["file"]) == pdf
    with pytest.raises(ValueError):
        db.change(conn, None, uid, 1)


def test_delete_all_issued(conn):
    uid = db.change(conn, shift())
    invoicing.sync(conn)
    invoicing.finalize(conn, invoicing.history(conn)[0])
    db.change(conn, None, uid, 1)
    invoicing.sync(conn)
    correction = invoicing.history(conn)[0]
    assert Decimal(correction["snapshot"]["total"]) == 0
    invoicing.finalize(conn, correction)


def test_receipt_bundle(conn):
    img = BytesIO()
    Image.new("RGB", (5, 5)).save(img, "PNG")
    key = files.receipt(img.getvalue())
    r = Record(kind="expense", day=day, vendor="=Evil", amount=40, category="Other", receipt=key)
    assert "'=Evil" in exports.csv_data([r], {}).decode()
    archive = ZipFile(BytesIO(exports.bundle([r], {}, 2024)))
    assert archive.read("receipts/" + key) == img.getvalue()
    with pytest.raises(ValueError):
        files.receipt(b"bogus")
    with pytest.raises(ValueError):
        files.fetch("../.env")


def test_voice_fields():
    names = ["Maple Clinic", "Lakeview Clinic"]
    assert voice.extract(
        "I worked seven and a half hours at Maple Clinic yesterday at sixty dollars an hour",
        "shift",
        names,
        date(2024, 3, 1),
    ) == [dict(day=day, rate=60, name="Maple Clinic", hours=7, mins=30)]
    assert voice.time_worked("9 am to 5 pm with a 30-minute unpaid lunch") == 450
    rows = voice.extract("4 hours at Maple and 3 hours at Lakeview today", "shift", names, day)
    assert [r["name"] for r in rows] == names
    assert voice.extract("I spent $45 on supplies yesterday", "expense", [], day)[0]["amount"] == 45
    assert (
        voice.extract(
            "I received $2,800 for 80 hours from City Hospital", "pay", ["City Hospital"], day
        )[0]["amount"]
        == 2800
    )
