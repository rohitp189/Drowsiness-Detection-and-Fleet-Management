"""Driver pages: start a journey and monitor, trip history, profile and vehicles."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

from drowsiness import analytics, db
from drowsiness.auth import valid_email, valid_phone
from drowsiness.settings import ROOT

from . import charts, reports
from .common import engine, require_role

LOG_FILE = Path(tempfile.gettempdir()) / "drowsiness_monitor.log"


# --------------------------------------------------------------- monitoring
def _monitor_running() -> bool:
    proc = st.session_state.get("monitor_proc")
    return proc is not None and proc.poll() is None


def _start_monitor(driver_id: int, journey_id: int, camera: int, sound: bool) -> None:
    cmd = [sys.executable, "-m", "drowsiness.monitor", "--driver-id", str(driver_id), "--journey-id", str(journey_id)]
    cmd += ["--camera", str(camera)]
    if not sound:
        cmd.append("--no-sound")
    st.session_state.pop("monitor_output", None)
    with open(LOG_FILE, "w", encoding="utf-8") as log:  # the child keeps its own handle
        st.session_state.monitor_proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)


@st.fragment(run_every=2)
def _monitor_status() -> None:
    proc = st.session_state.get("monitor_proc")
    if proc is None:
        return
    if proc.poll() is None:
        st.info(
            "The monitor window is open. Look at the camera for 3 seconds to calibrate, then drive. "
            "Press **Q** in that window to finish the session.",
            icon="🎥",
        )
        if st.button("Force stop monitor"):
            proc.terminate()
        return
    st.session_state.monitor_proc = None
    output = LOG_FILE.read_text(encoding="utf-8", errors="replace") if LOG_FILE.exists() else ""
    st.session_state.monitor_output = (proc.returncode, output)
    st.rerun()


def drive_page() -> None:
    user = require_role("driver")
    driver_id = user["driver_id"]
    st.title("Drive")

    vehicles = db.list_vehicles(engine(), driver_id)
    journeys = db.list_journeys(engine(), driver_id)
    open_journeys = journeys[journeys["status"] == "planned"]

    if vehicles.empty:
        st.warning("Add a vehicle on the **Profile & vehicles** page before planning a journey.")
        return

    finished = st.session_state.get("finished_journey")
    if finished is not None and open_journeys.empty:
        done = journeys[journeys["id"] == finished]
        if not done.empty:
            st.success("Trip finished. Here is your trip report.")
            reports.trip_report(done.iloc[0], db.list_sessions(engine(), journey_id=finished), key="finished")
            st.divider()
            if st.button("Plan a new journey", type="primary"):
                st.session_state.pop("finished_journey", None)
                st.rerun()
            return

    if open_journeys.empty:
        st.subheader("Plan a journey")
        with st.form("plan_journey"):
            labels = {f"{v['name']} ({v['number']})": int(v["id"]) for _, v in vehicles.iterrows()}
            c1, c2 = st.columns(2)
            vehicle = c1.selectbox("Vehicle", list(labels))
            goods = c2.text_input("Goods", placeholder="e.g. Electronics")
            source = c1.text_input("From")
            destination = c2.text_input("To")
            start = c1.date_input("Start date", value=date.today(), min_value=date.today() - timedelta(days=1))
            end = c2.date_input("Expected end date", value=date.today() + timedelta(days=1))
            distance = c1.number_input("Distance (km)", min_value=0.0, step=10.0)
            submitted = st.form_submit_button("Create journey", type="primary")
        if submitted:
            if not source.strip() or not destination.strip():
                st.error("Enter where the journey starts and ends.")
            elif end < start:
                st.error("The end date cannot be before the start date.")
            else:
                db.create_journey(
                    engine(),
                    driver_id,
                    labels[vehicle],
                    source.strip(),
                    destination.strip(),
                    start,
                    end,
                    goods.strip(),
                    distance,
                )
                st.rerun()
        return

    journey = open_journeys.iloc[0]
    journey_id = int(journey["id"])
    st.subheader(f"{journey['source']} → {journey['destination']}")
    st.caption(
        f"{journey['vehicle_name']} ({journey['vehicle_number']}) · {journey['goods_type'] or 'No goods listed'} "
        f"· {journey['distance_km']:.0f} km · starts {journey['start_date']:%d %b %Y}"
    )

    returncode, output = st.session_state.get("monitor_output", (None, ""))
    if returncode is not None:
        if returncode == 0:
            if "Saved as session" in output:
                st.success("Session finished and saved.")
            else:
                st.warning("Session ended, but no face was tracked after calibration, so nothing was saved.")
        else:
            errors = [line for line in output.splitlines() if line.startswith("Error:")]
            st.error(errors[-1] if errors else "The monitor stopped with an error.")
        if output.strip():
            with st.expander("Monitor output"):
                st.code(output[-3000:])

    mode = st.segmented_control(
        "Source",
        ["Live webcam", "Recorded video"],
        default="Live webcam",
        key="drive_mode",
        label_visibility="collapsed",
    )
    if mode != "Recorded video":
        st.markdown("Opens the camera in its own window on this computer. The alarm plays through your speakers.")
        c1, c2, c3 = st.columns([1, 1, 2], vertical_alignment="bottom")
        camera = c1.number_input("Camera", min_value=0, max_value=9, value=0, help="0 is the built-in webcam")
        sound = c2.toggle("Sound", value=True)
        if c3.button("Start monitoring", type="primary", disabled=_monitor_running()):
            _start_monitor(driver_id, journey_id, int(camera), sound)
            st.rerun()
        _monitor_status()

    else:
        st.markdown("Upload a dashcam or phone clip of the driver's face. It is analysed with the same detector.")
        clip = st.file_uploader("Video file", type=["mp4", "avi", "mov", "mkv"])
        if clip is not None and st.button("Analyse video"):
            from drowsiness.monitor import run

            with tempfile.NamedTemporaryFile(suffix=Path(clip.name).suffix, delete=False) as tmp:
                tmp.write(clip.getbuffer())
            try:
                with st.spinner("Analysing..."):
                    summary, started, ended = run(video=tmp.name, headless=True, sound=False)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
            if summary.monitored_s <= 0:
                st.error("No face was found after calibration, so nothing was saved.")
            else:
                db.save_session(engine(), summary, started, ended, journey_id, driver_id)
                st.success(
                    f"Saved: {summary.drowsy_episodes} drowsy episodes, {summary.yawns} yawns, "
                    f"PERCLOS {summary.perclos * 100:.1f}%."
                )

    sessions = db.list_sessions(engine(), journey_id=journey_id)
    st.subheader("Sessions on this journey")
    if sessions.empty:
        st.caption("No sessions yet.")
    else:
        reports.session_cards(sessions, key="drive")

    st.divider()
    if st.button("Finish journey", disabled=_monitor_running()):
        db.complete_journey(engine(), journey_id)
        st.session_state.finished_journey = journey_id
        st.session_state.pop("monitor_output", None)
        st.rerun()


# ------------------------------------------------------------------ history
def trips_page() -> None:
    user = require_role("driver")
    st.title("My trips")
    sessions = db.list_sessions(engine(), driver_id=user["driver_id"])
    journeys = db.list_journeys(engine(), user["driver_id"])
    if sessions.empty:
        st.info("No monitored sessions yet. Start one from the **Drive** page.")
        return

    k = analytics.kpis(sessions)
    c = st.columns(4)
    c[0].metric("Sessions", k["sessions"], border=True)
    c[1].metric("Hours monitored", f"{k['hours']:.1f}", border=True)
    c[2].metric("Drowsy episodes / hour", f"{k['drowsy_per_hour']:.2f}", border=True)
    c[3].metric("PERCLOS (time-weighted)", f"{k['perclos'] * 100:.1f}%", border=True)

    left, right = st.columns(2)
    left.plotly_chart(charts.perclos_per_session(sessions), width="stretch")
    right.plotly_chart(charts.events_per_session(sessions.tail(15)), width="stretch")

    st.subheader("Journeys")
    for _, j in journeys.iterrows():
        js = sessions[sessions["journey_id"] == j["id"]]
        label = f"{j['start_date']:%d %b %Y} · {j['source']} → {j['destination']} · {len(js)} session(s)"
        if j["status"] == "planned":
            label += " · in progress"
        with st.expander(label):
            reports.trip_report(j, js, key=f"trip{j['id']}")


# ------------------------------------------------------------------ profile
def profile_page() -> None:
    user = require_role("driver")
    driver_id = user["driver_id"]
    driver = db.get_driver(engine(), driver_id)
    st.title("Profile & vehicles")

    with st.form("profile"):
        c1, c2 = st.columns(2)
        c1.text_input("Name", value=driver["name"], disabled=True)
        c2.text_input("Licence", value=driver["license_no"], disabled=True)
        email = c1.text_input("Email", value=driver["email"])
        phone = c2.text_input("Phone", value=driver["phone"])
        city = c1.text_input("City", value=driver["city"] or "")
        country = c2.text_input("Country", value=driver["country"] or "")
        address = st.text_area("Address", value=driver["address"] or "")
        saved = st.form_submit_button("Save changes")
    if saved:
        if not valid_email(email) or not valid_phone(phone):
            st.error("Check the email and phone number.")
        elif email.strip() != driver["email"] and db.email_taken(engine(), email.strip()):
            st.error("Another account uses that email.")
        else:
            db.update_driver(
                engine(),
                driver_id,
                email=email.strip(),
                phone=phone.strip(),
                city=city.strip(),
                country=country.strip(),
                address=address.strip(),
            )
            st.success("Saved.")

    st.subheader("Vehicles")
    vehicles = db.list_vehicles(engine(), driver_id)
    if vehicles.empty:
        st.caption("No vehicles yet.")
    for _, v in vehicles.iterrows():
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown(f"**{v['name']}** · {v['type']} · `{v['number']}` · owner {v['owner_name']}")
        if c2.button("Remove", key=f"del_{v['id']}"):
            db.delete_vehicle(engine(), int(v["id"]), driver_id)
            st.rerun()

    with st.form("add_vehicle", clear_on_submit=True):
        st.markdown("**Add a vehicle**")
        c1, c2 = st.columns(2)
        name = c1.text_input("Name / model", placeholder="Tata Signa 4825")
        vtype = c2.selectbox("Type", ["Truck", "Van", "Bus", "Car", "Other"])
        number = c1.text_input("Registration number", placeholder="MH12AB1234")
        owner = c2.text_input("Owner", value=driver["name"])
        added = st.form_submit_button("Add vehicle")
    if added:
        number = number.strip().upper().replace(" ", "")
        if not name.strip() or not number or not owner.strip():
            st.error("Fill in the name, registration number and owner.")
        elif db.vehicle_number_taken(engine(), number):
            st.error("That registration number is already registered.")
        else:
            db.add_vehicle(engine(), driver_id, name.strip(), vtype, number, owner.strip())
            st.rerun()
