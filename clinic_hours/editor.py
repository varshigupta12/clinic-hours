"""One confirmation path for typed entries, speech suggestions and corrections."""

from datetime import date, timedelta
from decimal import Decimal

import streamlit as st
from pydantic import ValidationError

from . import db, files, voice
from .domain import Record, duration, money, sum_money, today
from .ui import card, new_generation, party_form, rerun, ss

CATEGORIES = [
    "Supplies",
    "Professional fees",
    "Insurance",
    "Education",
    "Equipment",
    "Travel & parking",
    "Accounting",
    "Phone & internet",
    "Other",
]
TITLE = {"shift": "shift", "annual": "year-end total", "pay": "pay", "expense": "expense"}


def dictate(kind, prefix, names):
    label = {
        "shift": "Add hours",
        "expense": "Describe expense",
        "pay": "Add pay",
        "annual": "Add annual pay",
    }[kind]
    with st.popover(label, type="primary", icon=":material/mic:", width="stretch"):
        st.caption(
            "Record up to 60 seconds in English. Audio is processed on the app server. Leave out patient details."
        )
        audio = st.audio_input("Record details", key=prefix + "audio" + str(ss.get("recording", 0)))
        transcript = st.text_input("Or type a sentence", key=prefix + "sentence")
        if st.button(
            "Fill in details",
            key=prefix + "dictate" + str(ss.get("recording", 0)),
            type="primary",
            disabled=not (audio or transcript),
        ):
            try:
                with st.spinner("Reading your entry…"):
                    text = transcript or voice.transcribe(audio.getvalue() if audio else b"")
                    drafts = voice.extract(text, kind, names, today())
                ss["queue" + prefix] = drafts
                ss["heard" + prefix] = text
                ss["apply" + prefix] = True
                ss.recording = ss.get("recording", 0) + 1
                st.rerun()
            except Exception:
                st.error(
                    "Could not read the recording. Try a shorter sentence, check the voice model or enter the details below."
                )


def apply_draft(prefix, parties, kind):
    queue = ss.get("queue" + prefix, [])
    if queue:
        st.caption("Heard · " + ss["heard" + prefix])
        st.info(f"Check all fields before saving. {len(queue)} to review.")
        if st.button("Discard voice suggestions", key=prefix + "discard"):
            new_generation()
            st.rerun()
    if not queue or not ss.pop("apply" + prefix, False):
        return
    fields = dict(queue[0])
    if name := fields.pop("name", ""):
        pid = next((i for i, p in parties.items() if p["name"].casefold() == name.casefold()), None)
        if not pid:
            ss[prefix + "suggest"] = name
        fields["party"] = pid or -1
        if kind == "shift" and pid and "rate" not in fields:
            fields["rate"] = float(parties[pid]["rate"])
    for key, val in fields.items():
        if key == "day" and not date(1900, 1, 1) <= val <= today():
            st.warning("Please check the work date.")
            continue
        if key == "year" and not 1900 <= val <= today().year:
            continue
        if key == "hours" and not 0 <= val <= 8784:
            continue
        ss[prefix + key] = val


def workplace(engine, kind, prefix, parties, initial):
    label = kind.title()
    key = prefix + "party"

    def assign_rate():
        if kind == "clinic" and ss[key] in parties:
            ss[prefix + "rate"] = float(parties[ss[key]]["rate"])

    if pid := ss.pop(prefix + "new", None):
        ss[key] = pid
        assign_rate()
    options = [None, -1, *parties.keys()]

    def display(i):
        if i == -1:
            return "+ Add new " + kind
        if not i:
            return "Select " + kind
        return parties[i]["name"]

    selected = st.selectbox(
        label,
        options,
        index=options.index(initial) if initial in options else 0,
        format_func=display,
        key=key,
        on_change=assign_rate,
    )
    if selected == -1:
        with st.container(border=True):
            st.markdown("**Add new " + kind + "**")
            if pid := party_form(
                engine,
                kind,
                suggested=ss.get(prefix + "suggest", ""),
                suggested_rate=ss.get(prefix + "rate", 0.0),
            ):
                ss[prefix + "new"] = pid
                rerun(label + " saved")
            st.button("Cancel", key=prefix + "cancelnew", on_click=lambda: ss.update({key: None}))
    return selected if selected in parties else None


