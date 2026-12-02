"""Aggregations for the dashboard (pure pandas, no UI).

Counts are normalised by monitored time: ten yawns in a ten-hour shift is not
the same as ten yawns in twenty minutes, so the dashboard reports events per
hour and time-weighted PERCLOS instead of raw totals.
"""

from __future__ import annotations

import pandas as pd

EVENT_COLUMNS = {
    "drowsy_episodes": "Drowsy episodes",
    "yawns": "Yawns",
    "head_nods": "Head nods",
    "distractions": "Eyes off road",
    "face_lost": "Face lost",
}

# Heuristic bands, not clinical cut-offs. PERCLOS around 0.15 is a commonly
# cited fatigue level in driver-monitoring research.
HIGH_RISK = {"drowsy_per_hour": 2.0, "perclos": 0.15}
MEDIUM_RISK = {"drowsy_per_hour": 0.5, "perclos": 0.08}


def _hours(df: pd.DataFrame) -> pd.Series:
    return df["monitored_s"].astype(float) / 3600.0


def kpis(sessions: pd.DataFrame) -> dict[str, float]:
    if sessions.empty:
        return {"sessions": 0, "hours": 0.0, "drowsy_per_hour": 0.0, "perclos": 0.0, "alarms": 0}
    hours = _hours(sessions).sum()
    return {
        "sessions": int(len(sessions)),
        "hours": float(hours),
        "drowsy_per_hour": float(sessions["drowsy_episodes"].sum() / hours) if hours else 0.0,
        "perclos": float((sessions["perclos"] * sessions["monitored_s"]).sum() / sessions["monitored_s"].sum())
        if sessions["monitored_s"].sum()
        else 0.0,
        "alarms": int(sessions["alarms"].sum()),
    }


def risk_level(drowsy_per_hour: float, perclos: float) -> str:
    if drowsy_per_hour >= HIGH_RISK["drowsy_per_hour"] or perclos >= HIGH_RISK["perclos"]:
        return "High"
    if drowsy_per_hour >= MEDIUM_RISK["drowsy_per_hour"] or perclos >= MEDIUM_RISK["perclos"]:
        return "Medium"
    return "Low"


def driver_summary(sessions: pd.DataFrame) -> pd.DataFrame:
    """One row per driver with time-normalised rates and a heuristic risk level."""
    columns = [
        "driver_name",
        "sessions",
        "hours",
        "drowsy_per_hour",
        "yawns_per_hour",
        "perclos",
        "longest_closure_s",
        "risk",
    ]
    if sessions.empty:
        return pd.DataFrame(columns=columns)
    df = sessions.assign(hours=_hours(sessions), closed_s=sessions["perclos"] * sessions["monitored_s"])
    g = df.groupby("driver_name", as_index=False).agg(
        sessions=("id", "count"),
        hours=("hours", "sum"),
        drowsy=("drowsy_episodes", "sum"),
        yawns=("yawns", "sum"),
        closed_s=("closed_s", "sum"),
        monitored_s=("monitored_s", "sum"),
        longest_closure_s=("longest_closure_s", "max"),
    )
    g["drowsy_per_hour"] = (g["drowsy"] / g["hours"]).where(g["hours"] > 0, 0.0)
    g["yawns_per_hour"] = (g["yawns"] / g["hours"]).where(g["hours"] > 0, 0.0)
    g["perclos"] = (g["closed_s"] / g["monitored_s"]).where(g["monitored_s"] > 0, 0.0)
    g["risk"] = [risk_level(d, p) for d, p in zip(g["drowsy_per_hour"], g["perclos"], strict=False)]
    return g[columns].sort_values("drowsy_per_hour", ascending=False, ignore_index=True)


def weekly_trend(sessions: pd.DataFrame) -> pd.DataFrame:
    """Drowsy episodes per monitored hour, by week."""
    if sessions.empty:
        return pd.DataFrame(columns=["week", "hours", "drowsy_per_hour"])
    df = sessions.assign(hours=_hours(sessions), week=sessions["started_at"].dt.to_period("W").dt.start_time)
    g = df.groupby("week", as_index=False).agg(hours=("hours", "sum"), drowsy=("drowsy_episodes", "sum"))
    g["drowsy_per_hour"] = (g["drowsy"] / g["hours"]).where(g["hours"] > 0, 0.0)
    return g[["week", "hours", "drowsy_per_hour"]]


def events_by_session(sessions: pd.DataFrame) -> pd.DataFrame:
    """Long format (session, event type, count) for a stacked bar chart."""
    if sessions.empty:
        return pd.DataFrame(columns=["session", "started_at", "event", "count"])
    df = sessions.assign(session=sessions["started_at"].dt.strftime("%d %b %H:%M"))
    long = df.melt(
        id_vars=["session", "started_at"], value_vars=list(EVENT_COLUMNS), var_name="event", value_name="count"
    )
    long["event"] = long["event"].map(EVENT_COLUMNS)
    return long.sort_values("started_at", ignore_index=True)


def event_totals(sessions: pd.DataFrame) -> pd.DataFrame:
    if sessions.empty:
        return pd.DataFrame(columns=["event", "count", "per_hour"])
    hours = _hours(sessions).sum()
    rows = [
        {"event": label, "count": int(sessions[col].sum()), "per_hour": sessions[col].sum() / hours if hours else 0.0}
        for col, label in EVENT_COLUMNS.items()
    ]
    return pd.DataFrame(rows).sort_values("count", ascending=False, ignore_index=True)
