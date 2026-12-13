"""Shared Streamlit controls and state transitions."""

import html
from decimal import Decimal

import streamlit as st

from . import db
from .domain import today

ss = st.session_state


def rerun(message=""):
    ss.notice = message
    st.rerun()


def heading(title, subtitle):
    st.title(title)
    st.caption(subtitle)


def card(title, detail, amount, style=""):
    def e(x):
        return html.escape(str(x))

    st.html(
        f'<div class="summary {style}"><div class="eyebrow">{e(title)}</div><div class="big">{e(amount)}</div><div class="sub">{e(detail)}</div></div>'
    )


def year_picker(rows):
    year = today().year
    return st.selectbox(
        "Calendar year",
        sorted({r.day.year for r in rows} | set(range(year - 5, year + 1)), reverse=True),
        key="year_" + ss.page,
    )


def new_generation():
    for k in list(ss):
        if isinstance(k, str) and k.startswith(("queue", "heard", "apply")):
            ss.pop(k, None)
    ss.generation = ss.get("generation", 0) + 1


def party_form(engine, kind, p=None, suggested="", suggested_rate=0):
    p = p or {}
    d = p.get("details", {})
    label = "clinic" if kind == "clinic" else "employer"
    with st.form(f"party{kind}{p.get('id', '')}_{ss.get('generation', 0)}", border=False):
        name = st.text_input(label.title() + " name", p.get("name", suggested))
        rate = 0.0
        details = {}
        if kind == "clinic":
            rate = st.number_input(
                "Usual hourly rate (CAD)",
                min_value=0.0,
                value=float(p.get("rate", suggested_rate)),
                step=1.0,
            )
            with st.expander("Billing details · optional for now", expanded=bool(p)):
                details["address"] = st.text_area("Billing address", d.get("address", ""))
                details["email"] = st.text_input("Billing email", d.get("email", ""))
                details["contact"] = st.text_input("Contact person", d.get("contact", ""))
                details["terms"] = st.number_input("Payment due in days", 0, 365, d.get("terms", 30))
                details["tax"] = str(
                    st.number_input(
                        "GST/HST rate (%)",
                        0.0,
                        100.0,
                        float(d.get("tax", 0)),
                        step=0.5,
                        help="Set the rate applicable to your services before issuing invoices.",
                    )
                )
        active = st.checkbox("Active", p.get("active", True)) if p else True
        if st.form_submit_button(
            "Save changes" if p else "Save and select " + label, type="primary", width="stretch"
        ):
            try:
                with engine.begin() as conn:
                    pid = db.save_party(
                        conn, kind, name, Decimal(str(rate)), details, active, p.get("id")
                    )
                return pid
            except ValueError as exc:
                st.warning(str(exc))
    return None


def settings_page(engine, parties, owner):
    heading("Settings", "Manage your workplaces and the details shown on invoices.")
    tabs = st.tabs(["Business profile", "Clinics", "Employers"])
    with tabs[0], st.form("owner"):
        values = {}
        values["name"] = st.text_input("Your name or business name", owner.get("name", ""))
        values["address"] = st.text_area("Address", owner.get("address", ""))
        values["email"] = st.text_input("Contact email", owner.get("email", ""))
        values["registration"] = st.text_input(
            "GST/HST registration number (if applicable)", owner.get("registration", "")
        )
        values["instructions"] = st.text_area("Payment instructions", owner.get("instructions", ""))
        if st.form_submit_button("Save profile", type="primary"):
            with engine.begin() as conn:
                db.save_settings(conn, values)
            rerun("Business profile saved")
    for kind, tab in zip(("clinic", "employer"), tabs[1:], strict=True):
        with tab:
            st.caption("Uncheck Active to archive a workplace. Previous entries stay in your history.")
            choices = [None] + [k for k, v in parties.items() if v["kind"] == kind]

            def fmt(i, k=kind):
                return (
                    parties[i]["name"] + ("" if parties[i]["active"] else " (archived)")
                    if i
                    else "+ Add new " + k
                )

            pid = st.selectbox("Manage " + kind, choices, format_func=fmt, key="manage_" + kind)
            if party_form(engine, kind, parties.get(pid)):
                new_generation()
                rerun("Workplace saved")


def style():
    st.html("""<style>
    .stApp {background:#fcfdfd}
    [data-testid="stMainBlockContainer"]{max-width:1150px;padding-top:2.8rem;padding-bottom:5rem}
    [data-testid="stHeader"]{background:transparent}
    [data-testid="stSidebar"]{border-right:1px solid #e3ece9}
    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"]{padding-top:1rem}
    .brand{display:flex;align-items:center;gap:.6rem;font-weight:760;letter-spacing:-1px;font-size:1.5rem;margin:.5rem 0 1.6rem}
    .brand:before{content:"";width:28px;height:28px;border:3px solid #006659;border-radius:50%;background:linear-gradient(#006659 0 0) center 25%/2.5px 40% no-repeat,linear-gradient(30deg,transparent 41%,#006659 43% 59%,transparent 61%) 73% 70%/10px 8px no-repeat}
    .brand svg{display:none}
    [data-testid="stCaptionContainer"] p{color:#506576}
    [data-testid="stFormSubmitButton"] button{min-height:2.8rem}
    .st-key-duration [data-testid="stHorizontalBlock"]{flex-wrap:nowrap!important}
    .st-key-duration [data-testid="stColumn"]{min-width:0!important}
    .st-key-duration [data-testid="stNumberInput"] button{min-width:1.5rem!important;width:1.7rem!important}

    [data-testid="stPageLink-NavLink"]{padding:.65rem .8rem;border-radius:.65rem}
    [data-testid="stPageLink-NavLink"][aria-current="page"]{background:#d7efe7;color:#005548}
    h1,h2,h3 {letter-spacing:-.04em}
    h1 {font-size:2.15rem!important;padding-bottom:.25rem!important}
    h3{font-size:1.26rem!important}
    .summary{background:#e1f6ec;border:1px solid #c6e9da;border-radius:14px;padding:18px 20px;color:#054f47;margin:.1rem 0}
    .summary.plain{background:white;border-color:#dce8e4;color:#14283e}
    .eyebrow{font-weight:600;font-size:.92rem}
    .big{font-weight:730;font-size:clamp(1.35rem,2.8vw,2rem);letter-spacing:-.04em;overflow-wrap:anywhere}
    .sub{font-size:.9rem;line-height:1.5;overflow-wrap:anywhere}
    [data-testid="stVerticalBlockBorderWrapper"] {background:white}
    .stButton button,.stDownloadButton button{min-height:2.8rem}
    .st-key-save_shift button,.st-key-save_pay button,.st-key-save_annual button,.st-key-save_expense button{min-height:3.1rem}
    @media(max-width:680px){[data-testid="stMainBlockContainer"]{padding:3.3rem 1rem 4rem} h1{font-size:1.85rem!important} }
    </style>""")
