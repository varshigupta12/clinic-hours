"""Create one live draft per clinic/month and freeze each issued revision."""

from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import delete, insert, select, update

from . import db, files
from .domain import cents, duration, money, today
from .schema import invoices


def history(conn):
    return [
        dict(r)
        for r in conn.execute(
            select(invoices).order_by(invoices.c.month.desc(), invoices.c.id.desc())
        ).mappings()
    ]


def groups(conn):
    result = {}
    for uid, (r, _) in db.records(conn).items():
        if r.kind == "shift":
            key = (r.party, r.day.isoformat()[:7])
            result.setdefault(key, []).append(
                dict(id=uid, date=str(r.day), minutes=r.minutes, rate=str(r.rate), amount=str(r.amount))
            )
    for lines in result.values():
        lines.sort(key=lambda x: (x["date"], x["id"]))
    return result


def snapshot(lines, party, profile):
    subtotal = sum((Decimal(line["amount"]) for line in lines), Decimal(0))
    tax_rate = Decimal(party["details"].get("tax", "0"))
    tax = cents(subtotal * tax_rate / 100)
    return dict(
        lines=lines,
        name=party["name"],
        billing=party["details"],
        profile=profile,
        subtotal=str(subtotal),
        tax=str(tax),
        total=str(subtotal + tax),
    )


def sync(conn, as_of=None):
    """Catch up all closed months. Revisions are proposed only when work changes."""
    cutoff = str(as_of or today())[:7]
    by_clinic = groups(conn)
    clinics = db.all_parties(conn)
    owner = db.settings(conn)
    existing = {}
    for inv in history(conn):
        existing.setdefault((inv["party"], inv["month"]), []).append(inv)
    count = 0
    for key in sorted(set(existing) | set(by_clinic)):
        pid, month = key
        if month >= cutoff:
            continue
        lines = by_clinic.get(key, [])
        versions = existing.get(key, [])
        draft = next((v for v in versions if v["status"] == "Draft"), None)
        issued = next((v for v in versions if v["status"] != "Draft"), None)
        if lines == (issued["snapshot"]["lines"] if issued else []):
            if draft:
                conn.execute(
                    delete(invoices).where(invoices.c.id == draft["id"], invoices.c.status == "Draft")
                )
            continue
        snap = snapshot(lines, clinics[pid], owner)
        if draft:
            if draft["snapshot"] != snap:
                conn.execute(
                    update(invoices)
                    .where(invoices.c.id == draft["id"], invoices.c.status == "Draft")
                    .values(snapshot=snap)
                )
        else:
            conn.execute(
                insert(invoices).values(
                    party=pid, month=month, revision=len(versions) + 1, status="Draft", snapshot=snap
                )
            )
            count += 1
    return count


def number(inv):
    return f"CH-{inv['month'].replace('-', '')}-{inv['party']:03d}-R{inv['revision']}"


def finalize(conn, inv):
    sync(conn)
    current = (
        conn.execute(select(invoices).where(invoices.c.id == inv["id"]).with_for_update())
        .mappings()
        .first()
    )
    if not current or dict(current) != inv or current.status != "Draft":
        raise ValueError("Draft changed. Refresh and review it again.")
    snap = dict(current.snapshot)
    if not snap["profile"].get("name") or not snap["billing"].get("address"):
        raise ValueError("Add your name and the clinic billing address in Settings first.")
    if Decimal(snap["billing"].get("tax", 0)) and not snap["profile"].get("registration"):
        raise ValueError("Enter your GST/HST number in Settings first.")
    snap["issued"] = str(today())
    snap["due"] = str(today() + timedelta(days=int(snap["billing"].get("terms", 30))))
    key = files.store(pdf(number(inv), snap, inv["revision"]), "pdf")
    result = conn.execute(
        update(invoices)
        .where(invoices.c.id == inv["id"], invoices.c.status == "Draft")
        .values(status="Issued", snapshot=snap, file=key)
    )
    if result.rowcount != 1:
        raise ValueError("Invoice already finalized.")


def payment(conn, inv, day):
    if day and (day > today() or str(day) < inv["snapshot"]["issued"]):
        raise ValueError("Use a payment date between the issue date and today.")
    conn.execute(
        update(invoices)
        .where(invoices.c.id == inv["id"], invoices.c.status != "Draft")
        .values(paid=day, status="Paid" if day else "Issued")
    )


def pdf(code, snap, revision):
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, title=code, leftMargin=44, rightMargin=44, topMargin=48, bottomMargin=48
    )
    styles = getSampleStyleSheet()
    teal = colors.HexColor("#006659")
    styles["Heading1"].textColor = teal
    parts = []

    def line(value, style="BodyText"):
        if value:
            parts.append(Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style]))

    owner = snap["profile"]
    bill = snap["billing"]
    line("INVOICE   /   " + code, "Heading1")
    if revision > 1:
        line("Correction • Replaces revision " + str(revision - 1))
    line("Issued " + snap["issued"] + "     |     Due " + snap["due"] + "     |     CAD")
    line(owner["name"], "Heading2")
    line(owner.get("address"))
    line(owner.get("email"))
    if owner.get("registration"):
        line("GST/HST " + owner["registration"])
    line("Bill to   /   " + snap["name"], "Heading2")
    for k in ("contact", "address", "email"):
        line(bill.get(k))
    parts.append(Spacer(1, 20))
    data = [["Service date", "Hours", "Hourly rate", "Amount"]]
    data.extend(
        [r["date"], duration(r["minutes"]), money(Decimal(r["rate"])), money(Decimal(r["amount"]))]
        for r in snap["lines"]
    )
    data.extend(
        [
            ["", "", "Subtotal", money(Decimal(snap["subtotal"]))],
            ["", "", f"GST/HST {bill.get('tax', 0)}%", money(Decimal(snap["tax"]))],
            ["", "", "Total CAD", money(Decimal(snap["total"]))],
        ]
    )
    table = Table(data, colWidths=[130, 100, 126, 130], rowHeights=25, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), teal),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f0f7f5")]),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("NOSPLIT", (0, -3), (-1, -1)),
            ]
        )
    )
    parts.append(table)
    if owner.get("instructions"):
        line("Payment instructions", "Heading2")
        line(owner["instructions"])
    doc.build(parts)
    return buf.getvalue()


if __name__ == "__main__":
    with db.connect().begin() as conn:
        print(f"{sync(conn)} new draft(s)")
