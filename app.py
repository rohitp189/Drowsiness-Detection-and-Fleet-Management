"""Streamlit entry point: ``streamlit run app.py``."""

import streamlit as st

from ui import admin_pages, auth_pages, driver_pages
from ui.common import current_user

st.set_page_config(page_title="Drowsiness Detection and Fleet Management", page_icon="🚚", layout="wide")

user = current_user()
home = st.Page(auth_pages.home_page, title="Home", icon=":material/home:", default=True)

if user is None:
    pages = {
        "": [home],
        "Account": [
            st.Page(auth_pages.login_page, title="Log in", icon=":material/login:"),
            st.Page(auth_pages.register_page, title="Register", icon=":material/person_add:"),
        ],
    }
elif user["role"] == "admin":
    pages = {
        "": [home],
        "Fleet": [
            st.Page(admin_pages.fleet_page, title="Fleet overview", icon=":material/monitoring:"),
            st.Page(admin_pages.drivers_page, title="Drivers", icon=":material/badge:"),
        ],
        "Account": [st.Page(auth_pages.account_page, title="Account", icon=":material/account_circle:")],
    }
else:
    pages = {
        "": [home],
        "Driving": [
            st.Page(driver_pages.drive_page, title="Drive", icon=":material/directions_car:"),
            st.Page(driver_pages.trips_page, title="My trips", icon=":material/insights:"),
            st.Page(driver_pages.profile_page, title="Profile & vehicles", icon=":material/badge:"),
        ],
        "Account": [st.Page(auth_pages.account_page, title="Account", icon=":material/account_circle:")],
    }

if user:
    st.sidebar.caption(f"Signed in as **{user['display_name']}**")

st.navigation(pages).run()
