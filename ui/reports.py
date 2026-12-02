"""Session cards and the end-of-trip report, shared by driver and admin pages."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from drowsiness import analytics, db

from . import charts
from .common import RISK_BADGE, engine, fmt_minutes

ADVICE = {
    "High": "Frequent drowsiness signs on this trip. Plan shorter driving stints and proper rest before the next one.",
    "Medium": "Some fatigue signs. Take a break every two hours and avoid driving through your usual low-energy hours.",
    "Low": "No significant fatigue pattern on this trip.",
}


def session_cards(sessions: pd.DataFrame, key: str = "s") -> None:
    for _, s in sessions.sort_values("started_at", ascending=False).iterrows():
        title = f"{s['started_at']:%d %b %Y, %H:%M} · {fmt_minutes(s['monitored_s'])} monitored"
        with st.expander(title):
            c = st.columns(5)
            c[0].metric("Drowsy episodes", int(s["drowsy_episodes"]))
            c[1].metric("Yawns", int(s["yawns"]))
            c[2].metric("Head nods", int(s["head_nods"]))
            c[3].metric("PERCLOS", f"{s['perclos'] * 100:.1f}%")
            c[4].metric("Longest closure", f"{s['longest_closure_s']:.1f} s")
            events = db.list_events(engine(), int(s["id"]))
            if events.empty:
                st.caption("No alerts in this session.")
            else:
                st.plotly_chart(
                    charts.session_timeline(events, s["monitored_s"]),
                    width="stretch",
                    key=f"{key}_timeline_{s['id']}",
                )


def trip_report(journey: pd.Series, sessions: pd.DataFrame, key: str = "r") -> None:
    """Full report for one journey: totals, risk verdict, charts, sessions and CSV export."""
    status = "Completed" if journey["status"] == "completed" else "In progress"
    st.markdown(f"#### {journey['source']} → {journey['destination']}")
    st.caption(
        f"{status} · {journey['driver_name']} · {journey['vehicle_name']} ({journey['vehicle_number']}) · "
        f"{journey['goods_type'] or 'No goods listed'} · {journey['distance_km']:.0f} km · "
        f"{journey['start_date']:%d %b %Y}"
    )
    if sessions.empty:
        st.info("No monitoring sessions were recorded on this trip.")
        return

    k = analytics.kpis(sessions)
    risk = analytics.risk_level(k["drowsy_per_hour"], k["perclos"])
    c = st.columns(4)
    c[0].metric("Monitored", fmt_minutes(sessions["monitored_s"].sum()), border=True)
    c[1].metric("Drowsy episodes", int(sessions["drowsy_episodes"].sum()), border=True)
    c[2].metric("PERCLOS", f"{k['perclos'] * 100:.1f}%", border=True)
    c[3].metric("Fatigue level", RISK_BADGE[risk], border=True)
    c = st.columns(4)
    c[0].metric("Yawns", int(sessions["yawns"].sum()), border=True)
    c[1].metric("Head nods", int(sessions["head_nods"].sum()), border=True)
    c[2].metric("Eyes off road", int(sessions["distractions"].sum()), border=True)
    c[3].metric("Longest closure", f"{sessions['longest_closure_s'].max():.1f} s", border=True)
    st.markdown(f"**{risk} fatigue:** {ADVICE[risk]}")

    if len(sessions) > 1:
        st.plotly_chart(charts.events_per_session(sessions), width="stretch", key=f"{key}_events")
    session_cards(sessions, key=key)

    export = sessions[
        [
            "started_at",
            "ended_at",
            "monitored_s",
            "eye_closures",
            "drowsy_episodes",
            "yawns",
            "head_nods",
            "distractions",
            "face_lost",
            "alarms",
            "perclos",
            "longest_closure_s",
        ]
    ]
    st.download_button(
        "Download report (CSV)",
        export.to_csv(index=False).encode("utf-8"),
        file_name=f"trip_{int(journey['id'])}_{journey['source']}_{journey['destination']}.csv".replace(" ", "_"),
        mime="text/csv",
        key=f"{key}_csv",
    )
