"""Streamlit page composition. Calculations and persistence live outside these views."""

from collections import defaultdict
from decimal import Decimal

import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import select

from . import db, exports, files, invoicing
from .domain import duration, money, monthly, sum_money, today, totals
from .editor import TITLE, editor
from .schema import audit
from .ui import card, heading, new_generation, rerun, ss, year_picker


def home(engine, parties, entries):
    now = today()
    heading("Home", f"{now:%A, %B %d, %Y}   ·   Ontario, Canada")
    if ss.get("last") and ss.last[0] in entries and entries[ss.last[0]][1] == ss.last[1]:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.success("Entry saved.")
            if st.button("Undo"):
                with engine.begin() as conn:
                    db.change(conn, None, *ss.last)
                del ss.last
                rerun("Entry undone")
    left, right = st.columns([1.36, 1], gap="large")
    work = [r for r, _ in entries.values() if r.kind == "shift"]
    with left, st.container(border=True):
        mode = st.segmented_control(
            "Entry type",
            ["Clinic shift", "Employee pay"],
            default="Clinic shift",
            selection_mode="single",
            required=True,
            label_visibility="collapsed",
            width="stretch",
        )
        if mode == "Clinic shift":
            if (
                work
                and parties[work[0].party]["active"]
                and st.button("Repeat last shift", icon=":material/replay:", width="stretch")
            ):
                ss.copy = work[0]
                new_generation()
                st.rerun()
            editor(engine, parties, entries, "shift", copy=ss.get("copy"))
        else:
            f = st.radio("Pay frequency", ["Biweekly", "Monthly", "Year-end total"], horizontal=True)
            editor(engine, parties, entries, "annual" if f == "Year-end total" else "pay", frequency=f)
    with right:
        current = [r for r in work if r.day.year == now.year and r.day.month == now.month]
        card(
            f"{now:%B} clinic earnings",
            f"{duration(sum(r.minutes for r in current))} worked · {len(current)} shifts",
            money(sum_money(current)),
        )
        with st.container(border=True):
            st.subheader("Recent shifts")
            if not work:
                st.caption(
                    "Your last three clinic shifts will appear here. Choose + Add new clinic to get started."
                )
            for r in work[:3]:
                st.text(parties[r.party]["name"])
                st.caption(f"{r.day:%b %d} · {duration(r.minutes)} · {money(r.amount)}")
            st.page_link(
                ss.pages["Hours History"],
                label="View hours and invoices",
                icon=":material/arrow_forward:",
            )
        with engine.connect() as conn:
            draft_count = sum(i["status"] == "Draft" for i in invoicing.history(conn))
        if draft_count:
            st.info(f"{draft_count} invoice draft(s) ready in Hours History.")
        st.page_link(ss.pages["Expenses"], label="Record an expense", icon=":material/add_circle:")


def list_entries(engine, parties, entries, filtered, section):
    if not filtered:
        st.info("No entries match this view.")
        return
    ids = list(filtered)
    pages = (len(ids) + 9) // 10
    start = 0
    if pages > 1:
        start = 10 * (st.number_input("Page", 1, pages, 1) - 1)
    for uid in ids[start : start + 10]:
        r, version = entries[uid]
        name = parties[r.party]["name"] if r.party else r.vendor
        with st.container(border=True):
            left, right = st.columns([3, 1])
            left.text(name)
            desc = r.category if r.kind == "expense" else duration(r.minutes)
            if r.kind == "shift":
                desc += " at " + money(r.rate) + "/h"
            left.caption(f"{r.day:%d %b %Y} · {TITLE[r.kind].title()} · {desc}")
            right.markdown(f"**{money(r.amount)}**")
            if r.kind == "expense":
                left.caption(
                    f"Business portion {money(r.business)}"
                    + (" · Needs review" if r.review else "")
                    + ("" if r.receipt else " · Missing receipt")
                )
                if r.receipt:
                    st.download_button(
                        "View receipt",
                        lambda k=r.receipt: files.fetch(k),
                        file_name=r.receipt,
                        key="photo" + uid,
                    )
            with st.container(horizontal=True):
                if st.button("Edit", key="edit" + uid, icon=":material/edit:"):
                    new_generation()
                    ss.editing = uid
                    ss.edit_version = version
                    st.rerun()
                with st.popover("Remove"):
                    st.warning("Remove this entry? Invoiced changes will require review.")
                    if st.button("Confirm removal", key="delete" + uid):
                        with engine.begin() as conn:
                            db.change(conn, None, uid, version)
                        rerun("Entry removed")
                if (
                    r.kind == "shift"
                    and parties[r.party]["active"]
                    and st.button("Repeat", key="repeat" + uid)
                ):
                    ss.copy = r
                    ss.pop("editing", None)
                    new_generation()
                    st.switch_page(ss.pages["Home"])
    st.caption(f"Showing {start + 1}–{min(start + 10, len(ids))} of {len(ids)}")


