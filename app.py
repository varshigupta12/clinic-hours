"""Streamlit entry point. All data access follows the owner check."""

import os

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from clinic_hours import db, pages
from clinic_hours.ui import settings_page, ss, style

st.set_page_config(
    page_title="Clinic Hours", page_icon=":material/schedule:", layout="wide", menu_items={}
)
style()


def authorize():
    owner = os.getenv("OWNER_EMAIL", "").strip().casefold()
    if not owner:
        if (
            st.get_option("server.address") not in ("127.0.0.1", "localhost", "::1")
            or os.getenv("DATABASE_URL")
            or os.getenv("CLINIC_BUCKET")
        ):
            st.error("Configure OWNER_EMAIL and OpenID Connect before using hosted mode.")
            st.stop()
        return
    if not st.user.is_logged_in:
        st.title("Clinic Hours")
        if st.button("Sign in with Google", type="primary"):
            st.login()
        st.stop()
    if (
        str(st.user.to_dict().get("email", "")).casefold() != owner
        or st.user.to_dict().get("email_verified") is not True
    ):
        st.error("This account does not have access.")
        if st.button("Sign out"):
            st.logout()
        st.stop()


@st.cache_resource
def database():
    return db.connect()


def display():
    engine = database()
    with engine.connect() as conn:
        parties = db.all_parties(conn)
        entries = db.records(conn)
        owner = db.settings(conn)
    rows = [r for r, _ in entries.values()]
    match ss.page:
        case "Home":
            pages.home(engine, parties, entries)
        case "Hours History":
            pages.history(engine, parties, entries)
        case "Expenses":
            pages.expenses(engine, parties, entries)
        case "Taxes":
            pages.taxes(parties, rows)
        case "Insights":
            pages.insights(engine, parties, rows)
        case "Settings":
            settings_page(engine, parties, owner)


authorize()
routes = {
    "Home": "home",
    "Hours History": "history",
    "Taxes": "account_balance",
    "Expenses": "receipt_long",
    "Insights": "bar_chart",
    "Settings": "settings",
}
ss.pages = {
    label: st.Page(
        display,
        title=label,
        icon=f":material/{icon}:",
        url_path=label.lower().replace(" ", "-"),
        default=label == "Home",
    )
    for label, icon in routes.items()
}
page = st.navigation(list(ss.pages.values()), position="hidden")
if page.title != ss.get("page"):
    ss.pop("editing", None)
    ss.pop("last", None)
    ss.page = page.title
with st.sidebar:
    st.html("""<div class="brand">Clinic Hours</div>""")
    for title, link in ss.pages.items():
        if title == "Settings":
            st.divider()
        st.page_link(link)
    st.space("large")
    st.caption("Ontario · CAD")
    if os.getenv("OWNER_EMAIL"):
        if st.button("Sign out"):
            st.logout()
    else:
        st.caption("Local workspace")
if msg := ss.pop("notice", None):
    st.toast(msg)
try:
    page.run()
except ValueError as exc:
    st.warning(str(exc))
except SQLAlchemyError:
    st.error("Couldn't complete the database operation. Check the connection and refresh your records.")