def editor(engine, parties, existing, kind, uid=None, copy=None, frequency="Biweekly"):
    original, version = existing.get(uid, (None, None))
    source = original or copy
    prefix = f"{kind}_{uid}_{ss.get('generation', 0)}_"

    def key(s):
        return prefix + s

    group = "clinic" if kind == "shift" else "employer"
    choices = {
        i: p
        for i, p in parties.items()
        if p["kind"] == group and (p["active"] or (source and i == source.party))
    }
    dictate(kind, prefix, [p["name"] for p in choices.values()] if kind != "expense" else [])
    apply_draft(prefix, choices, kind)
    values = {"kind": kind}
    selected = None
    upload = None
    if kind == "annual":
        year = st.number_input(
            "Calendar year",
            1900,
            today().year,
            original.day.year if original else today().year,
            key=key("year"),
        )
        day = date(year, 12, 31)
    else:
        day = st.date_input(
            "Pay date" if kind == "pay" else "Date",
            original.day if original else today(),
            min_value=date(1900, 1, 1),
            max_value=today(),
            key=key("day"),
        )
    values["day"] = day
    if kind != "expense":
        selected = workplace(engine, group, prefix, choices, source.party if source else None)
        values["party"] = selected
        if kind == "pay":
            if original:
                frequency = st.radio(
                    "Frequency",
                    ["Biweekly", "Monthly"],
                    index=int(original.frequency == "Monthly"),
                    horizontal=True,
                    key=key("freq"),
                )
            left, right = st.columns(2)
            default = day - timedelta(days=13) if frequency == "Biweekly" else day.replace(day=1)
            values.update(
                frequency=frequency,
                start=left.date_input(
                    "Period start",
                    original.start if original else default,
                    key=key("start") + frequency,
                ),
                end=right.date_input(
                    "Period end", original.end if original else day, key=key("end") + frequency
                ),
            )
        if kind != "shift":
            st.caption("Hours are optional. Leave at zero if unknown.")
        with st.container(key="duration"):
            left, right = st.columns(2)
        h, m = divmod(source.minutes if source else 0, 60)
        values["minutes"] = left.number_input(
            "Hours", 0, 8784, h, key=key("hours")
        ) * 60 + right.number_input("Minutes", 0, 59, m, step=1, key=key("mins"))
        if kind == "shift":
            values["rate"] = Decimal(
                str(
                    st.number_input(
                        "Hourly rate (CAD)",
                        min_value=0.0,
                        value=float(source.rate) if source and key("rate") not in ss else "min",
                        step=1.0,
                        key=key("rate"),
                    )
                )
            )
    else:
        values["vendor"] = st.text_input("Vendor", source.vendor if source else "", key=key("vendor"))
        values["category"] = st.selectbox(
            "Category",
            CATEGORIES,
            index=CATEGORIES.index(source.category) if source else 0,
            key=key("category"),
        )
        values["percent"] = st.slider(
            "Business use (%)", 0, 100, source.percent if source else 100, key=key("percent")
        )
        values["review"] = st.checkbox(
            "Needs accountant review", value=source.review if source else False, key=key("review")
        )
        values["receipt"] = original.receipt if original else ""
        if values["receipt"]:
            st.caption("Receipt attached. Upload a new photo to replace it.")
        upload = st.file_uploader(
            "Receipt photo · optional", type=["jpg", "jpeg", "png", "heic", "heif"], key=key("receipt")
        )
    if kind != "shift":
        label = {
            "annual": "Employment income (T4 box 14)",
            "pay": "Gross pay (CAD)",
            "expense": "Amount (CAD)",
        }[kind]
        values["amount"] = Decimal(
            str(
                st.number_input(
                    label,
                    min_value=0.0,
                    value=float(source.amount) if source else 0.0,
                    step=1.0,
                    key=key("amount"),
                )
            )
        )
    if kind == "expense":
        values["notes"] = st.text_input(
            "Notes (optional)", source.notes if source else "", max_chars=500, key=key("notes")
        )
    try:
        rec = Record.model_validate(values)
    except ValidationError as exc:
        st.caption(exc.errors()[0]["msg"].removeprefix("Value error, "))
        st.button("Save " + TITLE[kind], disabled=True, width="stretch", key=key("disabled"))
        return
    who = parties[selected]["name"] if selected else rec.vendor
    detail = f"{who} · {day:%b %d, %Y}"
    if kind == "shift":
        detail += f" · {duration(rec.minutes)} × {money(rec.rate)}/h"
    if kind == "annual":
        logged = sum_money(
            r
            for r, _ in existing.values()
            if r.kind == "pay" and r.party == selected and r.day.year == day.year
        )
        detail = (
            f"{who} · {day.year} · Pay logged {money(logged)} · Difference {money(rec.amount - logged)}"
        )
        st.caption(
            "The confirmed T4 amount replaces this employer’s detailed pay in annual totals. Pay history stays available."
        )
    if kind == "expense":
        detail += f" · {rec.percent}% business use"
    if kind in ("annual", "pay"):
        detail += " · " + duration(rec.minutes)
    card("Check your entry" if kind != "expense" else "Business portion", detail, money(rec.business))
    dup = db.duplicate(existing, rec, uid)
    if dup and kind == "annual":
        st.warning("An annual total already exists. Edit it in Hours History.")
        return
    if dup and not st.checkbox("Similar entry found. Save another anyway?", key=key("duplicate")):
        return
    if original and kind == "shift":
        st.caption("Changes to invoiced hours will create a correction draft.")
    if st.button(
        "Save changes" if original else "Save " + TITLE[kind],
        type="primary",
        width="stretch",
        key="save_" + kind + str(ss.get("generation", 0)),
    ):
        try:
            if upload:
                rec.receipt = files.receipt(upload.getvalue())
            with engine.begin() as conn:
                saved = db.change(conn, rec, uid, version)
            if not original and kind != "expense":
                ss.last = (saved, 1)
        except ValueError as exc:
            st.error(str(exc))
            return
        queue = ss.get("queue" + prefix, [])
        if len(queue) > 1 and not original:
            ss["queue" + prefix] = queue[1:]
            ss["apply" + prefix] = True

        else:
            new_generation()
            ss.pop("editing", None)
            ss.pop("copy", None)
        rerun("Changes saved" if original else TITLE[kind].capitalize() + " saved")