def edit_active(engine, parties, entries):
    uid = ss.get("editing")
    if uid not in entries:
        return False
    st.subheader("Edit " + TITLE[entries[uid][0].kind])
    if st.button("Cancel changes"):
        ss.pop("editing")
        new_generation()
        st.rerun()
    if entries[uid][1] != ss.edit_version:
        st.warning("This record changed on another device. Cancel and reopen it before editing.")
        return True
    editor(engine, parties, entries, entries[uid][0].kind, uid=uid)
    return True


def history(engine, parties, entries):
    heading("Hours History", "Check your hours, correct a record or review your clinic invoices.")
    if edit_active(engine, parties, entries):
        return
    view = st.segmented_control(
        "View",
        ["Entries", "Invoices", "Change log"],
        default="Entries",
        required=True,
        label_visibility="collapsed",
    )
    if view == "Invoices":
        show_invoices(engine)
        return
    if view == "Change log":
        with engine.connect() as conn:
            changes = list(conn.execute(select(audit).order_by(audit.c.id.desc())).mappings())
        if not changes:
            st.caption("No changes yet.")
        for row in changes:
            with st.expander(f"{row.action} · {(row.after or row.before)['kind']} · {row.timestamp}"):
                st.json({"Before": row.before, "After": row.after})
        return
    data = {k: r for k, (r, _) in entries.items() if r.kind != "expense"}
    a, b, c = st.columns(3)
    period = a.selectbox(
        "Period",
        ["All dates", *sorted({str(r.day)[:7] for r in data.values()}, reverse=True), "Custom dates"],
    )
    who = b.selectbox(
        "Workplace",
        [None, *parties],
        format_func=lambda p: parties[p]["name"] if p else "All workplaces",
    )
    kind = c.selectbox(
        "Type",
        ["All entries", "shift", "pay", "annual"],
        format_func=lambda k: str(TITLE.get(k, k)).title(),
    )
    if period == "Custom dates":
        dates = st.date_input("Date range", (today().replace(day=1), today()))
        if len(dates) != 2:
            return
        data = {k: r for k, r in data.items() if dates[0] <= r.day <= dates[1]}
    elif period != "All dates":
        data = {k: r for k, r in data.items() if str(r.day).startswith(period)}
    data = {
        k: r
        for k, r in data.items()
        if (not who or who == r.party) and (kind == "All entries" or r.kind == kind)
    }
    work = [r for r in data.values() if r.kind == "shift"]
    if work:
        with st.expander("Hours by clinic"):
            st.table(
                [
                    {
                        "Clinic": parties[pid]["name"],
                        "Time": duration(sum(r.minutes for r in work if r.party == pid)),
                        "Earned": money(sum_money(r for r in work if r.party == pid)),
                    }
                    for pid in sorted({r.party for r in work})
                ]
            )
        card("Clinic earnings", duration(sum(r.minutes for r in work)), money(sum_money(work)))
    if data:
        records = list(data.values())
        with st.container(horizontal=True):
            st.download_button("CSV", exports.csv_data(records, parties), "entries.csv")
            st.download_button("Excel", exports.workbook(records, parties), "entries.xlsx")
    list_entries(engine, parties, entries, data, "history")


