"""Shared Streamlit helpers: database engine, session user, chart styling."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
from sqlalchemy.engine import Engine

from drowsiness import db

# Categorical colours in a fixed order (validated for colour-blind separation).
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
EVENT_COLOURS = {
    "Drowsy episodes": SERIES[0],
    "Yawns": SERIES[1],
    "Head nods": SERIES[2],
    "Eyes off road": SERIES[3],
    "Face lost": SERIES[4],
}
EVENT_LABELS = {
    "drowsy": "Drowsy episodes",
    "yawn": "Yawns",
    "head_nod": "Head nods",
    "distraction": "Eyes off road",
    "face_lost": "Face lost",
}
RISK_BADGE = {"High": "🔴 High", "Medium": "🟠 Medium", "Low": "🟢 Low"}


@st.cache_resource
def engine() -> Engine:
    return db.get_engine()


def current_user() -> dict | None:
    return st.session_state.get("user")


def require_role(role: str) -> dict:
    user = current_user()
    if not user or user["role"] != role:
        st.error("Please log in to view this page.")
        st.stop()
    return user


def style_figure(fig: go.Figure, height: int = 320, legend: bool = False) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=84 if legend else 40, b=8),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=None),
        title=dict(y=1.0, yref="container", yanchor="top", pad=dict(t=8)),
        hoverlabel=dict(namelength=-1),
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridwidth=1, zeroline=False, rangemode="tozero")
    return fig


def fmt_minutes(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} s"
    minutes = seconds / 60
    return f"{minutes / 60:.1f} h" if minutes >= 90 else f"{minutes:.0f} min"
