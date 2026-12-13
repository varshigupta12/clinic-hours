from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from clinic_hours import db


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINIC_DATA", str(tmp_path))
    for key in ("OWNER_EMAIL", "DATABASE_URL", "CLINIC_BUCKET"):
        monkeypatch.delenv(key, raising=False)
    st.cache_resource.clear()
    return AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=15).run()


def button(a, label):
    return next(b for b in a.button if b.label == label)


def test_create_clinic_and_confirm(app):
    a = app
    assert not a.exception
    a.number_input[0].set_value(7)
    a.number_input[1].set_value(30)
    a.selectbox[0].select(-1).run()
    assert not a.exception
    next(t for t in a.text_input if t.label == "Clinic name").input("Maple Clinic")
    next(t for t in a.number_input if t.label.startswith("Usual")).set_value(60.0)
    button(a, "Save and select clinic").click().run()
    assert not a.exception
    assert [n.value for n in a.number_input] == [7, 30, 60.0]
    with db.connect().connect() as c:
        assert not db.records(c)
    button(a, "Save shift").click().run()
    assert not a.exception
    with db.connect().connect() as c:
        assert next(iter(db.records(c).values()))[0].amount == 450
    button(a, "Undo").click().run()
    with db.connect().connect() as c:
        assert not db.records(c)


def test_voice(app):
    a = app
    with db.connect().begin() as conn:
        db.save_party(conn, "clinic", "Maple Clinic", 50, {})
    a.run()
    a.text_input[0].input("I worked seven hours at Maple Clinic at sixty dollars an hour").run()
    button(a, "Fill in details").click().run()
    assert not a.exception
    assert [n.value for n in a.number_input] == [7, 0, 60.0]
    assert not button(a, "Save shift").disabled


def test_hosted_without_owner_is_closed(app, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://not-a-real-host/db")
    app.run()
    assert app.error and not app.number_input


def test_owner_check(app, monkeypatch):
    monkeypatch.setenv("OWNER_EMAIL", "owner@example.test")
    app.user["is_logged_in"] = True
    app.user["email"] = "stranger@example.test"
    app.user["email_verified"] = True
    app.run()
    assert app.error and not app.number_input
    app.user["email"] = "owner@example.test"
    app.run()
    assert not app.error and app.number_input
