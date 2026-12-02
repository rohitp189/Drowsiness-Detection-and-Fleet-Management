"""Plotly figures shared by the driver and admin pages."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from drowsiness import analytics

from .common import EVENT_COLOURS, EVENT_LABELS, SERIES, style_figure


def events_per_session(sessions: pd.DataFrame) -> go.Figure:
    long = analytics.events_by_session(sessions)
    fig = px.bar(
        long,
        x="session",
        y="count",
        color="event",
        color_discrete_map=EVENT_COLOURS,
        category_orders={"event": list(EVENT_COLOURS)},
        labels={"session": "", "count": "Events", "event": ""},
        title="Events per session",
    )
    fig.update_traces(marker_line_width=0, hovertemplate="%{x}<br>%{fullData.name}: %{y}<extra></extra>")
    return style_figure(fig, legend=True)


def perclos_per_session(sessions: pd.DataFrame) -> go.Figure:
    df = sessions.assign(perclos_pct=sessions["perclos"] * 100)
    fig = px.scatter(
        df,
        x="started_at",
        y="perclos_pct",
        labels={"started_at": "", "perclos_pct": "PERCLOS (%)"},
        title="PERCLOS per session (share of time with eyes closed)",
    )
    fig.update_traces(
        marker=dict(color=SERIES[0], size=9),
        hovertemplate="%{x|%d %b %H:%M}<br>PERCLOS %{y:.1f}%<extra></extra>",
    )
    fig.add_hline(
        y=15, line_dash="dot", line_width=1, annotation_text="15% fatigue level", annotation_position="top left"
    )
    return style_figure(fig)


def session_timeline(events: pd.DataFrame, duration_s: float) -> go.Figure:
    df = events[events["kind"].isin(EVENT_LABELS)].assign(
        event=lambda d: d["kind"].map(EVENT_LABELS), minute=lambda d: d["offset_s"] / 60
    )
    order = [e for e in EVENT_COLOURS if e in set(df["event"])] or list(EVENT_COLOURS)
    fig = px.scatter(
        df,
        x="minute",
        y="event",
        color="event",
        color_discrete_map=EVENT_COLOURS,
        category_orders={"event": order},
        labels={"minute": "Minutes into session", "event": ""},
        title="Session timeline",
    )
    fig.update_traces(
        marker=dict(size=11, symbol="line-ns", line=dict(width=3)),
        hovertemplate="%{y} at %{x:.1f} min<extra></extra>",
    )
    for trace in fig.data:  # "line" markers are drawn with the outline colour
        trace.marker.line.color = trace.marker.color
    fig.update_layout(showlegend=False)
    fig.update_xaxes(range=[0, max(duration_s / 60, 1)], showgrid=True)
    return style_figure(fig, height=60 + 45 * len(order))


def driver_rates(summary: pd.DataFrame) -> go.Figure:
    df = summary.sort_values("drowsy_per_hour")
    fig = px.bar(
        df,
        x="drowsy_per_hour",
        y="driver_name",
        orientation="h",
        labels={"drowsy_per_hour": "Drowsy episodes per monitored hour", "driver_name": ""},
        title="Drowsy episodes per hour, by driver",
        text=df["drowsy_per_hour"].map("{:.2f}".format),
    )
    fig.update_traces(
        marker_color=SERIES[0],
        textposition="outside",
        cliponaxis=False,
        hovertemplate="%{y}: %{x:.2f} per hour<extra></extra>",
    )
    return style_figure(fig, height=60 + 42 * max(len(df), 3))


def weekly_trend(sessions: pd.DataFrame) -> go.Figure:
    trend = analytics.weekly_trend(sessions)
    fig = px.line(
        trend,
        x="week",
        y="drowsy_per_hour",
        markers=True,
        labels={"week": "Week starting", "drowsy_per_hour": "Episodes per hour"},
        title="Fleet drowsy episodes per hour, weekly",
        custom_data=["hours"],
    )
    fig.update_traces(
        line=dict(color=SERIES[0], width=2),
        marker=dict(size=8),
        hovertemplate="Week of %{x|%d %b}<br>%{y:.2f} per hour<br>%{customdata[0]:.1f} h monitored<extra></extra>",
    )
    return style_figure(fig)


def event_mix(sessions: pd.DataFrame) -> go.Figure:
    totals = analytics.event_totals(sessions).sort_values("per_hour")
    fig = px.bar(
        totals,
        x="per_hour",
        y="event",
        orientation="h",
        labels={"per_hour": "Events per monitored hour", "event": ""},
        title="Event mix across the fleet",
        text=totals["per_hour"].map("{:.2f}".format),
        custom_data=["count"],
    )
    fig.update_traces(
        marker_color=SERIES[0],
        textposition="outside",
        cliponaxis=False,
        hovertemplate="%{y}: %{x:.2f} per hour (%{customdata[0]} total)<extra></extra>",
    )
    return style_figure(fig)