def show_invoices(engine):
    with engine.begin() as conn:
        invoicing.sync(conn)
        items = invoicing.history(conn)
    if not items:
        st.info("After your first month closes, one draft will appear here for each clinic.")
        return
    idx = st.selectbox(
        "Invoice",
        range(len(items)),
        format_func=lambda i: (
            f"{items[i]['month']} · {items[i]['snapshot']['name']} · {items[i]['status']} · R{items[i]['revision']}"
        ),
    )
    inv = items[idx]
    snap = inv["snapshot"]
    code = invoicing.number(inv)
    prev = next(
        (
            i
            for i in items
            if i["party"] == inv["party"]
            and i["month"] == inv["month"]
            and i["revision"] == inv["revision"] - 1
        ),
        None,
    )
    newer = any(
        i["party"] == inv["party"]
        and i["month"] == inv["month"]
        and i["revision"] > inv["revision"]
        and i["status"] != "Draft"
        for i in items
    )
    st.subheader(code)
    st.text(snap["name"])
    if prev:
        st.warning(
            f"Correction for {invoicing.number(prev)} ({prev['status']}). Review previous payments before issuing the replacement."
        )
    if newer:
        st.info("A newer revision replaces this document.")
    st.table(
        [
            {
                "Date": r["date"],
                "Hours": duration(r["minutes"]),
                "Rate": money(Decimal(r["rate"])),
                "Amount": money(Decimal(r["amount"])),
            }
            for r in snap["lines"]
        ]
    )
    card(
        "Total CAD",
        f"Subtotal {money(Decimal(snap['subtotal']))} · GST/HST {money(Decimal(snap['tax']))}",
        money(Decimal(snap["total"])),
    )
    if inv["status"] == "Draft":
        st.caption(
            "Check the billing address, tax rate and payment terms in Settings before finalizing."
        )
        import hashlib
        import json

        digest = hashlib.sha256(json.dumps(inv, sort_keys=True, default=str).encode()).hexdigest()
        if st.button("Finalize invoice", type="primary", key="finalize" + digest):
            try:
                with engine.begin() as conn:
                    invoicing.finalize(conn, inv)
                rerun("PDF ready")
            except ValueError as exc:
                st.warning(str(exc))
    else:
        st.download_button(
            "Download invoice PDF",
            files.fetch(inv["file"]),
            code + ".pdf",
            "application/pdf",
            type="primary",
        )
        if newer:
            return
        paid = inv["paid"]
        if paid:
            st.success(f"Paid on {paid}")
        else:
            day = st.date_input("Payment date", today(), max_value=today())
        if st.button("Undo payment" if paid else "Mark as paid"):
            with engine.begin() as conn:
                invoicing.payment(conn, inv, None if paid else day)
            rerun("Payment status updated")


def summary_downloads(rows, parties, year):
    with st.container(horizontal=True):
        st.download_button(
            "Export summary",
            exports.workbook(rows, parties, year),
            f"{year}-summary.xlsx",
            icon=":material/download:",
        )
        st.download_button(
            "Include receipts",
            lambda: exports.bundle(rows, parties, year),
            file_name=f"{year}-records.zip",
            icon=":material/folder_zip:",
        )


def taxes(parties, records):
    heading("Taxes", "Calendar-year totals in CAD. Use these records for tax preparation.")
    year = year_picker(records)
    data = [r for r in records if r.day.year == year]
    t = totals(data, year)
    a, b = st.columns(2)
    with a:
        card("Self-employed", duration(int(t["clinic_minutes"])) + " worked", money(t["clinic"]))
    with b:
        card(
            "Employee",
            duration(int(t["employee_minutes"])) + " recorded",
            money(t["employee"]),
            "plain",
        )
    st.subheader(f"January 1 – December 31, {year}")
    st.table(
        [
            {"Summary": label, "CAD": money(t[key])}
            for label, key in [
                ("Combined gross income", "gross"),
                ("Business expenses", "cost"),
                ("Net self-employment", "net"),
                ("Combined after expenses", "combined"),
                ("Pending expense review", "pending"),
            ]
        ]
    )
    st.caption(
        "Clinic earnings use work dates. Employee pay uses pay dates. Confirmed T4 totals replace the same employer’s pay for that year. The summary excludes sales tax collected and does not calculate tax payable."
    )
    for r in data:
        if r.kind == "annual":
            logged = sum_money(p for p in data if p.kind == "pay" and p.party == r.party)
            st.text(
                f"{parties[r.party]['name']} · T4 {money(r.amount)} · Pay recorded {money(logged)} · Difference {money(r.amount - logged)}"
            )
    summary_downloads(data, parties, year)


def expenses(engine, parties, entries):
    heading("Expenses", "Track purchases, attach receipts and check your annual business costs.")
    if edit_active(engine, parties, entries):
        return
    year = year_picker([r for r, _ in entries.values()])
    rows = {k: r for k, (r, _) in entries.items() if r.kind == "expense" and r.day.year == year}
    t = totals(list(rows.values()), year)
    card(
        f"{year} business expenses",
        f"{money(t['pending'])} pending review · {sum(not r.receipt for r in rows.values())} missing receipts",
        money(t["cost"]),
    )
    view = st.segmented_control(
        "Expenses",
        ["Add expense", "History & receipts"],
        default="Add expense",
        required=True,
        label_visibility="collapsed",
    )
    if view == "Add expense":
        editor(engine, parties, entries, "expense")
    else:
        if rows:
            summary_downloads(list(rows.values()), parties, year)
            cats = defaultdict(Decimal)
            for r in rows.values():
                if not r.review:
                    cats[r.category] += r.business
            st.table([{"Category": k, "Business use": money(v)} for k, v in cats.items()])
        list_entries(engine, parties, entries, rows, "expenses")


