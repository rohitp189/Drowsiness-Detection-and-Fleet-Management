"""Fleet manager pages."""

from __future__ import annotations

import streamlit as st

from drowsiness import analytics, db
from drowsiness.auth import hash_password, password_problems

from . import charts, reports
from .common import RISK_BADGE, engine, require_role


def fleet_page() -> None:
    require_role("admin")
    st.title("Fleet overview")
    sessions = db.list_sessions(engine())
    counts = db.count_rows(engine())

    k = analytics.kpis(sessions)
    c = st.columns(5)
    c[0].metric("Drivers", counts["drivers"], border=True)
    c[1].metric("Journeys", counts["journeys"], border=True)
    c[2].metric("Hours monitored", f"{k['hours']:.1f}", border=True)
    c[3].metric("Drowsy episodes / hour", f"{k['drowsy_per_hour']:.2f}", border=True)
    c[4].metric("Fleet PERCLOS", f"{k['perclos'] * 100:.1f}%", border=True)

    if sessions.empty:
        st.info("No monitoring sessions yet.")
        return

    summary = analytics.driver_summary(sessions)
    left, right = st.columns(2)
    left.plotly_chart(charts.driver_rates(summary), width="stretch")
    right.plotly_chart(charts.weekly_trend(sessions), width="stretch")

    left, right = st.columns(2)
    left.plotly_chart(charts.event_mix(sessions), width="stretch")
    with right:
        st.markdown("**Driver risk**")
        table = summary.assign(risk=summary["risk"].map(RISK_BADGE), perclos=summary["perclos"] * 100)
        st.dataframe(
            table,
            hide_index=True,
            column_order=["driver_name", "risk", "drowsy_per_hour", "perclos", "yawns_per_hour", "hours", "sessions"],
            width="stretch",
            column_config={
                "driver_name": "Driver",
                "sessions": "Sessions",
                "hours": st.column_config.NumberColumn("Hours", format="%.1f"),
                "drowsy_per_hour": st.column_config.NumberColumn("Drowsy / h", format="%.2f"),
                "yawns_per_hour": st.column_config.NumberColumn("Yawns / h", format="%.2f"),
                "perclos": st.column_config.NumberColumn("PERCLOS %", format="%.1f"),
                "longest_closure_s": st.column_config.NumberColumn("Longest closure (s)", format="%.1f"),
                "risk": "Risk",
            },
        )
        st.caption(
            "Risk is a simple rule, not a validated score: High at 2+ drowsy episodes per hour or PERCLOS of 15%+, "
            "Medium at 0.5+ per hour or 8%+."
        )


def drivers_page() -> None:
    require_role("admin")
    st.title("Drivers")
    drivers = db.list_drivers(engine())
    if drivers.empty:
        st.info("No drivers have registered yet.")
        return

    names = {f"{r['name']} ({r['username']})": r for _, r in drivers.iterrows()}
    choice = st.selectbox("Driver", list(names))
    d = names[choice]
    driver_id = int(d["id"])

    c1, c2 = st.columns(2)
    with c1.container(border=True):
        st.markdown(f"**{d['name']}**")
        st.write(f"📧 {d['email']}  \n📞 {d['phone']}  \n📍 {d['city']}, {d['country']}")
        st.caption(f"Licence {d['license_no']} · registered {d['registered_at']:%d %b %Y}")
    with c2.container(border=True):
        sessions = db.list_sessions(engine(), driver_id=driver_id)
        k = analytics.kpis(sessions)
        m = st.columns(3)
        m[0].metric("Hours", f"{k['hours']:.1f}")
        m[1].metric("Drowsy / h", f"{k['drowsy_per_hour']:.2f}")
        m[2].metric("PERCLOS", f"{k['perclos'] * 100:.1f}%")

    st.subheader("Vehicles")
    vehicles = db.list_vehicles(engine(), driver_id)
    if vehicles.empty:
        st.caption("None.")
    else:
        st.dataframe(
            vehicles[["name", "type", "number", "owner_name"]],
            hide_index=True,
            width="stretch",
            column_config={"name": "Vehicle", "type": "Type", "number": "Registration", "owner_name": "Owner"},
        )

    st.subheader("Journeys and sessions")
    journeys = db.list_journeys(engine(), driver_id)
    if journeys.empty:
        st.caption("No journeys yet.")
    else:
        per_journey = sessions.groupby("journey_id").agg(
            sessions=("id", "count"),
            drowsy=("drowsy_episodes", "sum"),
            yawns=("yawns", "sum"),
            monitored_s=("monitored_s", "sum"),
        )
        table = journeys.join(per_journey, on="id").fillna({"sessions": 0, "drowsy": 0, "yawns": 0, "monitored_s": 0})
        table["hours"] = table["monitored_s"] / 3600
        st.dataframe(
            table[
                [
                    "start_date",
                    "source",
                    "destination",
                    "vehicle_number",
                    "goods_type",
                    "distance_km",
                    "status",
                    "sessions",
                    "hours",
                    "drowsy",
                    "yawns",
                ]
            ],
            hide_index=True,
            width="stretch",
            column_config={
                "start_date": st.column_config.DateColumn("Start", format="DD MMM YYYY"),
                "source": "From",
                "destination": "To",
                "vehicle_number": "Vehicle",
                "goods_type": "Goods",
                "distance_km": st.column_config.NumberColumn("km", format="%.0f"),
                "status": "Status",
                "sessions": st.column_config.NumberColumn("Sessions", format="%d"),
                "hours": st.column_config.NumberColumn("Hours", format="%.1f"),
                "drowsy": st.column_config.NumberColumn("Drowsy", format="%d"),
                "yawns": st.column_config.NumberColumn("Yawns", format="%d"),
            },
        )

        st.markdown("**Trip report**")
        options = {
            f"{j['start_date']:%d %b %Y} · {j['source']} → {j['destination']}": j for _, j in journeys.iterrows()
        }
        picked = options[st.selectbox("Journey", list(options), label_visibility="collapsed")]
        with st.container(border=True):
            reports.trip_report(picked, sessions[sessions["journey_id"] == picked["id"]], key="admin")

    with st.expander("Reset this driver's password"):
        with st.form("admin_reset", clear_on_submit=True):
            new = st.text_input("New password", type="password")
            submitted = st.form_submit_button("Reset password")
        if submitted:
            if problems := password_problems(new):
                st.error("Password needs " + ", ".join(problems) + ".")
            else:
                db.set_password(engine(), d["username"], hash_password(new))
                st.success(f"Password for {d['username']} has been reset. Share it with them securely.")
