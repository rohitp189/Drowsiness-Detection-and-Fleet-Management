"""Home, login, registration and account pages."""

from __future__ import annotations

from datetime import date

import streamlit as st

from drowsiness import db
from drowsiness.auth import check_password, hash_password, password_problems, valid_email, valid_phone, valid_username
from drowsiness.settings import ASSETS_DIR

from .common import current_user, engine


def home_page() -> None:
    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        st.title("Drowsiness Detection and Fleet Management")
        st.markdown(
            "Real-time fatigue monitoring for drivers, with a fleet dashboard for managers. "
            "A webcam watches the driver's eyes, mouth and head pose; the system sounds an alarm "
            "when the eyes stay closed or the head drops, and logs every session for review."
        )
        user = current_user()
        if user:
            st.success(f"Logged in as **{user['display_name']}**. Use the sidebar to continue.")
        else:
            st.info("Log in from the sidebar, or register as a new driver.")
    with right:
        st.image(str(ASSETS_DIR / "hero.jpg"), width="stretch")

    st.subheader("How it works")
    cols = st.columns(4)
    steps = [
        ("1. Calibrate", "The first 3 seconds learn the driver's normal open-eye ratio and head position."),
        (
            "2. Measure",
            "MediaPipe tracks 478 face landmarks per frame to compute eye and mouth ratios and head angles.",
        ),
        (
            "3. Alert",
            "Eyes closed for 1.5 s or a head nod triggers a looping alarm; yawns and looking away give a warning.",
        ),
        ("4. Review", "Each session is saved with PERCLOS, event counts and a timeline for drivers and managers."),
    ]
    for col, (title, text) in zip(cols, steps, strict=False):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)

    st.subheader("What is measured")
    st.markdown(
        """
| Signal | Measure | Triggers |
|---|---|---|
| Eye closure | Eye aspect ratio (EAR) under a per-driver threshold | Drowsy alarm after 1.5 s closed |
| PERCLOS | Share of the last 60 s with eyes closed | Fatigue warning at 15% |
| Yawn | Mouth aspect ratio (MAR) above 0.6 for 1 s | Warning |
| Head nod | Pitch more than 20° from the calibrated pose for 1.5 s | Alarm |
| Eyes off road | Yaw more than 35° from the calibrated pose for 2 s | Warning |
"""
    )


def login_page() -> None:
    st.title("Log in")
    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary")
    if not submitted:
        st.caption("Forgot your password? Ask your fleet admin to reset it.")
        return
    user = db.get_user(engine(), username.strip())
    if not user or not check_password(password, user["password_hash"]):
        st.error("Wrong username or password.")
        return
    display_name = "Admin"
    if user["role"] == "driver":
        driver = db.get_driver(engine(), user["driver_id"])
        display_name = driver["name"] if driver else username
    st.session_state.user = {
        "username": user["username"],
        "role": user["role"],
        "driver_id": user["driver_id"],
        "display_name": display_name,
    }
    st.rerun()


def register_page() -> None:
    st.title("Register as a driver")
    with st.form("register", clear_on_submit=False):
        c1, c2 = st.columns(2)
        username = c1.text_input("Username", max_chars=30, help="3-30 letters, numbers, dots, dashes or underscores")
        name = c2.text_input("Full name", max_chars=80)
        email = c1.text_input("Email", max_chars=120)
        phone = c2.text_input("Phone", max_chars=20)
        license_no = c1.text_input("Driving licence number", max_chars=30)
        gender = c2.selectbox("Gender", ["Male", "Female", "Other", "Prefer not to say"])
        dob = c1.date_input("Date of birth", value=date(1990, 1, 1), min_value=date(1940, 1, 1), max_value=date.today())
        city = c2.text_input("City", max_chars=60)
        country = c1.text_input("Country", value="India", max_chars=60)
        address = st.text_area("Address", max_chars=200)
        c1, c2 = st.columns(2)
        password = c1.text_input("Password", type="password")
        confirm = c2.text_input("Confirm password", type="password")
        st.caption("Password: 8+ characters with upper and lower case letters, a number and a special character.")
        submitted = st.form_submit_button("Register", type="primary")
    if not submitted:
        return

    errors = []
    if not all(x.strip() for x in (username, name, email, phone, license_no, city, country)):
        errors.append("Please fill in every field.")
    if username and not valid_username(username):
        errors.append("Username can only use letters, numbers, dots, dashes and underscores (3-30).")
    if email and not valid_email(email):
        errors.append("That email address does not look right.")
    if phone and not valid_phone(phone):
        errors.append("Phone should be 7-15 digits.")
    if problems := password_problems(password):
        errors.append("Password needs " + ", ".join(problems) + ".")
    if password != confirm:
        errors.append("Passwords do not match.")
    if not errors and db.username_taken(engine(), username.strip()):
        errors.append("That username is taken.")
    if not errors and db.email_taken(engine(), email.strip()):
        errors.append("An account with that email already exists.")
    if errors:
        for e in errors:
            st.error(e)
        return

    db.create_driver(
        engine(),
        username=username.strip(),
        password_hash=hash_password(password),
        name=name.strip(),
        email=email.strip(),
        phone=phone.strip(),
        address=address.strip(),
        gender=gender,
        dob=dob,
        city=city.strip(),
        country=country.strip(),
        license_no=license_no.strip(),
    )
    st.success("Registered. You can now log in.")


def account_page() -> None:
    user = current_user()
    st.title("Account")
    st.write(f"Logged in as **{user['username']}** ({user['role']}).")
    with st.form("change_password", clear_on_submit=True):
        st.subheader("Change password")
        old = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submitted = st.form_submit_button("Update password")
    if submitted:
        record = db.get_user(engine(), user["username"])
        if not record or not check_password(old, record["password_hash"]):
            st.error("Current password is wrong.")
        elif problems := password_problems(new):
            st.error("New password needs " + ", ".join(problems) + ".")
        elif new != confirm:
            st.error("New passwords do not match.")
        elif old == new:
            st.error("New password must be different.")
        else:
            db.set_password(engine(), user["username"], hash_password(new))
            st.success("Password updated.")
    st.divider()
    if st.button("Log out"):
        st.session_state.clear()
        st.rerun()