def insights(engine, parties, records):
    heading("Insights", "See what drives your earnings and where your time goes.")
    year = year_picker(records)
    rows = [r for r in records if r.day.year == year]
    if not rows:
        st.info("Add a shift, pay or expense to see your first chart.")
        return
    t = totals(rows, year)
    points = monthly(rows, year)
    a, b, c = st.columns(3)
    with a:
        card("Clinic earnings", "Before expenses", money(t["clinic"]))
    with b:
        card(
            "Average hourly rate",
            "Weighted by hours",
            money(t["clinic"] * 60 / t["clinic_minutes"]) if t["clinic_minutes"] else "—",
            "plain",
        )
    with c:
        card("Net clinic income", "After business expenses", money(t["net"]), "plain")
    st.subheader("Monthly income and expenses")
    fig = go.Figure()
    for k, color in [
        ("Clinic income", "#006659"),
        ("Expenses", "#e39b28"),
        ("Employee pay", "#7186bd"),
    ]:
        fig.add_bar(
            name=k, x=[r["Month"] for r in points], y=[float(r[k]) for r in points], marker_color=color
        )
    fig.update_layout(
        height=330, margin=dict(l=0, r=0, t=0, b=0), legend=dict(orientation="h"), yaxis_tickprefix="$"
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Employee bars use individual pay entries. Annual T4 adjustments are shown only in annual totals."
    )
    active = [r for r in points if r["Hours"] and (year != today().year or r != points[-1])]
    if len(active) > 1:
        high = max(active, key=lambda p: p["Clinic income"])
        low = min(active, key=lambda p: p["Clinic income"])
        st.write(
            f"Among completed months with shifts, **{high['Month']}** earned the most ({money(high['Clinic income'])}) and **{low['Month']}** the least ({money(low['Clinic income'])})."
        )
    by_clinic = defaultdict(list)
    for r in rows:
        if r.kind == "shift":
            by_clinic[parties[r.party]["name"]].append(r)
    if by_clinic:
        st.subheader("Work by clinic")
        stats = []
        for name, shifts in by_clinic.items():
            minutes = sum(r.minutes for r in shifts)
            total = sum_money(shifts)
            stats.append(
                {
                    "Clinic": name,
                    "Hours": duration(minutes),
                    "Earnings": money(total),
                    "Per hour": money(total * 60 / minutes),
                }
            )
        st.table(stats)
    with engine.connect() as conn:
        latest = {}
        for item in invoicing.history(conn):
            if item["month"].startswith(str(year)) and item["status"] != "Draft":
                latest.setdefault((item["party"], item["month"]), item)
    balance = sum(
        (Decimal(i["snapshot"]["total"]) for i in latest.values() if i["status"] == "Issued"),
        Decimal(0),
    )
    st.caption(f"Issued invoices awaiting payment · {money(balance)}")
    detail_charts(rows, records, year, points)


def detail_charts(rows, records, year, points):
    from itertools import accumulate

    mode = st.selectbox(
        "Explore trends",
        ["Cumulative income", "Hours by weekday", "Spending categories", "Year over year"],
    )
    chart = go.Figure()
    months = [p["Month"] for p in points]
    if mode == "Cumulative income":
        for label, color in [("Clinic income", "#006659"), ("Employee pay", "#7186bd")]:
            chart.add_scatter(
                name=label,
                x=months,
                y=list(accumulate(float(p[label]) for p in points)),
                line_color=color,
            )
        st.caption("Based on individual entries, excluding year-end replacements.")
    elif mode == "Hours by weekday":
        weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        shifts = [r for r in rows if r.kind == "shift"]
        matrix = [
            [
                sum(r.minutes for r in shifts if r.day.month == m and r.day.weekday() == d) / 60
                for d in range(7)
            ]
            for m in range(1, len(points) + 1)
        ]
        chart.add_heatmap(
            x=weekdays, y=months, z=matrix, colorscale=["#e6f6f0", "#006659"], colorbar_title="Hours"
        )
    elif mode == "Spending categories":
        costs = defaultdict(Decimal)
        for r in rows:
            if r.kind == "expense" and not r.review:
                costs[r.category] += r.business
        if not costs:
            st.caption("Record a business expense to see this breakdown.")
            return
        chart.add_bar(x=list(costs), y=[float(v) for v in costs.values()], marker_color="#006659")
    else:
        for y, color in [(year, "#006659"), (year - 1, "#7186bd")]:
            chart.add_bar(
                name=str(y),
                x=months,
                y=[float(p["Clinic income"]) for p in monthly(records, y)[: len(months)]],
                marker_color=color,
            )
        st.caption("Clinic earnings by work month. The current month is partial.")
    chart.update_layout(height=310, margin=dict(l=0, r=0, t=12, b=0), legend=dict(orientation="h"))
    st.plotly_chart(chart, width="stretch")
